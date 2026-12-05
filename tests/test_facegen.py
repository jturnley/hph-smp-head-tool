"""FaceGen conversion planning (Phase 6): head-part groups and morphs.ini merging, on made-up data.

    python -I tests/test_facegen.py
"""
import sys
import tempfile
import types
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hph_male_plus import facegen  # noqa: E402


def _mesh_path(p):
    p = p.replace("/", "\\").strip("\\")
    return p[7:] if p.lower().startswith("meshes\\") else p


class _G:
    """Stand-in GameFiles: find() over a dict of rel path -> Path."""
    def __init__(self, files=None):
        self.files = {k.lower(): v for k, v in (files or {}).items()}
        self.plugins = []

    def find(self, rel):
        return self.files.get(rel.lower())


def _fake_tool(kids=(), orphans=()):
    headparts = types.SimpleNamespace(mesh_path=_mesh_path)
    hst = types.SimpleNamespace(child_heads=lambda g, info, action: (
        {k: "child" for k in kids if k in action}, {k: "orphan" for k in orphans if k in action}))
    return lambda: (None, headparts, None, hst)


def _rec(model, tri, chargen, plugin="High Poly Head.esm"):
    return {"model": model, "tris": {"tri": tri, "chargen": chargen}, "plugin": plugin}


SHARED = (r"KL\High Poly Head\MaleHead.nif", r"KL\High Poly Head\MaleHead.tri",
          r"KL\High Poly Head\MaleHeadCustomizations.tri")
RECS = {
    "00klh_maleheadnord": _rec(*SHARED),
    "00klh_maleheadbreton": _rec(*SHARED),
    "00klh_maleheadargonian": _rec(r"KL\High Poly Head\MaleHeadArgonian.nif", r"KL\High Poly Head\MaleHeadArgonian.tri",
                                   r"KL\High Poly Head\MaleHeadArgonianChargen.tri"),
}
M_HEAD = types.SimpleNamespace(mesh=types.SimpleNamespace(verts=np.zeros((4, 3))))


def _info(head, shapes=None, **kw):
    return {"head": head, "shapes": shapes or [head], "smp": [], "odd_bones": [], **kw}


def _plan(info, **fake):
    old = facegen._tool
    facegen._tool = _fake_tool(**fake)
    try:
        return facegen.plan_heads(_G(), info, RECS, M_HEAD, lambda s: None)
    finally:
        facegen._tool = old


def test_shared_head_parts_convert_together():
    info = {"a.nif": _info("00KLH_MaleHeadNord"), "b.nif": _info("00KLH_MaleHeadBreton")}
    plan = _plan(info)
    assert plan.action == {"a.nif": True, "b.nif": True}
    assert plan.groups["00klh_maleheadnord"] == plan.groups["00klh_maleheadbreton"]
    assert plan.groups["00klh_maleheadargonian"] != plan.groups["00klh_maleheadnord"]


def test_one_blocked_user_blocks_the_group():
    info = {"a.nif": _info("00KLH_MaleHeadNord"),
            "b.nif": _info("00KLH_MaleHeadBreton", odd_bones=["NPC Jaw"])}
    plan = _plan(info)
    assert plan.reason["b.nif"] == facegen.SKIP_BONES
    assert plan.action["a.nif"] is False and plan.reason["a.nif"] == facegen.SKIP_GROUP


def test_orphans_dont_block_but_children_do():
    info = {"a.nif": _info("00KLH_MaleHeadNord"), "o.nif": _info("00KLH_MaleHeadBreton")}
    plan = _plan(info, orphans=["o.nif"])
    assert plan.action["a.nif"] is True and plan.reason["o.nif"] == facegen.SKIP_ORPHAN
    plan = _plan(info, kids=["o.nif"])
    assert plan.reason["o.nif"] == facegen.SKIP_CHILD and plan.reason["a.nif"] == facegen.SKIP_GROUP


