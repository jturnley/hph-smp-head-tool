"""The shared output (outdir.py): each side removes only its own files, morphs.ini blocks and ini line edits.

    python -I tests/test_outdir.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import outdir  # noqa: E402

INI = r"meshes\actors\character\facegenmorphs\Some.esp\morphs.ini"
MFEE = r"SKSE\Plugins\MuFacialExpressionExtended\PPA.ini"


def _write(out, rel, text="x"):
    p = Path(out) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _run(out, side, files, ini_lines=None, edits=None, base_ini="", mfee_base="a\nb\nc\n"):
    before = outdir.claim(out, side)
    for f in files:
        _write(out, f, side)
    if ini_lines:
        outdir.write_block(out, INI, base_ini, side, outdir.HEADERS[side] + ": test", ini_lines)
    if edits:
        outdir.write_edits(out, MFEE, mfee_base, side, edits)
    outdir.record(out, side, before)


def test_sides_keep_each_others_files():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "HPHP_Tool_Output"
        _run(out, "women", ["meshes/w1.nif", "meshes/shared/w2.tri"], ["extension = w"], {0: "A-women"})
        _run(out, "men", ["meshes/m1.nif", "HPHP Male.esp"], ["extension = m"], {2: None})
        assert (out / "meshes/w1.nif").is_file() and (out / "meshes/m1.nif").is_file()
        ini = (out / INI).read_bytes().decode("utf-8")
        assert "extension = w" in ini and "extension = m" in ini
        assert (out / MFEE).read_text(encoding="utf-8").splitlines() == ["A-women", "b"]
        w = set((out / outdir.MANIFESTS["women"]).read_text(encoding="utf-8").split())
        m = set((out / outdir.MANIFESTS["men"]).read_text(encoding="utf-8").split())
        assert not (w & m), w & m
        assert not any("morphs.ini" in x or "PPA.ini" in x for x in w | m)

        # women again, now writing fewer files: their old ones go, the men's stay
        _run(out, "women", ["meshes/w1.nif"], ["extension = w2"], {1: "B-women"})
        assert not (out / "meshes/shared/w2.tri").exists() and not (out / "meshes/shared").exists()
        assert (out / "meshes/m1.nif").is_file() and (out / "HPHP Male.esp").is_file()
        ini = (out / INI).read_bytes().decode("utf-8")
        assert "extension = w2" in ini and "extension = m" in ini and "extension = w\r" not in ini
        assert (out / MFEE).read_text(encoding="utf-8").splitlines() == ["a", "B-women"]

        # men again with no ini lines or edits: their block and edit go, the women's stay
        _run(out, "men", ["meshes/m1.nif"])
        ini = (out / INI).read_bytes().decode("utf-8")
        assert "extension = m" not in ini and "extension = w2" in ini
        assert (out / MFEE).read_text(encoding="utf-8").splitlines() == ["a", "B-women", "c"]
        assert not (out / "HPHP Male.esp").exists()

        # women with nothing: shared files that only they held are removed
        _run(out, "women", [])
        assert not (out / INI).exists() and not (out / MFEE).exists()
        assert (out / "meshes/m1.nif").is_file()


def test_load_order_lines_kept():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        _run(out, "men", [], ["extension = male"], base_ini="[Head]\r\nextension = mine\r\n")
        _run(out, "women", [], ["extension = w"], base_ini="[Head]\r\nextension = mine\r\n")
        text = (out / INI).read_bytes().decode("utf-8")
        assert text.startswith("[Head]\r\nextension = mine\r\n")
        assert text.index("extension = w") < text.index("extension = male")


def test_refuses_other_folders():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        _write(out, "something.esp")
        try:
            outdir.claim(out, "men")
        except outdir.NotOurFolder:
            pass
        else:
            raise AssertionError("a folder with other files must be refused")
        assert (out / "something.esp").is_file()


def test_old_womens_output_replaced_whole():
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        _write(out, outdir.MARKERS["women"], "1.x")
        _write(out, "meshes/old.nif")
        outdir.claim(out, "women")
        assert not (out / "meshes").exists()


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
