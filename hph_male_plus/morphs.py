"""Phases 2-3: TRI morph transfer onto the male HPH+ topology. See PLAN.md.

TRI files are read and written with the HPH SMP Head Tool's trifile module (FRTRI003; trifile.Tri has .verts,
.faces, .uvs, .face_uvs, .morphs = {name: (n, 3) deltas}).

Sources (Data-relative, through gamefiles.GameFiles):
    base     meshes\\KL\\High Poly Head\\MaleHead.tri                (45 morphs)
    chargen  meshes\\KL\\High Poly Head\\MaleHeadCustomizations.tri  (132; no MaleHeadCharGen.tri exists)
    race     meshes\\KL\\High Poly Head\\MaleHeadRaces.tri           (10 morphs)
Targets (beside the new mesh):
    meshes\\HPHP\\head\\malehead.tri, maleheadchargen.tri, maleheadraces.tri
Expression packs (Phase 3): meshes\\Actors\\Character\\facegenmorphs\\morphs\\HPHP\\malehead_<pack>.tri

HPH male's TRIs keep the NIF's vertex order but sit in a different frame (about 120 units lower, roughly the head
bone's space, rotated by about 0.6 degrees); HPH+'s TRIs are in model space, like its NIF. So each source's frame is
measured (a rigid fit of the TRI base onto the NIF), its deltas are rotated into model space, then carried across.

The base TRI's expression morphs are the exception: they come from HPH+'s own femalehead.tri (same topology),
carried by DeltaTransport (deformation transfer from HPH+'s shape to the new head's). HPH male's mouth and eyelids are
too coarse for its deltas to open HPH+'s lips or close its lids when interpolated. The expression packs (Phase 3) are
HPH+'s too, carried the same way, except where HPH male has its own version of a morph (MALE_PACK_SOURCES).
"""
from dataclasses import dataclass
from pathlib import PurePath

import numpy as np

from . import hph_tool_path

# Data-relative paths: plain English keys and paths, never translated.
MALE_SOURCES = {
    "tri": r"meshes\KL\High Poly Head\MaleHead.tri",
    "chargen": r"meshes\KL\High Poly Head\MaleHeadCustomizations.tri",
    "race": r"meshes\KL\High Poly Head\MaleHeadRaces.tri",
}
MALE_TARGETS = {
    "tri": r"meshes\HPHP\head\malehead.tri",
    "chargen": r"meshes\HPHP\head\maleheadchargen.tri",
    "race": r"meshes\HPHP\head\maleheadraces.tri",
}
HPHP_TRI = r"meshes\HPHP\head\femalehead.tri"           # topology template (faces, UVs) for the new TRIs
EXPRESSION_DIR = r"meshes\Actors\Character\facegenmorphs\morphs\HPHP"
EXPRESSION_PACKS = ("ece", "efm", "cme", "expr", "extra", "nuska", "race", "rans")
MAX_FRAME_RESIDUAL = 0.5          # a TRI base further than this from its NIF (after the rigid fit) isn't HPH male's
MALE_ONLY = ("SkinnyMorph",)      # base-TRI morphs that shape the face (weight), kept from HPH male, not HPH+
FRAME_RINGS = 3                   # local_frames: rings the frame fit is averaged over (0 lets folds spin frames)
FRAME_SCALE = (0.7, 1.4)          # local_frames: clamp on the per-vertex scale
TRANSPORT_ANCHOR = 0.01           # DeltaTransport: pull towards per-vertex transported deltas (vs. edge changes)


class TriMismatch(Exception):
    """A source TRI doesn't match HPH male. args: (code, path, detail)."""


@dataclass
class Source:
    kind: str            # English key: "tri", "chargen", "race"
    path: object
    mod: str
    tri: object          # trifile.Tri
    rotation: np.ndarray  # (3, 3): source frame -> model space, for deltas
    residual: float


def _trifile():
    hph_tool_path()
    import trifile
    return trifile


