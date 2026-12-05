# Changelog

## 2.0.0

- **New window.** Rebuilt from scratch in Qt 6: Setup, Women's heads, Men's heads and Run pages, light or dark to match Windows, crisp at any display scaling. Settings from earlier versions carry over.
- **Men's heads.** The tool now builds a male High Poly Head+ on your PC from your High Poly Head and High Poly Head+ installs (offered for male characters in RaceMenu through `HPHP Male.esp`), and can convert male NPC heads to it, vanilla male heads included, with optional SMP physics. On the command line: `"HPH SMP Head Tool.exe" men --mo2 ... [--facegen] [--vanilla] [--smp]`.
- **The male head is symmetric.** High Poly Head's female and male UV layouts don't share a centre line (0.484 against 0.502), and the fit used to follow it, pulling the male HPH+ head about 0.4 units sideways: the ears sat at different heights, the eyes tilted, and one nostril was pushed into the nose and crumpled. Both sides now move alike, the neck seam keeps to its own side at the nape, and the head's UVs follow the male layout so the male textures still line up (a little better on the ears than before). Re-run the men's side to rebuild the male head and the NPC heads made from it.
- **The male head has male eyes and a male nose.** The male HPH+ head kept HPH+ female's eye openings: wider, with the outer corner raised, so the game's male eyes showed empty socket at the outer corners. The eyelids are now fitted to HPH male's openings (the game male head's: narrower, higher and level) and hug the male eyes as closely as HPH male's do. The nose also reached about 0.3 units short of HPH male's and spread too wide at the base; it now follows HPH male's nose, nostrils included.
- **One output mod, `HPHP_Tool_Output`,** for women's and men's heads. Each side replaces only its own files, so either can be re-run alone; where both change the same file (a plugin's `morphs.ini`, a MuFacialExpressionExtended ini), each keeps its own lines. A dry run no longer clears the output. The old `HPH_SMP_Head_Output` (and `HPH_Male_Plus_Output`, if you tried it) should be disabled or removed; the tool says so while they're enabled.
- **Progress you can follow.** Both sides now report each step as it starts and count the heads as they're checked and converted, then sum up the run in plain sentences and say how long it took. Internal details (file paths, fit numbers, timings per step) moved to the reports. Every message can be translated.
- **The women's override plugins are now `HPHP Female Heads - <plugin>.esp`**, matching the men's `HPHP Male Heads - <plugin>.esp`. Plugins from an earlier run named `HPHP Heads - <plugin>.esp` can be renamed or are replaced on the next run.
- **Removed:** the experimental contact lip physics (`--lip-tune`; the lips keep [Predator]'s physics and still stop at the teeth), and the BSArch option (`--bsarch`; the built-in archive reader handles every BSA).
- **Detection.** The Setup page shows which required and optional mods are installed. [Predator] High Poly Head SMP and DeepFit are detected: the physics options turn on only when [Predator]'s head is installed, and the DeepFit setting shows whether it fits women's mouths too.
- **[Predator] is now optional for HPH+ without physics.** Converting women's heads to HPH+ (`hphp`) uses High Poly Head's own female head as the reference when [Predator] isn't installed; heads that already have SMP physics are then left alone.
- **PyNifly is included** (GPLv3, unmodified, in `third_party/pynifly`); installing it in Blender is no longer needed. `--pynifly` still chooses another copy.
- **Licensed under the GNU GPL, version 3.**
- **The tool's own output must be disabled too.** Besides PGPatcher's output, the tool refuses to run while its earlier output is enabled (found by its marker files, its default name, the names of the 1.x output, or the chosen output folder's name). The window shows this on the Setup page.

## 1.4.0

- **The lips stop at the teeth.** Every lip bone gets a hard stop at its rest depth, so physics can no longer swing the lips behind the teeth when the head jerks (the "skull grin"). Lips still move outward, up, down and sideways. This applies to [Predator]'s own lip physics and to the contact retune (`--lip-tune`); with DeepFit moving the lips it changes nothing.
- Added this changelog; the release archive now includes it.

## 1.3.0

- **DeepFit support** (`--deepfit auto|on|off`, also in the window). When DeepFit is installed and fits women's mouths (`MalesOnly = 0`), the 13 lip, throat and cheek bones it moves are made kinematic in `HP_Head.xml`, so physics no longer fights it. Without DeepFit, or with `MalesOnly = 1`, the lips keep their physics.
- **DeepFit's mouth morphs on HPH+ heads.** DeepFit's jaw, lip and throat morphs for women's HPH heads (`DF_HPH_Human_Female.tri`, through MuFacialExpressionExtended) are carried over to HPH+ for the head parts the tool switches, like PPA's.
- **`--morphs-only`**: updates an existing output's morph extensions from the morph mods installed now, without rebuilding any head, so PGPatcher's output can stay enabled.
- Text is ready for translation (gettext).

## 1.2.0

- **Vanilla heads** (`--vanilla`, with `hphp` or `both`): NPCs on the game's own female head (human, elf and orc races, vampire variants and Dremora included) are converted to HPH+ through small ESL-flagged `HPHP Heads - <plugin>.esp` patches that copy each NPC's winning record and change only its head parts.

## 1.1.0

- **Lip physics kept as shipped by default.** 1.0.0 loosened [Predator]'s lips by default (several times the travel, softer springs); that is now the opt-in, experimental `--lip-tune`. The loosened lips could swing behind the teeth (fixed for good in 1.4.0).
- PPA's mouth morphs (`PPA_HPH.tri`, through MuFacialExpressionExtended) are carried over to HPH+ for switched head parts.
- In `hphp` mode, heads that already have HP_Head SMP keep their physics.
- Heads skinned to custom bones are left alone in every mode.

## 1.0.0

- First release: adds [Predator]'s HP_Head SMP physics and/or High Poly Head+ to NPC FaceGen heads, packaged as a mod-manager archive, with a check for enabled PGPatcher output.
