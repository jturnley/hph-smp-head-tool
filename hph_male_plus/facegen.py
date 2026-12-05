"""Phase 6: convert male NPC FaceGen heads built on HPH male to the male HPH+ head.

The same scheme the HPH SMP Head Tool uses for female heads, reusing its modules read-only:

1. Every FaceGen head NIF in the load order (loose and in plugin BSAs) whose head shape has exactly HPH male's layout
   is a candidate. Children's heads, FaceGen files with no NPC record behind them, heads with other bones or an SMP
   config are left alone (the tool's `child_heads` rules).
2. A head's sculpt is its FaceGen vertices minus its head part's base mesh; it is carried onto the male HPH+ head
   through the male binding (fit.split_mouth_binding), the same way as the chargen morphs.
3. A head part's model and TRIs are shared by every NPC (and the player) using it, so head parts that share files
   form a group, and a group converts only if every FaceGen head using it converts. Converted groups get the male
   HPH+ NIF and TRIs at their own paths, and RaceMenu morphs.ini lines that add the 8 male expression packs.

Writes only into the output folder. Never touches E:\\Code\\HPH Tool or any installed file.
"""
import csv
import os
import shutil
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import build, hph_tool_path, morphs, plugin, pynifly_path, smp, sources

FACEGEOM = r"meshes\actors\character\facegendata\facegeom"
FACEGENMORPHS = r"meshes\actors\character\facegenmorphs"
REPORT = "hph_male_plus_facegen.csv"
MANIFEST = "hph_male_plus_facegen_files.txt"     # what the last FaceGen run wrote, removed before the next one
STOCK_BONES = {"NPC Head [Head]", "NPC Spine2 [Spn2]"}
SMP_OUTPUT_MOD = "HPH_SMP_Head_Output"     # its morphs.ini lines must be kept when ours are merged in
TRI_FOR_KIND = {"tri": morphs.MALE_TARGETS["tri"], "chargen": morphs.MALE_TARGETS["chargen"],
                "race": morphs.MALE_TARGETS["race"]}

# Reasons are English codes (logic and the CSV); the CLI translates the counts it prints.
SKIP_NOT_HPH = "not an HPH male head"
SKIP_CHILD = "child head"
SKIP_ORPHAN = "no NPC record"
SKIP_BONES = "other bones"
SKIP_SMP = "has an SMP config"
SKIP_GROUP = "head part group can't convert"
SKIP_HEAD_PART = "head part not found"
SKIP_VANILLA = "vanilla head"                  # a vanilla head, without --vanilla
SKIP_TEMPLATE = "looks come from a template"
SKIP_NOT_MALE = "the NPC isn't male"
SKIP_NO_NPC = "no NPC record"
KIND_HPH, KIND_VANILLA = "HPH male", "vanilla"
VANILLA_NIF_REL = r"meshes\actors\character\character assets\malehead.nif"
CONFORM_TYPES = {"hair", "facialhair", "scar", "eyebrows"}     # head part types that sit on the skin


def _tool():
    hph_tool_path()
    import gamefiles, headparts, heads, hph_smp_tool    # noqa: E401
    return gamefiles, headparts, heads, hph_smp_tool


# ---------------------------------------------------------------- the male HPH+ head, as the HPH tool expects it

