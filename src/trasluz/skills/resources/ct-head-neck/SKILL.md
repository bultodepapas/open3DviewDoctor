---
name: ct-head-neck
description: What holds only for a CT of the head, the face or the neck, including cone-beam CT. The structure keys, tilted head series, and what dental work does. Use it when the chosen series is CT and the skull or the brain was labelled, or a person says that it is a head or neck CT.
license: Apache-2.0
---

# CT of the head and neck

`kind-ct` says what a CT can support, `part-head-neck` how head and neck are built, which bone is too thin, and the rule about privacy. This skill adds what holds only for the two together.

## Before the build

- **Tilted series.** Older CT of the head is often taken with a tilted gantry. The pipeline refuses it with `slice_step_along_normal`. Report that as it is.
- **Cone-beam CT**, as dentists use it, has fine voxels and unreliable brightness values. The pipeline does not treat it differently from CT, so the reason `intensity` is to be expected there. The teeth and the jaw are not labelled as parts, so the result is little or nothing. Say so before a build if the person has told you what kind of scan it is.

## What the software can label here

- `skull` as one piece, `brain` as one piece.
- `vertebrae_C1` to `vertebrae_C7`, `spinal_cord`.
- `thyroid_gland`, `trachea`, `esophagus`.
- `common_carotid_artery_left`, `common_carotid_artery_right`, `brachiocephalic_trunk`, `subclavian_artery_left` and its right partner, and the large veins at the base of the neck.

In the neck the middle vertebrae are the weakest for the segmentation model, and neighbours can merge (docs/research/01-segmentation-models.md).

## Traps

Dental work is the usual metal here. Its streaks cross the jaw, the mouth and the upper neck. `kind-ct` says what to tell the person.

## Never say

- That a rough or missing place near the teeth is a fault of the teeth or the bone.
- That the scan was tilted by mistake.
