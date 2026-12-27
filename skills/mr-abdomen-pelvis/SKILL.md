---
name: mr-abdomen-pelvis
description: What holds only for an MR of the abdomen or the pelvis. The structure keys with those that hold up best, and what many series and breathing do. Use it when the chosen series is MR and the whole liver, spleen, a kidney or the urinary bladder lies inside the scan, or a person says that it is an abdominal or pelvic MRI.
license: Apache-2.0
---

# MR of the abdomen and pelvis

`kind-mr` says what thick slices leave open and which checks are missing, `part-abdomen-pelvis` how the organs lie, which names are uncertain and what to present. This skill adds what holds only for the two together.

## Which series

Such studies hold many series: several contrasts, several planes, sometimes the same block repeated in time. The rules choose one. The others are not used.

Breathing moves the organs between slices, and the software does not detect it. So the outline of a `liver` or a kidney can jump from slice to slice.

## What the software can label here

- First choices: `liver`, `spleen`, `kidney_left`, `kidney_right`, `aorta`.
- With more care: `pancreas`, `gallbladder`, `stomach`, `duodenum`, `small_bowel`, `colon`, `adrenal_gland_left`, `adrenal_gland_right`, `portal_vein_and_splenic_vein`, `inferior_vena_cava`, `iliac_artery_left`, `iliac_vena_left` and their right partners.
- Pelvis: `urinary_bladder`, `prostate`, `sacrum`, `hip_left`, `hip_right`, `femur_left`, `femur_right`, the gluteal muscles, `iliopsoas_left`, `iliopsoas_right`.
- `vertebrae` and `intervertebral_discs`. If a spine model ran as well, single levels; `mr-spine` explains the keys.

"First choices" and "with more care" are advice for your choice. They are not states. The report's `state` is what you tell the person.

## Often partial

Besides what every scan of the belly cuts: `lung_left`, `lung_right`, `vertebrae`, `spinal_cord`. In a coronal block the front and the back of organs can be cut.

## Never say

- That an organ is bright or dark, or holds fat, iron or fluid.
- That two series show a change.