class MaleHPHPlus:
    """Duck-types heads.HPHPlus for heads.convert_to_hphp / heads.verify: matches HPH male FaceGen heads and carries
    their sculpt onto the male HPH+ head through the male binding. With `smp_npz` (smp.MaleSMP.save) it also carries
    the male HP_Head SMP setup: weights, helper-bone nodes and skin-to-bone transforms, and the XML path."""

    def __init__(self, stage_npz, head_nif, smp_npz=None):
        _, _, heads, _ = _tool()
        d = np.load(stage_npz)
        self.hph = heads.Topology("HPH male", d["m_verts"], [tuple(t) for t in d["m_tris"]], d["m_uvs"])
        self.m_tris = d["m_tris"]
        self.corner = self.m_tris[d["b_tri"]]
        self.bary = d["b_bary"]
        s = heads.pynifly.NifFile(str(head_nif)).shapes[0]
        self.P = np.asarray(s.verts, dtype=float)
        self.tris, self.uvs = s.tris, s.uvs
        self.partitions, self.partition_tris = s.partitions, s.partition_tris
        self.native_w = s.bone_weights
        self.native_s2b = {b: s.get_shape_skin_to_bone(b) for b in s.bone_names}
        self.frame = s
        self.N = None
        self.base_normals = heads.welded_normals(self.P, np.asarray(self.tris))
        self.smp_weights = None
        self.topology = heads.Topology("HPH+", self.P, self.tris, self.uvs, self.native_w)
        if smp_npz:
            ms = smp.MaleSMP.load(smp_npz)
            self.smp_weights = ms.weights()
            self.hph.s2b = {b: smp.buf(m) for b, m in ms.s2b.items()}
            self.hph.nodes = [(n, par, smp.buf(x)) for n, par, x in ms.nodes]
            self.hph.smp_string = ms.smp_string
            self.topology = heads.Topology("HPH+", self.P, self.tris, self.uvs, self.smp_weights, self.hph.s2b,
                                           self.hph.nodes, ms.smp_string)

    def transfer(self, deltas):
        d = np.asarray(deltas, dtype=float)
        return (d[self.corner] * self.bary[..., None]).sum(axis=1)

    def sculpt(self, head_verts, base_verts):
        return self.P + self.transfer(np.asarray(head_verts, dtype=float) - np.asarray(base_verts, dtype=float))

    def normals(self, verts):
        _, _, heads, _ = _tool()
        n = heads.welded_normals(verts, np.asarray(self.tris))
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def male_vanilla_fit(vanilla_nif, hp):
    """heads.VanillaFit for the game's male head. Its mesh (malehead.nif) keeps its vertices in the head bone's space
    where the female one is in model space, so they're brought into the male HPH+ head's frame through the two
    shapes' skin-to-head-bone transforms first (as convert_to_hphp does for vanilla FaceGen heads): the male HPH+
    head then lies within 0.05 units of it (median; NOTES.md)."""
    _, _, heads, _ = _tool()
    s = heads.pynifly.NifFile(str(vanilla_nif)).shapes[0]
    vx, rx = heads._bone_xf(s), heads._bone_xf(hp.frame)
    if vx is None or rx is None:
        raise ValueError("the vanilla male head or the male HPH+ head isn't skinned to the head bone")
    V = rx.from_bone(vx.to_bone(s.verts))
    fit = heads.VanillaFit.__new__(heads.VanillaFit)
    fit.hp = hp
    fit.topology = heads.Topology("vanilla", V, s.tris, s.uvs)
    T = np.asarray(s.tris)
    fit.T, fit.HT = T, np.asarray(hp.tris)
    tri, fit.bary, fit.dist = heads.closest_on_mesh(hp.P, V, T, side=heads.side_points(hp.P, fit.HT))
    fit.corner = T[tri]
    t2, fit.back_bary, _ = heads.closest_on_mesh(V, hp.P, fit.HT, side=heads.side_points(V, T))
    fit.back_corner = fit.HT[t2]
    return fit


W = {}


def _init(pynifly_dir, stage_npz, head_nif, smp_npz=None, vanilla_nif=None):
    _, _, heads, _ = _tool()
    heads.load_pynifly(pynifly_dir)
    W["hp"] = MaleHPHPlus(stage_npz, head_nif, smp_npz)
    W["vfit"] = male_vanilla_fit(vanilla_nif, W["hp"]) if vanilla_nif else None
    W["topos"] = [W["hp"].hph] + ([W["vfit"].topology] if W["vfit"] else [])


def _classify(item):
    key, path = item
    _, _, heads, _ = _tool()
    try:
        nif = heads.pynifly.NifFile(str(path))
        head, topo = heads.find_head(nif, W["topos"])
        r = {"key": key, "shapes": [s.name for s in nif.shapes], "head": None, "kind": None,
             "smp": heads.smp_strings(nif), "odd_bones": []}
        if head is not None:
            r.update(head=head.name, kind=KIND_VANILLA if topo.name == "vanilla" else KIND_HPH,
                     odd_bones=sorted(set(head.bone_names) - STOCK_BONES))
        return r
    except Exception as e:                       # a file PyNifly can't read is reported, not fatal
        return {"key": key, "error": f"{type(e).__name__}: {e}", "shapes": [], "head": None, "kind": None}


def _process(task):
    key, src, dst, base, use_smp, van = task
    _, _, heads, _ = _tool()
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        if van:
            heads.convert_to_hphp(src, dst, W["hp"], base, smp=use_smp, vfit=W["vfit"], rename=van["rename"],
                                  conform=van["conform"])
        else:
            heads.convert_to_hphp(src, dst, W["hp"], base, smp=use_smp)
        probs = heads.verify(dst, W["hp"].topology, smp=use_smp)
        if probs:
            raise ValueError("verify: " + "; ".join(probs))
        return key, "ok", ""
    except Exception as e:
        dst.unlink(missing_ok=True)
        return key, "error", f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------- planning

