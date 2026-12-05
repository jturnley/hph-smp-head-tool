"""Command-line entry: python -I run.py --mo2 <MO2 folder> [--profile P] --out <mod folder> [--dry-run]

Generates the male head mesh, its base, chargen and race TRIs, its expression packs, and the head-part plugin and
morphs.ini that let RaceMenu offer it (Phases 1-4). With --facegen, also converts NPCs' male HPH FaceGen heads
(Phase 6).
"""
import argparse
import sys
from pathlib import Path

from . import hph_tool_path
from .i18n import tr, trn

OUTPUT_MOD = "HPHP_Tool_Output"       # outdir.DEFAULT_NAME: shared with the women's side


def build_parser():
    ap = argparse.ArgumentParser(
        prog="hph_male_plus",
        description=tr("Generates a male High Poly Head+ from your installed HPH+ and High Poly Head."))
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mo2", metavar=tr("FOLDER"),
                     help=tr("The MO2 instance folder (the one containing ModOrganizer.ini)."))
    src.add_argument("--data", metavar=tr("FOLDER"),
                     help=tr("A Skyrim Data folder (Vortex or a manual install), read instead of MO2. Needs --out."))
    ap.add_argument("--profile", metavar=tr("NAME"),
                    help=tr("The MO2 profile to read. Default: MO2's selected profile."))
    ap.add_argument("--out", metavar=tr("FOLDER"),
                    help=tr("The output mod folder. Default: <MO2>\\mods\\{name}.").format(name=OUTPUT_MOD))
    ap.add_argument("--dry-run", action="store_true",
                    help=tr("Show what would be written without writing anything."))
    ap.add_argument("--hph-tool", metavar=tr("FOLDER"),
                    help=tr("The HPH SMP Head Tool's source folder, whose modules this tool reuses."))
    ap.add_argument("--pynifly", metavar=tr("FOLDER"),
                    help=tr("PyNifly's io_scene_nifly folder. Default: the copy that comes with this tool."))
    ap.add_argument("--exclude", metavar=tr("MOD"), action="append", default=[],
                    help=tr("Ignore MO2 mods whose name starts with this (repeatable)."))
    ap.add_argument("--facegen", action="store_true",
                    help=tr("Also convert NPCs' male High Poly Head FaceGen heads to the male HPH+ head."))
    ap.add_argument("--only", metavar=tr("TEXT"),
                    help=tr("With --facegen, only FaceGen files whose path contains this text (for a test run)."))
    ap.add_argument("--workers", metavar=tr("N"), type=int,
                    help=tr("With --facegen, the number of worker processes. Default: one per CPU."))
    ap.add_argument("--smp", action="store_true",
                    help=tr("With --facegen, also give the converted heads [Predator]'s HP_Head SMP lip, cheek, nose "
                            "and throat physics."))
    ap.add_argument("--vanilla", action="store_true",
                    help=tr("With --facegen, also convert NPCs on the game's own male head, through small NPC "
                            "override plugins."))
    return ap


def _input_line(key, where):
    """One translated sentence per input; `key` is build.generate's English key, never shown as is."""
    lines = {
        "HPH+ female": tr("HPH+ female head: {where}"),
        "HPH female": tr("HPH female head: {where}"),
        "HPH male": tr("HPH male head: {where}"),
        "HPH+ expression TRI": tr("HPH+ expression morphs: {where}"),
        "male base TRI": tr("HPH male base morphs: {where}"),
        "male chargen TRI": tr("HPH male character-creation morphs: {where}"),
        "male race TRI": tr("HPH male race morphs: {where}"),
        "male expr pack": tr("HPH male expression pack (for the expr pack): {where}"),
        "male race pack": tr("HPH male race pack (for the race pack): {where}"),
        "male extra pack": tr("HPH male character-creation morphs (for the extra pack): {where}"),
    }
    return lines.get(key, tr("Other input: {where}")).format(where=where)


def _summary(res):
    s = res.stats
    print(tr("The fitted head is {median:.3f} units from HPH male's surface (median; 95% within {p95:.3f}, "
             "furthest {max:.3f}).").format(median=s["new->M surface median"], p95=s["new->M surface 95th"],
                                            max=s["new->M surface max"]))
    n = s["triangles turned > 90 deg"]
    print(trn("{n} triangle turned over compared with HPH+.", "{n} triangles turned over compared with HPH+.", n)
          .format(n=n))
    print(tr("The neck seam is {gap:.4f} units from HPH male's neck at most.").format(gap=s["neck gap after max"]))
    for pack, c in res.packs.items():
        n = c["male"] + c["hphp"]
        print(trn("Expression pack {pack}: {n} morph, {male} of them from HPH male.",
                  "Expression pack {pack}: {n} morphs, {male} of them from HPH male.", n)
              .format(pack=pack, n=n, male=c["male"]))


