"""Phase 1: fit the HPH+ mesh (P, 5939 verts) onto the HPH male head (M, 3598 verts). See PLAN.md, Phase 1.

How it works (each step was chosen after the simpler ones failed; NOTES.md, "Fit", has the numbers and renders):
    1. displacement_field: for every HPH female (F) vertex, the point on M with the same UV. Right on the face
       (eyes, nose, lips land on the male features), wrong on the scalp, where the two UV layouts differ.
    2. register_female: non-rigid ICP of F onto M. Smoothness on the displacement, UV landmarks on the front of the
       face, closest points elsewhere (only where the surfaces face the same way), nothing inside the mouth.
    3. transplant_mouth: F's own closed mouth, moved by one similarity transform, replaces the registered one.
    4. fit_male: every P vertex moves with the F point it is bound to (heads.closest_on_mesh, as heads.HPHPlus binds
       HPH+ to HPH), so HPH+'s refinement rides along; then snap_neck seals the neck to M's neck boundary.
    5. male_weights: Head/Spine2 skin weights from M, through a binding of the new mesh to M.

Arrays are numpy: verts (n, 3) float, tris (f, 3) int, uvs (n, 2) float per vertex (NIF layout).
"""
from collections import defaultdict, deque
from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as sla
from scipy.spatial import cKDTree

from . import hph_tool_path


def _heads():
    hph_tool_path()
    import heads
    return heads


@dataclass
class Mesh:
    verts: np.ndarray
    tris: np.ndarray
    uvs: np.ndarray

    def __post_init__(self):
        self.verts = np.asarray(self.verts, dtype=float)
        self.tris = np.asarray(self.tris, dtype=np.int64)
        self.uvs = np.asarray(self.uvs, dtype=float)


@dataclass
class Binding:
    """Where each vertex of one mesh sits on another mesh's surface."""
    tri: np.ndarray        # (n,) triangle index on the target mesh
    bary: np.ndarray       # (n, 3) barycentric weights in that triangle
    dist: np.ndarray       # (n,) distance from the query point to that surface point (3D or UV, see the producer)

    def corners(self, target_tris):
        """(n, 3) vertex indices of the bound triangles."""
        return np.asarray(target_tris)[self.tri]

    def interpolate(self, target_tris, values):
        """Per-vertex `values` of the target mesh (positions, UVs, deltas, weights) blended at each bound point."""
        v = np.asarray(values, dtype=float)
        c = self.corners(target_tris)
        b = self.bary.reshape(self.bary.shape + (1,) * (v.ndim - 1))
        return (v[c] * b).sum(axis=1)


@dataclass
class FitResult:
    verts: np.ndarray                  # (n, 3) the new head, HPH+ topology
    m_binding: Binding                 # new verts on M (for weights and TRI morphs)
    stats: dict = field(default_factory=dict)   # English keys -> numbers, for the report


# ---------------------------------------------------------------- helpers

def weld_groups(verts, decimals=4):
    """Index of the position group of every vertex (verts at the same position share one)."""
    _, inv = np.unique(np.round(np.asarray(verts, dtype=float), decimals), axis=0, return_inverse=True)
    return inv.ravel()


def weld_average(values, groups):
    """`values` averaged within each weld group."""
    v = np.asarray(values, dtype=float)
    acc = np.zeros((groups.max() + 1,) + v.shape[1:])
    np.add.at(acc, groups, v)
    cnt = np.bincount(groups, minlength=len(acc)).reshape((-1,) + (1,) * (v.ndim - 1))
    return (acc / np.maximum(cnt, 1))[groups]


def vertex_neighbours(tris, n):
    nb = [set() for _ in range(n)]
    for a, b, c in np.asarray(tris):
        nb[a].update((b, c))
        nb[b].update((a, c))
        nb[c].update((a, b))
    return nb


