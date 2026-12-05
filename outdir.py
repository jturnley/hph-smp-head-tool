"""The output mod, shared by the women's side (hph_smp_tool.py) and the men's side (hph_male_plus).

Each side owns the files it wrote, listed in its manifest, and removes only those before it runs again, so either side
can be re-run alone without touching the other's files. The one kind of file both write is a plugin's RaceMenu
`morphs.ini` (facegenmorphs\\<plugin>\\morphs.ini): it holds the load order's own lines, then each side's lines in a
block that starts with that side's comment header. A side replaces or removes only its own block.

Sides are the English keys "women" and "men"; nothing here is shown to the user.
"""
import json
import os
import shutil
from pathlib import Path

DEFAULT_NAME = "HPHP_Tool_Output"
LEGACY_NAMES = ("HPH_SMP_Head_Output", "HPH_Male_Plus_Output")     # the two outputs before 2.0.0
MARKERS = {"women": "hph_smp_tool.stamp", "men": "hph_male_plus_output.txt"}
MANIFESTS = {"women": "hph_smp_tool_files.txt", "men": "hph_male_plus_files.txt"}
HEADERS = {"women": "# Added by hph_smp_tool.py", "men": "# Added by HPH Male Plus"}
ORDER = ("women", "men")
_KEEP = {n.lower() for n in (*MARKERS.values(), *MANIFESTS.values(), "hph_tool_shared.json")}


class NotOurFolder(Exception):
    """The folder exists, isn't empty, and wasn't made by this tool. args: (path,)."""


def is_ours(out):
    return any((Path(out) / m).is_file() for m in MARKERS.values())


def check(out):
    out = Path(out)
    if out.exists() and any(out.iterdir()) and not is_ours(out):
        raise NotOurFolder(str(out))


def all_files(out):
    out = Path(out)
    return {str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()}


def _side_of(line):
    s = line.strip()
    for side, h in HEADERS.items():
        if s.startswith(h):
            return side
    return None


def split_ini(text):
    """(the load order's text, {side: [header line, lines...]})."""
    base, blocks, cur = [], {}, None
    for line in text.splitlines():
        side = _side_of(line)
        if side:
            cur = blocks.setdefault(side, [])
            cur.append(line)
        elif cur is not None:
            if line.strip():
                cur.append(line)
        else:
            base.append(line)
    return "\r\n".join(base).rstrip("\r\n"), blocks


def join_ini(base, blocks):
    parts = [base] if base.strip() else []
    for side in ORDER:
        if blocks.get(side):
            parts.append("\r\n".join(blocks[side]))
    return "\r\n\r\n".join(parts) + "\r\n"


def is_shared(out, rel):
    """A morphs.ini holding a side's block, or a file kept by write_edits()."""
    if rel.lower() in _load_shared(out):
        return True
    if not rel.lower().endswith("morphs.ini"):
        return False
    try:
        return any(_side_of(l) for l in (Path(out) / rel).read_text(encoding="utf-8", errors="replace").splitlines())
    except OSError:
        return False


def write_block(out, rel, base_text, side, header, lines):
    """Put `side`'s block (`header` comment, then `lines`) into out\\rel, keeping the other side's block. A new file
    starts from `base_text`, the load order's own copy."""
    p = Path(out) / rel
    if p.is_file():
        base, blocks = split_ini(p.read_text(encoding="utf-8", errors="replace"))
    else:
        base, blocks = (base_text or "").rstrip("\r\n"), {}
    blocks[side] = [header, *lines]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(join_ini(base, blocks), encoding="utf-8", newline="")


SHARED = "hph_tool_shared.json"


def _load_shared(out):
    p = Path(out) / SHARED
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def _save_shared(out, data):
    p = Path(out) / SHARED
    if data:
        p.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    else:
        p.unlink(missing_ok=True)


def _render(out, rel, entry):
    lines = entry["base"].splitlines()
    for side in ORDER:
        for i, new in entry["edits"].get(side, {}).items():
            lines[int(i)] = new
    p = Path(out) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(l + "\r\n" for l in lines if l is not None), encoding="utf-8", newline="")


def write_edits(out, rel, base_text, side, edits):
    """A file both sides may change line by line (a MuFacialExpressionExtended ini): `edits` is {line index in
    `base_text`: new line, or None to drop it}. The file is the load order's copy with every side's edits; the copy
    and the edits are kept in SHARED, so either side can be re-run alone. If the load order's copy has changed since
    the other side ran, that side's edits no longer line up and are dropped (it needs a re-run)."""
    data = _load_shared(out)
    key = rel.lower()
    entry = data.get(key)
    if not entry or entry["base"] != base_text:
        entry = {"rel": rel, "base": base_text, "edits": {}}
    entry["edits"][side] = {str(i): v for i, v in edits.items()}
    data[key] = entry
    _render(out, entry["rel"], entry)
    _save_shared(out, data)


def _strip_edits(out, side):
    data = _load_shared(out)
    for key in list(data):
        entry = data[key]
        if entry["edits"].pop(side, None) is None:
            continue
        if any(entry["edits"].values()):
            _render(out, entry["rel"], entry)
        else:
            (Path(out) / entry["rel"]).unlink(missing_ok=True)
            del data[key]
    _save_shared(out, data)


def _strip_side(out, side):
    _strip_edits(out, side)
    for rel in all_files(out):
        if not rel.lower().endswith("morphs.ini"):
            continue
        p = Path(out) / rel
        base, blocks = split_ini(p.read_text(encoding="utf-8", errors="replace"))
        if side not in blocks:
            continue
        del blocks[side]
        if blocks:
            p.write_text(join_ini(base, blocks), encoding="utf-8", newline="")
        else:
            p.unlink()


def _prune(out):
    for d, _, files in os.walk(out, topdown=False):
        if d != str(out) and not files and not os.listdir(d):
            os.rmdir(d)


def claim(out, side):
    """Make `out` ready for `side` to write: refuse a folder that isn't ours, remove what `side` wrote last time
    (its listed files and its morphs.ini blocks), and return the files left, for record()."""
    out = Path(out)
    check(out)
    out.mkdir(parents=True, exist_ok=True)
    m = out / MANIFESTS[side]
    if m.is_file():
        for rel in m.read_text(encoding="utf-8").splitlines():
            if rel.strip():
                (out / rel.strip()).unlink(missing_ok=True)
        m.unlink()
    elif side == "women" and (out / MARKERS["women"]).is_file() and not (out / MARKERS["men"]).is_file():
        # a 1.x women's output, which listed nothing: it was all ours, as 1.x replaced it whole
        for p in out.iterdir():
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    _strip_side(out, side)
    _prune(out)
    (out / MARKERS[side]).write_text("Generated by the HPH SMP Head Tool; its files are replaced on every run. "
                                     "Don't redistribute.\n", encoding="utf-8")
    return all_files(out)


def record(out, side, before, append=False):
    """List the files `side` wrote since claim() (shared morphs.ini files and markers excluded)."""
    out = Path(out)
    mine = {r for r in all_files(out) - set(before) if r.lower() not in _KEEP and not is_shared(out, r)}
    m = out / MANIFESTS[side]
    if append and m.is_file():
        mine |= {l.strip() for l in m.read_text(encoding="utf-8").splitlines() if l.strip()}
    m.write_text("".join(f"{r}\n" for r in sorted(mine)), encoding="utf-8")
    _prune(out)