def rigid_frame(src_pts, dst_pts):
    """(rotation (3, 3), translation, max residual) of the best rigid fit src -> dst (no scale)."""
    a, b = np.asarray(src_pts, dtype=float), np.asarray(dst_pts, dtype=float)
    ca, cb = a.mean(axis=0), b.mean(axis=0)
    u, _, vt = np.linalg.svd((a - ca).T @ (b - cb))
    d = np.diag([1.0, 1.0, np.sign(np.linalg.det(u @ vt))])
    r = (u @ d @ vt).T
    t = cb - ca @ r.T
    res = np.linalg.norm(a @ r.T + t - b, axis=1).max()
    return r, t, float(res)


def find_source(g, kind, m_head):
    """The male TRI of `kind`: the copy in the same mod as the HPH male NIF in use, else the winning copy.

    Checks the vertex count and that its base lines up with the NIF after a rigid fit."""
    rel = MALE_SOURCES[kind]
    same = m_head.path.with_name(PurePath(rel).name)     # beside the NIF, in the same mod
    path = same if same.is_file() else g.find(rel)
    if not path:
        raise TriMismatch("missing", rel, "")
    tri = _trifile().read(path)
    if len(tri.verts) != len(m_head.mesh.verts):
        raise TriMismatch("verts", rel, f"{len(tri.verts)} verts, expected {len(m_head.mesh.verts)}")
    r, _, res = rigid_frame(tri.verts, m_head.mesh.verts)
    if res > MAX_FRAME_RESIDUAL:
        raise TriMismatch("frame", rel, f"base is {res:.2f} units from the NIF after a rigid fit")
    return Source(kind, path, g.origin(path), tri, r, res)


def transfer_deltas(m_binding, m_tris, deltas, rotation=None):
    """Per-vertex deltas on HPH male (a TRI morph) carried to the new head: barycentric blend at each bound point.

    The same as heads.HPHPlus.transfer, with the male binding from fit.fit_male. `rotation` turns deltas from the
    TRI's frame into model space first."""
    d = np.asarray(deltas, dtype=float)
    if rotation is not None:
        d = d @ np.asarray(rotation).T
    return m_binding.interpolate(m_tris, d)


def local_frames(p_mesh, new_verts, rings=FRAME_RINGS, scale_range=FRAME_SCALE):
    """(n, 3, 3) per-vertex similarity (rotation times scale) taking HPH+'s shape to the new head's around each vertex.

    Fitted on the edge vectors of each welded vertex's neighbourhood (Procrustes), the cross-covariances averaged over
    `rings` rings so a single folded triangle can't spin a frame. Seam copies share their welded vertex's frame."""
    from .fit import WeldedGraph
    import scipy.sparse as sp
    w = WeldedGraph(p_mesh)
    e = np.array(sp.triu(w.L, k=1).nonzero()).T
    i, j = e[:, 0], e[:, 1]
    x0, x1 = w.reduce(p_mesh.verts), w.reduce(new_verts)
    e0, e1 = x0[i] - x0[j], x1[i] - x1[j]
    cov = np.zeros((w.n, 3, 3))
    outer = e0[:, :, None] * e1[:, None, :]
    np.add.at(cov, i, outer)
    np.add.at(cov, j, outer)
    norm = np.zeros(w.n)
    sq = (e0 * e0).sum(axis=1)
    np.add.at(norm, i, sq)
    np.add.at(norm, j, sq)
    adj = sp.csr_matrix((np.ones(2 * len(i)), (np.r_[i, j], np.r_[j, i])), shape=(w.n, w.n)) + sp.eye(w.n)
    avg = sp.diags(1.0 / np.asarray(adj.sum(axis=1)).ravel()) @ adj
    cov = cov.reshape(w.n, 9)
    for _ in range(rings):
        cov, norm = avg @ cov, avg @ norm
    cov = cov.reshape(w.n, 3, 3)
    u, _, vt = np.linalg.svd(cov)
    flip = np.linalg.det(np.einsum("nij,njk->nik", u, vt)) < 0
    u[flip, :, 2] *= -1
    rot = np.einsum("nij,njk->nki", u, vt)                     # (u @ vt).T: maps P's edge vectors onto the new ones
    scale = np.einsum("nii->n", np.einsum("nij,njk->nik", rot, cov)) / np.maximum(norm, 1e-12)
    scale = np.clip(scale, *scale_range)
    return (rot * scale[:, None, None])[w.g]


