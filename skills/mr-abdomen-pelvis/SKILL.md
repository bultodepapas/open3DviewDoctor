---
name: mr-abdomen-pelvis
description: How to work on an MR of the abdomen or the pelvis. Use it when the chosen series is MR and the whole liver, spleen, a kidney or the urinary bladder lies inside the scan, or a person says that it is an abdominal or pelvic MRI.
license: Apache-2.0
---

# MR of the abdomen and pelvis

## Build

Leave `task` out; `total_mr` runs for MR. Such studies hold many series: several contrasts, several planes, sometimes the same block repeated in time. The rules choose one. If `sequence` is absent, the rules could not name the contrast. Leave it unnamed.

Only the chosen stack is used. Series with the role `fusion` are not combined with it yet.

## What the images can support

Series with thick slices give tier `B`, and most are of that kind. A 3D sequence can have smaller voxels; read `best_tier`. Breathing moves the organs between slices, which the software does not detect. Images far from the middle of the scanner are distorted by some millimetres according to published studies (docs/research/03-reconstruction-methods-and-limits.md); this scan was not tested for it.

Published results for this task are weaker than for CT and depend on the contrast: large organs do well, small glands and veins clearly less so (docs/research/01-segmentation-models.md).

## What the software can label here

- Dependable first choices: `liver`, `spleen`, `kidney_left`, `kidney_right`, `aorta`.
- With more care: `pancreas`, `gallbladder`, `stomach`, `duodenum`, `small_bowel`, `colon`, `adrenal_gland_left`, `adrenal_gland_right`, `portal_vein_and_splenic_vein`, `inferior_vena_cava`, `iliac_artery_left`, `iliac_vena_left` and their right partners.
- Pelvis: `urinary_bladder`, `prostate`, `sacrum`, `hip_left`, `hip_right`, `femur_left`, `femur_right`, the gluteal muscles, `iliopsoas_left`, `iliopsoas_right`.
- `vertebrae` and `intervertebral_discs`, each as one structure without level names.

The words "dependable" and "with more care" are advice for your choice. They are not states. The report's `state` is what you tell the person.

Not supported yet: the womb and the ovaries, zones of the prostate, the bile ducts, the rectum as a part of its own, the pelvic floor, segments of the liver, lymph nodes. Say so if asked. Many pelvic scans are about one of these, so say it early if the person has told you the region.

## Often partial

`lung_left`, `lung_right`, `heart`, `aorta`, `vertebrae`, `spinal_cord`, the back muscles, `colon`, `small_bowel`, and in a pelvic scan both thigh bones. In coronal blocks the front and the back of organs can be cut.

## Present first

Abdomen: `liver`, `spleen`, both kidneys, `aorta`. Pelvis: `urinary_bladder`, `sacrum`, both hip bones.

Views: `anterior` first, with the bowel hidden if it covers the organs; say so. `posterior` for the kidneys. With thick axial slices, `anterior` and the side views show mostly surface that was filled in between slices. It looks smooth and is an estimate.

## Traps

- **Fewer checks than on CT.** Brightness is not checked on MR. `consistent` rests on less.
- **Sides.** The heart is cut or absent, so expect a limit about sides, and say it. If a whole heart is present and no limit is listed, do not present the sides as proven: the check on the heart was measured on CT only. `liver` and `spleen` on their usual sides prove nothing about mirroring.
- **Bowel names** are weak, as on CT.
- **`prostate`** can be a wrong label. Infer nothing about the person from it.
- **Filling** sets the size of `urinary_bladder`, `stomach` and `gallbladder` on that day.

## Refuse or stop

Decline to compare series, moments or sides, and decline to speak about brightness: the model holds outlines and no signal.

## Never say

- Cysts, stones, masses, fatty or scarred liver, inflammation, or that none is visible.
- That contrast "lit up" something, or that an organ is bright or dark.
- That an organ is enlarged, small or normal.
- Anything about fertility, pregnancy or the cause of a symptom.
