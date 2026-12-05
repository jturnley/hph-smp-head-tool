"""Read the inputs from the load order: HPH+ female (P), HPH female (F), HPH male (M), and their TRIs. Read-only.

Paths and mod names are English keys, never translated.
"""
from dataclasses import dataclass
from pathlib import Path

from . import hph_tool_path, pynifly_path

# The HPH SMP Head Tool's output replaces HPH's FemaleHead.nif with an HPH+ head; never read it as "HPH female".
EXCLUDE_DEFAULT = ("HPHP_Tool_Output", "HPH_SMP_Head_Output", "HPH_Male_Plus_Output")   # the output, then the 1.x ones

P_NIF = r"meshes\HPHP\head\femalehead.nif"
P_TRIS = {"tri": r"meshes\HPHP\head\femalehead.tri",
          "chargen": r"meshes\HPHP\head\femaleheadchargen.tri",
          "race": r"meshes\HPHP\head\femaleheadraces.tri"}
F_NIF = r"meshes\KL\High Poly Head\FemaleHead.nif"
M_NIF = r"meshes\KL\High Poly Head\MaleHead.nif"
P_LAYOUT, F_LAYOUT, M_LAYOUT = (5939, 11649), (3832, 7164), (3598, 6992)   # (verts, tris)


class MissingInput(Exception):
    """An input file isn't in the load order or has the wrong layout. args: (code, path, detail)."""


@dataclass
class Head:
    path: Path
    mod: str
    nif: object          # pynifly.NifFile, kept open
    shape: object        # its head shape
    mesh: object         # fit.Mesh


# Files PGPatcher (and ParallaxGen) always write at the root of their output (as the HPH SMP Head Tool checks).
PGPATCHER_MARKERS = ["ParallaxGen_Diff.json", "PGPatcher_UpdateCache.bin", "PGPatcher.esp", "ParallaxGen.esp"]


def game_files(mo2, profile, exclude=(), base_archives=False, data=None):
    """The load order as MO2 builds it, minus our own and the HPH SMP Head Tool's output, and minus PGPatcher's
    generated output: nothing is ever built on generated files (the originals underneath are read instead; re-run
    PGPatcher afterwards). `.generated` lists the generated-output mods left out. `base_archives` adds the base
    game's mesh archives (vanilla NPC FaceGen heads and the vanilla head mesh). `data` is a plain Skyrim Data folder
    (Vortex or a manual install) read instead of MO2."""
    hph_tool_path()
    import gamefiles
    excl = list(EXCLUDE_DEFAULT) + list(exclude)
    src = {"data": str(data)} if data else {"mo2": str(mo2), "profile": profile}
    generated = gamefiles.GameFiles(**src, exclude_mods=excl).generated_outputs(PGPATCHER_MARKERS)
    g = gamefiles.GameFiles(**src, exclude_mods=excl + generated, base_archives=base_archives)
    g.generated = generated
    return g


def mods_folder(mo2, profile=None):
    """MO2's mods folder, as ModOrganizer.ini sets it (it can be moved off the instance folder)."""
    hph_tool_path()
    import gamefiles
    return gamefiles.GameFiles(mo2=str(mo2), profile=profile).mods_dir


def load_head(g, rel, nverts, ntris):
    """The highest-priority copy of `rel` with exactly the expected layout. Lower copies are tried when the winner
    was edited (DeepFit - Dynamic Mouths and Maws reshapes HPH male's mouth and drops triangles)."""
    hph_tool_path()
    import heads
    from .fit import Mesh
    found = []
    for name, root in g.roots:
        p = root / rel
        if not p.is_file():
            continue
        nif = heads.pynifly.NifFile(str(p))
        s = nif.shapes[0]
        found.append(f"{name}: {len(s.verts)}/{len(s.tris)}")
        if len(s.verts) == nverts and len(s.tris) == ntris:
            return Head(p, name, nif, s, Mesh(s.verts, s.tris, s.uvs))
    if not found:
        raise MissingInput("missing", rel, "")
    raise MissingInput("layout", rel, "; ".join(found))


def load_all(g, pynifly=None):
    """{'P': Head, 'F': Head, 'M': Head}."""
    hph_tool_path()
    import heads
    heads.load_pynifly(pynifly_path(pynifly))
    return {"P": load_head(g, P_NIF, *P_LAYOUT), "F": load_head(g, F_NIF, *F_LAYOUT),
            "M": load_head(g, M_NIF, *M_LAYOUT)}
