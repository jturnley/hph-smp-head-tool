"""The package imports, the CLI parses its options, and English is the fallback."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hph_male_plus import cli, fit, i18n, morphs, plugin  # noqa: E402,F401


def test_cli_parses_options():
    a = cli.build_parser().parse_args(["--mo2", "X", "--profile", "P", "--out", "O", "--dry-run"])
    assert (a.mo2, a.profile, a.out, a.dry_run) == ("X", "P", "O", True)


def test_english_fallback():
    assert i18n.tr("Hello.") == "Hello."
    assert i18n.trn("{n} file", "{n} files", 1).format(n=1) == "1 file"


if __name__ == "__main__":          # runnable without pytest: python -I tests/test_scaffold.py
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f()
            print("ok", name)
