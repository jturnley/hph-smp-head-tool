# PyNifly (bundled)

This folder holds an unmodified copy of part of **PyNifly 28.3.0** by Bad Dog, which this tool uses to read and write NIF
files. It is laid out as in PyNifly's `io_scene_nifly` add-on folder:

- `pyn/`: PyNifly's Python package, copied from `io_scene_nifly\pyn` without changes.
- `NiflyDLL.dll`: PyNifly's native library, built by the PyNifly project from its own source and from
  [nifly](https://github.com/ousnius/nifly). Unchanged; SHA-256
  `78a21f1229676d625b09cb0f8b9be8b3a2f564aeb8109bffbac7f62a3157e9f1`.

PyNifly is licensed under the **GNU General Public License, version 3** (see `LICENSE`, the GPLv3 text). The complete
source, including the source of `NiflyDLL.dll`, is at https://github.com/BadDogSkyrim/PyNifly (release 28.3.0 under
Releases).

The tool loads this copy unless `--pynifly` points at another `io_scene_nifly` folder. To update it, copy `pyn\` and
`NiflyDLL.dll` from a newer PyNifly release over these files and update the version and checksum above.
