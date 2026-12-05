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

The mod contains only the app. It adds no files that the game loads. (The output it generates is a separate mod; with vanilla heads converted, that output includes plugins.)

## Using the app

1. Run `HPH SMP Head Tool.exe`. If it's installed inside a portable MO2 instance or Skyrim's Data folder, the game setup is filled in for you.
2. Pick a mode.
3. Choose your MO2 folder (the one containing `ModOrganizer.ini`) and profile, or your Skyrim Data folder.
4. Leave the output folder at its default, `<MO2>\mods\HPH_SMP_Head_Output`. It's a generated output mod, like PGPatcher's, which MO2 picks up after a refresh. Vortex and manual installs: choose a folder, then install it as a mod.
5. Click **Run**. A full load order takes a few minutes. Try **Dry run** first to see what would change.
6. In MO2, refresh, enable the output mod, and place it **below** (so it wins over) every mod whose FaceGen heads it replaced. If you converted vanilla heads, also enable its `HPHP Heads - *.esp` plugins in the right pane and keep them last.

### PGPatcher users

Like PGPatcher does with DynDOLOD and TexGen output, this tool won't run while PGPatcher's output mod or its own earlier output mod is enabled, so heads are always built from the original meshes. It recognises PGPatcher's output by the files PGPatcher writes into it, and its own by the `hph_smp_tool.stamp` file it writes (or the name `HPH_SMP_Head_Output`, or your chosen output folder's name), whatever the mods are called. The order is:

1. Disable both PGPatcher's output mod (e.g. `pg_output`) and `HPH_SMP_Head_Output`.
2. Run this tool.
3. Enable `HPH_SMP_Head_Output` and PGPatcher's output mod again.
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

- **no HPH/HPH+ head**: vanilla or other head meshes. Left alone (see "Vanilla heads" to convert vanilla female heads).
- **child head / child NPC**: children's heads are never changed, in any mode or layout. A head counts as a child's when its NPC's race is flagged Child, or when any of its shapes is a head part named for children. Head parts children share with others are never switched to HPH+, so the adults sharing them get SMP only (`both`) or are skipped (`hphp`).
- **no active NPC record behind this FaceGen file**: nothing in the game uses the file, and its age can't be checked. Left alone; it doesn't stop shared head parts from converting.
- **layout N head: ...**: a COtR-style head that can't take SMP: a male head, or a head too far from its layout's base (see "COtR heads").
- **vanilla head: ...**: with `--vanilla`, a vanilla head that couldn't be converted, and why.
- **already has another SMP config**: the head already uses a different physics setup. Left alone.
- **head skinned to other bones**: the head uses custom bones. Left alone, in every mode, because neither the SMP weights nor the HPH+ rebuild would keep them.
- In `hphp` mode, a head that already has HP_Head SMP is converted with its physics kept rather than losing it.
- **SMP only: head part shared with ...**: see below.

**Shared head parts.** An NPC's head part model and TRI files are shared by every NPC using that head part, including the player at character creation. The tool therefore switches a head part to HPH+ only if *every* FaceGen head using it (and every head part sharing its files) converts cleanly. Otherwise those heads fall back to SMP-only (`both`) or are skipped (`hphp`).

**Extra morphs on switched head parts.** [Predator]'s SMP head uses MuFacialExpressionExtended to attach PPA's mouth morphs (`PPA_HPH.tri`) to the HPH head's expression TRI. Those morphs are built for HPH's vertices, so when a head part switches to HPH+, the tool carries them over to HPH+ (as `PPA_HPH_HPHP.tri`) and writes a copy of the `.ini` that points at it. Any other MuFacialExpressionExtended file that extends a switched head part is handled the same way.

**Player character.** If your character uses a head part that gets switched to HPH+, RaceMenu builds your head from HPH+ from then on. An existing RaceMenu sculpt made on HPH may not carry over cleanly.

## DeepFit

