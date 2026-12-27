---
name: part-abdomen-pelvis
description: The belly and the pelvis as a part of the body, whatever kind of image shows them. How the organs are arranged, what the software can label, why bowel names and shared borders are uncertain, and what a missing organ does not mean. Use it when the images show the liver, the kidneys, the bowel, the bladder or the pelvis.
license: Apache-2.0
---

# The belly and the pelvis

## How it is built

- **Upper belly.** The `liver` lies under the ribs with the `gallbladder` on its underside. On the opposite side lie the `stomach` and, behind it, the `spleen`. The `pancreas` lies across the spine behind the stomach, with its head in the bend of the `duodenum`.
- **At the back**, beside the spine, lie the two kidneys, each with a small `adrenal_gland_left` or `adrenal_gland_right` above it.
- **Bowel.** The `duodenum` leads from the stomach into the `small_bowel`, many loops in the middle. The `colon` runs around them like a frame and ends in the pelvis.
- **Vessels.** The `aorta` and the `inferior_vena_cava` run side by side in front of the spine. In the lower back the `aorta` divides into two arteries, one for each leg, and two veins join to form the `inferior_vena_cava`. The `portal_vein_and_splenic_vein` leads from bowel and spleen to the liver.
- **Pelvis.** The two hip bones and the `sacrum` form a ring. Inside it lie the `urinary_bladder`, the last part of the bowel and the reproductive organs.
- Muscles surround all of it: the long ones beside the spine, those that lead to the thigh, and those of the buttock.

The organs lie close together with thin layers of fat between them. People with little fat have organs that touch along wide faces.

## What the software can label

All organs, vessels and bones named above, on CT and on MR, each as one piece. The skill for the pair gives the keys and says which are sure.

Not supported yet, on any kind of image: the ureters, the arteries of single organs, the bile ducts, segments of the liver, zones of the prostate, the womb and the ovaries, the rectum as a part of its own, the pelvic floor, lymph nodes, the wall of the belly. Many scans of the pelvis are about one of these. Say so early if the part is already known.

## Hard parts

- **Shared borders.** Where two soft organs touch, the line between them is less sure than their free surfaces.
- **Bowel names.** The segmentation model is known to confuse `colon`, `small_bowel` and `duodenum` (docs/research/01-segmentation-models.md). A piece can carry the wrong name even in the state `consistent`. Say this whenever bowel is the subject.
- **Small organs.** The `pancreas`, the adrenal glands and the `gallbladder` are small, and their outlines are less sure than those of the `liver`, the `spleen` and the kidneys.
- **Thin vessels** break into pieces or lose volume with thick slices.
- **Breathing** moves the upper organs. The software does not detect it.

## What size and absence do not mean

- `stomach`, `urinary_bladder` and `gallbladder` have the size they had at the moment of the scan. Do not explain their volume.
- **A structure that is absent** was not labelled. People can live without a gallbladder or with one kidney, and the software can also miss one. Do not choose between these.
- **`prostate`** is the only reproductive organ that the software can label, and the label can be wrong. Never infer anything about the person from its presence or absence.

## Usually cut by the scan

The lower parts of the lungs, `heart`, the lowest ribs, `aorta`, `esophagus`, the long muscles of the back and both thigh bones. In a scan of the upper belly alone also `colon`, `small_bowel` and the hip bones.

## Sides

`liver` and `spleen` on their usual sides do not prove that the scan is not mirrored: the project measured this. A scan of the belly cuts the heart, so expect `sides_from_scanner_record` or `sides_unconfirmed`, and say it. A question about "the left kidney" always needs it.

## Present first

Belly: `liver`, `spleen`, both kidneys, `pancreas`, `aorta`. Pelvis: `urinary_bladder`, `sacrum`, both hip bones.

Views: `anterior` for the organs. `colon` and `small_bowel` cover much of what lies behind them, so hide them for a second picture and say so. `posterior` shows the kidneys next to the spine. `left` and `right` show the depth of the organs.

## Refuse or stop

Decline to compare two kidneys, two scans or two moments. Decline to say what lies inside an organ: the model draws outlines only.

## Never say

- Stones, cysts, masses, inflammation, fluid, hernias, a fatty or scarred liver, or that none is visible.
- That an organ is enlarged, small, normal or in the wrong place, or that it was removed.
- Anything that explains pain or a symptom, or that is about fertility or pregnancy.
