"""What the game sees: loose files (MO2 virtual file system or a plain Data folder),
the active plugins in load order, and the BSAs those plugins load."""
import os
import re
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

BASE_MASTERS = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]


def norm(rel):
    """Canonical key for a Data-relative path: lower case, backslashes, no leading slash."""
    return rel.replace("/", "\\").strip("\\").lower()


BASE_ARCHIVES = ["Skyrim - Meshes0.bsa", "Skyrim - Meshes1.bsa"]


class GameFiles:
    def __init__(self, *, mo2=None, profile=None, data=None, exclude_mods=(), bsarch=None, base_archives=False):
        self.bsarch = bsarch
        self.base_archives = base_archives
        self._bsa_cache = {}
        if mo2:
            self._init_mo2(Path(mo2), profile, exclude_mods)
        elif data:
            self._init_data(Path(data))
        else:
            raise ValueError("give --mo2 or --data")
        self.bsas = self._find_bsas()

    # ------------------------------------------------------------------ setup
    def _init_mo2(self, mo2, profile, exclude_mods):
        ini = (mo2 / "ModOrganizer.ini").read_text(encoding="utf-8", errors="replace")

        def setting(key):
            m = re.search(rf"^{key}=(?:@ByteArray\()?(.*?)\)?\s*$", ini, re.M)
            return m.group(1).replace("\\\\", "\\") if m else None

        self.game_data = Path(setting("gamePath")) / "Data"
        profile = profile or setting("selected_profile") or "Default"
        base = Path(setting("base_directory") or mo2)
        mods_dir = Path((setting("mod_directory") or str(base / "mods")).replace("%BASE_DIR%", str(base)))
        overwrite = Path((setting("overwrite_directory") or str(base / "overwrite")).replace("%BASE_DIR%", str(base)))
        prof = Path((setting("profiles_directory") or str(base / "profiles")).replace("%BASE_DIR%", str(base))) / profile
        self.mods_dir = mods_dir
        excl = [e.lower() for e in exclude_mods]
        mods = []
        self.enabled_roots = [("<overwrite>", overwrite)]      # every enabled mod, exclusions or not
        for line in (prof / "modlist.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("+"):
                name = line[1:]
                self.enabled_roots.append((name, mods_dir / name))
                if not any(name.lower().startswith(e) for e in excl):
                    mods.append(name)
        # modlist.txt lists the highest priority first; overwrite beats every mod, the game folder loses to all.
        self.roots = [("<overwrite>", overwrite)] + [(m, mods_dir / m) for m in mods] + [("<game>", self.game_data)]
        self.plugins = self._load_order(prof / "plugins.txt", prof / "loadorder.txt")

    def _init_data(self, data):
        self.mods_dir = None
        self.game_data = data
        self.roots = [("<data>", data)]
        self.enabled_roots = self.roots
        appdata = Path(os.environ.get("LOCALAPPDATA", "")) / "Skyrim Special Edition"
        self.plugins = self._load_order(appdata / "plugins.txt", appdata / "loadorder.txt")

    def _load_order(self, plugins_txt, loadorder_txt):
        state = {}
        listed = []
        for line in plugins_txt.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            name = line.lstrip("*")
            state[name.lower()] = line.startswith("*")
            listed.append(name)
        ccc = self.game_data.parent / "Skyrim.ccc"
        implicit = BASE_MASTERS + (ccc.read_text().split() if ccc.exists() else [])
        if loadorder_txt.exists():
            order = [l.strip() for l in loadorder_txt.read_text(encoding="utf-8", errors="replace").splitlines()
                     if l.strip() and not l.startswith("#")]
        else:
            order = implicit + listed
        # A plugin not mentioned in plugins.txt at all is one the game loads implicitly.
        active = [p for p in order if state.get(p.lower(), p.lower() in {i.lower() for i in implicit})]
        return [(p, self.find_top(p)) for p in active if self.find_top(p)]

    # ------------------------------------------------------------------ loose files
    def find_top(self, name):
        """Winning file directly in Data (plugins, BSAs), via a per-root listing."""
        if not hasattr(self, "_top"):
            self._top = {}
            for _, root in reversed(self.roots):
                try:
                    for e in os.scandir(root):
                        if e.is_file():
                            self._top[e.name.lower()] = Path(e.path)
                except OSError:
                    pass
        return self._top.get(name.lower())

    def find(self, rel):
        """Absolute path of the winning loose file, or None."""
        if "\\" not in rel and "/" not in rel:
            return self.find_top(rel)
        for _, root in self.roots:
            p = root / rel
            if p.is_file():
                return p
        return None

    def generated_outputs(self, markers):
        """Enabled mods (or the Data folder) holding any of these marker files at their root."""
        marks = {m.lower() for m in markers}
        found = []
        for name, root in self.enabled_roots:
            try:
                if any(e.name.lower() in marks for e in os.scandir(root) if e.is_file()):
                    found.append(name)
            except OSError:
                pass
        return found

    def origin(self, path):
        for name, root in self.roots:
            try:
                Path(path).relative_to(root)
                return name
            except ValueError:
                pass
        return "?"

    def walk(self, reldir):
        """{normalised rel path: absolute path} of winning loose files under reldir."""
        out = {}
        for _, root in self.roots:
            base = root / reldir
            if not base.is_dir():
                continue
            for dirpath, _, files in os.walk(base):
                for f in files:
                    abs_ = Path(dirpath) / f
                    key = norm(str(abs_.relative_to(root)))
                    out.setdefault(key, abs_)
        return out

    # ------------------------------------------------------------------ archives
    def _find_bsas(self):
        """BSAs the game loads through plugins, in load order (later wins). With base_archives,
        the base game's own mesh archives come first (vanilla NPC heads and head meshes)."""
        out = []
        if self.base_archives:
            for name in BASE_ARCHIVES:
                p = self.find(name)
                if p:
                    out.append(p)
        for name, _ in self.plugins:
            stem = os.path.splitext(name)[0]
            for suffix in (".bsa", " - Textures.bsa"):
                p = self.find(stem + suffix)
                if p:
                    out.append(p)
        return out

    def bsa(self, path):
        if path not in self._bsa_cache:
            self._bsa_cache[path] = BSA(path)
        return self._bsa_cache[path]

    def walk_archives(self, reldir):
        """{normalised rel path: (bsa path, entry)} for files under reldir in loaded BSAs."""
        prefix = norm(reldir) + "\\"
        out = {}
        for p in self.bsas:
            for key, entry in self.bsa(p).files.items():
                if key.startswith(prefix):
                    out[key] = (p, entry)   # later archive wins
        return out

    def read_archived(self, bsa_path, key):
        return self.bsa(bsa_path).read(key, self.bsarch)


class BSA:
    """Minimal reader for Skyrim SE (v105) and LE (v104) BSA archives."""

    def __init__(self, path):
        self.path = Path(path)
        self.files = {}
        with open(path, "rb") as f:
            head = f.read(36)
            magic, ver, off, self.flags, nfolders, nfiles, _, _, _ = struct.unpack("<4sIIIIIIIH", head[:34])
            if magic != b"BSA\0" or ver not in (104, 105):
                return
            f.seek(off)
            rec = 24 if ver == 105 else 16
            counts = [struct.unpack_from("<I", f.read(rec), 8)[0] for _ in range(nfolders)]
            folders = []
            for c in counts:
                name = ""
                if self.flags & 1:
                    ln = f.read(1)[0]
                    name = f.read(ln).rstrip(b"\0").decode("cp1252", errors="replace")
                entries = [struct.unpack("<QII", f.read(16)) for _ in range(c)]
                folders.append((name, entries))
            names = f.read(sum(counts) * 256).split(b"\0") if self.flags & 2 else []
        i = 0
        for folder, entries in folders:
            for _, size, offset in entries:
                fname = names[i].decode("cp1252", errors="replace") if names else f"{i}"
                i += 1
                self.files[norm(folder + "\\" + fname)] = (offset, size)

    def read(self, key, bsarch=None):
        offset, size = self.files[key]
        compressed = bool(self.flags & 4) != bool(size & 0x40000000)
        size &= 0x3FFFFFFF
        with open(self.path, "rb") as f:
            f.seek(offset)
            if self.flags & 0x100:            # data is prefixed with its own file name
                ln = f.read(1)[0]
                f.seek(ln, 1)
                size -= 1 + ln
            data = f.read(size)
        if not compressed:
            return data
        try:
            import lz4.frame
            return lz4.frame.decompress(data[4:])
        except ImportError:
            if not bsarch:
                raise RuntimeError(f"{self.path.name} is compressed: pip install lz4, or pass --bsarch")
            return self._unpacked(bsarch).joinpath(key).read_bytes()

    def _unpacked(self, bsarch):
        """Fallback without lz4: unpack the whole archive once with BSArch."""
        if not hasattr(self, "_tmp"):
            self._tmp = Path(tempfile.mkdtemp(prefix="bsa_"))
            subprocess.run([str(bsarch), "unpack", str(self.path), str(self._tmp)], check=True,
                           stdout=subprocess.DEVNULL)
        return self._tmp

    def __del__(self):
        tmp = getattr(self, "_tmp", None)
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
