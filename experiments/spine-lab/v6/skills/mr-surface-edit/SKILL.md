---
name: mr-surface-edit
description: Produce controlled candidate meshes from an existing staged MRI surface when smoothing terraces or responding to repeated edge evidence. Use for reversible experimental edits.
---

# Propose a bounded MRI edit

Keep an untouched baseline. Use the V6 lab commands from the repository root. Inputs use LPS millimetres. Output folders are private. Each alternative needs a distinct identity.

- For terrace artefacts compare the two candidates from `fairing.py MODEL_NPZ OUT`. Review the clean prominence control and volume drift alongside the noisy cases. Lower roughness alone gives no reason to change a measured shape.
- For local position differences run `support_map.py BASE AXIAL_FIT MODEL_NPZ OUT`. Read its classes before interpreting any shift. A zero in a field with insufficient evidence does not mean exact alignment. Independent gradient positions can agree on the wrong boundary.
- For a staged V6 run use `propose.py OUT` once to generate paired and damped alternatives. It uses a shared deformation field. Check neighbouring structures even when only a disc supplied the observations. Preserve the frozen digest list before scoring.

Use the provided run script for the complete sequence. Never repair holes, join adjacent tissues or replace a rejected registration solely to improve a number. Use the candidate audit skill to interpret the blinded contrasts. Retain the baseline if observations do not distinguish the alternatives.
