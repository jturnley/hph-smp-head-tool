"""Head mesh operations: match topology, add HP_Head SMP skinning, retrofit HPH+.

Needs PyNifly (https://github.com/BadDogSkyrim/PyNifly); call load_pynifly() first."""
import ctypes
import glob
import os
import sys

import numpy as np
from scipy.spatial import cKDTree

SMP_NAME = "HDT Skinned Mesh Physics Object"
XML_REL = r"SKSE\Plugins\hdtSkinnedMeshConfigs\HP_Head SMP\HP_Head.xml"
PREDATOR_REF_REL = r"CalienteTools\BodySlide\ShapeData\[Predator] High Poly Head (SMP)\femaleHead.nif"
HPHP_NIF_REL = r"meshes\HPHP\head\femalehead.nif"
VANILLA_NIF_REL = r"meshes\actors\character\character assets\femalehead.nif"
HPHP_TRIS_REL = {"tri": r"meshes\HPHP\head\femalehead.tri",
                 "chargen": r"meshes\HPHP\head\femaleheadchargen.tri",
                 "race": r"meshes\HPHP\head\femaleheadraces.tri"}
MAX_BONES_PER_VERT = 4
HIDDEN = 0x1          # NiAVObject flag: not drawn

pynifly = nifly = _pynifly_dir = None


def load_pynifly(path=None):
    """Import PyNifly from `path` (the io_scene_nifly folder) or a Blender install."""
    global pynifly, nifly, _pynifly_dir
    if pynifly:
        return _pynifly_dir
    cands = [path] if path else []
    # the copy bundled with the tool (third_party/pynifly, GPLv3), then Blender's add-on
    here = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    cands.append(os.path.join(here, "third_party", "pynifly"))
    appdata = os.environ.get("APPDATA", "")
    cands += sorted(glob.glob(os.path.join(appdata, r"Blender Foundation\Blender\*\scripts\addons\io_scene_nifly")), reverse=True)
    cands += sorted(glob.glob(os.path.join(appdata, r"Blender Foundation\Blender\*\extensions\*\io_scene_nifly")), reverse=True)
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "NiflyDLL.dll")):
            sys.path.insert(0, c)
            from pyn import pynifly as p
            from pyn.niflydll import nifly as n
            pynifly, nifly, _pynifly_dir = p, n, c
            return c
    raise FileNotFoundError("PyNifly wasn't found. Install it as a Blender add-on, or extract its release zip "
                            "and set the PyNifly folder option to the io_scene_nifly folder inside.")


def _canon_tris(tris):
    return frozenset(tuple(sorted(t)) for t in tris)


# ---------------------------------------------------------------- references

class Topology:
    """A head mesh layout that FaceGen heads can be matched against, plus the SMP
    skinning to give such a head."""

    def __init__(self, name, verts, tris, uvs, weights=None, s2b=None, nodes=None, smp_string=None):
        self.name = name
        self.verts = np.asarray(verts, dtype=float)
        self.tris = tris
        self.tri_set = _canon_tris(tris)
        self.uvs = np.asarray(uvs, dtype=float) if uvs is not None else None
        self.weights, self.s2b, self.nodes, self.smp_string = weights, s2b, nodes, smp_string
        self.bones = list(weights) if weights else []

    def matches(self, shape):
        """None if the shape has this topology, else a reason. UV differences are allowed
        (UV-stretch-fix heads keep the vertex order); the caller can report them."""
        if len(shape.verts) != len(self.verts):
            return f"{len(shape.verts)} verts, not {len(self.verts)}"
        if _canon_tris(shape.tris) != self.tri_set:
            return "triangle set differs"
        return None

    def uv_diff(self, shape):
        if self.uvs is None:          # a layout read from a .tri base, whose UVs are indexed per face
            return 0.0
        return float(np.abs(np.asarray(shape.uvs) - self.uvs).sum(axis=1).max())


def load_predator(path, xml_rel=XML_REL):
    """The [Predator] SMP head: HPH topology with SMP helper bones and weights."""
    nif = pynifly.NifFile(str(path))
    s = nif.shapes[0]
    weights = s.bone_weights
    s2b = {b: s.get_shape_skin_to_bone(b) for b in weights}
    ed = nif.rootNode.get_extra_data(blockname="NiStringExtraData", name=SMP_NAME)
    nodes = [(n.name, n.parent.name, n.transform)
             for nid, n in sorted(nif.node_ids.items()) if nid and type(n) is pynifly.NiNode]
    return Topology("HPH", s.verts, s.tris, s.uvs, weights, s2b, nodes, ed.string_data if ed else xml_rel)


