"""NPC records: find the winning record behind a FaceGen head, and write override plugins
that give converted NPCs High Poly Head+'s head part.

A vanilla head part (FemaleHeadNord and friends) points at the vanilla head mesh and TRIs,
shared by every NPC on that head and by the player, so it can't be switched by replacing
files. Instead each converted NPC gets HPH+'s own head part (FemaleHead_HPHP) in place of
its Face head part, through a small override plugin.

The overrides copy the winning record byte for byte and change only its head part list
(PNAM). FormIDs inside a record are numbered by the master list of the plugin it came
from, so each output plugin carries that plugin's masters in the same order, then the
plugin itself, then HPHP.esp: every copied FormID keeps meaning what it meant. That is
why there is one output plugin per plugin that owns a winning record."""
import struct
import zlib

from headparts import _subrecords, _zstr, COMPRESSED, DELETED

FEMALE = 0x01          # ACBS flags
USE_TRAITS = 0x0001    # ACBS template flags: looks come from the template
ESL = 0x200            # TES4 flag: light plugin


def _masters(f):
    hdr = f.read(24)
    if hdr[:4] != b"TES4":
        return None, 0
    size = struct.unpack_from("<I", hdr, 4)[0]
    body = f.read(size)
    return [_zstr(v) for t, v in _subrecords(body) if t == b"MAST"], 24 + size


def _npc_records(path, sig=b"NPC_"):
    """(masters, [(raw formid, header, body)]) for every record of type `sig` in the plugin."""
    out = []
    with open(path, "rb") as f:
        masters, pos = _masters(f)
        if masters is None:
            return [], out
        f.seek(0, 2)
        end = f.tell()
        while pos + 24 <= end:
            f.seek(pos)
            typ, gsize, label = struct.unpack("<4sI4s", f.read(12))
            if typ != b"GRUP":
                break
            if label == sig:
                f.seek(pos + 24)
                data = f.read(gsize - 24)
                p = 0
                while p + 24 <= len(data):
                    rtyp, size, flags, fid = struct.unpack_from("<4sIII", data, p)
                    if rtyp == sig:
                        out.append((fid, data[p:p + 24], data[p + 24:p + 24 + size]))
                    p += 24 + size
            pos += gsize
    return masters, out


def load_winners(plugins, wanted):
    """plugins: [(name, path)] in load order; wanted: {(defining plugin lower, object id)}.
    Returns {key: winner} where winner = {plugin, masters, header, body}."""
    win = {}
    for name, path in plugins:
        masters, recs = _npc_records(path)
        for fid, hdr, body in recs:
            idx = fid >> 24
            owner = masters[idx] if idx < len(masters) else name
            key = (owner.lower(), fid & 0xFFFFFF)
            if key in wanted:
                win[key] = {"plugin": name, "masters": masters, "header": hdr, "body": body}
    return win


CHILD = 0x04           # RACE DATA flags


def load_child_races(plugins):
    """{(defining plugin lower, object id)} of races flagged Child, as the winning records say."""
    flags = {}
    for name, path in plugins:
        masters, recs = _npc_records(path, b"RACE")
        for fid, hdr, body in recs:
            idx = fid >> 24
            owner = masters[idx] if idx < len(masters) else name
            if struct.unpack_from("<I", hdr, 8)[0] & COMPRESSED:
                body = zlib.decompress(body[4:])
            for t, v in _subrecords(body):
                if t == b"DATA" and len(v) >= 36:
                    flags[(owner.lower(), fid & 0xFFFFFF)] = struct.unpack_from("<I", v, 32)[0]
                    break
    return {k for k, f in flags.items() if f & CHILD}


