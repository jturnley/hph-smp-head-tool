# HPH SMP Head Tool

Batch-upgrades the NPC heads in your load order that use **High Poly Head (HPH)**, for women and men.

**Women's heads**

| Mode | What it does |
|---|---|
| **SMP physics only** (`smp`) | Adds [Predator]'s HP_Head SMP physics (lips, cheeks, nose, throat) to HPH heads, and to HPH+ heads in `both` mode. |
| **High Poly Head+ only** (`hphp`) | Converts HPH heads to High Poly Head+ and carries each NPC's sculpt over. No physics. |
| **HPH+ with SMP physics** (`both`) | Converts to HPH+ and adds the SMP physics. |

**Men's heads**

There's no male High Poly Head+, so the tool builds one on your PC: it fits HPH+ onto High Poly Head's male head, and carries over HPH+'s expressions and HPH male's character-creation and race morphs. RaceMenu then offers it for male characters (`HPHP Male.esp`). It can also convert male NPC heads to it, vanilla male heads included, with or without SMP physics. See "Men's heads" below.

The tool reads everything through your load order (an MO2 profile or a plain Data folder). It never changes an existing file; everything it makes goes into one new mod, `HPHP_Tool_Output`, with a report of every head.

## Requirements

This tool contains **no files from the mods it builds on**. It reads them from your own install and stops with a link to the download page if one is missing. Please download them from the authors' pages linked here, and endorse them. The Setup page of the window shows which ones it found.

### Required

| Mod | Where to get it |
|---|---|
| **High Poly Head+** | https://www.nexusmods.com/skyrimspecialedition/mods/165964 |
| **High Poly Head SE 1.4** | https://drive.google.com/drive/folders/1V_jcYzwTiKnSv8Dbv-7Z0hh9SWbkn6Bi |
| RaceMenu | https://www.nexusmods.com/skyrimspecialedition/mods/19080 |

### For physics (optional, detected)

| Mod | Where to get it |
|---|---|
| **[Predator] High Poly Head SMP - Lips and Throat** | **LoversLab only (NSFW: adult content site):** https://www.loverslab.com/files/file/37160-high-poly-head-smp-lips-and-throat/. Its author permits no other download source, so don't re-upload it or anything made from it. |
| Faster HDT-SMP | https://www.nexusmods.com/skyrimspecialedition/mods/57339 |
| SMP Fixes (required by the SMP head) | **LoversLab (NSFW: adult content site):** https://www.loverslab.com/files/file/47329-smp-fixes/. **Or** GT Softbody, which includes the same files: https://www.nexusmods.com/skyrimspecialedition/mods/152103 |

Without [Predator]'s head, the physics options are off and everything else works: women's heads convert to HPH+ with High Poly Head's own female head as the reference, and men's heads convert without physics.

