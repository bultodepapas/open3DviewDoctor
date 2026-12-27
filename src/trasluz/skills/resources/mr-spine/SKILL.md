---
name: mr-spine
description: What holds only for an MR of the spine. Which model labelled it and what the structure keys tell, what sagittal slices leave open, and which views fit. Use it when the chosen series is MR and the images show the neck, chest or lower back part of the spine, or vertebrae, discs or the spinal cord were labelled.
license: Apache-2.0
---

# MR of the spine

`kind-mr` says what thick slices leave open, `part-spine` how a spine is built and why every level name is an estimate. This skill adds what holds only for the two together.

Routine MR of the spine shows discs, the spinal cord and the fluid around it, which CT does not separate well. Between the slices the model is an estimate. Both are worth saying.

## What runs

`total_mr` runs. When it finds a spine and a spine model is installed, that one runs too and replaces the spine: each vertebra and each disc becomes a structure of its own. Nothing has to be asked for.

The rules prefer sagittal slices for a spine, so the chosen stack is usually sagittal. An axial series is often split into short groups tilted to each disc, and each group counts as a stack.

## What the software can label here

Look at the structure keys in `get_report`. There are three cases, and the keys tell which one it is.

| Keys you see | What ran | What there is |
| --- | --- | --- |
| `vertebrae_L4` and `intervertebral_disc_L4_L5` | The spine model | Each vertebra with its arch and processes, each disc from C2-C3 down, `sacrum`, `spinal_cord`, `spinal_canal` |
| `vertebrae_L4` and `intervertebral_discs` | The second choice | Each vertebra and `sacrum`; all discs as one structure |
| `vertebrae` | The general model alone | All vertebrae as one structure, all discs as one |

- `spinal_canal` is the space **around** the cord: fluid, nerve roots and the tissue between. The cord is cut out of it, so the two do not overlap. In the lower back, below the end of the cord, it is all there is.
- From the general model in every case: `autochthon_left`, `autochthon_right`, `iliopsoas_left`, `iliopsoas_right`, `aorta`, `inferior_vena_cava`.

In the first two cases the name of each vertebra, and of each single disc, says that the level is an estimate. In the third there are no level names. If the person asks about a level then, say that single levels were not named, and stop. Do not count along the model yourself.

## What sagittal slices leave open

The front and back edges of a vertebra near the middle are the most certain, its sides and outer parts the least. `left` and `right` show the row in the plane that was measured. `posterior` and `anterior` show mostly surface that was filled in.

## Often partial

Much of it. A thin sagittal block can cut the sides as well. When all vertebrae are one structure, it is marked partial as soon as one of them reaches the edge. So the state `check_with_care` with `scan_edge` on the main structures is the common case, and no reason to repeat a warning for each.

## Traps

- **The order of the levels** is checked when they have names. With `vertebrae` alone there is no row to check, so `consistent` rests on even less.
- **Rounded discs, thin or missing arches** can come from the slice thickness. Do not interpret their shape.
- **Volumes** cover the part inside the scan. Those of `vertebrae` and `intervertebral_discs` are sums and describe no single bone or disc.

## Never say

- That a disc is flat, dark, thin, dry or normal.
- That the canal has room or has none, or anything about a nerve.
- That the spine model confirmed the general model, or the reverse.
