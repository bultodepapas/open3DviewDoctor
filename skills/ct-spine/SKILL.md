---
name: ct-spine
description: How to work on a CT of the neck, chest or lower back part of the spine. Use it when the chosen series is CT with a coded body part of spine, or whole vertebrae lie inside the scan without the organs of the trunk, or a person says that it is a spine CT.
license: Apache-2.0
---

# CT of the spine

## Build

Leave `task` out; `total` runs for CT. Spine studies often hold reformatted series, computed from the original slices. The rules reject them with `reformat` and pick the original. If only reformats are present, the study is refused; ask whether the person has the complete set of files.

## What the images can support

Tier `A` with thin slices, else `B`. Vertebral bodies hold up best. The small joints between neighbouring vertebrae are finer than the grid of the segmentation model, so neighbours may touch in the model where the images show a gap. Do not describe the space between two bones.

## What the software can label here

- Each vertebra by level: `vertebrae_C1` to `vertebrae_C7`, `vertebrae_T1` to `vertebrae_T12`, `vertebrae_L1` to `vertebrae_L5`, `vertebrae_S1`, and `sacrum`.
- `spinal_cord`, the back muscles `autochthon_left` and `autochthon_right`, `iliopsoas_left`, `iliopsoas_right`.
- Ribs one by one where they are in the field.

Not supported yet on CT: the discs, the nerve roots, the ligaments, and the parts of a single vertebra. `intervertebral_discs` exists for MR only. The gap between two vertebrae in the model is empty because nothing was labelled there.

## Level names are estimates

This is the main point of this skill.

- The model gives each vertebra a name. When the scan shows neither the top of the neck nor the `sacrum`, nothing in it fixes the count.
- The check behind the reason `order` looks for skipped, doubled or swapped names in the row. It cannot notice a row that is shifted as a whole.
- Some people have one vertebra more or fewer than the names allow for. The software cannot tell this from a counting error.

So say "labelled as", in every sentence with a level:

> EN: The program gave this bone its level name automatically. The name is an estimate.
>
> ES: El programa asignó de forma automática el nombre del nivel a este hueso. El nombre es una estimación.

If a level in the model differs from one in a report that the person has, do not decide which is right. The report has priority.

## Often partial

The first and last vertebra, `spinal_cord`, `aorta`, all muscles, and every organ at the side of the field, such as the kidneys or the lungs. Spine scans often use a small field, so the sides are cut as well. Leave the organs out of the presentation.

## Present first

The whole vertebrae as one row, then `sacrum` if it is there, then `spinal_cord`.

Views: `left` for the row, `anterior` and `posterior` next. Hide muscles and organs, and say so. `spinal_cord` lies inside the bones and does not show unless they are hidden. For a studio job, `context` with the vertebrae in `focus` keeps the ribs and `sacrum` as faint orientation.

## Traps

- **Sides.** A spine scan has no whole heart. Expect `sides_from_scanner_record` or `sides_unconfirmed`, and say it when a side comes up.
- **Metal** such as screws disturbs the images around it. The software neither detects nor labels it, and the model may show bone where metal is. If the person mentions metal, say this.
- **The curve** in the model is the curve while lying in the scanner. Give no angles; no tool measures one.

## Refuse or stop

Decline measurements between vertebrae, canal widths, angles and comparisons of heights. None of them is in the report.

## Never say

- A fracture, a slipped vertebra, wear, narrowing, a hernia, scoliosis, or that none is visible.
- That a vertebra is lower, flatter or more tilted than its neighbours.
- That a gap or contact between two bones means something.
- That levels are certain enough for an injection, an operation or a plan.