def boundary_edges(tris):
    """Edges used by exactly one triangle, as an (e, 2) array."""
    count = defaultdict(int)
    for t in np.asarray(tris):
        for i in range(3):
            a, b = int(t[i]), int(t[(i + 1) % 3])
            count[(min(a, b), max(a, b))] += 1
    return np.array([e for e, k in count.items() if k == 1], dtype=np.int64).reshape(-1, 2)


def boundary_components(tris):
    """Open edges grouped into connected components: [(edges (e, 2), verts)], one per hole (neck, mouth ring,
    eye and ear openings)."""
    e = boundary_edges(tris)
    parent = {}

    def find(a):
        while parent.setdefault(a, a) != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for a, b in e:
        parent[find(a)] = find(b)
    groups = defaultdict(list)
    for i, (a, b) in enumerate(e):
        groups[find(a)].append(i)
    return [(e[idx], np.unique(e[idx])) for idx in groups.values()]


def neck_boundary(verts, tris):
    """(edges, verts) of the neck opening.

    In a NIF every UV seam is a cut (its verts are duplicated), so open edges include all UV seams. On the mesh welded
    by position only the real openings stay open (neck, mouth ring); the neck is the lowest. Returns its edges in
    the original indexing, and every vertex at a neck position (seam copies included)."""
    v = np.asarray(verts, dtype=float)
    g = weld_groups(v)
    rep = np.zeros(g.max() + 1, dtype=np.int64)
    rep[g] = np.arange(len(g))                       # one representative original vertex per position
    wt = g[np.asarray(tris)]
    wt = wt[(wt[:, 0] != wt[:, 1]) & (wt[:, 1] != wt[:, 2]) & (wt[:, 0] != wt[:, 2])]
    comps = boundary_components(wt)
    edges, groups = min(comps, key=lambda c: v[rep[c[1]], 2].mean())
    return rep[edges], np.nonzero(np.isin(g, groups))[0]


def _closest_on_segments(points, a, b):
    """For each point, the closest point on any segment a[i]-b[i]: (point (n, 3), segment index, t, distance)."""
    ab = b - a
    t = ((points[:, None, :] - a[None]) * ab[None]).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-12)[None]
    t = np.clip(t, 0, 1)
    q = a[None] + t[..., None] * ab[None]
    d = np.linalg.norm(q - points[:, None, :], axis=2)
    j = d.argmin(axis=1)
    r = np.arange(len(points))
    return q[r, j], j, t[r, j], d[r, j]


# ---------------------------------------------------------------- the fit

def bind_to_female(p: Mesh, f: Mesh) -> Binding:
    """Bind every HPH+ vertex to its closest point on HPH female, with the lip-seam side tie-break."""
    h = _heads()
    tri, bary, dist = h.closest_on_mesh(p.verts, f.verts, f.tris, side=h.side_points(p.verts, p.tris))
    return Binding(tri, bary, dist)


def bind_to_mesh(src: Mesh, target: Mesh) -> Binding:
    """Any mesh's verts bound to `target`'s surface, closest point with the side tie-break."""
    return bind_to_female(src, target)


