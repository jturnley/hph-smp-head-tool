"""Read HDPT (head part) records from Skyrim plugins: editor ID, model and TRI paths.

A FaceGen head NIF names each shape after the editor ID of the head part it came from,
which is how a head shape is tied back to the files the game uses for expressions."""
import struct
import zlib

TRI_TYPES = {0: "race", 1: "tri", 2: "chargen"}
# HDPT PNAM: the head part's type
TYPES = {0: "misc", 1: "face", 2: "eyes", 3: "hair", 4: "facialhair", 5: "scar", 6: "eyebrows"}
FEMALE = 0x04                     # HDPT DATA flag
COMPRESSED = 0x00040000
DELETED = 0x20


def _subrecords(data):
    pos, big = 0, None
    while pos + 6 <= len(data):
        typ, size = struct.unpack_from("<4sH", data, pos)
        pos += 6
        if big is not None:
            size, big = big, None
        if typ == b"XXXX":
            big = struct.unpack_from("<I", data, pos)[0]
            pos += size
            continue
        yield typ, data[pos:pos + size]
        pos += size


def _zstr(b):
    return b.split(b"\0", 1)[0].decode("cp1252")


def read_plugin(path, plugin_name):
    """Yield (key, record) for each HDPT in the plugin. key = (defining plugin, object id)."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"TES4":
        return
    size = struct.unpack_from("<I", data, 4)[0]
    masters = [_zstr(v) for t, v in _subrecords(data[24:24 + size]) if t == b"MAST"]
    pos = 24 + size
    while pos + 24 <= len(data):
        typ, gsize, label = struct.unpack_from("<4sI4s", data, pos)
        if typ != b"GRUP":
            break
        if label == b"HDPT":
            yield from _hdpt_group(data, pos + 24, pos + gsize, masters, plugin_name)
        pos += gsize


def _hdpt_group(data, pos, end, masters, plugin_name):
    while pos < end:
        typ, size, flags, fid = struct.unpack_from("<4sIII", data, pos)
        body = data[pos + 24:pos + 24 + size]
        pos += 24 + size
        if typ != b"HDPT" or flags & DELETED:
            continue
        if flags & COMPRESSED:
            body = zlib.decompress(body[4:])
        idx = fid >> 24
        owner = masters[idx] if idx < len(masters) else plugin_name
        rec = {"edid": None, "model": None, "tris": {}, "plugin": owner, "from": plugin_name,
               "key": (owner.lower(), fid & 0xFFFFFF), "type": None, "female": False}
        tri_type = None
        for t, v in _subrecords(body):
            if t == b"EDID":
                rec["edid"] = _zstr(v)
            elif t == b"MODL":
                rec["model"] = _zstr(v)
            elif t == b"NAM0":
                tri_type = TRI_TYPES.get(struct.unpack("<I", v[:4])[0])
            elif t == b"NAM1" and tri_type:
                rec["tris"][tri_type] = _zstr(v)
            elif t == b"PNAM" and len(v) >= 4:
                rec["type"] = TYPES.get(struct.unpack("<I", v[:4])[0])
            elif t == b"DATA" and v:
                rec["female"] = bool(v[0] & FEMALE)
        yield (owner.lower(), fid & 0xFFFFFF), rec


def load_head_parts(plugins):
    """plugins: [(name, path)] in load order. Returns {editor id lower: winning record}."""
    winners = {}
    for name, path in plugins:
        for key, rec in read_plugin(path, name):
            prev = winners.get(key)
            if prev and not rec["edid"]:
                rec["edid"] = prev["edid"]
            winners[key] = rec
    return {r["edid"].lower(): r for r in winners.values() if r["edid"]}


def mesh_path(p):
    """Head part paths are relative to Meshes\\; some records include the prefix anyway."""
    p = p.replace("/", "\\").strip("\\")
    return p[7:] if p.lower().startswith("meshes\\") else p
