---
name: ct-head-neck
description: How to work on a CT of the head, the face or the neck, including cone-beam CT. Use it when the chosen series is CT and the skull or the brain was labelled, or a person says that it is a head or neck CT.
license: Apache-2.0
---

# CT of the head and neck

The software supports this region in outline only, and head images need the most care with privacy. Be clear about both at the start.

## Build

Leave `task` out; `total` runs for CT. Older head series are often taken with a tilted gantry. The pipeline refuses them with `slice_step_along_normal`, because straightening them would mean computing new images. Report that as it is.

## What the images can support

Tier `A` with thin slices, else `B`. The thin bone around the eyes and nose is thinner than the voxels of most scans. It can show holes or vanish. The project measured on phantoms that a plate thinner than one voxel can disappear (docs/accuracy-and-verification.md). A hole in thin bone is therefore no statement about the bone.

Cone-beam CT has fine voxels and unreliable brightness values. The pipeline does not treat it differently from CT, so the reason `intensity` is to be expected there.

## What the software can label here

- `skull` as one piece, `brain` as one piece.
- `vertebrae_C1` to `vertebrae_C7`, `spinal_cord`.
- `thyroid_gland`, `trachea`, `esophagus`.
- `common_carotid_artery_left`, `common_carotid_artery_right`, `brachiocephalic_trunk`, `subclavian_artery_left` and its right partner, and the large veins at the base of the neck.

Not supported yet: the jaw and the teeth as separate parts, the sinuses, the eyes, the ears, the skin and the face, parts and vessels of the brain, the voice box, the salivary glands, muscles of the neck, lymph nodes. A dental scan therefore gives little or nothing. Say this before a build if the person has told you the region.

## Often partial

In a head scan: `vertebrae_C1`, `vertebrae_C2`, and `skull` when the scan does not reach its base or its top. In a neck scan: `skull`, `brain`, `clavicula_left`, `clavicula_right`, the upper ribs, the upper lobes of the lungs, `aorta`.

## Present first

Head: `skull`, then `brain`. Neck: the vertebrae as a row, `trachea`, `thyroid_gland`, both common carotid arteries.

Views: `left` or `right` and `anterior` for the skull. `brain` lies inside `skull`, so it shows only with `skull` hidden; say so. `superior` suits the brain. For the neck, `left` for the row of vertebrae and `anterior` for `trachea` and `thyroid_gland`.

## Privacy

A head can identify its owner. Nothing that shows a head leaves this machine: no picture, no video, no model file. The pipeline does not remove the face from the images yet. If someone wants to send or publish a picture that contains `skull`, tell them this, and offer the same region without it.

> EN: A picture of a head can identify the person, so it stays on this computer.
>
> ES: Una imagen de la cabeza puede identificar a la persona, así que se queda en este computador.

## Traps

- **Sides.** There is no heart here, so nothing in the anatomy can confirm left and right. Expect `sides_from_scanner_record` or `sides_unconfirmed`, and say it. A head looks much the same mirrored.
- **Neck levels.** The middle neck vertebrae are the weakest for the segmentation model, and neighbours can merge (docs/research/01-segmentation-models.md). Say "labelled as".
- **Metal** from dental work leaves streaks. The software does not detect metal. If the person mentions it, say that surfaces near it are not dependable and that the report will not mark them.

## Refuse or stop

Decline to compare the two halves of the head or the brain, and decline any question about the inside of the brain: `brain` is an outer outline.

## Never say

- Bleeding, stroke, swelling, a tumour, a fracture, sinus disease, or that none is visible.
- That a hole or a gap in the skull is a defect of the bone.
- That the face or skull is symmetric or asymmetric.
- That the model suits dental, surgical or implant planning.
