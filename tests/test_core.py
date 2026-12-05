"""Fit and morph helpers on small synthetic meshes (no game files needed).

    python -I tests/test_core.py
"""
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hph_male_plus import build, fit, morphs  # noqa: E402


def grid(nx=17, nz=15, x=(-4.0, 4.0), z=(115.0, 122.0), y=5.0, slit=None):
    """A flat face-like grid in the x-z plane, facing +y. `slit` = (row, half_width) leaves out the quads between
    that row and the next for |x| < half_width (a mouth opening)."""
    xs, zs = np.linspace(*x, nx), np.linspace(*z, nz)
    verts = np.array([(a, y, b) for b in zs for a in xs], dtype=float)
    tris = []
    for j in range(nz - 1):
        for i in range(nx - 1):
            if slit and j == slit[0] and abs((xs[i] + xs[i + 1]) / 2) < slit[1]:
                continue
            a, b, c, d = j * nx + i, j * nx + i + 1, (j + 1) * nx + i, (j + 1) * nx + i + 1
            tris += [(a, b, d), (a, d, c)]
    tris = np.array(tris)
    return fit.Mesh(verts, tris, np.zeros((len(verts), 2))), xs, zs


def rotation(axis, deg):
    axis = np.asarray(axis, dtype=float) / np.linalg.norm(axis)
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    t = np.radians(deg)
    return np.eye(3) + np.sin(t) * k + (1 - np.cos(t)) * k @ k


def test_rigid_frame_recovers_rotation():
    rng = np.random.default_rng(1)
    a = rng.normal(size=(50, 3))
    r = rotation((0.2, 1, 0.3), 25)
    got, t, res = morphs.rigid_frame(a, a @ r.T + (1, 2, 3))
    assert np.allclose(got, r, atol=1e-9) and np.allclose(t, (1, 2, 3)) and res < 1e-9


def test_local_frames_follow_a_global_similarity():
    m, _, _ = grid()
    r = rotation((0, 0, 1), 30)
    moved = 1.2 * m.verts @ r.T + (3, -1, 2)
    frames = morphs.local_frames(m, moved)
    assert np.allclose(frames, 1.2 * r, atol=1e-6)
    d = np.tile((0.0, 0.1, 0.0), (len(m.verts), 1))
    assert np.allclose(morphs.transport_deltas(frames, d), d @ (1.2 * r).T)


def test_delta_transport_keeps_global_motions_exact():
    m, _, _ = grid()
    r = rotation((0, 1, 0), 20)
    moved = 1.1 * m.verts @ r.T
    t = morphs.DeltaTransport(m, moved)
    rng = np.random.default_rng(2)
    d = np.tile((0.3, -0.2, 0.5), (len(m.verts), 1)) + 0.05 * rng.normal(size=(len(m.verts), 3))
    assert np.allclose(t(d), d @ (1.1 * r).T, atol=1e-6)


def test_delta_transport_smooths_a_uniform_shift_across_varying_frames():
    m, _, _ = grid()
    bent = m.verts.copy()
    bent[:, 1] += 0.15 * (bent[:, 0] ** 2)              # a curved face: frames vary across it
    t = morphs.DeltaTransport(m, bent)
    out = t(np.tile((0.0, 0.0, 1.0), (len(m.verts), 1)))
    w = fit.WeldedGraph(m)
    lap = np.abs(w.L @ out).max()                       # a uniform shift stays (nearly) uniform
    per_vertex = np.abs(w.L @ morphs.transport_deltas(t.frames, np.tile((0.0, 0.0, 1.0), (len(m.verts), 1)))).max()
    assert lap < per_vertex


def test_local_frames_clamp_scale():
    m, _, _ = grid()
    frames = morphs.local_frames(m, m.verts * 3.0)
    assert np.allclose(np.linalg.norm(frames[:, :, 0], axis=1), morphs.FRAME_SCALE[1])


def test_lip_side_splits_at_the_opening():
    m, xs, zs = grid(slit=(7, 2.5))                  # opening between rows 7 and 8 (z 118.5 / 119.0)
    side = fit.lip_side(m, lip_z=(zs[7] + zs[8]) / 2)
    mid = np.abs(m.verts[:, 0]) < 1.0
    assert (side[mid & (m.verts[:, 2] >= zs[8])] > 0.5).all()
    assert (side[mid & (m.verts[:, 2] <= zs[7])] < 0.5).all()


def test_binding_interpolates_barycentric():
    tris = np.array([[0, 1, 2]])
    b = fit.Binding(np.array([0, 0]), np.array([[1.0, 0, 0], [0.2, 0.3, 0.5]]), np.zeros(2))
    vals = np.array([[0.0, 0, 0], [1.0, 0, 0], [0, 2.0, 0]])
    assert np.allclose(b.interpolate(tris, vals), [[0, 0, 0], [0.3, 1.0, 0]])


def test_check_out_refuses_other_folders():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        build.check_out(out)                          # empty: fine
        (out / "something.esp").write_bytes(b"")
        try:
            build.check_out(out)
        except build.NotOutputFolder:
            pass
        else:
            raise AssertionError("a folder with other files must be refused")
        (out / build.OUTPUT_MARKER).write_text("x")
        build.check_out(out)                          # our own previous output: fine


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
