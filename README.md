# HPH SMP Head Tool

Batch-upgrades the NPC FaceGen heads in your load order that use **High Poly Head (HPH)**:

| Mode | What it does |
|---|---|
| **SMP physics only** (`smp`) | Adds [Predator]'s HP_Head SMP physics (lips, cheeks, nose, throat) to HPH heads, and to HPH+ heads in `both` mode. |
| **High Poly Head+ only** (`hphp`) | Converts HPH heads to High Poly Head+ and carries each NPC's sculpt over. No physics. |
| **HPH+ with SMP physics** (`both`) | Converts to HPH+ and adds the SMP physics. |

The tool reads everything through your load order (an MO2 profile or a plain Data folder). It never changes an existing file; it writes a new mod folder plus a CSV report.

## Requirements

This tool contains **no files from either mod it builds on**. It reads them from your own install and stops with a link to the download page if either is missing. Please download them from the authors' pages linked here, and endorse them.

### Required mods (all modes)

| Mod | Where to get it |
|---|---|
| **[Predator] High Poly Head SMP - Lips and Throat** | **LoversLab only (NSFW: adult content site):** https://www.loverslab.com/files/file/37160-high-poly-head-smp-lips-and-throat/. Its author permits no other download source, so don't re-upload it or anything made from it. |
| **High Poly Head+** | https://www.nexusmods.com/skyrimspecialedition/mods/165964 |
| High Poly Head SE 1.4 | https://drive.google.com/drive/folders/1V_jcYzwTiKnSv8Dbv-7Z0hh9SWbkn6Bi |
| Faster HDT-SMP | https://www.nexusmods.com/skyrimspecialedition/mods/57339 |
| SMP Fixes (required by the SMP head) | **LoversLab (NSFW: adult content site):** https://www.loverslab.com/files/file/47329-smp-fixes/. **Or** GT Softbody, which includes the same files: https://www.nexusmods.com/skyrimspecialedition/mods/152103 |
| RaceMenu | https://www.nexusmods.com/skyrimspecialedition/mods/19080 |

Both the SMP head and HPH+ are required even in the single-purpose modes. The tool uses the SMP head's reference mesh to recognise HPH heads, and HPH+'s mesh to recognise HPH+ heads.

### Needed for HPH+ expressions (`hphp`, `both`)

- Expressive Facegen Morphs SE: https://www.nexusmods.com/skyrimspecialedition/mods/35785
- Expressive Facial Animation - Female: https://www.nexusmods.com/skyrimspecialedition/mods/19181

### Tool requirements

- **PyNifly** (https://github.com/BadDogSkyrim/PyNifly/releases) reads and writes the meshes. Blender itself isn't used. If PyNifly is installed as a Blender add-on, the tool finds it automatically in `%APPDATA%\Blender Foundation\Blender\<version>\scripts\addons` (or `extensions`). Without Blender, extract the PyNifly release zip and set **PyNifly folder** to the `io_scene_nifly` folder inside it.
- If you run from source instead of the exe: Python 3.11+ and `pip install -r requirements.txt` (numpy, scipy, lz4). Without lz4, pass `--bsarch path\to\BSArch.exe` to read compressed BSAs.

## Installing

Install the download like any other mod:

- **MO2:** install the archive and enable it. Then add `HPH SMP Head Tool\HPH SMP Head Tool.exe` from that mod's folder to MO2's executables, or just open the exe from the mod's folder. The app reads your MO2 setup directly either way.
- **Vortex:** install and deploy it. The exe ends up in `Skyrim Special Edition\Data\HPH SMP Head Tool\`.
- **Manually:** extract the `HPH SMP Head Tool` folder anywhere. You can delete `HPH_SMP_Head_Tool_YOU_CAN_DELETE_THIS_FILE.ini`; it's only there so mod managers accept the archive.

The mod contains only the app. It adds no files that the game loads.

## Using the app

1. Run `HPH SMP Head Tool.exe`. If it's installed inside a portable MO2 instance or Skyrim's Data folder, the game setup is filled in for you.
2. Pick a mode.
3. Choose your MO2 folder (the one containing `ModOrganizer.ini`) and profile, or your Skyrim Data folder.
4. Leave the output folder at its default, `<MO2>\mods\HPH_SMP_Head_Output`. It's a generated output mod, like PGPatcher's, which MO2 picks up after a refresh. Vortex and manual installs: choose a folder, then install it as a mod.
5. Click **Run**. A full load order takes a few minutes. Try **Dry run** first to see what would change.
6. In MO2, refresh, enable the output mod, and place it **below** (so it wins over) every mod whose FaceGen heads it replaced.

### PGPatcher users

Like PGPatcher does with DynDOLOD and TexGen output, this tool won't run while PGPatcher's output mod is enabled. It recognises that mod by the files PGPatcher writes into it, whatever the mod is called. The order is:

1. Disable PGPatcher's output mod (e.g. `pg_output`).
2. Run this tool.
3. Enable `HPH_SMP_Head_Output`.
4. Run PGPatcher as usual so it patches the new heads.

Whenever you change NPC or head mods, do all four steps again.

The output folder is replaced on every run. The tool refuses to write into a non-empty folder it didn't create.

From the command line:

```bash
python hph_smp_tool.py both --mo2 "D:\SkyrimSE-MO2"
```

Run `python hph_smp_tool.py --help` for every option. `python gui.py` opens the window.

### Building the exe

```bash
pip install -r requirements.txt pyinstaller
build_exe.bat
```

The result is `dist\HPH SMP Head Tool.exe`. PyNifly isn't bundled; the exe loads it from the user's Blender install at run time.

## What gets skipped, and why

Every FaceGen head is listed in `hph_smp_report.csv` with its action and a reason:

- **no HPH/HPH+ head**: vanilla or other head meshes. Left alone.
- **already has another SMP config**: the head already uses a different physics setup. Left alone.
- **head skinned to other bones**: the head uses custom bones. Left alone.
- **SMP only: head part shared with ...**: see below.

**Shared head parts.** An NPC's head part model and TRI files are shared by every NPC using that head part, including the player at character creation. The tool therefore switches a head part to HPH+ only if *every* FaceGen head using it (and every head part sharing its files) converts cleanly. Otherwise those heads fall back to SMP-only (`both`) or are skipped (`hphp`).

**Player character.** If your character uses a head part that gets switched to HPH+, RaceMenu builds your head from HPH+ from then on. An existing RaceMenu sculpt made on HPH may not carry over cleanly.

## Lip physics

By default the tool calms Predator's lip physics: lips rest at the sculpted shape, have a tighter range, and use stiffer, better-damped springs. Nose and cheeks keep the original settings. Untick **Calmer lip physics** (or pass `--no-lip-tune`) to keep Predator's values.

## Don't redistribute the output

The generated mod contains geometry and physics data derived from High Poly Head+ and [Predator]'s SMP head. Keep it for personal use. Share the tool, and let people generate their own output from their own downloads of these mods.