def uv_lookup(uv_points, m: Mesh, hint_positions, hint_normals=None, k=32, tol=1e-6) -> Binding:
    """For each UV point, the triangle of M containing it (UV space) and its barycentric weights.

    Where UV islands overlap or mirror (front and back of the ears, inner and outer lips, eyelids), several triangles
    contain the point. Those facing away from `hint_normals` are dropped (when any candidate faces the right way), then
    the one whose 3D point is closest to `hint_positions` wins. A point in no triangle (a UV gap) takes the nearest
    triangle in UV space. `dist` is the UV distance from the point to the chosen triangle (0 when inside)."""
    h = _heads()
    uv3 = np.c_[m.uvs, np.zeros(len(m.uvs))]
    cen = uv3[m.tris].mean(axis=1)
    pts = np.c_[np.asarray(uv_points, dtype=float), np.zeros(len(uv_points))]
    _, cand = cKDTree(cen).query(pts, k=k)
    a, b, c = (uv3[m.tris[cand][..., i]] for i in range(3))
    bary = h._closest_bary(pts[:, None, :], a, b, c)
    q = bary[..., 0:1] * a + bary[..., 1:2] * b + bary[..., 2:3] * c
    duv = np.linalg.norm(q - pts[:, None, :], axis=2)
    p3 = sum(bary[..., i:i + 1] * m.verts[m.tris[cand][..., i]] for i in range(3))
    d3 = np.linalg.norm(p3 - np.asarray(hint_positions, dtype=float)[:, None, :], axis=2)
    near = duv <= duv.min(axis=1, keepdims=True) + tol
    if hint_normals is not None:
        mv = m.verts[m.tris]
        tn = np.cross(mv[:, 1] - mv[:, 0], mv[:, 2] - mv[:, 0])
        tn /= np.maximum(np.linalg.norm(tn, axis=1, keepdims=True), 1e-12)
        facing = (tn[cand] * np.asarray(hint_normals, dtype=float)[:, None, :]).sum(-1) > 0
        ok = near & facing
        near = np.where(ok.any(axis=1, keepdims=True), ok, near)
    best = np.where(near, d3, np.inf).argmin(axis=1)
    r = np.arange(len(pts))
    return Binding(cand[r, best], bary[r, best], duv[r, best])


def displacement_field(f: Mesh, m: Mesh):
    """F -> M displacement per F vertex, through the shared UV layout. Returns (D (n, 3), binding, stats)."""
    normals = _heads().welded_normals(f.verts, f.tris)
    bind = uv_lookup(f.uvs, m, f.verts, normals)
    # Second pass: a smooth version of the first field moves the hints most of the way to M, so the nearest-in-3D
    # tie-break compares like with like where the heads differ by more than the thickness of a lip or ear.
    D1 = smooth_field(bind.interpolate(m.tris, m.verts) - f.verts, f.tris, 30)
    bind = uv_lookup(f.uvs, m, f.verts + D1, normals)
    target = bind.interpolate(m.tris, m.verts)
    D = weld_average(target - f.verts, weld_groups(f.verts))
    stats = {
        "uv miss median": float(np.median(bind.dist)), "uv miss max": float(bind.dist.max()),
        "uv misses > 0.005": int((bind.dist > 0.005).sum()),
        "F->M displacement median": float(np.median(np.linalg.norm(D, axis=1))),
        "F->M displacement max": float(np.linalg.norm(D, axis=1).max()),
    }
    return D, bind, stats


def smooth_field(D, tris, iterations=0, keep=None):
    """Optional Laplacian smoothing of a per-vertex field (iterations=0: unchanged). `keep`: verts held fixed."""
    D = np.asarray(D, dtype=float).copy()
    if not iterations:
        return D
    nb = vertex_neighbours(tris, len(D))
    for _ in range(iterations):
        avg = np.array([D[list(n)].mean(axis=0) if n else D[i] for i, n in enumerate(nb)])
        if keep is not None:
            avg[keep] = D[keep]
        D = 0.5 * D + 0.5 * avg
    return D