# ---------------------------------------------------------------- geometry

def closest_on_mesh(points, verts, tris, k=24, side=None, tie=1e-5):
    """(triangle index, barycentric weights, distance) of the closest surface point.

    `side`, one point per query point, breaks ties between triangles that are equally
    close: the one closest to the side point wins. Without it, a point on a seam where two
    surfaces touch (the closed lips of a head) lands on either surface at random."""
    cen = verts[tris].mean(axis=1)
    _, cand = cKDTree(cen).query(points, k=k)
    a, b, c = (verts[tris[cand][..., i]] for i in range(3))
    p = points[:, None, :]
    bary = _closest_bary(p, a, b, c)
    q = bary[..., 0:1] * a + bary[..., 1:2] * b + bary[..., 2:3] * c
    d = np.linalg.norm(q - p, axis=2)
    if side is not None:
        s = side[:, None, :]
        sb = _closest_bary(s, a, b, c)
        ds = np.linalg.norm(sb[..., 0:1] * a + sb[..., 1:2] * b + sb[..., 2:3] * c - s, axis=2)
        near = d <= d.min(axis=1, keepdims=True) + tie
        best = np.where(near, ds, np.inf).argmin(axis=1)
    else:
        best = d.argmin(axis=1)
    rows = np.arange(len(points))
    return cand[rows, best], bary[rows, best], d[rows, best]


def side_points(verts, tris, frac=0.25):
    """Each vertex moved a little way into its own triangles: a point that is unambiguously
    on the vertex's side of a seam, for closest_on_mesh's tie-break."""
    cen = verts[tris].mean(axis=1)
    acc = np.zeros_like(verts)
    cnt = np.zeros(len(verts))
    for i in range(3):
        np.add.at(acc, tris[:, i], cen)
        np.add.at(cnt, tris[:, i], 1)
    has = cnt > 0
    out = verts.copy()
    out[has] += frac * (acc[has] / cnt[has, None] - verts[has])
    return out