[DeepFit](https://github.com/nicklo8382-sys/DeepFit) moves the SMP head's lip, corner, throat and cheek bones itself during oral scenes, fitting them around the partner. SMP physics on the same bones overwrites what it sets, so the two fight. When DeepFit fits women's mouths too (`MalesOnly = 0` in its `DeepFit.ini`, "Women's heads too" in its menu), the tool's `HP_Head.xml` makes those 13 bones kinematic: they follow DeepFit instead of physics and still push what they touch. Nose Center keeps its physics. Contact lip physics (`--lip-tune`) isn't applied then, because DeepFit moves the lips.

- `--deepfit auto` (the default) does this when DeepFit's DLL is in your load order and `MalesOnly = 0`. With `MalesOnly = 1`, DeepFit leaves women's heads to their physics and nothing changes.
- `--deepfit on` always hands the bones over. `--deepfit off` never does.
- In the window: **DeepFit moves the SMP mouth**.
- The cheeks no longer jiggle outside scenes while DeepFit has them. If you turn DeepFit's women's setting off later, run the tool again.
- DeepFit ships its jaw, lip and throat morphs for women's HPH heads (`DF_HPH_Human_Female.tri`, through its MuFacialExpressionExtended file). They're built for HPH's vertices, so the tool carries them over to HPH+ for the head parts it switched, the same way as PPA's. Installed DeepFit (or any other mouth-morph mod) after your last run? `--morphs-only` updates the existing output's morph extensions without rebuilding any head, so PGPatcher's output can stay enabled.

## Vanilla heads (optional)

**Also convert vanilla female heads** (`--vanilla`, with `hphp` or `both`) converts NPCs that still use the game's own female head to HPH+. It covers the human, elf and orc races (vampire variants and Dremora included), and the base game's own NPCs as well as mod-added ones. Their sculpt, race shape (elf ears and so on) and FaceGen tint carry over. Brows, hairlines and hair near the scalp move with the skin under them; eyes and the mouth stay as they are, as they do on HPH heads.

Male heads, Khajiit and Argonian heads, and other custom heads can't be converted: High Poly Head+ and the SMP head exist only as a female human head.

Vanilla head parts (FemaleHeadNord and the rest) are shared by every NPC on the vanilla head and by the player, so they can't be switched by replacing files the way HPH head parts are. Instead the tool gives each converted NPC High Poly Head+'s own head part (`FemaleHead_HPHP` from `HPHP.esp`), through generated override plugins:

- One small ESL-flagged plugin, `HPHP Heads - <plugin>.esp`, for each plugin that holds a converted NPC's winning record. Each copies that winning record unchanged except for its head part list, so the NPC keeps whatever every other mod gave it.
- **Enable all of them and keep them at the end of your load order.** A plugin loading after them that edits the same NPCs would put the vanilla head part back and leave that NPC with mismatched expressions.
- They're generated patches like the FaceGen heads: run the tool again whenever you change NPC mods, and don't edit them by hand.

Skipped, with the reason in the report: child races, NPCs that take their looks from a template, FaceGen files with no NPC record behind them, heads whose head part isn't a vanilla-layout face, and old-format (`NiTriShape`) heads. Vanilla faces were painted for the vanilla mesh, so expect the same small texture misfits as on HPH heads converted to HPH+.

## COtR heads (SMP only)

In `smp` and `both` modes the tool also gives SMP physics to female heads on other head layouts, such as COtR (Redguarddiaspora's Refined series, 3,127 vertices) and COtR HQ (Karura's Ordinary People, 12,206 vertices). These heads keep their own mesh, UVs, textures and expression TRIs, and only gain the helper bones and weights. They are never converted to HPH+, because HPH+ has different UVs and their skins wouldn't line up.

- **How the weights are made.** The tool finds each such layout through the female face head parts in your plugins, and reads its base mesh from the head part's expression TRI. Each base vertex takes [Predator]'s weights at the closest point on the HPH head. The run log prints each layout's fit, the median and 95th-percentile gap to HPH where the helper bones act. A layout over 0.15 / 0.6 units is left alone, which is the case for the beast-race and child layouts.
- **Male heads are skipped.** [Predator]'s SMP head is female only, so its bones sit where a woman's lips and throat are.
- **Children are never included.** Child head parts don't define or join a layout, and child heads are skipped before anything else (see "What gets skipped").
- **Heads far from their layout's base are skipped,** more than 3 units where the bones act. This is a second safeguard against a head in another frame.
- The head shape names (`0HeadFemale`, `KWA_FemaleHead`, ...) are registered in `HP_Head.xml` like any other SMP head.
- `--no-cotr` turns this off.

## Lip physics

By default the tool keeps Predator's lip physics exactly as shipped. **Contact lip physics** (`--lip-tune`) is an experimental retune: Predator lets each lip move only about 0.1 units and rests the upper lip slightly open, and the retune gives the lips several times the travel and softer springs, with the upper and bottom lips resting slightly towards each other so they close onto whatever is in the mouth. Nose, cheeks and throat keep the original settings either way. The retune hasn't been tuned to satisfaction in game yet, so leave it off unless you want to experiment.

**The lips stop at the teeth**, with or without the retune. The lips rest only a fraction of a unit in front of the teeth, so any inward travel lets them swing behind the teeth when the head jerks, which looks like a skull grin. The tool gives every lip a hard stop at its rest depth: lips still move outward, up, down and sideways, but never into the mouth. (The teeth can't be made a collision object instead: the inner lip touches them at rest, so physics would push the lips constantly.) With DeepFit moving the lips, none of this applies: physics doesn't move them at all.

Lip contact needs a collision config on the other mesh that doesn't exclude the `HighPolyHead` tag. PPA (Penetration Physics) and GT Softbody both work. After editing `HP_Head.xml` by hand, type `smp reset` in the console to reload it.

## Don't redistribute the output

The generated mod contains geometry and physics data derived from High Poly Head+ and [Predator]'s SMP head. Keep it for personal use. Share the tool, and let people generate their own output from their own downloads of these mods.

## Licence

The HPH SMP Head Tool's code is licensed under the **GNU General Public License, version 3** ([LICENSE](LICENSE)).
This covers the code only. The files it generates are derived from the mods it reads, and the rule above still
applies to them.
