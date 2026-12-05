"""HPH Male Plus: generate a male High Poly Head+ from HPH+ female and HPH male (scaffold).

Modules:
    fit      UV-driven fit of the HPH+ mesh onto the HPH male head (Phase 1)
    morphs   base / chargen / race / expression TRI transfer (Phases 2-3)
    plugin   head-part records and morphs.ini (Phase 4)
    i18n     tr()/trn() for every user-facing string
    cli      command-line entry point

Part of the HPH SMP Head Tool: its modules (heads, gamefiles, trifile, ...) sit in the folder above this package, which
hph_tool_path() puts on sys.path.
"""
import os
import sys
from pathlib import Path

__version__ = "0.0.1"

# The tool's own folder: the one above this package, or PyInstaller's unpack folder in the exe.
TOOL_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
DEFAULT_HPH_TOOL = TOOL_DIR


def hph_tool_path(path=None):
    """Put the HPH SMP Head Tool's source folder on sys.path (so `import heads, gamefiles, trifile` works) and return it.

    `path`, else the HPH_TOOL environment variable, else DEFAULT_HPH_TOOL. In the exe the modules are bundled and
    importable already."""
    if getattr(sys, "frozen", False) and not path:
        return TOOL_DIR
    p = Path(path or os.environ.get("HPH_TOOL") or DEFAULT_HPH_TOOL)
    if not (p / "heads.py").is_file():
        raise FileNotFoundError(p)
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
    return p


def shared_output():
    """The tool's `outdir` module: the output mod both sides write into, and what each side owns in it."""
    hph_tool_path()
    import outdir
    return outdir


# PyNifly (GPLv3) ships with this tool: its `pyn` package and NiflyDLL.dll, laid out as in its io_scene_nifly folder.
BUNDLED_PYNIFLY = TOOL_DIR / "third_party" / "pynifly"


def pynifly_path(path=None):
    """The PyNifly folder to load: `path` when given, else the bundled copy, else None (the HPH SMP Head Tool then
    looks in Blender's add-ons)."""
    if path:
        return str(path)
    if (BUNDLED_PYNIFLY / "NiflyDLL.dll").is_file() and (BUNDLED_PYNIFLY / "pyn" / "pynifly.py").is_file():
        return str(BUNDLED_PYNIFLY)
    return None