def _closest_bary(p, a, b, c):
    """Closest point on triangle abc to p as barycentrics (Ericson, RTCD 5.1.5), vectorised."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = (ab * ap).sum(-1), (ac * ap).sum(-1)
    bp = p - b
    d3, d4 = (ab * bp).sum(-1), (ac * bp).sum(-1)
    cp = p - c
    d5, d6 = (ab * cp).sum(-1), (ac * cp).sum(-1)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    out = np.empty(d1.shape + (3,))
    eps = 1e-12
    den = va + vb + vc
    den = np.where(np.abs(den) < eps, eps, den)
    v, w = vb / den, vc / den
    out[..., 0], out[..., 1], out[..., 2] = 1 - v - w, v, w

    def put(mask, u0, u1, u2):
        out[mask, 0], out[mask, 1], out[mask, 2] = u0[mask], u1[mask], u2[mask]

    z, o = np.zeros_like(d1), np.ones_like(d1)
    t = np.clip(d1 / np.where(np.abs(d1 - d3) < eps, eps, d1 - d3), 0, 1)
    put((vc <= 0) & (d1 >= 0) & (d3 <= 0), 1 - t, t, z)
    t = np.clip(d2 / np.where(np.abs(d2 - d6) < eps, eps, d2 - d6), 0, 1)
    put((vb <= 0) & (d2 >= 0) & (d6 <= 0), 1 - t, z, t)
    e1, e2 = d4 - d3, d5 - d6
    t = np.clip(e1 / np.where(np.abs(e1 + e2) < eps, eps, e1 + e2), 0, 1)
    put((va <= 0) & (e1 >= 0) & (e2 >= 0), z, 1 - t, t)
    put((d1 <= 0) & (d2 <= 0), o, z, z)                  # vertex regions win
    put((d3 >= 0) & (d4 <= d3), z, o, z)
    put((d6 >= 0) & (d5 <= d6), z, z, o)
    return out


def welded_normals(verts, tris):
    """Area-weighted vertex normals, averaged across verts sharing a position (UV seams)."""
    fn = np.cross(verts[tris[:, 1]] - verts[tris[:, 0]], verts[tris[:, 2]] - verts[tris[:, 0]])
    _, weld = np.unique(np.round(verts, 4), axis=0, return_inverse=True)
    weld = weld.ravel()
    acc = np.zeros((weld.max() + 1, 3))
    for i in range(3):
        np.add.at(acc, weld[tris[:, i]], fn)
    n = acc[weld]
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


class HPHPlus:
    """High Poly Head+ fitted to the HPH layout: each HPH+ vertex follows the closest
    point on the HPH surface, for both the NPC's sculpt and the SMP weights."""

    def __init__(self, hphp_nif, hph: Topology):
        self._nif = pynifly.NifFile(str(hphp_nif))
        s = self.frame = self._nif.shapes[0]           # HPH+'s model-space frame (transform, global-to-skin)
        self.native_s2b = {b: s.get_shape_skin_to_bone(b) for b in s.bone_names}
        self.hph = hph
        self.P = np.asarray(s.verts, dtype=float)
        self.tris, self.uvs = s.tris, s.uvs
        self.partitions, self.partition_tris = s.partitions, s.partition_tris
        self.native_w = s.bone_weights
        self.N = np.asarray(s.normals, dtype=float) if s.normals else None
        self.base_normals = welded_normals(self.P, np.asarray(self.tris))
        T = np.asarray(hph.tris)
        # The lips meet along a seam of coincident verts (upper lip / bottom lip copies), so
        # tie-break by side, or lip-edge verts take the other lip's sculpt and weights.
        tri, self.bary, self.dist = closest_on_mesh(self.P, hph.verts, T,
                                                    side=side_points(self.P, np.asarray(self.tris)))
        self.corner = T[tri]
        # SMP weights interpolated from the HPH reference; where no helper bone reaches,
        # keep HPH+'s own Head/Spine2 weights.
        bones = hph.bones
        W = np.zeros((len(hph.verts), len(bones)))
        for j, b in enumerate(bones):
            for v, wt in hph.weights[b]:
                W[v, j] = wt
        Wn = (W[self.corner] * self.bary[..., None]).sum(axis=1)
        smp_cols = [j for j, b in enumerate(bones) if b not in self.native_w]
        native = Wn[:, smp_cols].sum(axis=1) < 1e-3
        nat = np.zeros_like(Wn)
        for b, vw in self.native_w.items():
            for v, wt in vw:
                nat[v, bones.index(b)] = wt
        Wn[native] = nat[native]
        order = np.argsort(-Wn, axis=1)
        Wn[np.arange(len(Wn))[:, None], order[:, MAX_BONES_PER_VERT:]] = 0
        Wn /= Wn.sum(axis=1, keepdims=True)
        self.smp_weights = {b: [(int(v), float(Wn[v, j])) for v in np.nonzero(Wn[:, j] > 1e-4)[0]]
                            for j, b in enumerate(bones)}
        self.topology = Topology("HPH+", self.P, self.tris, self.uvs, self.smp_weights, hph.s2b,
                                 hph.nodes, hph.smp_string)

    def sculpt(self, head_verts, base_verts):
        """HPH+ vertex positions carrying the NPC's sculpt (offsets from its HPH base)."""
        return self.P + self.transfer(np.asarray(head_verts, dtype=float) - np.asarray(base_verts, dtype=float))

    def transfer(self, deltas):
        """Per-vertex offsets on HPH (a sculpt, or a TRI morph) carried over to HPH+."""
        D = np.asarray(deltas, dtype=float)
        return (D[self.corner] * self.bary[..., None]).sum(axis=1)

    def normals(self, verts):
        """HPH+'s authored normals, bent by how much the sculpt changed the surface."""
        base = self.N if self.N is not None else self.base_normals
        n = base + welded_normals(verts, np.asarray(self.tris)) - self.base_normals
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