# FaceGen skip reasons (facegen.SKIP_* English codes) -> translated sentence with a count.
def _skip_line(reason, n):
    from . import facegen as fg
    lines = {
        fg.SKIP_NOT_HPH: trn("{n} FaceGen head isn't an HPH male head and was left alone.",
                             "{n} FaceGen heads aren't HPH male heads and were left alone.", n),
        fg.SKIP_CHILD: trn("{n} child's head was left alone.", "{n} children's heads were left alone.", n),
        fg.SKIP_ORPHAN: trn("{n} FaceGen head has no NPC record behind it and was left alone.",
                            "{n} FaceGen heads have no NPC record behind them and were left alone.", n),
        fg.SKIP_BONES: trn("{n} head has extra bones and was left alone.",
                           "{n} heads have extra bones and were left alone.", n),
        fg.SKIP_SMP: trn("{n} head already has an SMP config and was left alone.",
                         "{n} heads already have an SMP config and were left alone.", n),
        fg.SKIP_VANILLA: trn("{n} head is the game's own male head; run with --vanilla to convert it.",
                             "{n} heads are the game's own male head; run with --vanilla to convert them.", n),
        fg.SKIP_NOT_MALE: trn("{n} head with a male head mesh belongs to a female NPC and was left alone.",
                              "{n} heads with a male head mesh belong to female NPCs and were left alone.", n),
        fg.SKIP_TEMPLATE: trn("{n} NPC takes its looks from a template and was left alone.",
                              "{n} NPCs take their looks from a template and were left alone.", n),
        fg.SKIP_NO_NPC: trn("{n} FaceGen head has no usable NPC record and was left alone.",
                            "{n} FaceGen heads have no usable NPC record and were left alone.", n),
        fg.SKIP_HEAD_PART: trn("{n} head's head part wasn't found in the plugins, so it was left alone.",
                               "{n} heads' head parts weren't found in the plugins, so they were left alone.", n),
        fg.SKIP_GROUP: trn("{n} head was left alone because its head part is shared with a head that can't convert.",
                           "{n} heads were left alone because their head part is shared with a head that can't "
                           "convert.", n),
        "error": trn("{n} FaceGen head couldn't be read or converted.",
                     "{n} FaceGen heads couldn't be read or converted.", n),
    }
    return lines.get(reason, trn("{n} head was left alone for another reason.",
                                 "{n} heads were left alone for other reasons.", n)).format(n=n)


def _facegen(a, mo2, out, res):
    from . import facegen
    fr = facegen.convert_all(mo2, a.profile, out, res, workers=a.workers, only=a.only, dry_run=a.dry_run,
                             exclude=a.exclude, pynifly=a.pynifly, use_smp=a.smp, vanilla=a.vanilla,
                             progress=lambda line: None, data=a.data)
    if a.dry_run:
        print(trn("{n} male FaceGen head would be converted to the male HPH+ head.",
                  "{n} male FaceGen heads would be converted to the male HPH+ head.", fr.converted)
              .format(n=fr.converted))
    else:
        print(trn("{n} male FaceGen head was converted to the male HPH+ head.",
                  "{n} male FaceGen heads were converted to the male HPH+ head.", fr.converted)
              .format(n=fr.converted))
    skipped = {}
    for (action, why), n in fr.counts.items():
        if action == "-":
            skipped[why] = skipped.get(why, 0) + n
        elif why == "error":
            skipped["error"] = skipped.get("error", 0) + n
    for why, n in sorted(skipped.items()):
        print(_skip_line(why, n))
    if fr.vanilla:
        print(trn("{n} of them was on the game's own male head.", "{n} of them were on the game's own male head.",
                  fr.vanilla).format(n=fr.vanilla))
    if fr.npc_plugins:
        print(trn("{n} NPC override plugin gives those NPCs the male HPH+ head part (named \"HPHP Male Heads - "
                  "<plugin>.esp\").",
                  "{n} NPC override plugins give those NPCs the male HPH+ head part (named \"HPHP Male Heads - "
                  "<plugin>.esp\").", len(fr.npc_plugins)).format(n=len(fr.npc_plugins)))
    if fr.smp:
        print(tr("The converted heads have HP_Head SMP physics, configured by {xml}.").format(xml=fr.smp["xml"]))
        if fr.smp["deepfit"]:
            print(trn("DeepFit is installed, so it moves {n} mouth bone instead of physics.",
                      "DeepFit is installed, so it moves {n} mouth bones instead of physics.",
                      len(fr.smp["deepfit"])).format(n=len(fr.smp["deepfit"])))
    hp = fr.head_parts
    if hp["head parts"]:
        print(trn("{n} head part now uses the male HPH+ head ({files} files).",
                  "{n} head parts now use the male HPH+ head ({files} files).", hp["head parts"])
              .format(n=hp["head parts"], files=hp["files"]))
    for parts, why in fr.blockers:
        print(tr("These head parts couldn't switch: {parts} ({reason}).")
              .format(parts=", ".join(parts), reason=why), file=sys.stderr)
    if a.only:
        print(tr("This was a test run limited by --only: head parts weren't switched, so these heads are for checking "
                 "the meshes, not for the game."), file=sys.stderr)
    print(tr("The list of every FaceGen head and what happened to it is in {report}.").format(report=fr.report))
    return fr


