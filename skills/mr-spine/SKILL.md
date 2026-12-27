---
name: mr-spine
description: How to work on an MR of the neck, chest or lower back part of the spine, usually several series with thick slices. Use it when the chosen series is MR with a coded body part of spine, or vertebrae, discs or the spinal cord were labelled, or a person says that it is a spine MRI.
license: Apache-2.0
---

# MR of the spine

Routine spine MR is a set of flat series with thick slices, in two or three planes. It shows discs and the spinal cord, which CT does not separate well. As a 3D model it is coarse. Both are worth saying.

## Build

Leave `task` out; `total_mr` runs for MR. The rules prefer sagittal slices for a spine, so the chosen stack is usually sagittal. An axial series is often split into short groups tilted to each disc, and each group counts as a stack.

**One stack makes the model.** Other stacks may have the role `fusion`, which means that they share its coordinates. Combining them is planned and not built. Do not say that the planes were merged.

## What the images can support

Usually tier `B`. Outlines on each slice are measured. Between slices the shape is filled in. With sagittal slices this affects the left-right direction: the sides of a vertebra and its outer parts are the least certain, the front and back edges near the middle the most. A 3D sequence with small voxels can reach `A`; read `best_tier`, do not assume it.

> EN: The image slices are thick or far apart, so the shape between them was filled in.
>
> ES: Los cortes de la imagen son gruesos o están separados, así que la forma entre ellos se rellenó.

## What the software can label here

- `vertebrae`: **all vertebrae as one structure.** There are no level names on MR.
- `intervertebral_discs`: all discs as one structure.
- `spinal_cord`, `sacrum`.
- `autochthon_left`, `autochthon_right`, `iliopsoas_left`, `iliopsoas_right`, `aorta`, `inferior_vena_cava`.

Not supported yet: single levels, single discs, the nerve roots, the fluid around the cord, the ligaments and the small joints. Models for levels on MR are listed in docs/research/01-segmentation-models.md and are not built in.

> EN: On this kind of scan the software labels the bones as one group. It does not name single levels.
>
> ES: En este tipo de estudio el programa identifica los huesos como un solo grupo. No nombra niveles individuales.

If the person asks about a level such as one named in their report, say this and stop. Do not count along the model. Even where software names levels, the names are estimates when the scan holds no fixed end to count from.

## Often partial

Nearly everything, and that is what a regional scan does. `vertebrae`, `spinal_cord`, the muscles and the vessels continue above and below, and a thin sagittal block cuts the sides as well. `vertebrae` is marked partial as soon as one of them reaches the edge. So the state `check_with_care` with `scan_edge` on the main structures is the common case. Say it once for all of them, not as a list of warnings.

> EN: The flat face is where the images end. The body part itself goes on.
>
> ES: La cara plana indica dónde terminan las imágenes. Esa parte del cuerpo continúa.

## Present first

`vertebrae`, `intervertebral_discs`, `spinal_cord`, `sacrum`.

Views: `left` or `right` shows the row and matches the plane that was measured. `posterior` and `anterior` look along the coarse direction, so steps and flat areas there come from the slices. `spinal_cord` is hidden by the bones; hide `vertebrae` for a second picture and say so. For a studio job, `context` with `intervertebral_discs` and `spinal_cord` in `focus` works well.

## Traps

- **Fewer checks than on CT.** Brightness is not checked on MR (no fixed scale), and the order of levels cannot be checked (one label). The number of pieces is reported and not judged. `consistent` rests on less here. Say so to a clinician.
- **Sides.** No whole heart, so expect `sides_from_scanner_record` or `sides_unconfirmed`. Say it before you name a side, above all because sides matter to people with a spine MR.
- **Rounded or merged discs** can come from the slice thickness. Do not interpret their shape.
- **Volumes** of `vertebrae` and `intervertebral_discs` are sums over the part inside the scan. They describe no single bone or disc.

## Refuse or stop

Decline disc heights, canal widths, angles and any comparison of one disc with another. The report holds none of them, and a clinician view does not change that.

## Never say

- A hernia, a bulge, narrowing, a pinched nerve, wear, inflammation, or that none is visible.
- A level name of your own, or a guess at which level is which.
- That a disc is flat, dark, thin, dry or normal.
- Anything that links the model to pain, numbness or a treatment.
