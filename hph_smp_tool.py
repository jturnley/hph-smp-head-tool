"""Batch-upgrade NPC FaceGen heads built on High Poly Head (HPH).

  smp   add [Predator] HP_Head SMP physics (lips, cheeks, nose, throat)
  hphp  convert heads to High Poly Head+ (sculpt carried over), no physics
  both  convert to HPH+ with SMP physics

With --vanilla, hphp and both also convert vanilla female heads, writing small override
plugins that give those NPCs High Poly Head+'s head part.

Reads everything through your load order (MO2 profile or a plain Data folder), never
modifies an existing file, and writes a new mod folder plus a CSV report.
Run with --help for options; see README.md for requirements."""
import argparse
import csv
import os
import re
import shutil
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gamefiles
import headparts
import heads
import npcs
import outdir
import progress
import smpxml
import trifile
from i18n import tr, trn

__version__ = "2.0.0"

FACEGEOM = r"meshes\actors\character\facegendata\facegeom"
FACEGENMORPHS = r"meshes\actors\character\facegenmorphs"
HPHP_MORPHS_INI = FACEGENMORPHS + r"\HPHP.esp\morphs.ini"
STAMP = "hph_smp_tool.stamp"
OUTPUT_MOD = outdir.DEFAULT_NAME       # default MO2 output mod, like PGPatcher's; the men's side writes here too
MALE_STAMP = outdir.MARKERS["men"]     # the men's side marks the output too
# The --vanilla override plugins; the men's side writes "HPHP Male Heads - <plugin>.esp" (before 2.0.0: "HPHP Heads - ")
NPC_PLUGIN_PREFIX = "HPHP Female Heads - "

# ---------------------------------------------------------------- worker side

W = {}


def _init(pynifly_dir, predator, hphp_nif, vanilla_nif=None, cotr=()):
    heads.load_pynifly(pynifly_dir)
    W["hph"] = heads.load_predator(predator)
    W["hp"] = heads.HPHPlus(hphp_nif, W["hph"]) if hphp_nif else None
    W["topos"] = [W["hph"]] + ([W["hp"].topology] if W["hp"] else [])
    W["vfit"] = heads.VanillaFit(vanilla_nif, W["hp"]) if vanilla_nif and W["hp"] else None
    if W["vfit"]:
        W["topos"].append(W["vfit"].topology)
    # other head layouts (COtR and the like) that take SMP weights on their own mesh
    W["cotr"] = []
    for name, base in cotr:
        d = np.load(base)
        fit = heads.CotrFit(name, d["verts"], d["faces"], W["hph"])
        W["cotr"].append(fit)
        if fit.ok:
            W["topos"].append(fit.topology)


def _classify(item):
    key, path = item
    try:
        nif = heads.pynifly.NifFile(str(path))
        head, topo = heads.find_head(nif, W["topos"])
        r = {"key": key, "shapes": [s.name for s in nif.shapes], "head": None, "kind": None,
             "smp": heads.smp_strings(nif), "uv": "", "odd_bones": []}
        if head is not None:
            r.update(head=head.name, kind=topo.name, uv=f"{topo.uv_diff(head):.4f}",
                     odd_bones=sorted(set(head.bone_names) - set(W["hph"].bones)))
            if getattr(topo, "fit", None):
                r["gap"] = topo.fit.head_gap(head)
        return r
    except Exception as e:
        return {"key": key, "error": f"{type(e).__name__}: {e}", "shapes": []}


def _process(task):
    key, action, src, dst, base, van = task
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        if action == "smp":
            nif = heads.pynifly.NifFile(str(src))
            head, topo = heads.find_head(nif, W["topos"])
            fit = getattr(topo, "fit", None)
            if fit:
                topo = fit.topology_for(head)
            heads.add_smp(nif, head, topo)
            nif.filepath = str(dst)
            nif.save()
            probs = heads.verify(dst, topo, smp=True)
        else:
            smp = action == "hphp+smp"
            if van:
                heads.convert_to_hphp(src, dst, W["hp"], base, smp=smp, vfit=W["vfit"],
                                      rename=van["rename"], conform=van["conform"])
            else:
                heads.convert_to_hphp(src, dst, W["hp"], base, smp=smp)
            probs = heads.verify(dst, W["hp"].topology, smp=smp)
        if probs:
            raise ValueError("verify: " + "; ".join(probs))
        return key, "ok", ""
    except Exception as e:
        dst.unlink(missing_ok=True)
        return key, "error", f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------- main side

def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=tr("Upgrades women's NPC FaceGen heads built on High Poly Head. It reads "
                                                "your load order, never changes an existing file, and writes an "
                                                "output mod and a report."))
    ap.add_argument("mode", choices=["smp", "hphp", "both"],
                    help=tr("smp: add [Predator]'s HP_Head SMP physics. hphp: convert the heads to High Poly Head+. "
                            "both: convert them and add physics."))
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mo2", help=tr("The Mod Organizer 2 folder, the one that holds ModOrganizer.ini."))
    src.add_argument("--data", help=tr("The Skyrim Data folder, for Vortex or a manual install."))
    ap.add_argument("--profile", help=tr("The MO2 profile. Default: the one selected in MO2."))
    ap.add_argument("--out", help=tr("The output mod folder. Default with --mo2: <MO2>\\mods\\{name}.")
                    .format(name=OUTPUT_MOD))
    ap.add_argument("--exclude", action="append", default=[],
                    help=tr("Ignore MO2 mods whose names start with this text."))
    ap.add_argument("--only", help=tr("Only process FaceGen files whose path contains this text (for testing)."))
    ap.add_argument("--pynifly", help=tr("PyNifly's io_scene_nifly folder. Default: the copy that comes with the "
                                         "tool."))
    ap.add_argument("--deepfit", choices=["auto", "on", "off"], default="auto",
                    help=tr("Let DeepFit move the physics heads' lips, throat and cheeks itself. auto: when DeepFit "
                            "is installed and fits women's mouths too (MalesOnly = 0)."))
    ap.add_argument("--vanilla", action="store_true",
                    help=tr("hphp and both: also convert NPCs on the game's own female head (human, elf and orc "
                            "races), through override plugins that give them High Poly Head+'s head part."))
    ap.add_argument("--no-cotr", action="store_true",
                    help=tr("smp and both: leave heads on other head meshes (COtR, COtR HQ and others) alone, "
                            "instead of giving the female ones physics on their own mesh."))
    ap.add_argument("--dry-run", action="store_true", help=tr("Sort the heads and write the report only; no "
                                                              "meshes are written."))
    ap.add_argument("--morphs-only", action="store_true",
                    help=tr("Only update an existing output's morph extensions (MuFacialExpressionExtended files, "
                            "such as DeepFit's or PPA's mouth morphs, installed after the last run). No head is "
                            "rebuilt, so PGPatcher's output may stay enabled."))
    ap.add_argument("--workers", type=int, default=max(1, min(16, (os.cpu_count() or 4) - 2)),
                    help=tr("How many heads to work on at once."))
    return ap.parse_args(argv)


