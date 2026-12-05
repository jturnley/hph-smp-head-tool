"""Phase 4: the head-part plugin and morphs.ini for the male HPH+ head. See PLAN.md.

HPHP.esp has only the female head part (FemaleHead_HPHP: Face, Playable + Female, the three TRIs, valid races
HeadPartsAllRacesMinusBeast, no texture set). The male one mirrors it in a NEW plugin written into the output folder;
no installed plugin is ever edited. The plugin is tiny (one record), so it is written directly, byte for byte in the
layout HPHP.esp uses (checked against it in NOTES.md, "Plugin"), and read back by `read_plugin` before it counts.

Editor IDs, paths and the record name are identifiers, the same in every language (HPH+'s own record name is its
editor ID); the plugin holds no translatable text, so it needs no localized string files.
"""
import struct
from dataclasses import dataclass, field

PLUGIN_NAME = "HPHP Male.esp"
MODEL = r"HPHP\head\malehead.nif"
MORPHS_INI_REL = r"meshes\Actors\Character\facegenmorphs\{plugin}\morphs.ini"
MASTERS = ("Skyrim.esm",)
AUTHOR = "HPH Male Plus"
FORM_VERSION = 44
HEDR_VERSION = 1.7                       # as HPHP.esp
ESL_FLAG = 0x200
FIRST_ID = 0x800                         # first light-plugin object ID
HEAD_PARTS_ALL_RACES_MINUS_BEAST = 0x0A803F   # FormList in Skyrim.esm (master index 0)

# HDPT DATA flags and PNAM / NAM0 values (UESP; HPHP.esp's female record has DATA 0x05 = Playable | Female).
FLAG_BITS = {"Playable": 0x01, "Male": 0x02, "Female": 0x04, "IsExtraPart": 0x10, "UseSolidTint": 0x20}
PART_TYPES = {"Misc": 0, "Face": 1, "Eyes": 2, "Hair": 3, "FacialHair": 4, "Scar": 5, "Eyebrows": 6}
TRI_KINDS = {"RaceMorph": 0, "Tri": 1, "ChargenMorph": 2}
EMPTY_MODT = bytes.fromhex("020000000000000000000000")   # what HPHP.esp carries: header only, no texture hashes


class PluginError(Exception):
    """A plugin read back doesn't parse or doesn't match what was written. args: (detail,)."""


@dataclass
class HeadPart:
    """The fields of the male HDPT record. Editor IDs and paths are plain English keys, never translated."""
    editor_id: str = "MaleHead_HPHP"
    model: str = MODEL
    part_type: str = "Face"
    flags: tuple = ("Playable", "Male")
    tri_parts: tuple = (                  # (kind, path relative to meshes\), in HPHP.esp's order
        ("RaceMorph", r"HPHP\head\maleheadraces.tri"),
        ("Tri", r"HPHP\head\malehead.tri"),
        ("ChargenMorph", r"HPHP\head\maleheadchargen.tri"),
    )
    valid_races: int = HEAD_PARTS_ALL_RACES_MINUS_BEAST     # a FormID in master 0 (Skyrim.esm)
    form_id: int = FIRST_ID

    @property
    def chargen(self):
        return dict(self.tri_parts)["ChargenMorph"]


def _z(text):
    return text.encode("cp1252") + b"\0"


def _sub(sig, data):
    if len(data) > 0xFFFF:
        raise PluginError(f"{sig} is too long")
    return sig.encode("ascii") + struct.pack("<H", len(data)) + data


def _record(sig, flags, form_id, body):
    return sig.encode("ascii") + struct.pack("<IIIIHH", len(body), flags, form_id, 0, FORM_VERSION, 0) + body


def _group(label, records):
    body = b"".join(records)
    return b"GRUP" + struct.pack("<I4sIII", 24 + len(body), label.encode("ascii"), 0, 0, 0) + body


def head_part_record(hp: HeadPart, self_index):
    flags = 0
    for f in hp.flags:
        flags |= FLAG_BITS[f]
    body = [_sub("EDID", _z(hp.editor_id)), _sub("FULL", _z(hp.editor_id)), _sub("MODL", _z(hp.model)),
            _sub("MODT", EMPTY_MODT), _sub("DATA", bytes([flags])),
            _sub("PNAM", struct.pack("<I", PART_TYPES[hp.part_type]))]
    for kind, path in hp.tri_parts:
        body += [_sub("NAM0", struct.pack("<I", TRI_KINDS[kind])), _sub("NAM1", _z(path))]
    body.append(_sub("RNAM", struct.pack("<I", hp.valid_races)))
    return _record("HDPT", 0, (self_index << 24) | hp.form_id, b"".join(body))