class VanillaFit:
    """High Poly Head+ fitted to the vanilla female head: each HPH+ vertex follows the
    closest point on the vanilla surface, for the NPC's sculpt. SMP weights still come
    from the HPH fit (HPHPlus), since they belong to HPH+'s own layout."""

    def __init__(self, vanilla_nif, hp: HPHPlus):
        s = pynifly.NifFile(str(vanilla_nif)).shapes[0]
        self.hp = hp
        self.topology = Topology("vanilla", s.verts, s.tris, s.uvs)
        V, T = self.topology.verts, np.asarray(s.tris)
        self.T, self.HT = T, np.asarray(hp.tris)
        tri, self.bary, self.dist = closest_on_mesh(hp.P, V, T, side=side_points(hp.P, self.HT))
        self.corner = T[tri]
        # the other way: where each vanilla vertex lands on HPH+, for parts that sit on the skin
        t2, self.back_bary, _ = closest_on_mesh(V, hp.P, self.HT, side=side_points(V, T))
        self.back_corner = self.HT[t2]

    def sculpt(self, head_verts, base_verts):
        D = np.asarray(head_verts, dtype=float) - np.asarray(base_verts, dtype=float)
        return self.hp.P + (D[self.corner] * self.bary[..., None]).sum(axis=1)

    def conform(self, pts, head_verts, new_verts, radius=2.0):
        """Move points that sit on or near the vanilla head (brows, hairlines, hair at the
        scalp) by how far the head surface under them moved; the move fades out over
        `radius` units from the skin, so long hair hanging free stays put."""
        pts = np.asarray(pts, dtype=float)
        head_verts = np.asarray(head_verts, dtype=float)
        moved = (np.asarray(new_verts)[self.back_corner] * self.back_bary[..., None]).sum(axis=1) - head_verts
        tri, bary, d = closest_on_mesh(pts, head_verts, self.T)
        off = (moved[self.T[tri]] * bary[..., None]).sum(axis=1)
        w = np.clip(1 - d / radius, 0, 1)[:, None]
        return pts + w * off


class CotrFit:
    """A female head layout of its own (COtR, COtR HQ and the like) given [Predator]'s SMP
    weights without touching its mesh: each base vertex takes the weights at the closest
    point on the HPH reference surface. The head keeps its vertices, UVs, textures and
    expression TRIs; only bones and weights are added. The base comes from the head part's
    expression TRI, which has the same vertex order as every FaceGen head built on it."""

    # Gate on how well the layout lines up with HPH where the helper bones act (game units).
    MAX_MEDIAN, MAX_P95 = 0.15, 0.6

    def __init__(self, name, verts, tris, hph: Topology):
        V = np.asarray(verts, dtype=float)
        tris = [tuple(int(i) for i in t) for t in tris]
        own = np.asarray(tris)
        T = np.asarray(hph.tris)
        tri, bary, dist = closest_on_mesh(V, hph.verts, T, side=side_points(V, own))
        corner = T[tri]
        self.bones = list(hph.bones)
        Wm = np.zeros((len(hph.verts), len(self.bones)))
        for j, b in enumerate(self.bones):
            for v, wt in hph.weights[b]:
                Wm[v, j] = wt
        self.W = (Wm[corner] * bary[..., None]).sum(axis=1)
        smp = [j for j, b in enumerate(self.bones) if b not in ("NPC Head [Head]", "NPC Spine2 [Spn2]", "NPC Neck [Neck]")]
        region = self.W[:, smp].sum(axis=1) > 0.05
        self.mask = region
        self.region = int(region.sum())
        self.median = float(np.median(dist[region])) if region.any() else float("inf")
        self.p95 = float(np.percentile(dist[region], 95)) if region.any() else float("inf")
        self.ok = self.median <= self.MAX_MEDIAN and self.p95 <= self.MAX_P95
        self.topology = Topology(name, V, tris, None, None, hph.s2b, hph.nodes, hph.smp_string)
        self.topology.bones = self.bones
        self.topology.fit = self

    def summary(self):
        return (f"{self.topology.name}: {len(self.topology.verts)} verts, {self.region} take SMP weights, "
                f"gap to HPH median {self.median:.3f} / 95th pct {self.p95:.3f}"
                + ("" if self.ok else f" (over the {self.MAX_MEDIAN}/{self.MAX_P95} limit, skipped)"))

    # A head whose lips, nose and throat sit further than this from the base it was fitted on
    # is left alone: a child's head sharing an adult layout (Refined Children sits ~120 units
    # off), or a head in another frame. Adult sculpts measured 0.2-1.3.
    MAX_HEAD_GAP = 3.0

    def head_gap(self, head):
        """Median distance (game units) between this head and the base, where the helper bones act."""
        d = np.linalg.norm(np.asarray(head.verts, dtype=float)[self.mask] - self.topology.verts[self.mask], axis=1)
        return float(np.median(d))

    def topology_for(self, head):
        """A copy of the layout carrying the SMP weights for one head: the fitted weights where
        a helper bone reaches, the head's own Head/Spine2 skinning elsewhere."""
        Wn = self.W.copy()
        own = head.bone_weights
        smp = [j for j, b in enumerate(self.bones) if b not in own]
        native = Wn[:, smp].sum(axis=1) < 1e-3
        nat = np.zeros_like(Wn)
        for b, vw in own.items():
            j = self.bones.index(b)
            for v, wt in vw:
                nat[v, j] = wt
        Wn[native] = nat[native]
        order = np.argsort(-Wn, axis=1)
        Wn[np.arange(len(Wn))[:, None], order[:, MAX_BONES_PER_VERT:]] = 0
        Wn /= np.maximum(Wn.sum(axis=1, keepdims=True), 1e-12)
        t = Topology(self.topology.name, self.topology.verts, self.topology.tris, None,
                     {b: [(int(v), float(Wn[v, j])) for v in np.nonzero(Wn[:, j] > 1e-4)[0]]
                      for j, b in enumerate(self.bones)},
                     self.topology.s2b, self.topology.nodes, self.topology.smp_string)
        t.tri_set = self.topology.tri_set
        return t