@dataclass
class Plan:
    info: dict
    action: dict = field(default_factory=dict)       # FaceGen key -> True (convert) / False
    reason: dict = field(default_factory=dict)       # FaceGen key -> English code
    detail: dict = field(default_factory=dict)
    groups: dict = field(default_factory=dict)       # head part edid lower -> group id
    bad: dict = field(default_factory=dict)          # group id -> reason
    base: dict = field(default_factory=dict)         # head part edid lower -> base verts
    base_note: dict = field(default_factory=dict)    # head part edid lower -> "model" / "stock HPH male"
    van: dict = field(default_factory=dict)          # vanilla FaceGen key -> its plan (see plan_vanilla)


def _skip(plan, k, code, detail=""):
    plan.action[k], plan.reason[k], plan.detail[k] = False, code, detail


def plan_heads(g, info, recs, m_head, hp_topology_matches):
    """Decide what converts (see the module docstring). `hp_topology_matches(shape) -> None or reason`."""
    _, headparts, heads, hst = _tool()
    plan = Plan(info)
    for k, r in info.items():
        if "error" in r:
            _skip(plan, k, "error", r["error"])
        elif not r["head"]:
            _skip(plan, k, SKIP_NOT_HPH)
        elif r.get("kind") == KIND_VANILLA:
            _skip(plan, k, SKIP_VANILLA)             # plan_vanilla decides these
        elif r["odd_bones"]:
            _skip(plan, k, SKIP_BONES, ", ".join(r["odd_bones"][:3]))
        elif r["smp"]:
            _skip(plan, k, SKIP_SMP, r["smp"][0])
        else:
            plan.action[k] = True
    kids, orphans = hst.child_heads(g, info, {k: v for k, v in plan.action.items() if v})
    for k, why in kids.items():
        _skip(plan, k, SKIP_CHILD, why)
    for k, why in orphans.items():
        _skip(plan, k, SKIP_ORPHAN, why)

    # head parts sharing any file form one group
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_path = defaultdict(set)
    for e, rec in recs.items():
        for p in [rec["model"], *rec["tris"].values()]:
            if p:
                by_path[headparts.mesh_path(p).lower()].add(e)
    for eds in by_path.values():
        eds = sorted(eds)
        for e in eds[1:]:
            parent[find(e)] = find(eds[0])
    users = defaultdict(list)
    for k, r in info.items():
        for s in r["shapes"]:
            users[s.lower()].append(k)
    members = defaultdict(list)
    for e in recs:
        members[find(e)].append(e)
    cand = {info[k]["head"].lower() for k, v in plan.action.items() if v}
    for e in cand:
        rec = recs.get(e)
        if not rec or not rec["model"] or "tri" not in rec["tris"]:
            plan.bad[find(e)] = f"{SKIP_HEAD_PART}: {e}"
    for gid in {find(e) for e in cand} - set(plan.bad):
        for e in members[gid]:
            plan.base[e], plan.base_note[e] = _base_verts(g, recs[e], m_head, hp_topology_matches)
            for k in users.get(e, []):
                if k in orphans:
                    continue                 # nothing in the game uses that file
                if not plan.action.get(k) or info[k]["head"].lower() != e:
                    plan.bad[gid] = f"shared with {k} ({plan.reason.get(k) or 'not its head'})"
                    break
            if gid in plan.bad:
                break
    plan.groups = {e: find(e) for e in set(recs) | cand}
    for k, v in list(plan.action.items()):
        if v:
            gid = plan.groups[info[k]["head"].lower()]
            if gid in plan.bad:
                _skip(plan, k, SKIP_GROUP, plan.bad[gid])
    return plan


def _facegen_npc(key):
    """(defining plugin lower, object id) from a FaceGeom path ...\\<plugin>\\<formid>.nif, or None."""
    parts = key.split("\\")
    try:
        return parts[-2].lower(), int(os.path.splitext(parts[-1])[0], 16) & 0xFFFFFF
    except ValueError:
        return None


# The male HPH+ head part, as NPC overrides reference it. HPHP Male.esp is written by this tool (plugin.py) and isn't
# in the load order it reads, so the record is described here rather than read.
HPHP_MALE_PART = {"plugin": plugin.PLUGIN_NAME, "key": (plugin.PLUGIN_NAME.lower(), plugin.FIRST_ID),
                  "edid": plugin.HeadPart().editor_id}