def snap_neck(verts, p: Mesh, m: Mesh, *, relax_rings=4):
    """Move the fitted head's neck opening onto M's; fade the correction over `relax_rings` rings.

    Each boundary vertex goes to the closest point on M's boundary edges, which keeps the loop's order (both loops
    run round the same neck), so nothing folds. Returns (verts, stats)."""
    verts = np.asarray(verts, dtype=float).copy()
    _, pb = neck_boundary(p.verts, p.tris)
    me, _ = neck_boundary(m.verts, m.tris)
    before = _closest_on_segments(verts[pb], m.verts[me[:, 0]], m.verts[me[:, 1]])
    # Seam copies of a boundary vertex (same position, other UV) move with it and count as boundary.
    g = weld_groups(p.verts)
    gcorr = np.zeros((g.max() + 1, 3))
    gcorr[g[pb]] = before[0] - verts[pb]
    on = np.zeros(g.max() + 1, bool)
    on[g[pb]] = True
    fixed = np.nonzero(on[g])[0]
    corr = np.zeros_like(verts)
    corr[fixed] = gcorr[g[fixed]]
    # Spread inward: ring r keeps (1 - r / (relax_rings + 1)) of the average correction of its ring r-1 neighbours.
    nb = vertex_neighbours(p.tris, len(verts))
    ring = np.full(len(verts), -1)
    ring[fixed] = 0
    dq = deque(fixed.tolist())
    while dq:
        v = dq.popleft()
        if ring[v] >= relax_rings:
            continue
        for u in nb[v]:
            if ring[u] < 0:
                ring[u] = ring[v] + 1
                dq.append(u)
    for r in range(1, relax_rings + 1):
        idx = np.nonzero(ring == r)[0]
        for v in idx:
            src = [u for u in nb[v] if ring[u] == r - 1]
            corr[v] = np.mean(corr[src], axis=0) * (1 - r / (relax_rings + 1))
    inner = ring > 0
    corr[inner] = weld_average(corr, g)[inner]          # inner seam copies agree too
    verts += corr
    after = _closest_on_segments(verts[pb], m.verts[me[:, 0]], m.verts[me[:, 1]])
    return verts, {"neck gap before max": float(before[3].max()), "neck gap before median": float(np.median(before[3])),
                   "neck gap after max": float(after[3].max()), "neck verts": int(len(pb))}


# ---------------------------------------------------------------- F -> M registration (non-rigid ICP)

# The mouth of the HPH heads, in their shared model space (+y is where the face points, +z up). The tool only runs on
# the exact HPH layouts (sources.py checks vertex and triangle counts), so a fixed box is safe here.
MOUTH_BOX = ((0.0, 7.5, 118.7), (2.6, 2.0, 1.0))          # centre, half-sizes; y > 5.5


@dataclass
class Settings:
    """Registration knobs (defaults measured on HPH 1.4 + HPH+ 1.1; see NOTES.md, "Fit")."""
    stiffness: tuple = (50, 20, 10, 5, 2, 1, 0.5)   # smoothness schedule, high to low
    inner: int = 3                                    # closest-point updates per stiffness step
    landmark_weight: float = 10.0                     # UV correspondences on the face
    max_normal_angle: float = 60.0                    # closest points must face within this of the surface
    max_distance: float = 3.0
    mouth_core: float = 0.6                           # mouth transplant: fully moved within this of the lip seam
    mouth_ring: float = 1.0                           # ... blended out to here
    neck_rings: int = 4


class WeldedGraph:
    """Vertices merged by position (UV seams, the lip seam) with their uniform graph Laplacian."""

    def __init__(self, mesh: Mesh):
        self.g = weld_groups(mesh.verts)
        self.n = int(self.g.max()) + 1
        self.count = np.bincount(self.g, minlength=self.n)
        edges = set()
        for t in self.g[mesh.tris]:
            for i in range(3):
                a, b = int(t[i]), int(t[(i + 1) % 3])
                if a != b:
                    edges.add((min(a, b), max(a, b)))
        e = np.array(sorted(edges))
        deg = np.bincount(e.ravel(), minlength=self.n).astype(float)
        adj = sp.coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])),
                            shape=(self.n, self.n)).tocsr()
        self.L = (sp.diags(deg) - adj).tocsr()

    def reduce(self, values):
        """Per-vertex values -> per-welded-vertex means."""
        v = np.asarray(values, dtype=float)
        acc = np.zeros((self.n,) + v.shape[1:])
        np.add.at(acc, self.g, v)
        return acc / self.count.reshape((-1,) + (1,) * (v.ndim - 1))

    def any(self, mask):
        out = np.zeros(self.n, bool)
        out[self.g[np.asarray(mask, bool)]] = True
        return out