def deepfit_ini_value(text, key):
    """A key's value in an ini's text (the last one wins; ';' starts a comment), or None."""
    value = None
    for line in text.splitlines():
        line = line.split(";", 1)[0].strip()
        if "=" in line:
            k, v = line.split("=", 1)
            if k.strip().lower() == key.lower():
                value = v.strip()
    return value


def deepfit_wanted(g, choice):
    """Whether the SMP heads' mouth bones go to DeepFit, and a note saying why (or None).
    auto: when DeepFit's DLL is in the load order and it fits women's mouths too (MalesOnly = 0 in the winning
    DeepFit.ini). With MalesOnly = 1 DeepFit leaves women's heads to their physics, so nothing changes."""
    if choice == "off":
        return False, None
    if choice == "on":
        return True, None
    if not g.find("SKSE/Plugins/DeepFit.dll"):
        return False, None
    ini = g.find("SKSE/Plugins/DeepFit.ini")
    try:
        males_only = deepfit_ini_value(ini.read_text(encoding="utf-8", errors="replace"), "MalesOnly") if ini else None
    except OSError:
        males_only = None
    if males_only is not None and males_only not in ("0", "false", "False"):
        return False, tr("DeepFit is installed but fits only men's mouths (MalesOnly = 1), so the women's SMP heads "
                         "keep their lip physics.")
    return True, tr("DeepFit is installed and fits women's mouths too, so it moves their lips, throat and cheeks.")


def prepare_out(out, dry_run):
    """Ready the output for the women's side: their files from the last run are removed (the men's stay). A dry run
    removes nothing; only its report is written. Returns the files present, for outdir.record()."""
    try:
        if dry_run:
            outdir.check(out)
            out.mkdir(parents=True, exist_ok=True)
            return None
        return outdir.claim(out, "women")
    except outdir.NotOurFolder:
        raise ToolError(tr("{folder} exists and wasn't made by this tool; choose an empty or new folder.")
                        .format(folder=out))


PREDATOR = ("[Predator] High Poly Head SMP - Lips and Throat",
            "https://www.loverslab.com/files/file/37160-high-poly-head-smp-lips-and-throat/")
HPHP = ("High Poly Head+", "https://www.nexusmods.com/skyrimspecialedition/mods/165964")
EFM = ("Expressive Facegen Morphs SE", "https://www.nexusmods.com/skyrimspecialedition/mods/35785")
PYNIFLY = ("PyNifly", "https://github.com/BadDogSkyrim/PyNifly/releases")


class ToolError(Exception):
    pass


class MissingRequirement(ToolError):
    pass


class GeneratedOutputEnabled(ToolError):
    pass


# Files PGPatcher (and ParallaxGen before it) always writes at the root of its output.
PGPATCHER_MARKERS = ["ParallaxGen_Diff.json", "PGPatcher_UpdateCache.bin", "PGPatcher.esp", "ParallaxGen.esp"]


def own_outputs(g, names=()):
    """Enabled mods holding this tool's earlier output: found by the stamp file it writes at the output's root,
    or by name (the default output mod, or the --out folder's name) in case the stamp was removed."""
    found = g.generated_outputs([STAMP, MALE_STAMP])
    want = {n.lower() for n in (OUTPUT_MOD, *outdir.LEGACY_NAMES, *names) if n}
    for name, _ in g.enabled_roots:
        if name.lower() in want and name not in found:
            found.append(name)
    return found


def check_clean(g, out_names=()):
    """Like PGPatcher refusing to run with DynDOLOD/TexGen output enabled: heads must be generated from the
    original meshes, with PGPatcher run afterwards over the result. This tool's own earlier output must be
    disabled too, so nothing is built on what it generated last time."""
    pg = g.generated_outputs(PGPATCHER_MARKERS)
    own = own_outputs(g, out_names)
    if not pg and not own:
        return
    lines = []
    if pg:
        lines.append(tr("PGPatcher's output is enabled: {mods}.").format(mods=", ".join(f"'{n}'" for n in pg)))
    if own:
        lines.append(tr("This tool's earlier output is enabled: {mods}.").format(
            mods=", ".join(f"'{n}'" for n in own)))
    if pg and own:
        lines.append(tr("Disable both PGPatcher's output mod and this tool's output mod in your mod manager, then run "
                        "this tool again. Afterwards, enable the new output mod and PGPatcher's output mod, and re-run "
                        "PGPatcher so it patches the new heads."))
    elif pg:
        lines.append(tr("Disable PGPatcher's output mod in your mod manager, then run this tool again. Afterwards, "
                        "enable the new output mod and PGPatcher's output mod, and re-run PGPatcher so it patches the "
                        "new heads."))
    else:
        lines.append(tr("Disable this tool's output mod in your mod manager, then run this tool again. Afterwards, "
                        "enable the new output mod, and re-run PGPatcher if you use it, so it patches the new heads."))
    legacy = [n for n in own if n.lower() in {x.lower() for x in outdir.LEGACY_NAMES}]
    if legacy:
        lines.append(tr("Since version 2.0.0, women's and men's heads go into one output mod, {name}. Once it's "
                        "built, you can remove {mods}.").format(name=OUTPUT_MOD,
                                                                mods=", ".join(f"'{n}'" for n in legacy)))
    raise GeneratedOutputEnabled("\n\n".join(lines))


HPH = ("High Poly Head SE 1.4", "https://drive.google.com/drive/folders/1V_jcYzwTiKnSv8Dbv-7Z0hh9SWbkn6Bi")
HPH_FEMALE_REL = r"meshes\KL\High Poly Head\FemaleHead.nif"
HPH_FEMALE_VERTS = 3832