def plan_vanilla(g, plan, recs, vanilla_topology):
    """Vanilla male heads that can switch to the male HPH+ head part (through NPC override plugins): checks the head,
    its head part and the NPC behind it. Passing heads get plan.action True and plan.van[key]; the rest a reason."""
    _, headparts, heads, hst = _tool()
    import npcs
    info = plan.info
    keys = [k for k, r in info.items() if r.get("kind") == KIND_VANILLA]
    ok = []
    for k in keys:
        r = info[k]
        if r["odd_bones"]:
            _skip(plan, k, SKIP_BONES, ", ".join(r["odd_bones"][:3]))
        elif r["smp"]:
            _skip(plan, k, SKIP_SMP, r["smp"][0])
        else:
            ok.append(k)
    kids, orphans = hst.child_heads(g, info, {k: True for k in ok})
    for k, why in kids.items():
        _skip(plan, k, SKIP_CHILD, why)
    for k, why in orphans.items():
        _skip(plan, k, SKIP_ORPHAN, why)
    by_key = {r["key"]: r for r in recs.values()}
    wanted = {}
    for k in ok:
        if k in kids or k in orphans:
            continue
        r = info[k]
        rec = recs.get(r["head"].lower())
        if not rec or rec["type"] != "face":
            _skip(plan, k, SKIP_HEAD_PART, r["head"])
            continue
        npc = _facegen_npc(k)
        if not npc:
            _skip(plan, k, SKIP_NO_NPC, "file name isn't an NPC FormID")
            continue
        wanted[npc] = k
        conform = [s for s in r["shapes"] if recs.get(s.lower(), {}).get("type") in CONFORM_TYPES
                   or (recs.get(s.lower(), {}).get("type") == "misc" and "hairline" in s.lower())]
        # The sculpt is measured from the vanilla head itself (a FaceGen head is its head part's model plus the
        # NPC's morphs), as the HPH SMP Head Tool does for women.
        plan.van[k] = {"base": vanilla_topology.verts, "rename": HPHP_MALE_PART["edid"], "conform": conform,
                       "npc": npc}
    winners = npcs.load_winners(g.plugins, set(wanted))
    children = npcs.load_child_races(g.plugins)
    for npc, k in wanted.items():
        w = winners.get(npc)
        why = None
        if not w:
            code, why = SKIP_NO_NPC, "no NPC record in the load order for this FaceGen file"
        else:
            body, d = npcs.decode(w)
            code, why = ((SKIP_NO_NPC, "the NPC record is deleted") if d["deleted"]
                         else (SKIP_NOT_MALE, "") if d["female"]
                         else (SKIP_TEMPLATE, "") if d["traits"]
                         else (SKIP_CHILD, "child race") if d.get("race") in children
                         else (None, None))
        if code:
            _skip(plan, k, code, why)
            del plan.van[k]
            continue
        plan.van[k].update(winner=w, body=body, hp_part=HPHP_MALE_PART,
                           is_face=lambda key: by_key.get(key, {}).get("type") == "face")
        plan.action[k] = True
    return plan


NPC_PLUGIN = "HPHP Male Heads - {stem}.esp"


def write_npc_plugins(out, plan, keys, dry_run):
    """One ESL-flagged override plugin per plugin that owns a converted NPC's winning record, giving each NPC the male
    HPH+ head part (the HPH SMP Head Tool's npcs.py explains the layout). Named apart from that tool's
    'HPHP Heads - *.esp', so men's and women's overrides of the same plugin don't replace each other.
    Returns the plugin file names."""
    import re
    _, _, _, _ = _tool()
    import npcs
    by_plugin = defaultdict(list)
    for k in keys:
        by_plugin[plan.van[k]["winner"]["plugin"]].append(k)
    names = []
    for owner, ks in sorted(by_plugin.items(), key=lambda x: x[0].lower()):
        w0 = plan.van[ks[0]]["winner"]
        hp = plan.van[ks[0]]["hp_part"]
        masters = list(w0["masters"]) + [owner]
        low = [m.lower() for m in masters]
        if hp["plugin"].lower() not in low:
            masters.append(hp["plugin"])
            low.append(hp["plugin"].lower())
        new_part = (low.index(hp["plugin"].lower()) << 24) | hp["key"][1]
        stem = re.sub(r"[^\w .,'()&+-]", "_", os.path.splitext(owner)[0])[:40].strip()
        name, n = NPC_PLUGIN.format(stem=stem), 2
        while name.lower() in {x.lower() for x in names}:
            name, n = NPC_PLUGIN.format(stem=f"{stem} {n}"), n + 1
        names.append(name)
        recs = [(plan.van[k]["winner"]["header"],
                 npcs.swap_face(plan.van[k]["body"], plan.van[k]["winner"], plan.van[k]["is_face"], new_part))
                for k in sorted(ks)]
        if not dry_run:
            npcs.write_plugin(out / name, masters, recs, author=plugin.AUTHOR)
    return names