def transport_deltas(frames, deltas):
    """Deltas each turned and scaled by their vertex's frame. Fine for local morphs only: frames differ by ~10 degrees
    between neighbours, so a smooth, large motion (CME_HeadSmallNPC, the neck lengths) crumples. Use DeltaTransport."""
    return np.einsum("nij,nj->ni", frames, np.asarray(deltas, dtype=float))


class DeltaTransport:
    """HPH+ morphs (TRI deltas authored on HPH+) carried onto the new head, as in deformation transfer.

    Each edge's change (the difference of its two deltas) is turned and scaled by the edge's frame (local_frames,
    averaged over its ends), and the deltas are solved back from those edge changes (a Poisson solve on the welded
    mesh), lightly held to the per-vertex transported deltas by `anchor`. Smooth motions stay smooth, local detail
    follows the local shape. One factorisation serves every morph. Call with (n, 3) deltas."""

    def __init__(self, p_mesh, new_verts, anchor=TRANSPORT_ANCHOR):
        from .fit import WeldedGraph
        import scipy.sparse as sp
        import scipy.sparse.linalg as sla
        self.w = WeldedGraph(p_mesh)
        self.frames = local_frames(p_mesh, new_verts)
        self.fw = self.w.reduce(self.frames.reshape(-1, 9)).reshape(-1, 3, 3)
        e = np.array(sp.triu(self.w.L, k=1).nonzero()).T
        self.i, self.j = e[:, 0], e[:, 1]
        self.fe = (self.fw[self.i] + self.fw[self.j]) / 2
        self.anchor = anchor
        self.lu = sla.splu((self.w.L + anchor * sp.eye(self.w.n)).tocsc())

    def __call__(self, deltas):
        dw = self.w.reduce(deltas)
        g = np.einsum("nij,nj->ni", self.fe, dw[self.i] - dw[self.j])
        b = np.zeros((self.w.n, 3))
        np.add.at(b, self.i, g)
        np.add.at(b, self.j, -g)
        b += self.anchor * np.einsum("nij,nj->ni", self.fw, dw)
        return np.column_stack([self.lu.solve(b[:, k]) for k in range(3)])[self.w.g]


def build_base_tris(g, m_head, m_binding, new_verts, transport=None, template=None):
    """({target rel path: trifile.Tri}, [Source]) for base, chargen and race.

    Chargen and race morphs (and SkinnyMorph) come from HPH male's own TRIs, carried across with the male binding:
    they shape a male face. The base TRI's expression morphs (phonemes, blinks, brows, moods) come from HPH+'s own
    femalehead.tri (`template`), carried with `transport` (a DeltaTransport), when both are given and HPH+ has a morph of
    that name: HPH+'s are authored on this exact topology, so its lips part and its eyelids close, which deltas
    interpolated from HPH male's coarser mouth and lids don't. Keeps the male morph names and order. Each new TRI's
    base is the new head in model space, with HPH+'s faces and UVs."""
    tf = _trifile()
    if template is None:
        template = tf.read(g.find(HPHP_TRI))
    if len(template.verts) != len(new_verts):
        raise TriMismatch("verts", HPHP_TRI, f"{len(template.verts)} verts, expected {len(new_verts)}")
    out, used = {}, []
    for kind, target in MALE_TARGETS.items():
        src = find_source(g, kind, m_head)
        morphs = {}
        for name, d in src.tri.morphs.items():
            if transport is not None and kind == "tri" and name not in MALE_ONLY and name in template.morphs:
                morphs[name] = transport(template.morphs[name])
            else:
                morphs[name] = transfer_deltas(m_binding, m_head.mesh.tris, d, src.rotation)
        out[target] = tf.Tri(np.asarray(new_verts, dtype=np.float32), template.faces, template.uvs,
                             template.face_uvs, morphs)
        used.append(src)
    return out, used


def read_hphp_tri(g, rel, p_mesh):
    """An HPH+ TRI (model space, HPH+'s vertex order), checked against HPH+'s mesh."""
    path = g.find(rel)
    if not path:
        raise TriMismatch("missing", rel, "")
    tri = _trifile().read(path)
    if len(tri.verts) != len(p_mesh.verts):
        raise TriMismatch("verts", rel, f"{len(tri.verts)} verts, expected {len(p_mesh.verts)}")
    _, _, res = rigid_frame(tri.verts, p_mesh.verts)
    if res > MAX_FRAME_RESIDUAL:
        raise TriMismatch("frame", rel, f"base is {res:.2f} units from the NIF after a rigid fit")
    return path, tri


