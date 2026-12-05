"""The head-part plugin and morphs.ini (Phase 4).

    python -I tests/test_plugin.py
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hph_male_plus import plugin  # noqa: E402

HPHP_ESP = Path(r"D:\SkyrimSE-MO2\mods\High poly head plus\HPHP.esp")    # read only, when installed


def test_plugin_round_trips():
    hp = plugin.HeadPart()
    data = plugin.build_plugin(hp)
    assert plugin.verify_plugin(data, hp) == []
    p = plugin.read_plugin(data)
    assert p["flags"] & plugin.ESL_FLAG and p["masters"] == ["Skyrim.esm"]
    (rec,) = p["records"]
    assert rec["sig"] == "HDPT" and rec["form_id"] == 0x01000800
    subs = dict(rec["subs"])
    assert subs["DATA"] == b"\x03" and subs["PNAM"] == struct.pack("<I", 1)
    assert subs["EDID"] == b"MaleHead_HPHP\0"


def test_verify_catches_a_wrong_record():
    hp = plugin.HeadPart()
    other = plugin.HeadPart(model=r"HPHP\head\femalehead.nif")
    codes = [c for c, _ in plugin.verify_plugin(plugin.build_plugin(other), hp)]
    assert codes == ["model"]
    assert plugin.verify_plugin(b"junk", hp)[0][0] == "parse"


def test_same_layout_as_hphp_esp():
    if not HPHP_ESP.is_file():
        print("  (HPHP.esp not installed; skipped)")
        return
    female = plugin.read_plugin(HPHP_ESP.read_bytes())["records"][0]
    male = plugin.read_plugin(plugin.build_plugin(plugin.HeadPart()))["records"][0]
    assert [s for s, _ in female["subs"]] == [s for s, _ in male["subs"]]
    assert dict(female["subs"])["RNAM"] == dict(male["subs"])["RNAM"]
    assert dict(female["subs"])["DATA"] == b"\x05"           # Playable | Female, so Male is 0x02


def test_morphs_ini_line():
    text = plugin.morphs_ini_text(r"HPHP\head\maleheadchargen.tri", [r"HPHP\malehead_cme.tri", r"HPHP\malehead_ece.tri"])
    lines = [ln for ln in text.splitlines() if ln and not ln.startswith("#")]
    assert lines == [r"extension = HPHP\head\maleheadchargen.tri, HPHP\malehead_cme.tri, HPHP\malehead_ece.tri"]
    assert plugin.morphs_ini_rel() == r"meshes\Actors\Character\facegenmorphs\HPHP Male.esp\morphs.ini"


if __name__ == "__main__":          # runnable without pytest
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