def decode(w):
    """The winner's body, uncompressed, and a summary of the fields we use."""
    flags = struct.unpack_from("<I", w["header"], 8)[0]
    body = zlib.decompress(w["body"][4:]) if flags & COMPRESSED else w["body"]
    info = {"deleted": bool(flags & DELETED), "female": False, "traits": False, "head_parts": []}
    names = w["masters"] + [w["plugin"]]
    for t, v in _subrecords(body):
        if t == b"ACBS" and len(v) >= 20:
            info["female"] = bool(struct.unpack_from("<I", v, 0)[0] & FEMALE)
            tf = struct.unpack_from("<H", v, 18)[0]
            info["traits_flag"] = bool(tf & USE_TRAITS)
        elif t == b"RNAM" and len(v) == 4:
            fid = struct.unpack("<I", v)[0]
            idx = fid >> 24
            info["race"] = ((names[idx] if idx < len(names) else "?").lower(), fid & 0xFFFFFF)
        elif t == b"TPLT":
            info["template"] = True
        elif t == b"PNAM" and len(v) == 4:
            fid = struct.unpack("<I", v)[0]
            idx = fid >> 24
            owner = names[idx] if idx < len(names) else "?"
            info["head_parts"].append((owner.lower(), fid & 0xFFFFFF))
    info["traits"] = info.get("traits_flag", False) and info.get("template", False)
    return body, info


# NPC_ subrecords that follow the head part list, in Creation Kit order
_AFTER_PNAM = {b"HCLF", b"ZNAM", b"GNAM", b"NAM5", b"NAM6", b"NAM7", b"NAM8", b"CSDT", b"CSDI", b"CSDC",
               b"CSCR", b"DOFT", b"SOFT", b"DPLT", b"CRIF", b"FTST", b"QNAM", b"NAM9", b"NAMA", b"TINI",
               b"TINC", b"TINV", b"TIAS"}


def _iter_raw(body):
    """(type, raw bytes including header) per subrecord, keeping an XXXX size prefix
    attached to the subrecord it sizes."""
    pos = 0
    while pos + 6 <= len(body):
        typ, size = struct.unpack_from("<4sH", body, pos)
        if typ == b"XXXX":
            big = struct.unpack_from("<I", body, pos + 6)[0]
            nxt = pos + 6 + size
            end = nxt + 6 + big
            yield body[nxt:nxt + 4], body[pos:end]
            pos = end
            continue
        yield typ, body[pos:pos + 6 + size]
        pos += 6 + size


def swap_face(body, w, is_face, new_part):
    """Body with every Face head part removed from PNAM and `new_part` (a FormID in the
    output plugin's numbering) added where the head part list sits."""
    names = w["masters"] + [w["plugin"]]
    out, placed = [], False
    new = b"PNAM" + struct.pack("<HI", 4, new_part)
    last_dnam = None
    for typ, raw in _iter_raw(body):
        if typ == b"PNAM" and len(raw) == 10:
            fid = struct.unpack_from("<I", raw, 6)[0]
            idx = fid >> 24
            owner = names[idx] if idx < len(names) else "?"
            if is_face((owner.lower(), fid & 0xFFFFFF)):
                continue
            if not placed:
                out.append(new)
                placed = True
            out.append(raw)
            continue
        if not placed and typ in _AFTER_PNAM:
            out.append(new)
            placed = True
        out.append(raw)
        if typ == b"DNAM":
            last_dnam = len(out)
    if not placed:
        out.insert(last_dnam if last_dnam is not None else len(out), new)
    return b"".join(out)


def _sub(typ, data):
    return typ + struct.pack("<H", len(data)) + data


def write_plugin(path, masters, records, author="hph_smp_tool.py"):
    """An ESL-flagged plugin of NPC_ overrides. records: [(header, body)], body uncompressed."""
    hedr = struct.pack("<fII", 1.71, len(records) + 1, 0x800)
    tes4 = _sub(b"HEDR", hedr) + _sub(b"CNAM", author.encode("cp1252") + b"\0")
    for m in masters:
        tes4 += _sub(b"MAST", m.encode("cp1252") + b"\0") + _sub(b"DATA", b"\0" * 8)
    head = struct.pack("<4sIIIIHH", b"TES4", len(tes4), ESL, 0, 0, 44, 0) + tes4
    recs = b""
    for hdr, body in records:
        typ, _, flags, fid, vc, ver, unk = struct.unpack("<4sIIIIHH", hdr)
        recs += struct.pack("<4sIIIIHH", typ, len(body), flags & ~COMPRESSED, fid, vc, ver, unk) + body
    grup = struct.pack("<4sI4sIII", b"GRUP", 24 + len(recs), b"NPC_", 0, 0, 0) + recs
    with open(path, "wb") as f:
        f.write(head + grup)