def build_plugin(head_part: HeadPart, masters=MASTERS):
    """Bytes of a new ESL-flagged plugin holding the male HDPT."""
    hedr = struct.pack("<fII", HEDR_VERSION, 2, head_part.form_id + 1)     # 2 = the group + the record
    header = [_sub("HEDR", hedr), _sub("CNAM", _z(AUTHOR))]
    for m in masters:
        header += [_sub("MAST", _z(m)), _sub("DATA", bytes(8))]
    tes4 = _record("TES4", ESL_FLAG, 0, b"".join(header))
    return tes4 + _group("HDPT", [head_part_record(head_part, len(masters))])


def _subrecords(data):
    out, i = [], 0
    while i < len(data):
        if i + 6 > len(data):
            raise PluginError("subrecord header cut short")
        sig = data[i:i + 4].decode("ascii")
        n = struct.unpack_from("<H", data, i + 4)[0]
        out.append((sig, data[i + 6:i + 6 + n]))
        i += 6 + n
    if i != len(data):
        raise PluginError("subrecords overrun their record")
    return out


def read_plugin(data):
    """{'flags', 'masters', 'records': [{'sig', 'form_id', 'subs': [(sig, bytes)]}]} of a plugin's top-level groups.
    Enough to check what build_plugin wrote; not a general reader (no nested groups, no compression)."""
    if data[:4] != b"TES4":
        raise PluginError("no TES4 header")
    size, flags = struct.unpack_from("<II", data, 4)
    head = _subrecords(data[24:24 + size])
    masters = [v[:-1].decode("cp1252") for s, v in head if s == "MAST"]
    records, i = [], 24 + size
    while i < len(data):
        if data[i:i + 4] != b"GRUP":
            raise PluginError(f"expected a group at {i}")
        gsize = struct.unpack_from("<I", data, i + 4)[0]
        j, end = i + 24, i + gsize
        while j < end:
            sig = data[j:j + 4].decode("ascii")
            rsize, rflags, fid = struct.unpack_from("<III", data, j + 4)
            if rflags & 0x40000:
                raise PluginError("compressed records aren't read here")
            records.append({"sig": sig, "form_id": fid, "subs": _subrecords(data[j + 24:j + 24 + rsize])})
            j += 24 + rsize
        if j != end:
            raise PluginError("records overrun their group")
        i = end
    return {"flags": flags, "masters": masters, "records": records}


def verify_plugin(data, hp: HeadPart, masters=MASTERS):
    """Problems found reading the plugin back ([] when fine). English codes; the CLI translates."""
    try:
        p = read_plugin(data)
    except (PluginError, UnicodeDecodeError, struct.error) as e:
        return [("parse", str(e))]
    problems = []
    if not p["flags"] & ESL_FLAG:
        problems.append(("esl", "the light-plugin flag isn't set"))
    if p["masters"] != list(masters):
        problems.append(("masters", ", ".join(p["masters"])))
    hdpt = [r for r in p["records"] if r["sig"] == "HDPT"]
    if len(hdpt) != 1:
        return problems + [("records", f"{len(hdpt)} head parts")]
    subs = hdpt[0]["subs"]
    got = dict(subs)
    want_fid = (len(masters) << 24) | hp.form_id
    if hdpt[0]["form_id"] != want_fid:
        problems.append(("formid", f"{hdpt[0]['form_id']:08X}"))
    if got.get("MODL", b"")[:-1].decode("cp1252") != hp.model:
        problems.append(("model", repr(got.get("MODL"))))
    tris = [(n0, n1) for (s0, n0), (s1, n1) in zip(subs, subs[1:]) if s0 == "NAM0" and s1 == "NAM1"]
    want = [(struct.pack("<I", TRI_KINDS[k]), _z(path)) for k, path in hp.tri_parts]
    if tris != want:
        problems.append(("tris", f"{len(tris)} parts"))
    if got.get("RNAM") != struct.pack("<I", hp.valid_races):
        problems.append(("races", repr(got.get("RNAM"))))
    return problems


def morphs_ini_text(chargen, pack_files):
    """Contents of the male morphs.ini: one `extension = <chargen>, <pack>, ...` line, as HPH+'s female file has.

    `chargen` is relative to meshes\\; `pack_files` relative to meshes\\Actors\\Character\\facegenmorphs\\morphs\\,
    in HPH+'s pack order. Comments are RaceMenu's own syntax notes, in English like HPH+'s file."""
    return ("# source TRI, additional TRI\n"
            "# Source TRI relative to Meshes\\\n"
            "# Additional TRI relative to Meshes\\actors\\character\\FaceGenMorphs\\morphs\\\n"
            "# Generated by HPH Male Plus.\n\n"
            "# Male\n"
            f"extension = {', '.join([chargen] + list(pack_files))}\n")


def morphs_ini_rel(plugin=PLUGIN_NAME):
    return MORPHS_INI_REL.format(plugin=plugin)