# ---------------------------------------------------------------- nif helpers

def smp_strings(nif):
    return [ed.string_data for ed in nif.rootNode.extra_data(blockname="NiStringExtraData", name=SMP_NAME)]


def find_head(nif, topologies):
    """(shape, topology) for the first shape matching one of the topologies, else (None, None)."""
    for s in nif.shapes:
        for t in topologies:
            if len(s.verts) == len(t.verts) and t.matches(s) is None:
                return s, t
    return None, None


def add_smp(nif, head, ref: Topology):
    """In place: helper-bone nodes, SMP weights on the head, SMP config pointer on the root."""
    extra = set(head.bone_names) - set(ref.bones)
    if extra:
        raise ValueError(f"head skinned to non-reference bones {sorted(extra)}")
    existing = {n.name for n in nif.nodes.values()}
    for name, parent, xf in ref.nodes:
        if name not in existing:
            if parent not in existing:
                raise ValueError(f"parent node {parent!r} missing")
            nif.add_node(name, xf, parent)
            existing.add(name)
    for b in ref.bones:
        if b not in head.bone_names:
            head.add_bone(b)
    old = head.bone_weights
    head._bone_names = None
    for b in ref.bones:
        head.set_skin_to_bone_xform(b, ref.s2b[b])
        # setShapeWeights merges into what's there, so clear weights the reference doesn't have
        new = dict(ref.weights[b])
        stale = [(v, 0.0) for v, _ in old.get(b, []) if v not in new]
        head.setShapeWeights(b, list(new.items()) + stale)
    if ref.smp_string not in smp_strings(nif):
        pynifly.NiStringExtraData.New(nif, name=SMP_NAME, string_value=ref.smp_string, parent=nif.rootNode)


def _read_slot(nif, shape, layer):
    buf = ctypes.create_string_buffer(500)
    nifly.getShaderTextureSlot(nif._handle, shape._handle, layer, buf, 500)
    return buf.value.decode("utf-8")


