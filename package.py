"""Zip the built exe as an archive MO2 and Vortex install as a mod (the same layout PGPatcher uses):

  HPH SMP Head Tool/HPH SMP Head Tool.exe
  HPH SMP Head Tool/README.md
  HPH SMP Head Tool/CHANGELOG.md
  HPH SMP Head Tool/LICENSE                       <- GPLv3
  HPH SMP Head Tool/third_party/pynifly/...       <- PyNifly's licence and where its source is
  HPH_SMP_Head_Tool_YOU_CAN_DELETE_THIS_FILE.ini   <- a root file mod managers accept as valid mod data
"""
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hph_smp_tool import __version__

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "HPH SMP Head Tool"
EXE = os.path.join(HERE, "dist", NAME + ".exe")
MARKER = "HPH_SMP_Head_Tool_YOU_CAN_DELETE_THIS_FILE.ini"
MARKER_TEXT = ("; This dummy INI file exists so mod managers consider HPH SMP Head Tool a valid mod.\r\n"
               "; If you are installing it outside a mod manager, you can delete this file.\r\n")


def main():
    if not os.path.exists(EXE):
        sys.exit(f"build the exe first: {EXE} not found")
    out = os.path.join(HERE, "dist", f"{NAME} {__version__}.zip")
    if os.path.exists(out) and "--force" not in sys.argv:
        sys.exit(f"{out} already exists: bump __version__ for a new release, or pass --force to replace it")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(EXE, f"{NAME}/{NAME}.exe")
        z.write(os.path.join(HERE, "README.md"), f"{NAME}/README.md")
        z.write(os.path.join(HERE, "CHANGELOG.md"), f"{NAME}/CHANGELOG.md")
        z.write(os.path.join(HERE, "LICENSE"), f"{NAME}/LICENSE")
        for f in ("README.md", "LICENSE"):
            z.write(os.path.join(HERE, "third_party", "pynifly", f), f"{NAME}/third_party/pynifly/{f}")
        z.writestr(MARKER, MARKER_TEXT)
    print(f"packaged: {out}")


if __name__ == "__main__":
    main()
