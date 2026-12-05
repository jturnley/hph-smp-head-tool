"""Generate the male HPH+ head into an output folder: mesh (Phase 1), base/chargen/race TRIs (Phase 2), the
expression packs (Phase 3), and the head-part plugin and morphs.ini that make the game see it (Phase 4).

Writes only under `out` (a new mod folder); every file is read back and checked before the run counts.
"""
import json
from dataclasses import dataclass, field
import tempfile
from pathlib import Path

from . import fit, hph_tool_path, morphs, plugin, shared_output, sources
from .i18n import tr, trn

MALE_NIF = r"meshes\HPHP\head\malehead.nif"
SHAPE_NAME = "MaleHead_HPHP"
REPORT = "hph_male_plus_report.json"
OUTPUT_MARKER = "hph_male_plus_output.txt"
# HPH+'s own morphs.ini lists its packs in this order; the male file follows it.
INI_PACK_ORDER = ("cme", "ece", "rans", "nuska", "extra", "expr", "efm", "race")    # marks a folder as this tool's output; English, never translated


class NotOutputFolder(Exception):
    """`out` exists, isn't empty, and isn't a previous output of this tool. args: (path,)."""


@dataclass
class Result:
    files: list                                   # Data-relative paths written (or that would be written)
    stats: dict = field(default_factory=dict)     # English keys -> numbers
    inputs: dict = field(default_factory=dict)    # English keys -> "mod: path"
    packs: dict = field(default_factory=dict)     # expression pack -> {"male": n, "hphp": n, "source": "mod: path"}
    fit: object = None                            # fit.FitResult (for the FaceGen conversion)
    dry_head: object = None                       # dry run: the head written to a temporary folder for FaceGen
    claimed: object = None                        # files in `out` before this run (outdir.claim), for outdir.record
    m_head: object = None                         # sources.Head of HPH male
    generated: list = field(default_factory=list) # PGPatcher output mods read as if disabled


def _heads():
    hph_tool_path()
    import heads
    return heads


def write_nif(path, p_head, m_head, verts, weights, uvs):
    """The new head: HPH male's shape settings (block type, shader, male textures, skin frame) with HPH+'s topology
    and partitions, the fitted vertices, and HPH+'s UVs moved onto HPH male's layout (fit.male_uvs)."""
    h = _heads()
    src = m_head.nif
    dst = h.pynifly.NifFile()
    dst.initialize("SKYRIMSE", str(path), root_type=type(src.rootNode).__name__, root_name=src.rootNode.name)
    dst.rootNode.flags = src.rootNode.flags
    made = {src.rootNode.name: dst.rootNode}
    for nid, n in sorted(src.node_ids.items()):
        if nid and type(n) is h.pynifly.NiNode:
            made[n.name] = dst.add_node(n.name, n.transform, made[n.parent.name])
    ms = m_head.shape
    s2b = {b: ms.get_shape_skin_to_bone(b) for b in ms.bone_names}
    ps = p_head.shape
    new = h.copy_shape(dst, ms, made[ms.parent.name], verts=[tuple(v) for v in verts], tris=ps.tris, uvs=[tuple(u) for u in uvs],
                       weights=weights, s2b=s2b, partitions=ps.partitions, partition_tris=ps.partition_tris)
    new.name = SHAPE_NAME
    dst.save()


def verify_nif(path, nverts, ntris):
    """Problems found re-reading the written head ([] when fine). English codes for logic; the CLI translates."""
    h = _heads()
    s = h.pynifly.NifFile(str(path)).shapes[0]
    problems = []
    if len(s.verts) != nverts or len(s.tris) != ntris:
        problems.append(("layout", f"{len(s.verts)}/{len(s.tris)}"))
    if sorted(s.bone_names) != sorted(["NPC Head [Head]", "NPC Spine2 [Spn2]"]):
        problems.append(("bones", ", ".join(s.bone_names)))
    if len(s.partitions) != 3:
        problems.append(("partitions", str(len(s.partitions))))
    return problems


def check_out(out: Path):
    """Refuse to write into a folder that holds something else (an existing mod, say)."""
    od = shared_output()
    try:
        od.check(out)
    except od.NotOurFolder:
        raise NotOutputFolder(str(out))


def packs_order(packs):
    """Pack keys of {target path: Tri} from build_expression_packs, e.g. 'cme'."""
    return {Path(rel).stem.split("_", 1)[1] for rel in packs}


