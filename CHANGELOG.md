# Changelog

## Unreleased

- **The tool's own output must be disabled too.** Besides PGPatcher's output, the tool now refuses to run while its earlier output mod is enabled (found by its stamp file, the name `HPH_SMP_Head_Output`, or the chosen output folder's name). The message names each enabled mod and says to disable both, run the tool, then enable both again and re-run PGPatcher. The app checks this at start too.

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