def _base_verts(g, rec, m_head, matches):
    """The head part model's vertices (what a FaceGen sculpt is measured from), when the winning model has HPH male's
    exact layout; else HPH male's own (DeepFit, for one, replaces MaleHead.nif with an edited mouth)."""
    _, headparts, heads, _ = _tool()
    p = g.find("meshes\\" + headparts.mesh_path(rec["model"]))
    if p:
        try:
            s = heads.pynifly.NifFile(str(p)).shapes[0]
            if matches(s) is None:
                return np.asarray(s.verts, dtype=float), "model"
        except Exception:
            pass
    return np.asarray(m_head.mesh.verts, dtype=float), "stock HPH male"


# ---------------------------------------------------------------- head part files and morphs.ini

def write_head_parts(g_all, out, converted_groups, plan, recs, pack_files):
    """Male HPH+ NIF and TRIs at every converted head part's paths; morphs.ini lines adding the male packs to each
    chargen TRI, merged into the winning morphs.ini of the head part's plugin (`g_all` must see the HPH SMP Head
    Tool's output, so its lines survive). Returns {"files": n, "head parts": n, "ini": [rel paths]}."""
    _, headparts, _, _ = _tool()
    eds = sorted(e for e in recs if plan.groups.get(e) in converted_groups)
    src = {"model": out / build.MALE_NIF, **{k: out / v for k, v in TRI_FOR_KIND.items()}}
    written = set()
    for e in eds:
        rec = recs[e]
        for kind, p in [("model", rec["model"]), *rec["tris"].items()]:
            if not p or kind not in src:
                continue
            dst = out / "meshes" / headparts.mesh_path(p)
            if str(dst).lower() in written or dst.resolve() == src[kind].resolve():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src[kind], dst)
            written.add(str(dst).lower())
    by_plugin = defaultdict(list)
    for e in eds:
        cg = recs[e]["tris"].get("chargen")
        if cg:
            for spelling in dict.fromkeys([headparts.mesh_path(cg), cg]):
                by_plugin[recs[e]["plugin"]].append(f"extension = {spelling}, {', '.join(pack_files)}")
    inis = []
    for plugin_name, lines in sorted(by_plugin.items()):
        rel = rf"{FACEGENMORPHS}\{plugin_name}\morphs.ini"
        existing = g_all.find(rel)
        text = existing.read_text(encoding="utf-8", errors="replace") if existing else ""
        have = {ln.split("=", 1)[1].split(",")[0].strip().lower() for ln in text.splitlines()
                if ln.strip().lower().startswith("extension") and "=" in ln}
        new = [ln for ln in dict.fromkeys(lines) if ln.split("=", 1)[1].split(",")[0].strip().lower() not in have]
        if not new:
            continue
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        block = "\r\n".join(([""] if text.strip() else [])
                            + ["# Added by HPH Male Plus: male HPH+ expression packs for head parts switched to it"]
                            + new)
        dst.write_text(text.rstrip("\r\n") + block + "\r\n", encoding="utf-8", newline="")
        inis.append(rel)
    return {"files": len(written), "head parts": len(eds), "ini": inis}


MFEE_DIR = r"SKSE\Plugins\MuFacialExpressionExtended"
MFEE_SUFFIX = "_HPHPMale"


def _read_any(g, rel):
    """Bytes of the winning copy of `rel` (loose, else from a plugin BSA), or None."""
    gamefiles, _, _, _ = _tool()
    p = g.find(rel)
    if p:
        return p.read_bytes()
    hit = g.walk_archives(os.path.dirname(rel)).get(gamefiles.norm(rel))
    return g.read_archived(hit[0], gamefiles.norm(rel)) if hit else None