def generate(mo2, profile, out, *, dry_run=False, pynifly=None, exclude=(), settings=None, data=None,
             progress=None) -> Result:
    """`progress` gets a translated line as each step starts."""
    say = progress or (lambda line: None)
    g = sources.game_files(mo2, profile, exclude, data=data)
    say(trn("The load order has {n} active plugin.", "The load order has {n} active plugins.", len(g.plugins))
        .format(n=len(g.plugins)))
    H = sources.load_all(g, pynifly)
    P, F, M = H["P"], H["F"], H["M"]
    say(tr("Fitting High Poly Head+ onto High Poly Head's male head…"))
    r = fit.fit_male(P.mesh, F.mesh, M.mesh, settings)
    transport = morphs.DeltaTransport(P.mesh, r.verts)
    p_tri, template = morphs.read_hphp_tri(g, morphs.HPHP_TRI, P.mesh)
    say(tr("Building the male head's base, character-creation and race morphs…"))
    tris, used = morphs.build_base_tris(g, M, r.m_binding, r.verts, transport, template)
    say(tr("Building the male head's expression packs…"))
    packs, pack_report = morphs.build_expression_packs(g, M, r.m_binding, r.verts, P.mesh, transport, template)
    n_morphs = sum(c["male"] + c["hphp"] for c in pack_report.values())
    say(trn("Built {n} expression pack with {morphs} morphs.", "Built {n} expression packs with {morphs} morphs.",
            len(pack_report)).format(n=len(pack_report), morphs=n_morphs))
    tris.update(packs)
    weights = fit.male_weights(r.m_binding, M.mesh, M.shape.bone_weights)
    head_part = plugin.HeadPart()
    plugin_bytes = plugin.build_plugin(head_part)
    pack_rel = [str(Path(morphs.target_name(p)).relative_to(Path(morphs.EXPRESSION_DIR).parent))
                for p in INI_PACK_ORDER if p in packs_order(packs)]
    ini_text = plugin.morphs_ini_text(head_part.chargen, pack_rel)
    ini_rel = plugin.morphs_ini_rel()
    files = [MALE_NIF] + list(tris) + [plugin.PLUGIN_NAME, ini_rel]
    res = Result(files, dict(r.stats),
                 {k: f"{h.mod}: {h.path}" for k, h in (("HPH+ female", P), ("HPH female", F), ("HPH male", M))})
    res.packs = pack_report
    res.fit, res.m_head, res.generated = r, M, list(g.generated)
    res.inputs["HPH+ expression TRI"] = f"{g.origin(p_tri)}: {p_tri}"
    for pack, c in pack_report.items():
        res.stats[f"{pack} pack morphs from HPH male"] = c["male"]
        res.stats[f"{pack} pack morphs from HPH+"] = c["hphp"]
        if c["source"]:
            res.inputs[f"male {pack} pack"] = c["source"]
    for s in used:
        res.inputs[f"male {dict(tri='base').get(s.kind, s.kind)} TRI"] = f"{s.mod}: {s.path}"
        res.stats[f"{s.kind} TRI morphs"] = len(s.tri.morphs)
        res.stats[f"{s.kind} TRI frame residual"] = s.residual
    if dry_run:
        check_out(Path(out))
        # Nothing goes into `out`, but a dry FaceGen run still needs the head to measure against.
        tmp = Path(tempfile.mkdtemp(prefix="hph_male_plus_dry_"))
        res.dry_head = tmp / Path(MALE_NIF).name
        write_nif(res.dry_head, P, M, r.verts, weights, r.uvs)
        return res
    out = Path(out)
    check_out(out)
    # The output is shared with the women's side: remove only what this side wrote last time.
    res.claimed = shared_output().claim(out, "men")
    tf = morphs._trifile()
    nif_path = out / MALE_NIF
    nif_path.parent.mkdir(parents=True, exist_ok=True)
    write_nif(nif_path, P, M, r.verts, weights, r.uvs)
    problems = verify_nif(nif_path, len(P.mesh.verts), len(P.mesh.tris))
    res.stats["nif problems"] = len(problems)
    for rel, tri in tris.items():
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        tf.write(out / rel, tri)
        back = tf.read(out / rel)
        res.stats[f"{Path(rel).name} reread morphs"] = len(back.morphs)
    (out / plugin.PLUGIN_NAME).write_bytes(plugin_bytes)
    plugin_problems = plugin.verify_plugin((out / plugin.PLUGIN_NAME).read_bytes(), head_part)
    problems += [("plugin " + code, detail) for code, detail in plugin_problems]
    res.stats["plugin problems"] = len(plugin_problems)
    (out / ini_rel).parent.mkdir(parents=True, exist_ok=True)
    (out / ini_rel).write_text(ini_text, encoding="utf-8")
    (out / REPORT).write_text(json.dumps({"inputs": res.inputs, "stats": res.stats, "files": files,
                                          "packs": res.packs, "problems": problems}, indent=2, default=float),
                            encoding="utf-8")
    return res