def _face_normals(verts, tris):
    n = np.cross(verts[tris[:, 1]] - verts[tris[:, 0]], verts[tris[:, 2]] - verts[tris[:, 0]])
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def _folded(base, moved, tris, deg=60.0):
    """Verts of triangles that turn more than `deg` going from `base` to `moved`."""
    d = (_face_normals(base, tris) * _face_normals(moved, tris)).sum(axis=1)
    out = np.zeros(len(base), bool)
    out[tris[d < np.cos(np.radians(deg))].ravel()] = True
    return out


def mouth_regions(f: Mesh, landmarks):
    """(in mouth box, lip seam verts, mouth interior verts, distance to the lip seam) on F.

    The lip seam is F's coincident upper/lower lip verts. The interior is everything in the mouth box that isn't a
    face landmark: inner lips and the mouth bag, which the closest-point term would pull onto the wrong male surfaces."""
    c, hs = (np.asarray(x) for x in MOUTH_BOX)
    box = np.all(np.abs(f.verts - c) < hs, axis=1) & (f.verts[:, 1] > 5.5)
    g = weld_groups(f.verts)
    seam = box & (np.bincount(g)[g] > 1)
    dist, _ = cKDTree(f.verts[seam]).query(f.verts)
    return box, seam, box & ~landmarks, dist


def register_female(f: Mesh, m: Mesh, s: Settings = None):
    """HPH female deformed onto HPH male: (verts (n, 3), stats).

    Non-rigid ICP: a smoothness term on the displacement (Laplacian of HPH female's shape), relaxed step by step;
    UV-correspondence landmarks on the front of the face (where the two UV layouts agree), and closest points on M
    everywhere else that faces the same way. The mouth interior gets neither and follows its surroundings."""
    s = s or Settings()
    h = _heads()
    W = WeldedGraph(f)
    D0, _, stats = displacement_field(f, m)
    nF = h.welded_normals(f.verts, f.tris)
    face = (f.verts[:, 1] > 1.0) & (nF[:, 1] > 0.2) & ~_dilate(_folded(f.verts, f.verts + D0, f.tris, 60.0), f, 1)
    _, _, interior, _ = mouth_regions(f, face)
    lm = W.any(face) * s.landmark_weight
    targets = W.reduce(f.verts + D0)
    X0 = W.reduce(f.verts)
    LtL = (W.L.T @ W.L).tocsr()
    rest = LtL @ X0
    mn = h.welded_normals(m.verts, m.tris)
    X = X0.copy()
    for stiff in s.stiffness:
        for _ in range(s.inner):
            xv = X[W.g]
            tri, bary, dist = h.closest_on_mesh(xv, m.verts, m.tris)
            cp = (m.verts[m.tris[tri]] * bary[..., None]).sum(axis=1)
            nm = (mn[m.tris[tri]] * bary[..., None]).sum(axis=1)
            ok = ((nm * h.welded_normals(xv, f.tris)).sum(axis=1) > np.cos(np.radians(s.max_normal_angle)))
            ok &= (dist < s.max_distance) & ~interior
            wc = W.reduce(ok.astype(float))
            A = (stiff * LtL + sp.diags(wc + lm)).tocsc()
            rhs = stiff * rest + wc[:, None] * W.reduce(cp) + lm[:, None] * targets
            lu = sla.splu(A)
            X = np.column_stack([lu.solve(rhs[:, k]) for k in range(3)])
    out = X[W.g]
    stats["face landmarks"] = int(face.sum())
    stats["landmark error median"] = float(np.median(np.linalg.norm(out - (f.verts + D0), axis=1)[face]))
    out = transplant_mouth(f, out, face, s)
    return out, stats


def _dilate(mask, mesh: Mesh, rings):
    nb = vertex_neighbours(mesh.tris, len(mesh.verts))
    g = weld_groups(mesh.verts)
    m = np.asarray(mask, bool).copy()
    for _ in range(rings):
        grow = m.copy()
        for i in np.nonzero(m)[0]:
            grow[list(nb[i])] = True
        m = weld_average(grow.astype(float), g) > 0
    return m