def hph_reference(g):
    """High Poly Head's own female head, the HPH reference when [Predator]'s SMP head isn't installed: the highest
    priority copy with HPH's layout (a mod that reshapes it may drop vertices)."""
    for _, root in g.roots:
        p = root / HPH_FEMALE_REL
        if p.is_file() and len(heads.pynifly.NifFile(str(p)).shapes[0].verts) == HPH_FEMALE_VERTS:
            return p
    raise MissingRequirement(tr("{mod} is required, but {path} wasn't found in your load order.\n"
                                "Install and enable it from {url}").format(mod=HPH[0], path=HPH_FEMALE_REL, url=HPH[1]))


def require(g, rel, mod):
    """Both source mods are hard requirements: their files are read from your install,
    never shipped with this tool."""
    p = g.find(rel)
    if not p:
        if "loverslab.com" in mod[1]:
            raise MissingRequirement(tr("{mod} is required, but {path} wasn't found in your load order.\n"
                                        "Install and enable it from {url} (LoversLab, an adult site).")
                                     .format(mod=mod[0], path=rel, url=mod[1]))
        raise MissingRequirement(tr("{mod} is required, but {path} wasn't found in your load order.\n"
                                    "Install and enable it from {url}").format(mod=mod[0], path=rel, url=mod[1]))
    return p


def main(argv=None):
    a = parse_args(argv)
    t0 = time.time()
    if not a.out and not a.mo2:
        raise ToolError(tr("--out is needed with --data: choose a folder for the output mod."))
    excl = [OUTPUT_MOD, *outdir.LEGACY_NAMES] + ([Path(a.out).name] if a.out else []) + a.exclude
    a.vanilla = a.vanilla and a.mode != "smp"
    print(tr("Reading the load order…"))
    g = gamefiles.GameFiles(mo2=a.mo2, profile=a.profile, data=a.data, exclude_mods=excl, base_archives=a.vanilla)
    out = Path(a.out).resolve() if a.out else g.mods_dir / OUTPUT_MOD
    if a.morphs_only:
        return morphs_only(a, g, out)
    check_clean(g, [out.name])
    try:
        pyn_dir = heads.load_pynifly(a.pynifly)
    except FileNotFoundError as e:
        raise MissingRequirement(tr("PyNifly wasn't found at {path}.\nGet it from {url}")
                                 .format(path=e, url=PYNIFLY[1]))
    if a.mode == "hphp":
        # Physics isn't wanted, so [Predator]'s head is only the HPH reference: High Poly Head's own female head
        # serves when [Predator] isn't installed.
        predator, xml_src = g.find(heads.PREDATOR_REF_REL), g.find(heads.XML_REL)
        if not predator or not xml_src:
            predator, xml_src = hph_reference(g), None
            print(tr("[Predator] High Poly Head SMP isn't installed, so High Poly Head's own female head is the "
                     "reference, and heads that already have SMP physics are left alone."))
    else:
        predator = require(g, heads.PREDATOR_REF_REL, PREDATOR)
        xml_src = require(g, heads.XML_REL, PREDATOR)
    hphp_nif = require(g, heads.HPHP_NIF_REL, HPHP)
    for rel in heads.HPHP_TRIS_REL.values():
        require(g, rel, HPHP)
    if a.mode != "smp" and not any(n.lower() == "expressive facegen morphs.esl" for n, _ in g.plugins):
        print(tr("Warning: {mod} isn't active. High Poly Head+'s expression morphs are built for it (and for "
                 "Expressive Facial Animation); get it from {url}").format(mod=EFM[0], url=EFM[1]))
    print(progress.plugins_line(len(g.plugins)))
    before = prepare_out(out, a.dry_run)

    # ---- gather FaceGen heads (loose files win over archives)
    loose = {k: v for k, v in g.walk(FACEGEOM).items() if k.endswith(".nif")}
    archived = {k: v for k, v in g.walk_archives(FACEGEOM).items() if k.endswith(".nif") and k not in loose}
    if a.only:
        loose = {k: v for k, v in loose.items() if a.only.lower() in k}
        archived = {k: v for k, v in archived.items() if a.only.lower() in k}
    stage = g.stage = Path(tempfile.mkdtemp(prefix="hph_smp_"))
    source, origin = {}, {}
    for k, p in loose.items():
        source[k], origin[k] = p, g.origin(p)
    for k, (bsa, _) in archived.items():
        p = stage / k
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(g.read_archived(bsa, k))
        source[k], origin[k] = p, f"{Path(bsa).name} (archive)"
    print(progress.found_line(len(loose) + len(archived)))
    vanilla_nif = None
    if a.vanilla:
        raw = _read_any(g, heads.VANILLA_NIF_REL)
        if raw is None:
            raise ToolError(tr("--vanilla needs the game's female head mesh, but {path} wasn't found in the game's "
                               "archives.").format(path=heads.VANILLA_NIF_REL))
        vanilla_nif = stage / "vanilla" / "femalehead.nif"
        vanilla_nif.parent.mkdir(parents=True)
        vanilla_nif.write_bytes(raw)

    cotr = {} if a.no_cotr or a.mode == "hphp" else find_cotr_layouts(g, stage, predator, hphp_nif)

    try:
        run(a, g, out, predator, xml_src, hphp_nif, source, origin, pyn_dir, t0, vanilla_nif, cotr)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        if before is not None:
            outdir.record(out, "women", before)