def copy_shape(dst, src, parent, *, verts=None, tris=None, uvs=None, normals=None, weights=None, s2b=None,
               partitions=None, partition_tris=None, frame=None):
    """Recreate shape `src` in `dst`, optionally with new geometry and skinning. Keeps block
    type, flags, shader, textures, alpha, skin instance type and partitions. `frame`, a
    shape whose transform and global-to-skin to use instead of src's."""
    fr = frame or src
    none = pynifly.NODEID_NONE
    bare = src.properties.shaderPropertyID == none
    props = src.properties.copy()
    if bare:
        # A shape with no shader (eye dummies and the like) draws nothing. The rebuild can't
        # leave it without one, so it gets a default shader and the hidden flag instead.
        props.flags |= HIDDEN
    for f in ("shaderPropertyID", "alphaPropertyID", "skinInstanceID", "controllerID", "collisionID"):
        setattr(props, f, none)
    props.extraDataCount = 0
    props.propertyCount = 0
    new = dst.createShapeFromData(
        src.name,
        verts if verts is not None else src.verts,
        tris if tris is not None else src.tris,
        uvs if uvs is not None else src.uvs,
        # Model-space-normal shapes (FaceGen heads) store no vertex normals; keep it that way.
        (normals if normals is not None else src.normals) if src.properties.hasNormals else None,
        props=props, parent=parent)
    new.transform = fr.transform
    if not bare:
        new.shader._properties = src.shader.properties.copy()
        new.shader.name = src.shader.name
        new.save_shader_attributes()
        for layer in range(9):
            t = _read_slot(src.file, src, layer)
            if t:
                nifly.setShaderTextureSlot(dst._handle, new._handle, layer, t.encode("utf-8"))
    if src.has_alpha_property:
        new._alpha = pynifly.NiAlphaProperty(file=dst, parent=new)
        new._alpha._properties = src.alpha_property.properties.copy()
        new.save_alpha_property()
    if src.has_skin_instance:
        if weights is None:
            sw = src.bone_weights
            weights = {b: sw.get(b, []) for b in src.bone_names}   # keep source bone order
        x = s2b or {}
        new.skin()
        if fr.has_global_to_skin:
            new.set_global_to_skin(fr.global_to_skin)
        for b in weights:
            new.add_bone(b)
        for b, vw in weights.items():
            new.set_skin_to_bone_xform(b, x.get(b) or src.get_shape_skin_to_bone(b))
            new.setShapeWeights(b, vw)
        if src.skin_instance_name == "NiSkinInstance":
            new.demote_skin_instance()        # eyes/mouth/brows use a plain skin instance
        else:
            new.set_partitions(partitions if partitions is not None else src.partitions,
                               partition_tris if partition_tris is not None else src.partition_tris)
    return new


def _xf(t):
    return np.array(list(t.translation) + [x for row in t.rotation for x in row] + [t.scale], dtype=float)


HEAD_BONE = "NPC Head [Head]"


class _BoneXf:
    """A shape's skin-to-bone transform for one bone: bone = s * R @ v + t."""

    def __init__(self, x):
        self.t, self.R, self.s = x[:3], x[3:12].reshape(3, 3), x[12]

    def to_bone(self, v):
        return self.s * (np.asarray(v, dtype=float) @ self.R.T) + self.t

    def from_bone(self, b):
        return ((np.asarray(b, dtype=float) - self.t) @ self.R) / self.s


def _bone_xf(shape, bone=HEAD_BONE):
    """The shape's skin-to-bone transform for `bone`, or None if it isn't skinned to it."""
    if not shape.has_skin_instance or bone not in shape.bone_names:
        return None
    return _BoneXf(_xf(shape.get_shape_skin_to_bone(bone)))


def _to_model(t, verts):
    """Shape-space vertices to model space, for a transform with no rotation (FaceGen
    shapes carry at most a translation and scale). None if the transform rotates."""
    x = _xf(t)
    if not np.allclose(x[3:12], np.eye(3).ravel(), atol=1e-4):
        return None
    return np.asarray(verts, dtype=float) * x[12] + x[:3]


