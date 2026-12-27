---
name: ct-abdomen-pelvis
description: How to work on a CT of the abdomen, the pelvis or both. Use it when the chosen series is CT and a whole kidney or the urinary bladder lies inside the scan while the chest does not, or a person says that it is an abdominal or pelvic CT.
license: Apache-2.0
---

# CT of the abdomen and pelvis

## Build

Leave `task` out; `total` runs for CT. If a study holds several CT stacks, use the one the rules chose. They may be the same region at different moments after contrast. The tools do not say which moment a stack shows, so do not guess it.

## What the images can support

Tier `A` with thin slices, else `B`. Solid organs and large bones hold up best. Soft organs that touch each other are separated by small differences in brightness, so their shared borders are less certain than their free surfaces, and more so without contrast. The tier does not express this. Say it in general terms when someone asks how exact a border is.

## What the software can label here

- `liver`, `spleen`, `pancreas`, `gallbladder`, `stomach`, `duodenum`, `small_bowel`, `colon`.
- `kidney_left`, `kidney_right`, `adrenal_gland_left`, `adrenal_gland_right`, `urinary_bladder`, `prostate`.
- `aorta`, `inferior_vena_cava`, `portal_vein_and_splenic_vein`, `iliac_artery_left`, `iliac_vena_left` and their right partners.
- `sacrum`, `hip_left`, `hip_right`, vertebrae by level, `autochthon_left`, `iliopsoas_left`, the `gluteus_maximus_left` group and their right partners.

Not supported yet: the ureters, the arteries of single organs, segments of the liver, the womb and the ovaries, lymph nodes, the abdominal wall. Say so if asked.

## Often partial

The lower lobes of the lungs, `heart`, the lowest ribs, `aorta`, `esophagus`, `autochthon_left`, `autochthon_right`, `femur_left`, `femur_right`. In a scan of the upper abdomen alone also `colon`, `small_bowel` and the hip bones.

## Present first

`liver`, `spleen`, both kidneys, `pancreas`, `aorta`. For the pelvis: `urinary_bladder`, `sacrum`, both hip bones.

Views: `anterior` for the organs. `colon` and `small_bowel` cover much of what lies behind them, so hide them for a second picture and say so. `posterior` shows the kidneys next to the spine. `left` and `right` show the curve of the spine and the depth of the organs.

## Traps

- **Bowel.** The segmentation model is known to confuse `colon`, `small_bowel` and `duodenum` (docs/research/01-segmentation-models.md). A bowel piece can carry the wrong name even in the state `consistent`. Say this whenever bowel is the subject.
- **Filling.** `stomach`, `urinary_bladder` and `gallbladder` have the size they had at the moment of the scan. Do not explain their volume.
- **Sides.** `liver` and `spleen` on their usual sides do not prove that the scan is not mirrored: the project measured this. Abdominal scans cut the heart, so expect `sides_from_scanner_record` or `sides_unconfirmed`, and say it.
- **`prostate`** is the only reproductive organ the software can label. A label can be wrong. Never infer anything about the person from its presence or absence.
- **A structure that is absent** was not labelled. People can live without a gallbladder or with one kidney, and the software can also miss one. Do not choose between these.
- **Level names** of vertebrae rest on the model alone when neither end of the spine is in the scan. Say "labelled as".

## Refuse or stop

Decline to compare two kidneys, two scans or two moments. Decline to say what lies inside an organ: the model draws outlines only.

## Never say

- Stones, cysts, masses, inflammation, fluid, hernias, or that none is visible.
- That an organ is enlarged, fatty, normal or in the wrong place.
- Anything that explains pain or a symptom.
- That an organ was removed.
