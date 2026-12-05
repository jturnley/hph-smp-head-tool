"""Rewrite the translation templates from every tr("..."), trn("...", "...", n) and noop("...") call:

    locale/hph_smp_tool.pot     the window and the women's heads (domain "hph_smp_tool")
    locale/hph_male_plus.pot    the men's heads (domain "hph_male_plus")

    python -I pot_extract.py
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DOMAINS = {
    "hph_smp_tool": sorted(ROOT.glob("*.py")) + sorted((ROOT / "ui").glob("*.py")),
    "hph_male_plus": sorted((ROOT / "hph_male_plus").glob("*.py")),
}


def _q(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def extract(sources):
    entries = {}          # (msgid, plural) -> [locations]
    for f in sources:
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                continue
            args = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if node.func.id in ("tr", "noop") and args:
                key = (args[0], None)
            elif node.func.id == "trn" and len(args) >= 2:
                key = (args[0], args[1])
            else:
                continue
            entries.setdefault(key, []).append(f"{f.relative_to(ROOT).as_posix()}:{node.lineno}")
    return entries


def write(domain, entries):
    out = ['msgid ""', 'msgstr ""', '"Content-Type: text/plain; charset=UTF-8\\n"',
           '"Plural-Forms: nplurals=2; plural=(n != 1);\\n"', ""]
    for (msgid, plural), locs in entries.items():
        out.append("#: " + " ".join(locs))
        out.append("msgid " + _q(msgid))
        if plural is None:
            out.append('msgstr ""')
        else:
            out += ["msgid_plural " + _q(plural), 'msgstr[0] ""', 'msgstr[1] ""']
        out.append("")
    dst = ROOT / "locale" / f"{domain}.pot"
    dst.parent.mkdir(exist_ok=True)
    dst.write_text("\n".join(out), encoding="utf-8")
    print(f"{len(entries)} strings -> {dst}")


if __name__ == "__main__":
    for domain, sources in DOMAINS.items():
        write(domain, extract(sources))