def main(argv=None):
    run = {}
    try:
        return _main(argv, run)
    finally:
        # List what this side wrote into the shared output, also after a failure, so the next run removes it.
        res = run.get("res")
        if res is not None and res.claimed is not None:
            from . import shared_output
            shared_output().record(run["out"], "men", res.claimed)


def _main(argv, run):
    a = build_parser().parse_args(argv)
    mo2 = Path(a.mo2) if a.mo2 else None
    if mo2 and not (mo2 / "ModOrganizer.ini").is_file():
        print(tr("No ModOrganizer.ini was found in {folder}.").format(folder=mo2), file=sys.stderr)
        return 2
    if a.data and not (Path(a.data) / "Skyrim.esm").is_file():
        print(tr("No Skyrim.esm was found in {folder}, so it isn't a Skyrim Data folder.").format(folder=a.data),
              file=sys.stderr)
        return 2
    if a.data and not a.out:
        print(tr("--out is needed with --data: choose a folder for the output mod."), file=sys.stderr)
        return 2
    try:
        tool = hph_tool_path(a.hph_tool)
    except FileNotFoundError as e:
        print(tr("The HPH SMP Head Tool's source wasn't found at {folder}.").format(folder=e.args[0]), file=sys.stderr)
        return 2
    from . import build, plugin, morphs, sources
    if (a.smp or a.vanilla or a.only) and not a.facegen:
        print(tr("--smp, --vanilla and --only only work together with --facegen."), file=sys.stderr)
        return 2
    out = Path(a.out) if a.out else sources.mods_folder(mo2, a.profile) / OUTPUT_MOD
    if mo2:
        print(tr("Reading MO2 at {mo2}.").format(mo2=mo2))
    else:
        print(tr("Reading the Data folder {folder}.").format(folder=a.data))
    try:
        res = build.generate(mo2, a.profile, out, dry_run=a.dry_run, pynifly=a.pynifly, exclude=a.exclude,
                             data=a.data)
    except sources.MissingInput as e:
        code, path, detail = e.args
        if code == "missing":
            print(tr("{path} isn't in the load order. Install High Poly Head SE and High Poly Head+.").format(path=path),
                  file=sys.stderr)
        else:
            print(tr("No copy of {path} has the expected layout ({detail}).").format(path=path, detail=detail),
                  file=sys.stderr)
        return 2
    except morphs.TriMismatch as e:
        code, path, detail = e.args
        print(tr("{path} doesn't match HPH male's head ({detail}).").format(path=path, detail=detail or code),
              file=sys.stderr)
        return 2
    except build.NotOutputFolder as e:
        print(tr("{folder} already holds other files. Choose an empty folder or a previous output folder.")
              .format(folder=e.args[0]), file=sys.stderr)
        return 2
    run["res"], run["out"] = res, out
    for key, value in res.inputs.items():
        print(_input_line(key, value))
    _summary(res)
    if a.dry_run:
        print(tr("Dry run: nothing was written. These files would go to {folder}:").format(folder=out))
    else:
        print(tr("Wrote these files to {folder}:").format(folder=out))
    for f in res.files:
        print("  " + f)
    if res.stats.get("nif problems"):
        print(tr("The written mesh failed its check; see {report}.").format(report=out / build.REPORT), file=sys.stderr)
        return 1
    if res.stats.get("plugin problems"):
        print(tr("The written plugin failed its check; see {report}.").format(report=out / build.REPORT),
              file=sys.stderr)
        return 1
    for mod in res.generated:
        print(tr("{mod} is generated output (PGPatcher), so it was read as if disabled; the original files under it "
                 "were used.").format(mod=mod))
    fr = None
    if a.facegen:
        from . import facegen
        try:
            fr = _facegen(a, mo2, out, res)
        except facegen.MissingSMPReference as e:
            print(tr("--smp needs [Predator] High Poly Head SMP - Lips and Throat (LoversLab, an adult site), but "
                     "{path} isn't in the load order.").format(path=e.args[0]), file=sys.stderr)
            return 2
        except facegen.MissingVanillaHead as e:
            print(tr("--vanilla needs the game's male head mesh, but {path} wasn't found in the game's archives.")
                  .format(path=e.args[0]), file=sys.stderr)
            return 2
    if res.dry_head:
        import shutil
        shutil.rmtree(Path(res.dry_head).parent, ignore_errors=True)
    if not a.dry_run:
        print(tr("To use the head, install {folder} as a mod in your mod manager and enable {plugin}. RaceMenu then offers it as "
                 "a face for male characters of every race except Argonians and Khajiit.")
              .format(folder=out, plugin=plugin.PLUGIN_NAME))
        if fr is None:
            print(tr("NPCs keep their own heads; run again with --facegen to convert them."))
        else:
            print(tr("Place {folder} below High Poly Head and your NPC mods in your mod manager, so its heads win.")
                  .format(folder=out.name))
            if fr.npc_plugins:
                print(tr("Enable {plugin} and every 'HPHP Male Heads' plugin, after every other "
                         "plugin.").format(plugin=plugin.PLUGIN_NAME))
            if res.generated:
                print(tr("Then run PGPatcher again, so its output is rebuilt from the converted heads."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