def morphs_only(a, g, out):
    """--morphs-only: carry the morphs of every MuFacialExpressionExtended extension of the output's HPH+ head
    parts over to HPH+ again (write_mfee), into the existing output. The head parts are the TRIs the output holds
    outside FaceGenMorphs and facegendata; nothing else in the output changes."""
    if not (out / STAMP).exists():
        raise ToolError(tr("--morphs-only needs an output this tool made, and {folder} isn't one. Run the tool "
                           "once without it first.").format(folder=out))
    try:
        pyn_dir = heads.load_pynifly(a.pynifly)
    except FileNotFoundError as e:
        raise MissingRequirement(tr("PyNifly wasn't found at {path}.\nGet it from {url}")
                                 .format(path=e, url=PYNIFLY[1]))
    predator = g.find(heads.PREDATOR_REF_REL) or hph_reference(g)
    hphp_nif = require(g, heads.HPHP_NIF_REL, HPHP)
    for rel in heads.HPHP_TRIS_REL.values():
        require(g, rel, HPHP)
    tri_paths = set()
    listed = out / outdir.MANIFESTS["women"]
    # The women's own TRIs only: the men's side writes into the same output.
    mine = ([out / l.strip() for l in listed.read_text(encoding="utf-8").splitlines() if l.strip()]
            if listed.is_file() else list(out.rglob("*.tri")))
    for p in mine:
        try:
            rel = str(p.relative_to(out / "meshes"))
        except ValueError:
            continue
        if not rel.lower().endswith(".tri"):
            continue
        low = rel.lower()
        if "facegenmorphs" in low or "facegendata" in low:
            continue
        tri_paths.add(headparts.mesh_path(rel).lower())
    if not tri_paths:
        print(tr("The output has no HPH+ head parts, so there are no morph extensions to carry over."))
        return
    _init(pyn_dir, str(predator), str(hphp_nif))
    g.stage = Path(tempfile.mkdtemp(prefix="hph_smp_"))
    before = outdir.all_files(out)
    try:
        notes = write_mfee(g, out, tri_paths)
    finally:
        shutil.rmtree(g.stage, ignore_errors=True)
        outdir.record(out, "women", before, append=True)
    for n in notes:
        print("  " + n)
    print(tr("Morph extensions updated for {count} HPH+ head part files.").format(count=len(tri_paths)))


CHILD_NAME = re.compile(r"child", re.I)


def child_heads(g, info, action):
    """({FaceGen key: reason} for children, {FaceGen key: reason} for orphans) among the heads
    the tool would otherwise change. A head is a child's when its NPC's winning record has a
    race flagged Child, or when any of its shapes is a head part named for children. A
    FaceGen file with no active NPC record behind it is an orphan: nothing in the game uses
    it and its age can't be checked, so it is left alone too."""
    keys = {k: _facegen_npc(k) for k, v in action.items() if v}
    win = npcs.load_winners(g.plugins, {n for n in keys.values() if n})
    kid_races = npcs.load_child_races(g.plugins)
    kids, orphans = {}, {}
    for k, npc in keys.items():
        named = [s for s in info[k].get("shapes", []) if CHILD_NAME.search(s)]
        if named:
            kids[k] = f"child head: head part {named[0]}"
        elif not npc or npc not in win:
            orphans[k] = "no active NPC record behind this FaceGen file, so its age can't be checked"
        elif npcs.decode(win[npc])[1].get("race") in kid_races:
            kids[k] = "child NPC (its race is flagged Child)"
    return kids, orphans


def find_cotr_layouts(g, stage, predator, hphp_nif):
    """Head layouts other than HPH, HPH+ and vanilla that female face head parts use (COtR,
    COtR HQ and the like), read from each head part's expression TRI. Returns
    {layout name: {"base": .npz path, "female": {edid}, "male": {edid}}}; the base is the
    first female head part's TRI of that layout."""
    recs = headparts.load_head_parts(g.plugins)
    known = set()
    for rel in (heads.PREDATOR_REF_REL, heads.HPHP_NIF_REL):
        p = g.find(rel)
        if p:
            known.add(len(heads.pynifly.NifFile(str(p)).shapes[0].verts))
    known |= {996, 898}                       # vanilla female and male heads
    layouts, by_tri = {}, {}
    for edid, r in sorted(recs.items()):
        if r["type"] != "face" or "tri" not in r["tris"] or CHILD_NAME.search(edid):
            continue                  # children's head parts never define or join a layout
        rel = "meshes\\" + headparts.mesh_path(r["tris"]["tri"])
        sig = by_tri.get(rel.lower())
        if sig is None:
            raw = _read_any(g, rel)
            if raw is None:
                continue
            p = stage / "cotr" / f"{len(by_tri)}.tri"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(raw)
            try:
                t = trifile.read(p)
            except ValueError:
                continue
            if len(t.verts) in known:
                by_tri[rel.lower()] = False
                continue
            sig = by_tri[rel.lower()] = (len(t.verts), hash(heads._canon_tris(t.faces.tolist())), t)
        if not sig:
            continue
        n, h, t = sig
        name = f"layout {n}"
        L = layouts.setdefault((n, h), {"name": name, "female": set(), "male": set(), "base": None})
        L["female" if r["female"] else "male"].add(edid)
        if r["female"] and L["base"] is None:
            L["base"] = stage / "cotr" / f"{name.replace(' ', '_')}_{len(layouts)}.npz"
            np.savez(L["base"], verts=t.verts, faces=t.faces)
    out = {}
    for L in layouts.values():
        if L["base"] is None:          # male only: no female base to fit from
            continue
        nm = L["name"] if L["name"] not in out else f"{L['name']}b"
        out[nm] = {"base": str(L["base"]), "female": L["female"], "male": L["male"]}
    if out:
        print(trn("Found {n} other head mesh with female head parts (such as COtR); those heads get physics on their "
                  "own mesh.", "Found {n} other head meshes with female head parts (such as COtR); those heads get "
                  "physics on their own mesh.", len(out)).format(n=len(out)))
    return out