def write_mfee(g_all, out, stage, tri_paths, hp, base_tri):
    """MuFacialExpressionExtended attaches extra morph TRIs to a head part's expression TRI by path (DeepFit's
    ppa_male_hph.ini adds PPA's mouth morphs to KL\\High Poly Head\\MaleHead.tri). Those morphs are on HPH male's
    layout, so for head parts switched to male HPH+ they're carried over through the male binding and the extension
    is pointed at the converted copy, in a copy of the winning ini (same file name, so it replaces it).
    Returns English notes for the log."""
    import re
    gamefiles, headparts, _, _ = _tool()
    import trifile
    n_m, n_p = len(hp.hph.verts), len(hp.P)
    made, notes = {}, []
    for key, path in sorted(g_all.walk(MFEE_DIR).items()):
        if not key.endswith(".ini"):
            continue
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        lines, changed = [], False
        for line in text.splitlines():
            m = re.match(r"(\s*ExtensionFile\s*=\s*)(.*)$", line, re.I)
            parts = [x.strip() for x in m.group(2).split(",")] if m else []
            if len(parts) < 2 or headparts.mesh_path(parts[0]).lower() not in tri_paths:
                lines.append(line)
                continue
            new = [parts[0]]
            for morph in parts[1:]:
                rel = headparts.mesh_path(morph)
                if rel.lower() not in made:
                    made[rel.lower()] = None
                    raw = _read_any(g_all, "meshes\\" + rel)
                    if raw is None:
                        notes.append(f"MFEE: {rel} not found; extension dropped for male HPH+ head parts")
                        continue
                    src = stage / "mfee" / gamefiles.norm(rel)
                    src.parent.mkdir(parents=True, exist_ok=True)
                    src.write_bytes(raw)
                    t = trifile.read(src)
                    if len(t.verts) == n_p:
                        made[rel.lower()] = rel
                    elif len(t.verts) == n_m:
                        conv = trifile.Tri(base_tri.verts, base_tri.faces, base_tri.uvs, base_tri.face_uvs,
                                           {k: hp.transfer(d) for k, d in t.morphs.items()})
                        stem, ext = os.path.splitext(rel)
                        made[rel.lower()] = stem + MFEE_SUFFIX + ext
                        dst = out / "meshes" / made[rel.lower()]
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        trifile.write(dst, conv)
                    else:
                        notes.append(f"MFEE: {rel} has {len(t.verts)} verts (not HPH male); extension dropped "
                                     "for male HPH+ head parts")
                if made[rel.lower()]:
                    new.append(made[rel.lower()])
            changed = True
            if len(new) > 1:
                lines.append(m.group(1) + ", ".join(new))
        if changed:
            sub = os.path.dirname(os.path.relpath(key, gamefiles.norm(MFEE_DIR)))
            dst = out / MFEE_DIR / sub / path.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8", newline="")
            notes.append(f"MFEE: {dst.name} pointed at male HPH+ copies of its morphs")
    return notes


# ---------------------------------------------------------------- the run

def _remove_previous(out):
    """Delete the files the previous FaceGen run listed, so heads and head parts it switched don't linger."""
    m = out / MANIFEST
    if not m.is_file():
        return
    for line in m.read_text(encoding="utf-8").splitlines():
        if line.strip():
            (out / line.strip()).unlink(missing_ok=True)
    m.unlink()
    for d, _, files in os.walk(out, topdown=False):
        if not files and not os.listdir(d):
            os.rmdir(d)


def _write_manifest(out, res):
    keep = {f.lower() for f in res.files} | {x.lower() for x in (build.REPORT, build.OUTPUT_MARKER, MANIFEST)}
    mine = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()
                  and str(p.relative_to(out)).lower() not in keep)
    (out / MANIFEST).write_text("".join(f"{m}\n" for m in mine), encoding="utf-8")


@dataclass
class FaceGenResult:
    counts: Counter                 # (action, status/reason) -> n
    converted: int
    head_parts: dict
    report: Path
    blockers: list                  # [(group head parts, reason)] for candidate groups that couldn't convert
    generated: list                 # PGPatcher output mods read as if disabled
    vanilla: int = 0                # vanilla heads converted (or planned)
    npc_plugins: list = field(default_factory=list)   # NPC override plugins written for them
    smp: dict = field(default_factory=dict)            # {"xml": rel path, "deepfit": [bones]} when SMP was added


class MissingSMPReference(Exception):
    """--smp without [Predator]'s SMP head installed. args: (path,)."""


class MissingVanillaHead(Exception):
    """--vanilla but the game's male head mesh wasn't found. args: (path,)."""


