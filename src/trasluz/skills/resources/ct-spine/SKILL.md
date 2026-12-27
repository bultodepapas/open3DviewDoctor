---
name: ct-spine
description: What holds only for a CT of the spine. Which structures the task labels, why the discs are missing, and which views and traps belong to this pair. Use it when the chosen series is CT and the images show the neck, chest or lower back part of the spine.
license: Apache-2.0
---

# CT of the spine

`kind-ct` says what a CT can support, `part-spine` how a spine is built and why every level name is an estimate. This skill adds what holds only for the two together.

## Before the build

Studies of the spine often hold reformatted series, computed from the original slices. The rules reject them with `reformat` and pick the original. If only reformats are present, the study is refused; ask whether the person has the complete set of files.

## What the software can label here

- Each vertebra by level: `vertebrae_C1` to `vertebrae_C7`, `vertebrae_T1` to `vertebrae_T12`, `vertebrae_L1` to `vertebrae_L5`, `vertebrae_S1`, and `sacrum`.
- `spinal_cord`, the back muscles `autochthon_left` and `autochthon_right`, `iliopsoas_left`, `iliopsoas_right`.
- Ribs one by one where they are in the field.

**No discs on CT.** They are labelled on MR only. The gap between two vertebrae in the model is empty because nothing was labelled there. Say this when someone looks for the discs. The canal is not a structure of its own on CT either.

## What holds up

The bodies of the vertebrae hold up best. The small joints between neighbours are finer than the grid of the segmentation model. In the neck the middle vertebrae are the weakest, and neighbours can merge (docs/research/01-segmentation-models.md).

## Often partial

A CT of the spine often uses a small field, so the sides are cut as well: the kidneys, the lungs, the muscles, the `aorta`.

## Views

`left` for the row, `anterior` and `posterior` next. Hide muscles and organs, and say so. `spinal_cord` lies inside the bones and does not show unless they are hidden. `render_context` with the vertebrae in `focus` keeps the ribs and `sacrum` as faint orientation.

## Traps

Screws and rods are common in the spine, and `kind-ct` says what metal does to a model. If the person mentions them, say it before you show the vertebrae.

## Never say

- That the gap between two vertebrae shows the height or the state of a disc.
- That a disc is missing in the person because the model shows none.
