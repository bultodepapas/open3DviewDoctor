---
name: ct-chest
description: What holds only for a CT of the chest. The structure keys, what slice thickness does to ribs, and what a whole heart is good for. Use it when the chosen series is CT and the whole heart or both upper lobes of the lungs lie inside the scan, or a person says that it is a chest CT.
license: Apache-2.0
---

# CT of the chest

`kind-ct` says what a CT can support, `part-chest` how the chest is built and what to present. This skill adds what holds only for the two together.

## What the images can support

CT of the chest with thin slices can reach tier `A`. Many series are stored with thicker slices; then the ceiling is `B`. That matters most here for the ribs, which run slanted through the slices, and for the thin parts of the shoulder blades.

## What the software can label here

- Lungs by lobe: `lung_upper_lobe_left`, `lung_lower_lobe_left`, `lung_upper_lobe_right`, `lung_middle_lobe_right`, `lung_lower_lobe_right`.
- `heart` as one piece, `atrial_appendage_left`, `aorta`, `superior_vena_cava`, `pulmonary_vein`, and the large vessels to the neck and arms: `brachiocephalic_trunk`, `common_carotid_artery_left`, `subclavian_artery_left`, `brachiocephalic_vein_left` and their right partners.
- `trachea`, `esophagus`, `thyroid_gland`.
- Ribs one by one (`rib_left_1` to `rib_right_12`), `sternum`, `costal_cartilages`, `scapula_left`, `clavicula_left` and their right partners, vertebrae by level.

Present the five lobes one by one, and hide `costal_cartilages` together with the ribs and `sternum` when you show the organs.

## Sides

With a whole `heart` the software checks its shape. If no limit about the sides is listed, that check raised nothing. If the check stops the study, there is no model, and a person must look at the orientation.

## Never say

- That a vessel or the heart holds calcium, or that it does not.
- That contrast agent reached a vessel or did not.
