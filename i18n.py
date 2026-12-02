"""Translation for the tool and its window (gettext, domain "hph_smp_tool").

Everything a user reads goes through tr("Whole sentence with {names}.").format(...) or
trn("one", "many", n).format(...); text is never built from pieces, and nothing the tool parses or compares is
translated. A translation is locale/<language>/LC_MESSAGES/hph_smp_tool.mo beside the exe (or this file), made from
locale/hph_smp_tool.pot with Poedit. The language is LANGUAGE / LC_ALL / LANG when set, else Windows' display
language. Without a translation everything reads in English.

    python -I pot_extract.py        # rewrites locale/hph_smp_tool.pot
"""
import gettext
import locale
import os
import sys
from pathlib import Path

DOMAIN = "hph_smp_tool"


def _folder():
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    return base / "locale"


def _languages():
    for key in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(key):
            return [x for x in os.environ[key].split(":") if x]
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(buf, 85):
            code = buf.value.replace("-", "_")           # de-DE -> de_DE
            return [code, code.split("_")[0]]
    except Exception:  # noqa: BLE001 (not Windows)
        pass
    try:
        code = locale.getlocale()[0] or ""
        return [code, code.split("_")[0]] if code else []
    except Exception:  # noqa: BLE001
        return []


_t = gettext.translation(DOMAIN, _folder(), languages=_languages() or None, fallback=True)


def tr(text):
    """``text`` in the user's language."""
    return _t.gettext(text)


def trn(one, many, n):
    """The plural form of ``n``; format it with ``n=`` afterwards."""
    return _t.ngettext(one, many, n)


def noop(text):
    """Marks a string for the template without translating it yet (tables built at import)."""
    return text