def _similarity(a, b):
    """The rotation + uniform scale + translation taking points a onto b (least squares), as a function."""
    ca, cb = a.mean(axis=0), b.mean(axis=0)
    u, sv, vt = np.linalg.svd((a - ca).T @ (b - cb))
    d = np.diag([1.0, 1.0, np.sign(np.linalg.det(u @ vt))])
    r = (u @ d @ vt).T
    scale = (sv * np.diag(d)).sum() / ((a - ca) ** 2).sum()
    return lambda x: scale * (np.asarray(x) - ca) @ r.T + cb


def transplant_mouth(f: Mesh, registered, landmarks, s: Settings):
    """Replace the registered mouth with HPH female's own closed mouth, moved by one similarity transform.

    The inner lips can't be registered (HPH male's lips close at a crease in front of an open mouth ring, HPH female's
    at a welded seam), and deforming them crumples the lip line. So the mouth within `mouth_core` of the lip seam (and
    the interior) is HPH female's, fitted to where the registration put the ring around it, and blended out to
    `mouth_ring`."""
    _, _, interior, dist = mouth_regions(f, landmarks)
    ring = (dist >= s.mouth_core) & (dist < s.mouth_ring) & ~interior
    moved = _similarity(f.verts[ring], registered[ring])(f.verts)
    w = np.clip((s.mouth_ring - dist) / (s.mouth_ring - s.mouth_core), 0, 1)
    w[interior] = 1
    w = w * w * (3 - 2 * w)
    out = registered * (1 - w[:, None]) + moved * w[:, None]
    return weld_average(out, weld_groups(f.verts))


LIP_Z = 118.65            # HPH male's lip line (and the fitted head's, which follows it)
LIP_ANCHOR = 1.3          # lip_side: face above/below the lip line by this much is pinned upper/lower
LIP_REGION = ((0.0, 7.5, LIP_Z), (3.2, 3.5, 1.4))   # split_mouth_binding: centre, half-sizes; y > 4


def lip_side(mesh: Mesh, lip_z=LIP_Z):
    """Per vertex, 1 for the upper lip side of the mouth, 0 for the lower (a harmonic field on the welded mesh).

    The face well above the lip line is pinned at 1, well below at 0; the mouth opening is a cut in the mesh, so the
    field jumps across it and 0.5 separates the lips, meeting at the corners."""
    w = WeldedGraph(mesh)
    x = w.reduce(mesh.verts)
    near = (np.abs(x[:, 0]) < 3.5) & (x[:, 1] > 3.0)
    up = near & (x[:, 2] > lip_z + LIP_ANCHOR)
    lo = near & (x[:, 2] < lip_z - LIP_ANCHOR)
    fixed = up | lo
    val = up.astype(float)
    fi, fx = np.nonzero(~fixed)[0], np.nonzero(fixed)[0]
    L = w.L.tocsr()
    val[fi] = sla.spsolve(L[fi][:, fi].tocsc(), -(L[fi][:, fx] @ val[fx]))
    return val[w.g]


def split_mouth_binding(new: Mesh, m: Mesh, binding: Binding) -> Binding:
    """The binding with the lips rebound: upper-lip verts only onto HPH male's upper lip, lower onto lower.

    Plain closest points bind HPH+ lip verts near the lip line to whichever male lip is nearer, so a morph that parts
    or shifts the lips (Overbite, OrcRace) tears HPH+'s lips into slabs."""
    h = _heads()
    c, hs = (np.asarray(x) for x in LIP_REGION)
    region = np.all(np.abs(new.verts - c) < hs, axis=1) & (new.verts[:, 1] > 4.0)
    s_new, s_m = lip_side(new), lip_side(m)
    upper_tri = s_m[m.tris].mean(axis=1) > 0.5
    tri, bary, dist = binding.tri.copy(), binding.bary.copy(), binding.dist.copy()
    for want in (True, False):
        sel = region & ((s_new > 0.5) == want)
        idx = np.nonzero(upper_tri == want)[0]
        if sel.any() and len(idx):
            t, b, d = h.closest_on_mesh(new.verts[sel], m.verts, m.tris[idx])
            tri[sel], bary[sel], dist[sel] = idx[t], b, d
    return Binding(tri, bary, dist)