def run(a, g, out, predator, xml_src, hphp_nif, source, origin, pyn_dir, t0, vanilla_nif=None, cotr=None):
    heads_mode = a.mode != "smp"
    cotr = cotr or {}
    init = (pyn_dir, str(predator), str(hphp_nif) if hphp_nif else None, str(vanilla_nif) if vanilla_nif else None,
            tuple((k, v["base"]) for k, v in cotr.items()))
    with ProcessPoolExecutor(a.workers, initializer=_init, initargs=init) as ex:
        tick = progress.Ticker(len(source), progress.checked_line)
        info = {}
        for r in ex.map(_classify, sorted(source.items()), chunksize=32):
            info[r["key"]] = r
            tick.step()

        _init(*init)   # for the main process
        our_xml = W["hph"].smp_string
        action, reason = {}, {}
        vanilla = set()         # FaceGen keys converted from the vanilla head

        def smp_ok(r):
            if r["odd_bones"]:
                return f"head skinned to other bones: {r['odd_bones'][:3]}"
            other = [s for s in r["smp"] if s.lower() != our_xml.lower()]
            if other:
                return f"already has another SMP config: {other[0]}"
            return None

        def smp_action(k, r):
            why = smp_ok(r)
            if why:
                action[k], reason[k] = None, why
            elif our_xml.lower() in (s.lower() for s in r["smp"]):
                action[k], reason[k] = None, "already has HP_Head SMP"
            else:
                action[k] = "smp"

        for k, r in info.items():
            if "error" in r:
                action[k], reason[k] = None, r["error"]
            elif not r["head"]:
                action[k], reason[k] = None, "no HPH/HPH+ head"
            elif r["kind"] in cotr:
                L = cotr[r["kind"]]
                if r["head"].lower() in L["male"] or r["head"].lower() not in L["female"]:
                    action[k], reason[k] = None, f"{r['kind']} head: male heads aren't supported yet"
                elif r.get("gap", 0) > heads.CotrFit.MAX_HEAD_GAP:
                    action[k], reason[k] = None, (f"{r['kind']} head: {r['gap']:.2f} units from the base it was "
                                                  f"fitted on (a child head, or another frame)")
                else:
                    smp_action(k, r)    # SMP on its own mesh; never converted to HPH+
            elif r["kind"] == "vanilla":
                action[k], reason[k] = None, smp_ok(r)
                if not action[k] and not reason[k]:
                    action[k] = "hphp+smp" if a.mode == "both" else "hphp"
                    vanilla.add(k)
            elif a.mode == "smp" or (r["kind"] == "HPH+" and a.mode == "both"):
                smp_action(k, r)
            elif r["kind"] == "HPH+":
                action[k], reason[k] = None, "already HPH+"
            elif smp_ok(r):
                # Custom bones or another physics setup don't survive the rebuild; the head
                # stays HPH, and any head part it shares stays HPH too (see plan_head_parts).
                action[k], reason[k] = None, smp_ok(r)
            elif a.mode == "both" or our_xml.lower() in (s.lower() for s in r["smp"]):
                # hphp keeps HP_Head SMP on heads that already have it, rather than dropping it; without
                # [Predator]'s head (xml_src None) there are no SMP weights to keep, so the head stays as it is.
                if xml_src is None:
                    action[k], reason[k] = None, "has HP_Head SMP, but [Predator] isn't installed to rebuild it"
                else:
                    action[k] = "hphp+smp"
            else:
                action[k] = "hphp"

        # ---- never touch a child's head, in any mode or layout
        kids, orphans = child_heads(g, info, action)
        for k, why in {**kids, **orphans}.items():
            action[k], reason[k] = None, why
        vanilla -= set(kids) | set(orphans)
        if kids:
            print(trn("{n} child's head is left alone.", "{n} children's heads are left alone.", len(kids))
                  .format(n=len(kids)))
        if orphans:
            print(trn("{n} FaceGen file has no NPC record behind it and is left alone.",
                      "{n} FaceGen files have no NPC record behind them and are left alone.", len(orphans))
                  .format(n=len(orphans)))

        # ---- HPH+ conversion: group heads by the head-part files they share
        base, groups, hp_recs = {}, {}, {}
        if heads_mode:
            base, groups, hp_recs = plan_head_parts(g, info, action, reason, a.mode, skip=vanilla, ignore=orphans)
        van = {}
        if vanilla:
            van = plan_vanilla(g, info, action, reason, vanilla, hp_recs)
            vanilla &= set(van)

        # ---- process, then fall back any head part group with a failure
        results = {}
        pending = [k for k, v in action.items() if v]
        if pending and not a.dry_run:
            print(progress.converting_line(len(pending)))
        while pending and not a.dry_run:
            tasks = [(k, action[k], str(source[k]), str(out / k),
                      van[k]["base"] if k in van else base.get(info[k]["head"].lower()),
                      {"rename": van[k]["rename"], "conform": van[k]["conform"]} if k in van else None)
                     for k in pending]
            failed_groups = set()
            tick = progress.Ticker(len(tasks), progress.converted_line)
            for k, status, detail in ex.map(_process, tasks, chunksize=8):
                results[k] = (status, detail)
                if status != "ok" and action[k].startswith("hphp") and k not in van:
                    failed_groups.add(groups[info[k]["head"].lower()])
                tick.step()
            pending = []
            if failed_groups:
                pending = fall_back(failed_groups, groups, info, action, reason, results, out, a.mode, smp_action)
                print(trn("A head failed, so the heads sharing its head part files stay on High Poly Head. Redoing "
                          "{n} head with physics only…", "A head failed, so the heads sharing its head part files "
                          "stay on High Poly Head. Redoing {n} heads with physics only…", len(pending))
                      .format(n=len(pending)) if pending else
                      tr("A head failed, so the heads sharing its head part files stay on High Poly Head."))
        converted = {info[k]["head"].lower() for k, v in action.items()
                     if v and v.startswith("hphp") and k not in van and results.get(k, ("ok",))[0] == "ok"}

    # ---- head part files, morphs.ini, XML, NPC override plugins (each step's notes are shown as it finishes)
    def say(lines):
        for line in lines:
            print(line)

    if heads_mode and not a.dry_run and converted:
        print(tr("Switching the converted heads' head parts to HPH+…"))
        say(write_head_parts(g, out, converted, groups, hp_recs))
    smp_names = sorted({van[k]["rename"] if k in van else info[k]["head"] for k, v in action.items()
                        if v in ("smp", "hphp+smp") and results.get(k, ("",))[0] == "ok"})
    if van:
        done = [k for k in van if action.get(k) and results.get(k, ("ok" if a.dry_run else "",))[0] == "ok"]
        say(write_npc_plugins(out, van, done, results, a.dry_run))
    if smp_names and not a.dry_run:
        dst = out / heads.XML_REL
        dst.parent.mkdir(parents=True, exist_ok=True)
        deepfit, why = deepfit_wanted(g, a.deepfit)
        added, handed, guarded = smpxml.patch(xml_src, dst, smp_names, deepfit=deepfit)
        print(trn("HP_Head.xml: {n} head shape name was added for physics.",
                  "HP_Head.xml: {n} head shape names were added for physics.", len(added)).format(n=len(added)))
        if guarded and not handed:
            print(tr("HP_Head.xml: the lips stop at the teeth; physics can't swing them into the mouth."))
        if why:
            print(why)
        if handed:
            print(tr("HP_Head.xml: {count} mouth bones are moved by DeepFit, not by physics ({bones}).").format(
                count=len(handed), bones=", ".join(handed)))

    # ---- report
    rows = []
    for k in sorted(info):
        r = info[k]
        act = action.get(k)
        status, detail = results.get(k, ("planned" if act and a.dry_run else ("ok" if act else "skipped"),
                                          reason.get(k, "")))
        rows.append({"file": k, "source": origin[k], "head_shape": r.get("head") or "", "kind": r.get("kind") or "",
                     "action": act or "", "status": status, "detail": detail or reason.get(k, ""),
                     "uv_diff": r.get("uv", "")})
    report = out / "hph_smp_report.csv"
    with open(report, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for d, _, files in os.walk(out, topdown=False):
        if not files and not os.listdir(d):
            os.rmdir(d)

    print()
    say(summary_lines(rows, a.dry_run))
    print(tr("The list of every FaceGen head and what happened to it is in {report}.").format(report=report))
    print(tr("Finished in {time}.").format(time=progress.duration(time.time() - t0)))
    if g.mods_dir and not a.dry_run and out.parent.resolve() == Path(g.mods_dir).resolve():
        print(tr("In MO2: refresh (F5), enable '{mod}' and keep it below the mods whose heads it replaces. Run the "
                 "tool again after changing NPC or head mods.").format(mod=out.name))


def summary_lines(rows, dry_run):
    """The run's outcome in sentences, from the report rows (whose action and status are English codes)."""
    c = Counter((r["action"], r["status"]) for r in rows)
    lines = []

    def add(n, text):
        if n:
            lines.append(text.format(n=n))

    if dry_run:
        n = sum(k for (act, st), k in c.items() if act and st == "planned")
        add(n, trn("{n} head would be changed. This was a dry run, so nothing was written.",
                   "{n} heads would be changed. This was a dry run, so nothing was written.", n))
    else:
        n = c[("hphp+smp", "ok")]
        add(n, trn("{n} head was converted to HPH+ with physics.", "{n} heads were converted to HPH+ with physics.", n))
        n = c[("hphp", "ok")]
        add(n, trn("{n} head was converted to HPH+.", "{n} heads were converted to HPH+.", n))
        n = c[("smp", "ok")]
        add(n, trn("{n} head got physics on its own mesh.", "{n} heads got physics on their own mesh.", n))
        n = sum(k for (act, st), k in c.items() if act and st == "error")
        add(n, trn("{n} head couldn't be converted; the report has the error.",
                   "{n} heads couldn't be converted; the report has the error for each.", n))
    n = sum(k for (act, _), k in c.items() if not act)
    add(n, trn("{n} FaceGen head was left alone; the report says why.",
               "{n} FaceGen heads were left alone; the report says why for each.", n))
    return lines


CONFORM_TYPES = {"hair", "facialhair", "scar", "eyebrows"}     # head part types that sit on the skin
HPHP_PART_MODEL = r"hphp\head\femalehead.nif"


def _facegen_npc(key):
    """(defining plugin lower, object id) from a FaceGeom path ...\\<plugin>\\<formid>.nif."""
    parts = key.split("\\")
    try:
        return parts[-2].lower(), int(os.path.splitext(parts[-1])[0], 16) & 0xFFFFFF
    except ValueError:
        return None


def plan_vanilla(g, info, action, reason, keys, recs):
    """Check each vanilla head that would convert: its head part, the NPC behind it, and
    what to move with the skin. Heads that fail a check are skipped with the reason.
    Returns {key: plan} for the ones that pass."""
    def skip(k, why):
        action[k], reason[k] = None, f"vanilla head: {why}"

    hp_part = sorted((r for r in recs.values() if headparts.mesh_path(r["model"] or "").lower() == HPHP_PART_MODEL
                      and r["type"] == "face"), key=lambda r: r["plugin"].lower() != "hphp.esp")
    if not hp_part:
        for k in keys:
            skip(k, "High Poly Head+'s head part (HPHP.esp) isn't in the load order")
        return {}
    hp_part = hp_part[0]
    by_key = {r["key"]: r for r in recs.values()}
    vfit = W["vfit"]
    bases, plans, wanted = {}, {}, {}
    for k in sorted(keys):
        r = info[k]
        rec = recs.get(r["head"].lower())
        if not rec or not rec["model"]:
            skip(k, f"head part {r['head']} not found in plugins")
            continue
        if rec["type"] != "face":
            skip(k, f"head part {r['head']} isn't a face head part")
            continue
        m = headparts.mesh_path(rec["model"]).lower()
        if m not in bases:
            bases[m] = _base_verts(g, rec, vfit.topology)
        if isinstance(bases[m], str):
            skip(k, f"head part {r['head']}: {bases[m]}")
            continue
        # The head part's model only has to have the vanilla layout. The sculpt is measured
        # from the vanilla head itself: a FaceGen head is the head part's model plus the NPC's
        # morphs, so this keeps a custom head part's own shape too.
        bases[m] = vfit.topology.verts
        npc = _facegen_npc(k)
        if not npc:
            skip(k, "file name isn't an NPC FormID")
            continue
        wanted[npc] = k
        conform = [s for s in r["shapes"] if recs.get(s.lower(), {}).get("type") in CONFORM_TYPES
                   or (recs.get(s.lower(), {}).get("type") == "misc" and "hairline" in s.lower())]
        plans[k] = {"base": bases[m], "rename": hp_part["edid"], "conform": conform, "npc": npc}
    winners = npcs.load_winners(g.plugins, set(wanted))
    children = npcs.load_child_races(g.plugins)
    for npc, k in wanted.items():
        w = winners.get(npc)
        if not w:
            skip(k, "no NPC record in the load order for this FaceGen file")
            del plans[k]
            continue
        body, d = npcs.decode(w)
        why = ("the NPC record is deleted" if d["deleted"] else "the NPC isn't female" if not d["female"]
               else "the NPC takes its looks from a template" if d["traits"]
               else "child race (High Poly Head+ and its physics are adult heads)" if d.get("race") in children
               else None)
        if why:
            skip(k, why)
            del plans[k]
            continue
        plans[k].update(winner=w, body=body, hp_part=hp_part,
                        is_face=lambda key: by_key.get(key, {}).get("type") == "face")
    return plans


def write_npc_plugins(out, van, done, results, dry_run):
    """One ESL-flagged override plugin per plugin that owns a converted NPC's winning record
    (see npcs.py for why), giving each NPC High Poly Head+'s head part."""
    by_plugin = defaultdict(list)
    for k in done:
        by_plugin[van[k]["winner"]["plugin"]].append(k)
    if not by_plugin:
        return []
    names = set()
    for plugin, keys in sorted(by_plugin.items(), key=lambda x: x[0].lower()):
        w0 = van[keys[0]]["winner"]
        hp = van[keys[0]]["hp_part"]
        masters = list(w0["masters"]) + [plugin]
        low = [m.lower() for m in masters]
        if hp["plugin"].lower() not in low:
            masters.append(hp["plugin"])
            low.append(hp["plugin"].lower())
        new_part = (low.index(hp["plugin"].lower()) << 24) | hp["key"][1]
        stem = re.sub(r"[^\w .,'()&+-]", "_", os.path.splitext(plugin)[0])[:40].strip()
        name = f"{NPC_PLUGIN_PREFIX}{stem}.esp"
        n = 2
        while name.lower() in names:
            name, n = f"{NPC_PLUGIN_PREFIX}{stem} {n}.esp", n + 1
        names.add(name.lower())
        recs = [(van[k]["winner"]["header"], npcs.swap_face(van[k]["body"], van[k]["winner"], van[k]["is_face"], new_part))
                for k in sorted(keys)]
        if not dry_run:
            npcs.write_plugin(out / name, masters, recs)
            for k in keys:
                results[k] = ("ok", f"head part set by {name}")
    total = sum(len(v) for v in by_plugin.values())
    if dry_run:
        line = trn("{n} NPC on the game's own female head would get HPH+'s head part through override plugins.",
                   "{n} NPCs on the game's own female head would get HPH+'s head part through override plugins.",
                   total)
    else:
        line = trn("{n} NPC on the game's own female head gets HPH+'s head part through override plugins.",
                   "{n} NPCs on the game's own female head get HPH+'s head part through override plugins.", total)
    return [line.format(n=total),
            trn("{n} override plugin is named \"{prefix}<plugin>.esp\". Enable it after every other plugin.",
                "{n} override plugins are named \"{prefix}<plugin>.esp\". Enable them all, after every other plugin.",
                len(by_plugin)).format(n=len(by_plugin), prefix=NPC_PLUGIN_PREFIX)]


def plan_head_parts(g, info, action, reason, mode, skip=(), ignore=()):
    """Decide which head parts can switch to HPH+. A head part's model and TRI files are
    shared by every NPC (and the player) using it, so a group of head parts sharing files
    converts only if every FaceGen head using any of them converts too."""
    recs = headparts.load_head_parts(g.plugins)
    by_path = defaultdict(set)
    for edid, r in recs.items():
        for p in [r["model"], *r["tris"].values()]:
            if p:
                by_path[headparts.mesh_path(p).lower()].add(edid)
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for eds in by_path.values():
        eds = list(eds)
        for e in eds[1:]:
            parent[find(e)] = find(eds[0])

    users = defaultdict(list)            # head part editor id -> FaceGen files with a shape of that name
    for k, r in info.items():
        for s in r["shapes"]:
            users[s.lower()].append(k)

    members = defaultdict(list)
    for e in recs:
        members[find(e)].append(e)

    bad, base = {}, {}
    cand = {info[k]["head"].lower() for k, v in action.items() if v and v.startswith("hphp") and k not in skip}
    hph = W["hph"]
    missing = {e for e in cand if not recs.get(e) or not recs[e]["model"] or "tri" not in recs[e]["tris"]}
    for e in missing:
        bad[find(e)] = f"head part {e} not found in plugins (or has no model/expression TRI)"
    for gid in {find(e) for e in cand} - set(bad):
        for e in members[gid]:
            v = _base_verts(g, recs[e], hph)
            if isinstance(v, str):
                bad[gid] = f"head part {recs[e]['edid']}: {v}"
                break
            base[e] = v
            for k in users.get(e, []):
                if k in ignore:       # a FaceGen file no NPC uses: switching the head part can't affect it
                    continue
                if k in skip or action.get(k) not in ("hphp", "hphp+smp") or info[k]["head"].lower() != e:
                    bad[gid] = f"head part shared with {k}, which can't convert ({reason.get(k) or 'not an HPH head'})"
                    break
            if gid in bad:
                break
    groups = {e: find(e) for e in set(recs) | cand}
    for k, v in list(action.items()):
        if v and v.startswith("hphp") and k not in skip:
            gid = groups[info[k]["head"].lower()]
            if gid in bad:
                _fallback_one(k, info, action, reason, mode, bad[gid])
    return base, groups, recs


def _fallback_one(k, info, action, reason, mode, why):
    if mode == "both":
        action[k] = "smp"
        reason[k] = f"SMP only: {why}"
    else:
        action[k], reason[k] = None, why


def fall_back(failed, groups, info, action, reason, results, out, mode, smp_action):
    redo = []
    for k, v in list(action.items()):
        if v and v.startswith("hphp") and groups[info[k]["head"].lower()] in failed:
            (out / k).unlink(missing_ok=True)
            status, detail = results.pop(k, ("ok", ""))
            why = (f"HPH+ conversion failed: {detail}" if status != "ok"
                   else "another head sharing this head part failed to convert")
            if mode == "both":
                smp_action(k, info[k])
                if action[k]:
                    reason[k] = f"SMP only: {why}"
                    redo.append(k)
            else:
                action[k], reason[k] = None, why
    return redo


def _base_verts(g, rec, hph):
    """The head part model's vertices, which a FaceGen head's sculpt is measured from.
    `hph` is the topology the model must have (HPH, or vanilla for --vanilla)."""
    rel = "meshes\\" + headparts.mesh_path(rec["model"])
    p = g.find(rel)
    if not p:
        hit = g.walk_archives(os.path.dirname(rel)).get(gamefiles.norm(rel))
        if not hit:
            # Some NPC mods ship only the TRIs (the game never loads an NPC's head part model).
            # Head part models on HPH topology are the stock HPH shape, so use that.
            return hph.verts.copy()
        p = g.stage / "headparts" / gamefiles.norm(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(g.read_archived(hit[0], gamefiles.norm(rel)))
    s = heads.pynifly.NifFile(str(p)).shapes[0]
    why = hph.matches(s)
    return why if why else heads.np.asarray(s.verts, dtype=float)


MFEE_DIR = r"SKSE\Plugins\MuFacialExpressionExtended"


def _read_any(g, rel):
    """Bytes of the winning copy of `rel` (loose, else from a plugin BSA), or None."""
    p = g.find(rel)
    if p:
        return p.read_bytes()
    hit = g.walk_archives(os.path.dirname(rel)).get(gamefiles.norm(rel))
    return g.read_archived(hit[0], gamefiles.norm(rel)) if hit else None


def write_mfee(g, out, tri_paths):
    """MuFacialExpressionExtended attaches extra morph TRIs to a head part's expression TRI
    by path ([Predator]'s PPA_HPH.ini adds PPA's mouth morphs to the HPH head this way).
    Those morphs are built on HPH's vertex layout, so for head parts now switched to HPH+
    carry them over to HPH+ and point the extension at the converted copy."""
    hp = W["hp"]
    n_hph, n_hp = len(hp.hph.verts), len(hp.P)
    base = None
    made, notes = {}, []
    for key, path in sorted(g.walk(MFEE_DIR).items()):
        if not key.endswith(".ini"):
            continue
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        edits = {}
        for i, line in enumerate(text.splitlines()):
            m = re.match(r"(\s*ExtensionFile\s*=\s*)(.*)$", line, re.I)
            parts = [x.strip() for x in m.group(2).split(",")] if m else []
            if len(parts) < 2 or headparts.mesh_path(parts[0]).lower() not in tri_paths:
                continue
            new = [parts[0]]
            for morph in parts[1:]:
                rel = headparts.mesh_path(morph)
                if rel.lower() not in made:
                    made[rel.lower()] = None
                    raw = _read_any(g, "meshes\\" + rel)
                    if raw is None:
                        notes.append(tr("MFEE: {path} wasn't found, so the HPH+ head parts don't get this morph "
                                        "extension.").format(path=rel))
                        continue
                    src = g.stage / "mfee" / gamefiles.norm(rel)
                    src.parent.mkdir(parents=True, exist_ok=True)
                    src.write_bytes(raw)
                    t = trifile.read(src)
                    if len(t.verts) == n_hp:
                        made[rel.lower()] = rel                      # already HPH+
                    elif len(t.verts) == n_hph:
                        if base is None:
                            base = trifile.read(g.find(heads.HPHP_TRIS_REL["tri"]))
                        conv = trifile.Tri(base.verts, base.faces, base.uvs, base.face_uvs,
                                           {k: hp.transfer(d) for k, d in t.morphs.items()})
                        stem, ext = os.path.splitext(rel)
                        made[rel.lower()] = stem + "_HPHP" + ext
                        dst = out / "meshes" / made[rel.lower()]
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        trifile.write(dst, conv)
                    else:
                        notes.append(tr("MFEE: {path} isn't built on High Poly Head ({count} vertices), so the HPH+ "
                                        "head parts don't get this morph extension.")
                                     .format(path=rel, count=len(t.verts)))
                if made[rel.lower()]:
                    new.append(made[rel.lower()])
            edits[i] = m.group(1) + ", ".join(new) if len(new) > 1 else None
        if edits:
            sub = os.path.dirname(os.path.relpath(key, gamefiles.norm(MFEE_DIR)))
            rel = os.path.join(MFEE_DIR, sub, path.name)    # keep the original file name's case
            # the men's side may change other lines of the same file
            outdir.write_edits(out, os.path.normpath(rel), text, "women", edits)
            notes.append(tr("MFEE: {file} now points at HPH+ copies of its morphs.").format(file=path.name))
    return notes


def write_head_parts(g, out, converted, groups, recs):
    """HPH+ model and TRIs at every converted head part's paths, plus RaceMenu morphs.ini
    extensions so HPH+'s expression morphs (EFM/EFA) apply to them."""
    gids = {groups[e] for e in converted}
    eds = sorted(e for e in recs if groups[e] in gids)   # every head part sharing files with a converted one
    src = {"model": g.find(heads.HPHP_NIF_REL), **{t: g.find(p) for t, p in heads.HPHP_TRIS_REL.items()}}
    written = set()
    for e in eds:
        r = recs[e]
        for kind, p in [("model", r["model"]), *r["tris"].items()]:
            if not p or not src.get(kind):
                continue
            dst = out / "meshes" / headparts.mesh_path(p)
            if str(dst).lower() not in written:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src[kind], dst)
                written.add(str(dst).lower())
    notes = [trn("{n} head part was switched to HPH+.", "{n} head parts were switched to HPH+.", len(eds))
             .format(n=len(eds))]
    tri_paths = {headparts.mesh_path(p).lower() for e in eds for p in recs[e]["tris"].values() if p}
    notes += write_mfee(g, out, tri_paths)

    ini = g.find(HPHP_MORPHS_INI)
    extras = None
    if ini:
        for line in ini.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().lower().startswith("extension") and "femaleheadchargen.tri" in line.lower():
                parts = [x.strip() for x in line.split("=", 1)[1].split(",")]
                if parts[0].lower().endswith(r"hphp\head\femaleheadchargen.tri"):
                    extras = parts[1:]
    if not extras:
        return notes + [tr("HPH+'s morphs.ini wasn't found, so the switched head parts don't get its expression "
                           "morphs.")]
    by_plugin = defaultdict(list)
    for e in eds:
        r = recs[e]
        cg = r["tris"].get("chargen")
        if cg:
            for spelling in dict.fromkeys([headparts.mesh_path(cg), cg]):
                by_plugin[r["plugin"]].append(f"extension = {spelling}, {', '.join(extras)}")
    for plugin, lines in by_plugin.items():
        rel = rf"{FACEGENMORPHS}\{plugin}\morphs.ini"
        existing = g.find(rel)
        text = existing.read_text(encoding="utf-8", errors="replace") if existing else ""
        have = {l.split("=", 1)[1].split(",")[0].strip().lower() for l in text.splitlines()
                if l.strip().lower().startswith("extension") and "=" in l}
        new = [l for l in dict.fromkeys(lines) if l.split("=", 1)[1].split(",")[0].strip().lower() not in have]
        if not new:
            continue
        outdir.write_block(out, rel, text, "women",
                           outdir.HEADERS["women"] + ": HPH+ expression morphs for head parts switched to HPH+", new)
    notes.append(trn("RaceMenu's morphs.ini got HPH+'s expression morphs for {n} plugin's head parts.",
                     "RaceMenu's morphs.ini got HPH+'s expression morphs for {n} plugins' head parts.",
                     len(by_plugin)).format(n=len(by_plugin)))
    return notes


if __name__ == "__main__":
    try:
        main()
    except ToolError as e:
        sys.exit(f"ERROR: {e}")