def read_male_tri(g, kind, rel, m_head):
    """A TRI on HPH male's vertex order (Source), preferring the copy in the same mod as the HPH male NIF in use."""
    path = None
    for name, root in g.roots:
        if name == m_head.mod and (root / rel).is_file():
            path = root / rel
    path = path or g.find(rel)
    if not path:
        raise TriMismatch("missing", rel, "")
    tri = _trifile().read(path)
    if len(tri.verts) != len(m_head.mesh.verts):
        raise TriMismatch("verts", rel, f"{len(tri.verts)} verts, expected {len(m_head.mesh.verts)}")
    r, _, res = rigid_frame(tri.verts, m_head.mesh.verts)
    if res > MAX_FRAME_RESIDUAL:
        raise TriMismatch("frame", rel, f"base is {res:.2f} units from the NIF after a rigid fit")
    return Source(kind, path, g.origin(path), tri, r, res)


# Expression packs: which HPH male TRI (if any) supplies male versions of a pack's morphs, by name.
#   expr: KL's male expression pack; only SkinnyMorph is taken from it (MALE_ONLY), like the base TRI.
#   race: KL's male race shapes, all taken.
#   extra: HPH+'s "RM_<name>" sliders are RaceMenu's chargen sliders; HPH male's chargen TRI has them as "<name>".
MALE_PACK_SOURCES = {
    "expr": (r"meshes\Actors\Character\facegenmorphs\morphs\KL\malehead_expr.tri", "EXPR_", MALE_ONLY),
    "race": (r"meshes\Actors\Character\facegenmorphs\morphs\KL\malehead_race.tri", "", None),
    "extra": (MALE_SOURCES["chargen"], "RM_", None),
}


def hphp_pack(pack):
    return str(PurePath(EXPRESSION_DIR) / f"femalehead_{pack}.tri")


def build_expression_packs(g, m_head, m_binding, new_verts, p_mesh, transport, template):
    """({target rel path: trifile.Tri}, {pack: {"male": n, "hphp": n, "source": path or ""}}) for EXPRESSION_PACKS.

    Every pack keeps HPH+'s morph names and order (its morphs.ini and sliders name them). Each morph is HPH male's when
    MALE_PACK_SOURCES has a male version of it (carried with the male binding), else HPH+'s own, turned and scaled to
    the new head by `transport` (a DeltaTransport). A missing male source just means all of that pack is HPH+'s."""
    tf = _trifile()
    out, report = {}, {}
    for pack in EXPRESSION_PACKS:
        _, ptri = read_hphp_tri(g, hphp_pack(pack), p_mesh)
        male, src_path, only = {}, "", None
        if pack in MALE_PACK_SOURCES:
            rel, prefix, only = MALE_PACK_SOURCES[pack]
            try:
                src = read_male_tri(g, pack, rel, m_head)
            except TriMismatch:
                src = None
            if src is not None:
                src_path = f"{src.mod}: {src.path}"
                for name, d in src.tri.morphs.items():
                    key = name if name.startswith(prefix) else prefix + name
                    if (only is None and key in ptri.morphs) or (only is not None and key[len(prefix):] in only):
                        male[key] = (d, src.rotation)
        morphs, counts = {}, {"male": 0, "hphp": 0, "source": src_path}
        names = list(ptri.morphs) + [n for n in male if n not in ptri.morphs]   # e.g. EXPR_SkinnyMorph
        for name in names:
            if name in male:
                d, rot = male[name]
                morphs[name] = transfer_deltas(m_binding, m_head.mesh.tris, d, rot)
                counts["male"] += 1
            else:
                morphs[name] = transport(ptri.morphs[name])
                counts["hphp"] += 1
        out[target_name(pack)] = tf.Tri(np.asarray(new_verts, dtype=np.float32), template.faces, template.uvs,
                                        template.face_uvs, morphs)
        report[pack] = counts
    return out, report


def target_name(pack):
    """Data-relative path of a male expression pack."""
    return str(PurePath(EXPRESSION_DIR) / f"malehead_{pack}.tri")