def fit_male(p: Mesh, f: Mesh, m: Mesh, s: Settings = None) -> FitResult:
    """New HPH+-topology vertex positions on the male head, with its binding to M and quality stats.

    HPH female is registered onto HPH male (register_female); every HPH+ vertex then moves with the HPH female point
    it is bound to, so HPH+'s own refinement rides along; the neck is snapped to HPH male's."""
    s = s or Settings()
    f_on_m, stats = register_female(f, m, s)
    pf = bind_to_female(p, f)
    stats["P->F surface max"] = float(pf.dist.max())
    verts = p.verts + pf.interpolate(f.tris, f_on_m - f.verts)
    verts = weld_average(verts, weld_groups(p.verts))   # P's coincident verts (UV seams) stay together
    verts, neck = snap_neck(verts, p, m, relax_rings=s.neck_rings)
    stats.update(neck)
    new = Mesh(verts, p.tris, p.uvs)
    mb = bind_to_mesh(new, m)
    stats.update(quality(p, new, mb))      # distances from the plain closest-point binding
    mb = split_mouth_binding(new, m, mb)
    return FitResult(verts, mb, stats)


def quality(p: Mesh, new: Mesh, m_binding: Binding):
    """Checks on a fitted head: distance to M's surface, flipped triangles, stretched edges, split seams."""
    def fnorm(v, t):
        n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)

    dots = (fnorm(p.verts, p.tris) * fnorm(new.verts, p.tris)).sum(axis=1)
    e = np.r_[p.tris[:, [0, 1]], p.tris[:, [1, 2]], p.tris[:, [2, 0]]]
    lp = np.linalg.norm(p.verts[e[:, 0]] - p.verts[e[:, 1]], axis=1)
    ln = np.linalg.norm(new.verts[e[:, 0]] - new.verts[e[:, 1]], axis=1)
    ratio = ln / np.maximum(lp, 1e-9)
    g = weld_groups(p.verts)
    split = np.linalg.norm(new.verts - weld_average(new.verts, g), axis=1).max()
    return {
        "new->M surface median": float(np.median(m_binding.dist)),
        "new->M surface 95th": float(np.percentile(m_binding.dist, 95)),
        "new->M surface max": float(m_binding.dist.max()),
        "triangles turned > 90 deg": int((dots < 0).sum()),
        "triangles turned > 45 deg": int((dots < np.cos(np.radians(45))).sum()),
        "edge stretch 1st pct": float(np.percentile(ratio, 1)),
        "edge stretch 99th pct": float(np.percentile(ratio, 99)),
        "seam split max": float(split),
    }


def male_weights(m_binding: Binding, m: Mesh, m_weights, max_bones=4):
    """Skin weights for the new head: M's per-vertex weights blended at each bound point, normalised.

    `m_weights` is PyNifly's {bone: [(vert, weight), ...]}; returns the same shape for the new topology."""
    bones = list(m_weights)
    W = np.zeros((len(m.verts), len(bones)))
    for j, b in enumerate(bones):
        for v, w in m_weights[b]:
            W[v, j] = w
    Wn = m_binding.interpolate(m.tris, W)
    if len(bones) > max_bones:
        order = np.argsort(-Wn, axis=1)
        Wn[np.arange(len(Wn))[:, None], order[:, max_bones:]] = 0
    Wn /= np.maximum(Wn.sum(axis=1, keepdims=True), 1e-12)
    return {b: [(int(v), float(Wn[v, j])) for v in np.nonzero(Wn[:, j] > 1e-4)[0]] for j, b in enumerate(bones)}