def test_a_head_using_another_shape_name_blocks():
    # a FaceGen file that carries the Nord head part's shape but isn't an HPH male head (another layout)
    info = {"a.nif": _info("00KLH_MaleHeadNord"), "x.nif": _info(None, shapes=["00KLH_MaleHeadNord"])}
    plan = _plan(info)
    assert plan.reason["x.nif"] == facegen.SKIP_NOT_HPH and plan.reason["a.nif"] == facegen.SKIP_GROUP


def test_morphs_ini_merge_keeps_existing_lines():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        head = d / "out"
        for rel in [facegen.build.MALE_NIF, *facegen.TRI_FOR_KIND.values()]:
            (head / rel).parent.mkdir(parents=True, exist_ok=True)
            (head / rel).write_bytes(b"x")
        existing = d / "existing_morphs.ini"
        existing.write_text("extension = Other\\Thing.tri, Other\\Pack.tri\r\n", encoding="utf-8")
        rel = rf"{facegen.FACEGENMORPHS}\High Poly Head.esm\morphs.ini"
        plan = facegen.Plan({}, groups={e: ("g" if e != "00klh_maleheadargonian" else "h") for e in RECS})
        old = facegen._tool
        facegen._tool = _fake_tool()
        try:
            r = facegen.write_head_parts(_G({rel: existing}), head, {"g"}, plan, RECS, [r"HPHP\malehead_cme.tri"])
        finally:
            facegen._tool = old
        assert r["head parts"] == 2 and r["files"] == 3          # one shared model + 2 TRIs (no race TRI listed)
        text = (head / rel).read_text(encoding="utf-8")
        assert "extension = Other\\Thing.tri, Other\\Pack.tri" in text
        assert "extension = KL\\High Poly Head\\MaleHeadCustomizations.tri, HPHP\\malehead_cme.tri" in text
        assert not (head / "meshes" / r"KL\High Poly Head\MaleHeadArgonian.nif").exists()


def test_vanilla_heads_leave_the_hph_plan():
    info = {"a.nif": _info("00KLH_MaleHeadNord", kind=facegen.KIND_HPH),
            "v.nif": _info("MaleHeadNord", kind=facegen.KIND_VANILLA)}
    plan = _plan(info)
    assert plan.action["a.nif"] is True
    assert plan.action["v.nif"] is False and plan.reason["v.nif"] == facegen.SKIP_VANILLA


def test_facegen_npc_from_path():
    assert facegen._facegen_npc(r"meshes\actors\character\facegendata\facegeom\skyrim.esm\0001327d.nif") == \
        ("skyrim.esm", 0x1327D)
    assert facegen._facegen_npc(r"meshes\x\notanid.nif") is None


def test_npc_plugins_are_named_apart_from_the_hph_tools():
    # the women's side writes 'HPHP Female Heads - <plugin>.esp'; ours must never replace those
    assert facegen.NPC_PLUGIN.format(stem="Skyrim") == "HPHP Male Heads - Skyrim.esp"
    import hph_smp_tool
    assert hph_smp_tool.NPC_PLUGIN_PREFIX + "Skyrim.esp" != facegen.NPC_PLUGIN.format(stem="Skyrim")
    assert facegen.HPHP_MALE_PART["key"] == ("hphp male.esp", 0x800)


def test_male_smp_round_trips():
    from hph_male_plus import smp
    eye = np.eye(4)
    shifted = eye.copy()
    shifted[:3, 3] = (0.5, 1.0, -0.25)
    ms = smp.MaleSMP(["NPC Head [Head]", "Upper Lip Center"], np.array([[1.0, 0.0], [0.3, 0.7]]),
                     {"NPC Head [Head]": eye, "Upper Lip Center": shifted},
                     [("Pre Mouth Center", "NPC Head [Head]", shifted)], {})
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "smp.npz"
        ms.save(path)
        back = smp.MaleSMP.load(path)
    assert back.bones == ms.bones and back.smp_string == smp.MALE_XML_REL
    assert np.allclose(back.s2b["Upper Lip Center"], shifted)
    assert back.nodes[0][:2] == ("Pre Mouth Center", "NPC Head [Head]")
    assert back.weights() == {"NPC Head [Head]": [(0, 1.0), (1, 0.3)], "Upper Lip Center": [(1, 0.7)]}


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
