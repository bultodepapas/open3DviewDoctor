---
name: ct-abdomen-pelvis
description: What holds only for a CT of the abdomen, the pelvis or both. The structure keys, and what the moment after contrast agent does. Use it when the chosen series is CT and a whole kidney or the urinary bladder lies inside the scan while the chest does not, or a person says that it is an abdominal or pelvic CT.
license: Apache-2.0
---

# CT of the abdomen and pelvis

`kind-ct` says what a CT can support, `part-abdomen-pelvis` how the organs lie, which names are uncertain and what to present. This skill adds what holds only for the two together.

## Which series

A study of the belly often holds the same region several times, at different moments after contrast agent. Use the one that the rules chose. Do not say which moment it shows.

## What the software can label here

- `liver`, `spleen`, `pancreas`, `gallbladder`, `stomach`, `duodenum`, `small_bowel`, `colon`.
- `kidney_left`, `kidney_right`, `adrenal_gland_left`, `adrenal_gland_right`, `urinary_bladder`, `prostate`.
- `aorta`, `inferior_vena_cava`, `portal_vein_and_splenic_vein`, `iliac_artery_left`, `iliac_vena_left` and their right partners.
- `sacrum`, `hip_left`, `hip_right`, vertebrae by level, `autochthon_left`, `iliopsoas_left`, the `gluteus_maximus_left` group and their right partners.

Solid organs and large bones hold up best.

## Levels of the vertebrae

A scan of the belly rarely shows the top of the spine, and often not the `sacrum` either. Then the level names rest on the model alone. Say "labelled as".

## Never say

- That an organ takes up contrast agent well, late or not at all.
- That gas or contents of the bowel mean something.