def convert_to_hphp(src_path, dst_path, hp: HPHPlus, base_verts, smp: bool, vfit: "VanillaFit" = None,
                    rename=None, conform=()):
    """Write a copy of FaceGen nif `src_path` with its HPH head (or vanilla head, with
    `vfit`) replaced by HPH+ (sculpt carried over), with SMP skinning if `smp`.
    `rename` renames the head shape (it must match the NPC's head part editor ID);
    shapes named in `conform` are moved with the skin under them. Returns the head shape name."""
    src = pynifly.NifFile(str(src_path))
    head, topo = find_head(src, [vfit.topology if vfit else hp.hph])
    if head is None:
        raise ValueError("no vanilla head" if vfit else "no HPH head")
    root_extra = []
    for ed in src.rootNode.extra_data():
        if type(ed) is not pynifly.NiStringExtraData:
            raise ValueError(f"root has {type(ed).__name__} extra data; not rebuilt")
        root_extra.append((ed.name, ed.string_data))
    others = [s for n, s in root_extra if n == SMP_NAME and s != hp.hph.smp_string]
    if others:
        raise ValueError(f"already has another SMP config: {others[0]}")
    if head.blockname == "NiTriShape":
        raise ValueError("head is an old-format NiTriShape, which can't be rebuilt")
    dst = pynifly.NifFile()
    dst.initialize("SKYRIMSE", str(dst_path), root_type=type(src.rootNode).__name__, root_name=src.rootNode.name)
    dst.rootNode.flags = src.rootNode.flags
    made = {src.rootNode.name: dst.rootNode}
    for nid, n in sorted(src.node_ids.items()):
        if nid and type(n) is pynifly.NiNode:
            made[n.name] = dst.add_node(n.name, n.transform, made[n.parent.name])
    if smp:
        for name, parent, xf in hp.hph.nodes:
            if name not in made:
                made[name] = dst.add_node(name, xf, made[parent])
    head_verts, frame = head.verts, None
    if vfit:
        # Vanilla FaceGen shapes keep their vertices in the head bone's space, where HPH heads
        # and the SMP reference are in model space. Go through the skin-to-head-bone
        # transforms (what the game uses to place them), and write the head in HPH+'s frame.
        src_x, ref_x = _bone_xf(head), _bone_xf(hp.frame)
        if src_x is None or ref_x is None:
            raise ValueError(f"head isn't skinned to {HEAD_BONE}; not converted")
        head_verts = ref_x.from_bone(src_x.to_bone(head.verts))
        frame = hp.frame
    sculpted = (vfit or hp).sculpt(head_verts, base_verts)
    verts = [tuple(v) for v in sculpted]
    conform = {c.lower() for c in conform}
    normals = [tuple(v) for v in hp.normals(sculpted)] if head.properties.hasNormals else None
    for s in src.shapes:
        if s.name == head.name:
            if smp:
                w, x = hp.smp_weights, hp.hph.s2b
            elif vfit:
                w, x = hp.native_w, hp.native_s2b
            else:
                w, x = hp.native_w, {b: head.get_shape_skin_to_bone(b) for b in hp.native_w}
            new = copy_shape(dst, s, made[s.parent.name], verts=verts, tris=hp.tris, uvs=hp.uvs, normals=normals,
                             weights=w, s2b=x, partitions=hp.partitions, partition_tris=hp.partition_tris,
                             frame=frame)
            if rename:
                new.name = rename
        elif vfit and s.name.lower() in conform and _bone_xf(s) is not None:
            sx = _bone_xf(s)
            pts = ref_x.from_bone(sx.to_bone(s.verts))                 # into the head's model space
            moved = vfit.conform(pts, head_verts, sculpted)
            copy_shape(dst, s, made[s.parent.name], verts=[tuple(v) for v in sx.from_bone(ref_x.to_bone(moved))])
        else:
            copy_shape(dst, s, made[s.parent.name])
    for name, value in root_extra:
        pynifly.NiStringExtraData.New(dst, name=name, string_value=value, parent=dst.rootNode)
    if smp and hp.hph.smp_string not in [v for n, v in root_extra if n == SMP_NAME]:
        pynifly.NiStringExtraData.New(dst, name=SMP_NAME, string_value=hp.hph.smp_string, parent=dst.rootNode)
    dst.save()
    return rename or head.name


def verify(path, topo: Topology, smp: bool):
    """Re-open an output and check the head round-tripped. Returns a list of problems."""
    nif = pynifly.NifFile(str(path))
    head, _ = find_head(nif, [topo])
    if head is None:
        return ["head not found after save"]
    problems = []
    if topo.name == "HPH+":
        # the head must sit where HPH+ sits, in the same frame as the skinning expects
        off = np.abs(np.asarray(head.verts).mean(axis=0) - topo.verts.mean(axis=0)).max()
        if off > 3 or (_to_model(head.transform, head.verts) is None
                       or np.abs(_xf(head.transform)[:3]).max() > 1e-2):
            problems.append(f"head out of HPH+'s frame (centre off by {off:.1f})")
    if smp:
        if topo.smp_string not in smp_strings(nif):
            problems.append("SMP extra data missing")
        if set(head.bone_names) != set(topo.bones):
            problems.append("bones differ")
        got = head.bone_weights
        worst = max((abs(dict(got.get(b, [])).get(v, 0.0) - w) for b, vw in topo.weights.items() for v, w in vw),
                    default=0.0)
        if worst > 1e-3:
            problems.append(f"weights off by {worst:.4f}")
        names = {n.name for n in nif.nodes.values()}
        if any(n not in names for n, _, _ in topo.nodes):
            problems.append("helper nodes missing")
    sums = np.zeros(len(head.verts))
    for vw in head.bone_weights.values():
        for v, w in vw:
            sums[v] += w
    if np.abs(sums - 1).max() > 1e-2:
        problems.append("vertex weights don't sum to 1")
    return problems
