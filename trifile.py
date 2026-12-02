"""FaceGen .tri files (FRTRI003): read and write base mesh plus difference morphs.

Only what head-part morph files need. Stat ("mod") morphs aren't supported; read() refuses
files that have them rather than silently dropping them."""
import struct

import numpy as np

SIG = b"FRTRI003"


class Tri:
    def __init__(self, verts, faces, uvs, face_uvs, morphs):
        self.verts = np.asarray(verts, dtype=np.float32)       # (n, 3)
        self.faces = np.asarray(faces, dtype=np.uint32)        # (f, 3)
        self.uvs = np.asarray(uvs, dtype=np.float32).reshape(-1, 2)
        self.face_uvs = np.asarray(face_uvs, dtype=np.uint32).reshape(-1, 3)
        self.morphs = morphs                                   # {name: (n, 3) float deltas}


def read(path):
    data = open(path, "rb").read()
    if data[:8] != SIG:
        raise ValueError(f"{path}: not a FRTRI003 file")
    nv, nf, _, _, _, nuv, _, nm, nmod, naddv = struct.unpack_from("<10I", data, 8)
    if nmod or naddv:
        raise ValueError(f"{path}: has stat morphs, which aren't supported")
    pos = 0x40
    verts = np.frombuffer(data, "<f4", nv * 3, pos).reshape(nv, 3)
    pos += nv * 12
    faces = np.frombuffer(data, "<u4", nf * 3, pos).reshape(nf, 3)
    pos += nf * 12
    uvs = np.frombuffer(data, "<f4", nuv * 2, pos).reshape(nuv, 2)
    pos += nuv * 8
    face_uvs = np.frombuffer(data, "<u4", nf * 3, pos).reshape(nf, 3) if nuv else np.zeros((0, 3), np.uint32)
    pos += nf * 12 if nuv else 0
    morphs = {}
    for _ in range(nm):
        n = struct.unpack_from("<I", data, pos)[0]
        name = data[pos + 4:pos + 4 + n].split(b"\0", 1)[0].decode("cp1252")
        pos += 4 + n
        scale = struct.unpack_from("<f", data, pos)[0]
        pos += 4
        d = np.frombuffer(data, "<i2", nv * 3, pos).reshape(nv, 3)
        pos += nv * 6
        morphs[name] = d.astype(np.float64) * scale
    return Tri(verts, faces, uvs, face_uvs, morphs)


def write(path, tri: Tri):
    nv, nf, nuv = len(tri.verts), len(tri.faces), len(tri.uvs)
    out = [SIG, struct.pack("<14I", nv, nf, 0, 0, 0, nuv, 1 if nuv else 0, len(tri.morphs), 0, 0, 0, 0, 0, 0)]
    out += [tri.verts.astype("<f4").tobytes(), tri.faces.astype("<u4").tobytes()]
    if nuv:
        out += [tri.uvs.astype("<f4").tobytes(), tri.face_uvs.astype("<u4").tobytes()]
    for name, d in tri.morphs.items():
        d = np.asarray(d, dtype=np.float64)
        scale = float(np.abs(d).max()) / 32767 or 1e-6
        nb = name.encode("cp1252") + b"\0"
        out += [struct.pack("<I", len(nb)), nb, struct.pack("<f", scale),
                np.round(d / scale).clip(-32767, 32767).astype("<i2").tobytes()]
    with open(path, "wb") as f:
        f.write(b"".join(out))
