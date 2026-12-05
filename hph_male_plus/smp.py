"""Phase 5: HP_Head SMP physics for the male HPH+ head. See PLAN.md.

[Predator]'s SMP head is HPH female with 13 helper bones (lips, cheeks, nose, throat) and their weights. The HPH SMP
Head Tool carries those weights onto HPH+ female (heads.HPHPlus: each HPH+ vertex takes the weights at its closest
point on [Predator]'s HPH). The male HPH+ head has HPH+ female's vertex order, so vertex v takes the same helper
weights; the head's own Head/Spine2 weights fill in where no helper reaches, as on the female head.

Where the bones sit is what changes: each helper bone moves with the stretch of face it drives (the weighted mean of how
far its vertices moved from HPH+ female to the male head), so a lip bone stays in the male lip. HPH male's Head and
Spine2 bones sit exactly where HPH female's do (NOTES.md), so their transforms are kept, and so is the neck. The
"Pre ..." nodes follow their bone; the mouth's centre nodes move by the lip bones' mean.

The male heads point at their own copy of HP_Head.xml (MALE_XML_REL): their shape names are registered in it, and when
DeepFit is installed the mouth bones it drives are made kinematic, because DeepFit fits men's mouths whatever its
MalesOnly setting says. The female heads' XML is never touched.
"""
from dataclasses import dataclass

import numpy as np

from . import hph_tool_path

MALE_XML_REL = r"SKSE\Plugins\hdtSkinnedMeshConfigs\HPH Male Plus\HP_Head_Male.xml"
SKELETON = ("NPC Head [Head]", "NPC Spine2 [Spn2]", "NPC Neck [Neck]", "Scene Root")
MOUTH_CENTRES = ("Pre Mouth Center", "Base Mouth Center")
MAX_BONES_PER_VERT = 4


def _heads():
    hph_tool_path()
    import heads
    return heads


def matrix(tb):
    """4x4 of a PyNifly TransformBuf (p' = s R p + t)."""
    m = np.eye(4)
    m[:3, :3] = np.array([list(r) for r in tb.rotation], dtype=float) * tb.scale
    m[:3, 3] = list(tb.translation)
    return m


def buf(m):
    """A PyNifly TransformBuf from a 4x4 with uniform scale."""
    h = _heads()
    s = float(np.cbrt(np.linalg.det(m[:3, :3])))
    t = h.pynifly.TransformBuf()
    t.store(m[:3, 3], m[:3, :3] / s, [s, s, s])
    return t


@dataclass
class MaleSMP:
    bones: list          # bone names, in [Predator]'s order
    W: np.ndarray        # (verts, bones) weights on the male HPH+ head
    s2b: dict            # bone -> 4x4 skin-to-bone
    nodes: list          # [(name, parent, 4x4 local transform)] in [Predator]'s order
    shift: dict          # helper bone -> (3,) how far it moved from its female place
    smp_string: str = MALE_XML_REL

    def weights(self):
        return {b: [(int(v), float(self.W[v, j])) for v in np.nonzero(self.W[:, j] > 1e-4)[0]]
                for j, b in enumerate(self.bones)}

    def save(self, path):
        np.savez(path, bones=np.array(self.bones), W=self.W, s2b=np.stack([self.s2b[b] for b in self.bones]),
                 node_names=np.array([n for n, _, _ in self.nodes]), node_parents=np.array([p for _, p, _ in self.nodes]),
                 node_xf=np.stack([x for _, _, x in self.nodes]), smp_string=np.array(self.smp_string))

    @classmethod
    def load(cls, path):
        d = np.load(path)
        bones = [str(b) for b in d["bones"]]
        return cls(bones, d["W"], dict(zip(bones, d["s2b"])),
                   [(str(n), str(p), x) for n, p, x in zip(d["node_names"], d["node_parents"], d["node_xf"])],
                   {}, str(d["smp_string"]))


