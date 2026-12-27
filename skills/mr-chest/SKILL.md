---
name: mr-chest
description: What holds only for an MR of the chest. The few structures that the task labels there, that ribs and breastbone are missing, and that a whole heart confirms no side on MR. Use it when the chosen series is MR and the whole heart lies inside the scan, or a person says that it is a chest or heart MRI.
license: Apache-2.0
---

# MR of the chest

`kind-mr` says what thick slices leave open, `part-chest` how the chest is built. This skill adds what holds only for the two together.

Many are made for the heart or the vessels. The software labels the `heart` as one piece and nothing inside it. Tell the person before a build.

## What the software can label here

- `heart`, `aorta`, `inferior_vena_cava`, `esophagus`.
- `lung_left`, `lung_right`, each as one piece, without lobes.
- `scapula_left`, `clavicula_left`, `humerus_left` and their right partners, `vertebrae`, `intervertebral_discs`, `spinal_cord`.

There are no ribs, no breastbone and no airway in this model, because the task for MR has no such labels. An empty place there means nothing about the person.

## What the images can support

Series of the heart are often tilted to its own axis and hold few slices. Each direction is a stack of its own, and one stack makes the model. Series that show the heart moving repeat the same few slices. They are not a volume.

## Sides

A whole `heart` does **not** settle left and right on MR: the check on its shape was measured on CT only. Do not use the position of the heart as an argument.

## Present first

`heart`, `aorta`, then the lungs. Views: `anterior`, then `left`.

## Never say

- That the heart is enlarged, thick, weak or normal, or how well it pumps.
- That a vessel is wide, narrow or torn, or that none of this is visible.
- That a rib or the breastbone is missing in the person.
