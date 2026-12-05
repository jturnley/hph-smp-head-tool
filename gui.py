"""Entry point of the HPH SMP Head Tool (and of the packaged exe).

With no arguments it opens the window. With arguments it runs without one:
    HPH SMP Head Tool.exe both --mo2 ... --out ...      women's heads (smp | hphp | both), see hph_smp_tool.py
    HPH SMP Head Tool.exe men --mo2 ... [--facegen]     the male HPH+ head and men's NPC heads, see hph_male_plus
The exe has no console, so command-line output goes to hph_smp_tool.log in %TEMP%."""
import multiprocessing
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hph_smp_tool as tool  # noqa: E402

APP = "HPH SMP Head Tool"


def cli(argv):
    log = None
    if sys.stdout is None:
        log = open(Path(os.environ.get("TEMP", ".")) / "hph_smp_tool.log", "w", encoding="utf-8")
        sys.stdout = sys.stderr = log
    try:
        if argv[0] == "men":
            from hph_male_plus import cli as male
            return male.main(argv[1:])
        tool.main(argv)
        return 0
    except tool.ToolError as e:
        print(f"ERROR: {e}")
        return 1
    finally:
        if log:
            log.close()


def window():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from ui import theme
    from ui.window import Window

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    theme.apply(app)
    w = Window()
    w.show()
    return app.exec()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(cli(sys.argv[1:]) if len(sys.argv) > 1 else window())