def convert_all(mo2, profile, out, res, *, workers=None, only=None, dry_run=False, exclude=(), pynifly=None,
                use_smp=False, vanilla=False, progress=print, data=None):
    """Convert the load order's male HPH FaceGen heads (and, with `vanilla`, vanilla male heads) into `out`, which
    must already hold the generated head. With `use_smp` the converted heads also get HP_Head SMP (phase 5).
    `res` is build.generate's Result (it carries the fit). `progress` gets English status lines for a log."""
    gamefiles, headparts, heads, hst = _tool()
    out = Path(out)
    head_nif = out / build.MALE_NIF
    if dry_run and getattr(res, "dry_head", None):
        head_nif = Path(res.dry_head)
    if not head_nif.is_file():
        raise FileNotFoundError(str(head_nif))
    # Heads are converted from the original meshes, never from PGPatcher's patched copies (re-run it afterwards):
    # its output mods are read as if disabled.
    g = sources.game_files(mo2, profile, exclude, base_archives=vanilla, data=data)
    generated = g.generated
    src = {"data": str(data)} if data else {"mo2": str(mo2), "profile": profile}
    g_all = gamefiles.GameFiles(**src,
                                exclude_mods=["HPH_Male_Plus_Output", out.name] + list(generated))
    m_head = res.m_head
    pyn_dir = heads.load_pynifly(pynifly_path(pynifly))
    predator = xml_src = None
    if use_smp:
        predator, xml_src = g.find(heads.PREDATOR_REF_REL), g.find(heads.XML_REL)
        if not predator or not xml_src:
            raise MissingSMPReference(heads.PREDATOR_REF_REL if not predator else heads.XML_REL)
    if not dry_run:
        _remove_previous(out)
    stage = Path(tempfile.mkdtemp(prefix="hph_male_plus_"))
    g.stage = stage
    try:
        npz = stage / "male.npz"
        b = res.fit.m_binding
        np.savez(npz, m_verts=m_head.mesh.verts, m_tris=np.asarray(m_head.mesh.tris), m_uvs=m_head.mesh.uvs,
                 b_tri=b.tri, b_bary=b.bary)
        smp_npz = None
        if use_smp:
            s = heads.pynifly.NifFile(str(head_nif)).shapes[0]
            ms, _ = smp.male_smp(predator, g.find(heads.HPHP_NIF_REL), s.verts, s.bone_weights)
            smp_npz = stage / "smp.npz"
            ms.save(smp_npz)
        vanilla_nif = None
        if vanilla:
            raw = _read_any(g, VANILLA_NIF_REL)
            if raw is None:
                raise MissingVanillaHead(VANILLA_NIF_REL)
            vanilla_nif = stage / "vanilla" / "malehead.nif"
            vanilla_nif.parent.mkdir(parents=True)
            vanilla_nif.write_bytes(raw)
        loose = {k: v for k, v in g.walk(FACEGEOM).items() if k.endswith(".nif")}
        archived = {k: v for k, v in g.walk_archives(FACEGEOM).items() if k.endswith(".nif") and k not in loose}
        if only:
            loose = {k: v for k, v in loose.items() if only.lower() in k}
            archived = {k: v for k, v in archived.items() if only.lower() in k}
        source, origin = {}, {}
        for k, p in loose.items():
            source[k], origin[k] = p, g.origin(p)
        for k, (bsa, _) in archived.items():
            p = stage / k
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(g.read_archived(bsa, k))
            source[k], origin[k] = p, f"{Path(bsa).name} (archive)"
        progress(f"{len(loose)} loose + {len(archived)} archived FaceGen heads")
        init = (pyn_dir, str(npz), str(head_nif), str(smp_npz) if smp_npz else None,
                str(vanilla_nif) if vanilla_nif else None)
        with ProcessPoolExecutor(workers, initializer=_init, initargs=init) as ex:
            info = {r["key"]: r for r in ex.map(_classify, sorted(source.items()), chunksize=32)}
            _init(*init)
            recs = headparts.load_head_parts(g.plugins)
            plan = plan_heads(g, info, recs, m_head, W["hp"].hph.matches)
            if vanilla:
                plan_vanilla(g, plan, recs, W["vfit"].topology)
            progress(f"{sum(1 for r in info.values() if r.get('kind') == KIND_HPH)} HPH male heads, "
                     f"{sum(1 for r in info.values() if r.get('kind') == KIND_VANILLA)} vanilla male heads; "
                     f"{sum(1 for v in plan.action.values() if v)} planned")
            results = {}
            pending = [k for k, v in plan.action.items() if v]
            while pending and not dry_run:
                tasks = [(k, str(source[k]), str(out / k),
                          plan.van[k]["base"] if k in plan.van else plan.base[info[k]["head"].lower()], use_smp,
                          {"rename": plan.van[k]["rename"], "conform": plan.van[k]["conform"]} if k in plan.van
                          else None)
                         for k in pending]
                failed = set()
                for k, status, detail in ex.map(_process, tasks, chunksize=8):
                    results[k] = (status, detail)
                    if status != "ok":
                        if k in plan.van:                             # a vanilla head fails on its own
                            _skip(plan, k, "error", detail)
                        else:
                            failed.add(plan.groups[info[k]["head"].lower()])
                pending = []
                for k, v in list(plan.action.items()):            # a failure takes its whole group back
                    if v and k not in plan.van and plan.groups[info[k]["head"].lower()] in failed:
                        (out / k).unlink(missing_ok=True)
                        status, detail = results.pop(k, ("ok", ""))
                        _skip(plan, k, SKIP_GROUP if status == "ok" else "error",
                              detail or "another head in its head part group failed")
                        plan.bad[plan.groups[info[k]["head"].lower()]] = "a head in the group failed to convert"
        done = [k for k, v in plan.action.items() if v]
        van_done = [k for k in done if k in plan.van]
        converted_groups = {plan.groups[info[k]["head"].lower()] for k in done if k not in plan.van}
        hp_info = {"files": 0, "head parts": 0, "ini": []}
        # A test run (--only) sees only some of each head part's users, so it never switches head parts: its heads
        # are for checking the meshes, not for the game.
        if converted_groups and not dry_run and not only:
            pack_files = [str(Path(morphs.target_name(p)).relative_to(Path(morphs.EXPRESSION_DIR).parent))
                          for p in build.INI_PACK_ORDER]
            hp_info = write_head_parts(g_all, out, converted_groups, plan, recs, pack_files)
            import trifile
            tri_paths = {headparts.mesh_path(p).lower() for e in recs if plan.groups.get(e) in converted_groups
                         for p in recs[e]["tris"].values() if p}
            hp_info["notes"] = write_mfee(g_all, out, stage, tri_paths, W["hp"],
                                          trifile.read(out / TRI_FOR_KIND["tri"]))
            for note in hp_info["notes"]:
                progress(note)
        npc_plugins = write_npc_plugins(out, plan, van_done, dry_run) if van_done else []
        smp_info = {}
        if use_smp and done:
            names = sorted({HPHP_MALE_PART["edid"] if k in plan.van else info[k]["head"] for k in done})
            deepfit = smp.deepfit_installed(g)
            handed = []
            if not dry_run:
                _, handed = smp.write_male_xml(xml_src, out, names, deepfit)
            smp_info = {"xml": smp.MALE_XML_REL, "deepfit": handed if deepfit else [], "shapes": len(names)}
        rows = []
        for k in sorted(info):
            act = "convert" if plan.action.get(k) else ""
            status, detail = results.get(k, ("planned" if act and dry_run else ("ok" if act else "skipped"),
                                             plan.detail.get(k, "")))
            rows.append({"file": k, "source": origin[k], "layout": info[k].get("kind") or "",
                         "head_shape": info[k].get("head") or "", "action": act, "status": status,
                         "reason": "" if act else plan.reason.get(k, ""), "detail": detail})
        out.mkdir(parents=True, exist_ok=True)
        report = out / REPORT
        with open(report, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["file", "source", "layout", "head_shape", "action", "status", "reason",
                                              "detail"])
            w.writeheader()
            w.writerows(rows)
        counts = Counter((r["action"] or "-", r["status"] if r["action"] else r["reason"]) for r in rows)
        members = defaultdict(list)
        for e, gid in plan.groups.items():
            members[gid].append(e)
        cand_groups = {plan.groups[info[k]["head"].lower()] for k in info
                       if info[k].get("kind") == KIND_HPH and info[k]["head"].lower() in plan.groups}
        blockers = [(sorted(members[gid])[:4], plan.bad[gid]) for gid in sorted(cand_groups & set(plan.bad))]
        if not dry_run:
            _write_manifest(out, res)
        ok = [r for r in rows if r["action"] and r["status"] in ("ok", "planned")]
        return FaceGenResult(counts, len(ok), hp_info, report, blockers, generated,
                             vanilla=sum(1 for r in ok if r["layout"] == KIND_VANILLA),
                             npc_plugins=npc_plugins, smp=smp_info)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        if dry_run and getattr(res, "dry_head", None):
            shutil.rmtree(Path(res.dry_head).parent, ignore_errors=True)
