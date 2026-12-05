"""What the load order has, for the window: requirements, optional mods (physics, DeepFit) and generated output that
must be disabled. Read-only; every check is a file or plugin lookup, so it takes a moment even on a large MO2 setup.

Keys and states are English codes the window maps to translated text; nothing here is shown as is.
"""
from dataclasses import dataclass, field

import gamefiles
import heads
import hph_smp_tool as tool
import outdir

# (key, name, download page). Names are product names and stay untranslated.
MODS = {
    "hph": ("High Poly Head SE 1.4", tool.HPH[1]),
    "hphp": ("High Poly Head+", tool.HPHP[1]),
    "racemenu": ("RaceMenu", "https://www.nexusmods.com/skyrimspecialedition/mods/19080"),
    "efm": ("Expressive Facegen Morphs SE", tool.EFM[1]),
    "predator": ("[Predator] High Poly Head SMP - Lips and Throat", tool.PREDATOR[1]),
    "smp": ("Faster HDT-SMP", "https://www.nexusmods.com/skyrimspecialedition/mods/57339"),
    "deepfit": ("DeepFit", "https://github.com/nicklo8382-sys/DeepFit"),
}

HPH_MALE_REL = r"meshes\KL\High Poly Head\MaleHead.nif"
SMP_DLLS = ("SKSE/Plugins/hdtSMP64.dll",)


@dataclass
class Found:
    """found: key -> True/False; deepfit: None (not installed), "all" or "men" (MalesOnly = 1);
    blocked: the GeneratedOutputEnabled message (English codes stay in the tool), or None."""
    found: dict = field(default_factory=dict)
    deepfit: str = None
    blocked: str = None
    mods_dir: str = None
    error: str = None

    @property
    def physics(self):
        return self.found.get("predator", False)


def detect(mo2=None, profile=None, data=None):
    r = Found()
    try:
        src = {"mo2": mo2, "profile": profile or None} if mo2 else {"data": data}
        g = gamefiles.GameFiles(**src, exclude_mods=[tool.OUTPUT_MOD, *outdir.LEGACY_NAMES])
    except Exception as e:                      # an unreadable folder or profile: shown, not fatal
        r.error = f"{type(e).__name__}: {e}"
        return r
    r.mods_dir = str(g.mods_dir) if g.mods_dir else None
    f = r.found
    f["hph"] = bool(g.find(tool.HPH_FEMALE_REL) and g.find(HPH_MALE_REL))
    f["hphp"] = bool(g.find(heads.HPHP_NIF_REL)) and all(g.find(p) for p in heads.HPHP_TRIS_REL.values())
    f["racemenu"] = bool(g.find("SKSE/Plugins/skee64.dll"))
    f["efm"] = any(n.lower() == "expressive facegen morphs.esl" for n, _ in g.plugins)
    f["predator"] = bool(g.find(heads.PREDATOR_REF_REL) and g.find(heads.XML_REL))
    f["smp"] = any(g.find(p) for p in SMP_DLLS)
    f["deepfit"] = bool(g.find("SKSE/Plugins/DeepFit.dll"))
    if f["deepfit"]:
        wanted, _ = tool.deepfit_wanted(g, "auto")
        r.deepfit = "all" if wanted else "men"
    try:
        tool.check_clean(g)
    except tool.GeneratedOutputEnabled as e:
        r.blocked = str(e)
    return r