def male_smp(predator_nif, hphp_nif, male_verts, male_native_w):
    """The male head's SMP setup from [Predator]'s reference head (`predator_nif`), HPH+ female (`hphp_nif`) and the
    male HPH+ vertices (same order as HPH+ female). `male_native_w`: the male head's own {bone: [(v, w)]}."""
    h = _heads()
    ref = h.load_predator(predator_nif)
    fem = h.HPHPlus(hphp_nif, ref)                     # its corner/bary: HPH+ vertex -> [Predator]'s surface
    bones = list(ref.bones)
    nv = len(fem.P)
    if len(male_verts) != nv:
        raise ValueError(f"male head has {len(male_verts)} verts, HPH+ {nv}")
    Wr = np.zeros((len(ref.verts), len(bones)))
    for j, b in enumerate(bones):
        for v, wt in ref.weights[b]:
            Wr[v, j] = wt
    W = (Wr[fem.corner] * fem.bary[..., None]).sum(axis=1)
    native_cols = [j for j, b in enumerate(bones) if b in male_native_w]
    helper_cols = [j for j in range(len(bones)) if j not in native_cols]
    native = W[:, helper_cols].sum(axis=1) < 1e-3
    nat = np.zeros_like(W)
    for b, vw in male_native_w.items():
        if b not in bones:
            raise ValueError(f"the male head is skinned to {b}, which [Predator]'s head doesn't have")
        for v, wt in vw:
            nat[v, bones.index(b)] = wt
    W[native] = nat[native]
    order = np.argsort(-W, axis=1)
    W[np.arange(nv)[:, None], order[:, MAX_BONES_PER_VERT:]] = 0
    W /= np.maximum(W.sum(axis=1, keepdims=True), 1e-12)

    # where each helper bone goes: with the face it drives
    move = np.asarray(male_verts, dtype=float) - fem.P
    shift = {}
    for j in helper_cols:
        w = W[:, j]
        shift[bones[j]] = (move * w[:, None]).sum(axis=0) / w.sum() if w.sum() > 0 else np.zeros(3)
    lips = [d for b, d in shift.items() if "Lip" in b]
    world = {"Scene Root": np.eye(4)}
    for name, parent, xf in ref.nodes:
        world[name] = world[parent] @ matrix(xf)
    children = {}
    for name, parent, _ in ref.nodes:
        children.setdefault(parent, []).append(name)
    new_world = {}
    for name, _, _ in ref.nodes:
        if name in shift:
            d = shift[name]
        elif name in MOUTH_CENTRES:
            d = np.mean(lips, axis=0)
        elif name.startswith("Pre ") and any(c in shift for c in children.get(name, [])):
            d = shift[[c for c in children[name] if c in shift][0]]
        else:
            d = np.zeros(3)
        m = world[name].copy()
        m[:3, 3] += d
        new_world[name] = m
    new_world["Scene Root"] = np.eye(4)
    nodes = [(name, parent, np.linalg.inv(new_world[parent]) @ new_world[name]) for name, parent, _ in ref.nodes]
    s2b = {}
    for b in bones:
        if b in shift:
            s2b[b] = np.linalg.inv(new_world[b])
        else:
            s2b[b] = matrix(ref.s2b[b])
    return MaleSMP(bones, W, s2b, nodes, shift), ref


def deepfit_installed(g):
    return bool(g.find("SKSE/Plugins/DeepFit.dll"))


def write_male_xml(xml_src, out, shape_names, deepfit):
    """The male heads' HP_Head.xml: [Predator]'s, with `shape_names` registered, the lips stopped at the teeth, and
    with `deepfit` the mouth bones DeepFit drives made kinematic. Returns (path, bones handed to DeepFit)."""
    hph_tool_path()
    import smpxml
    dst = out / MALE_XML_REL
    dst.parent.mkdir(parents=True, exist_ok=True)
    _, _, handed, _ = smpxml.patch(xml_src, dst, shape_names, lip_tune=False, deepfit=deepfit)
    return dst, handed