**DeepFit** (https://github.com/nicklo8382-sys/DeepFit) is detected too; see "DeepFit".

### Needed for HPH+ expressions

- Expressive Facegen Morphs SE: https://www.nexusmods.com/skyrimspecialedition/mods/35785
- Expressive Facial Animation - Female (and - Male, for men): https://www.nexusmods.com/skyrimspecialedition/mods/19181

### Tool requirements

- Nothing else for the exe. **PyNifly**, which reads and writes the meshes, comes with it (GPLv3, unmodified, in `third_party\pynifly`; see its README there). **PyNifly folder** under Advanced picks another copy.
- If you run from source instead of the exe: Python 3.11+ and `pip install -r requirements.txt` (numpy, scipy, lz4, PySide6-Essentials).

## Installing

Install the download like any other mod:

- **MO2:** install the archive and enable it. Then add `HPH SMP Head Tool\HPH SMP Head Tool.exe` from that mod's folder to MO2's executables, or just open the exe from the mod's folder. The app reads your MO2 setup directly either way.
- **Vortex:** install and deploy it. The exe ends up in `Skyrim Special Edition\Data\HPH SMP Head Tool\`.
- **Manually:** extract the `HPH SMP Head Tool` folder anywhere. You can delete `HPH_SMP_Head_Tool_YOU_CAN_DELETE_THIS_FILE.ini`; it's only there so mod managers accept the archive.

The mod contains only the app. It adds no files that the game loads. (The output it generates is a separate mod, which can include plugins.)

## Using the app

1. Run `HPH SMP Head Tool.exe`. If it's installed inside a portable MO2 instance or Skyrim's Data folder, the game setup is filled in for you.
2. **Setup:** choose Mod Organizer 2 (its folder and profile) or Vortex / a Data folder. The page lists what's installed and says if generated output has to be disabled first. Leave the output mod at its default, `<MO2>\mods\HPHP_Tool_Output`; with Vortex or a manual install, choose a folder and install it as a mod afterwards. Women's and men's heads both go into it.
3. **Women's heads** and **Men's heads:** choose what to do. Options that need a mod you don't have are greyed out, with the reason.
4. **Run:** check the summary and click **Start**. Try **Dry run** first to see what would change. The log shows each step as it starts and counts the heads as they're checked and converted, so you can see it's working. On a large load order a full run can take half an hour (see "How long a run takes").
5. In your mod manager, enable the output mod and place it **below** (so it wins over) every mod whose heads it replaces. Enable its plugins (`HPHP Male.esp`, and any `HPHP Female Heads - *.esp` and `HPHP Male Heads - *.esp`), and keep them last.

### PGPatcher users

Like PGPatcher does with DynDOLOD and TexGen output, this tool won't run while PGPatcher's output mod or its own earlier output is enabled, so heads are always built from the original meshes. It recognises PGPatcher's output by the files PGPatcher writes into it, and its own by the marker files it writes (or the name `HPHP_Tool_Output`, the names of the two output mods before 2.0.0, `HPH_SMP_Head_Output` and `HPH_Male_Plus_Output`, or your chosen output folder's name), whatever the mods are called. The order is:

1. Disable PGPatcher's output mod (e.g. `pg_output`) and this tool's output mod.
2. Run this tool.
3. Enable the output mod and PGPatcher's output mod again.
4. Run PGPatcher as usual so it patches the new heads.

Whenever you change NPC or head mods, do all four steps again.

Each run replaces what it made last time in the output folder: a women's run replaces the women's files and a men's run the men's, so running only one keeps the other's files. Each side lists its files in the folder (`hph_smp_tool_files.txt`, `hph_male_plus_files.txt`). Where both write the same file, a plugin's RaceMenu `morphs.ini` or a MuFacialExpressionExtended ini, each keeps its own lines in it. The tool refuses to write into a non-empty folder it didn't create.

**Upgrading from 1.x:** 1.x wrote women's heads to `HPH_SMP_Head_Output` (and the separate HPH Male Plus tool wrote `HPH_Male_Plus_Output`). Disable or remove those, then run the tool for women and men to fill `HPHP_Tool_Output`.

From the command line (the exe takes the same arguments and writes its log to `%TEMP%\hph_smp_tool.log`):

```bash
python gui.py both --mo2 "D:\SkyrimSE-MO2"
python gui.py men --mo2 "D:\SkyrimSE-MO2" --facegen --vanilla --smp
```

`python hph_smp_tool.py --help` and `python gui.py men --help` list every option. `python gui.py` opens the window.

### Building the exe

```bash
pip install -r requirements.txt pyinstaller
build_exe.bat
```

The result is `dist\HPH SMP Head Tool.exe` and the mod-manager zip `dist\HPH SMP Head Tool <version>.zip`, which includes the licences. PyNifly is bundled.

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

## How long a run takes

Both sides read every FaceGen head in your load order, then rebuild each head they convert: the sculpt is carried over vertex by vertex and the head is checked after writing. That last step takes most of the time, about a tenth of a second to a few tenths per head across all worker processes (**Worker processes** under Advanced; more is faster if you have the cores).

The men's side usually takes longer than the women's, but not because a man's head is slower: building the male HPH+ head takes only seconds. Most load orders simply have more male NPCs. On a load order with about 12,000 FaceGen files, the women's side converted about 3,600 heads in 10 minutes and the men's side about 6,400 in 15 minutes, nearly twice as many, mostly from **Include NPCs on the game's own male head**: there are many more vanilla men (guards, bandits, soldiers) than vanilla women.

## Men's heads

The male High Poly Head+ is built on your PC each run, from your own High Poly Head and High Poly Head+ installs: HPH female is registered onto HPH male (its eye openings fitted to HPH male's, so the lids hug the game's male eyes), kept symmetric left to right, and HPH+ follows it through its binding to HPH female, so the male head has HPH+'s 5,939-vertex mesh, with its UVs moved onto HPH male's layout so the male textures line up. Its expressions are HPH+'s own, turned and scaled to the male shape; its character-creation and race morphs (and SkinnyMorph) come from HPH male. The output mod (`HPHP_Tool_Output`, shared with the women's heads) holds the head, its TRIs and expression packs, `HPHP Male.esp` and its `morphs.ini`. RaceMenu then offers it for male characters of every race except Argonians and Khajiit.

- **Convert male NPC heads** (`--facegen`): every male NPC FaceGen head on HPH male's mesh is converted, sculpt carried over, and the HPH male head parts they use switch to the male HPH+ head. Head parts that share files switch together, and only when every head using them converts.
- **Include NPCs on the game's own male head** (`--vanilla`): converted too, and given the male HPH+ head part through small ESL-flagged override plugins, `HPHP Male Heads - <plugin>.esp`. Enable them all, after every other plugin.
- **Add SMP physics** (`--smp`, needs [Predator]'s head): [Predator]'s 13 lip, cheek, nose and throat bones, moved onto the male face, configured by their own `SKSE\Plugins\hdtSkinnedMeshConfigs\HPH Male Plus\HP_Head_Male.xml`, so the women's `HP_Head.xml` isn't changed. With DeepFit installed, it moves the mouth bones instead of physics.
- Children, female NPCs, NPCs that take their looks from a template and FaceGen files with no NPC record are left alone. Every head and what happened to it is in `hph_male_plus_facegen.csv` in the output.

## DeepFit

[DeepFit](https://github.com/nicklo8382-sys/DeepFit) moves the SMP head's lip, corner, throat and cheek bones itself during oral scenes, fitting them around the partner. SMP physics on the same bones overwrites what it sets, so the two fight. When DeepFit fits women's mouths too (`MalesOnly = 0` in its `DeepFit.ini`, "Women's heads too" in its menu), the tool's `HP_Head.xml` makes those 13 bones kinematic: they follow DeepFit instead of physics and still push what they touch. Nose Center keeps its physics.

- `--deepfit auto` (the default) does this when DeepFit's DLL is in your load order and `MalesOnly = 0`. With `MalesOnly = 1`, DeepFit leaves women's heads to their physics and nothing changes.
- `--deepfit on` always hands the bones over. `--deepfit off` never does.
- In the window: **DeepFit moves the mouth bones** on the Women's heads page, which also says whether DeepFit was found and fits women's mouths.
- The cheeks no longer jiggle outside scenes while DeepFit has them. If you turn DeepFit's women's setting off later, run the tool again.
- DeepFit ships its jaw, lip and throat morphs for women's HPH heads (`DF_HPH_Human_Female.tri`, through its MuFacialExpressionExtended file). They're built for HPH's vertices, so the tool carries them over to HPH+ for the head parts it switched, the same way as PPA's. Installed DeepFit (or any other mouth-morph mod) after your last run? `--morphs-only` updates the existing output's morph extensions without rebuilding any head, so PGPatcher's output can stay enabled.

## Vanilla heads (optional)

**Also convert vanilla female heads** (`--vanilla`, with `hphp` or `both`) converts NPCs that still use the game's own female head to HPH+. It covers the human, elf and orc races (vampire variants and Dremora included), and the base game's own NPCs as well as mod-added ones. Their sculpt, race shape (elf ears and so on) and FaceGen tint carry over. Brows, hairlines and hair near the scalp move with the skin under them; eyes and the mouth stay as they are, as they do on HPH heads.

Khajiit and Argonian heads and other custom heads can't be converted. Vanilla male heads are handled on the men's side (see "Men's heads").

Vanilla head parts (FemaleHeadNord and the rest) are shared by every NPC on the vanilla head and by the player, so they can't be switched by replacing files the way HPH head parts are. Instead the tool gives each converted NPC High Poly Head+'s own head part (`FemaleHead_HPHP` from `HPHP.esp`), through generated override plugins:

- One small ESL-flagged plugin, `HPHP Female Heads - <plugin>.esp`, for each plugin that holds a converted NPC's winning record. Each copies that winning record unchanged except for its head part list, so the NPC keeps whatever every other mod gave it.
- Before 2.0.0 these were named `HPHP Heads - <plugin>.esp`. If you still have plugins with that name, they come from an earlier run: disable them, or rename them to the new name (they hold only overrides, so the rename is safe).
- **Enable all of them and keep them at the end of your load order.** A plugin loading after them that edits the same NPCs would put the vanilla head part back and leave that NPC with mismatched expressions.
- They're generated patches like the FaceGen heads: run the tool again whenever you change NPC mods, and don't edit them by hand.

Skipped, with the reason in the report: child races, NPCs that take their looks from a template, FaceGen files with no NPC record behind them, heads whose head part isn't a vanilla-layout face, and old-format (`NiTriShape`) heads. Vanilla faces were painted for the vanilla mesh, so expect the same small texture misfits as on HPH heads converted to HPH+.

## COtR heads (SMP only)

In `smp` and `both` modes the tool also gives SMP physics to female heads on other head layouts, such as COtR (Redguarddiaspora's Refined series, 3,127 vertices) and COtR HQ (Karura's Ordinary People, 12,206 vertices). These heads keep their own mesh, UVs, textures and expression TRIs, and only gain the helper bones and weights. They are never converted to HPH+, because HPH+ has different UVs and their skins wouldn't line up.

- **How the weights are made.** The tool finds each such layout through the female face head parts in your plugins, and reads its base mesh from the head part's expression TRI. Each base vertex takes [Predator]'s weights at the closest point on the HPH head. The run log says how many such layouts it found. A layout whose fit to HPH is worse than 0.15 units (median) or 0.6 units (95th percentile) where the helper bones act is left alone, which is the case for the beast-race and child layouts.
- **Male heads are skipped.** [Predator]'s SMP head is female only, so its bones sit where a woman's lips and throat are.
- **Children are never included.** Child head parts don't define or join a layout, and child heads are skipped before anything else (see "What gets skipped").
- **Heads far from their layout's base are skipped,** more than 3 units where the bones act. This is a second safeguard against a head in another frame.
- The head shape names (`0HeadFemale`, `KWA_FemaleHead`, ...) are registered in `HP_Head.xml` like any other SMP head.
- `--no-cotr` turns this off.

## Lip physics

The tool keeps [Predator]'s lip physics as shipped, with one change: **the lips stop at the teeth.** The lips rest only a fraction of a unit in front of the teeth, so any inward travel lets them swing behind the teeth when the head jerks, which looks like a skull grin. The tool gives every lip a hard stop at its rest depth: lips still move outward, up, down and sideways, but never into the mouth. (The teeth can't be made a collision object instead: the inner lip touches them at rest, so physics would push the lips constantly.) With DeepFit moving the lips, none of this applies: physics doesn't move them at all.

Lip contact needs a collision config on the other mesh that doesn't exclude the `HighPolyHead` tag. PPA (Penetration Physics) and GT Softbody both work. After editing `HP_Head.xml` by hand, type `smp reset` in the console to reload it.

## Don't redistribute the output

The generated mods contain geometry, morphs and physics data derived from High Poly Head+, High Poly Head, the expression mods and [Predator]'s SMP head. Keep them for personal use. Share the tool, and let people generate their own output from their own downloads of these mods.

## Licence

The HPH SMP Head Tool's code is licensed under the **GNU General Public License, version 3** ([LICENSE](LICENSE)).
This covers the code only. The files it generates are derived from the mods it reads, and the rule above still
applies to them. The source is at https://github.com/jturnley/hph-smp-head-tool. PyNifly (`third_party\pynifly`) is
GPLv3 too; its README there says where its source is.

## Translations

Everything the window and the tool show goes through gettext, in two domains: `hph_smp_tool` (the window and the
women's heads) and `hph_male_plus` (the men's heads). `python -I pot_extract.py` rewrites both templates in `locale\`.
To contribute a translation, open a `.pot` in [Poedit](https://poedit.net/), save your language as
`locale\<language>\LC_MESSAGES\<domain>.po` (Poedit writes the `.mo` beside it), and open a pull request with the `.po`
files. Without a translation everything reads in English.
