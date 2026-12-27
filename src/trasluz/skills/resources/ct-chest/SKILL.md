---
name: ct-chest
description: How to work on a CT of the chest. Use it when the chosen series is CT and the whole heart or both upper lobes of the lungs lie inside the scan, or a person says that it is a chest CT.
license: Apache-2.0
---

# CT of the chest

## Build

Leave `task` out; `total` runs for CT. Contrast makes no difference to the call. The tools do not say whether contrast was used, so do not mention it unless the person does.

## What the images can support

Tier `A` needs every voxel side within the project's limit, which thin-slice chest CT can meet. Many chest series are stored with thicker slices; then the ceiling is `B` and the shape between slices is filled in. That matters most here for ribs, which run slanted through the slices, and for the thin parts of the shoulder blades.

The model runs on its own coarser grid, so tier `A` is about the images and is no promise of fine detail.

## What the software can label here

- Lungs by lobe: `lung_upper_lobe_left`, `lung_lower_lobe_left`, `lung_upper_lobe_right`, `lung_middle_lobe_right`, `lung_lower_lobe_right`.
- `heart` as one piece, `atrial_appendage_left`, `aorta`, `superior_vena_cava`, `pulmonary_vein` and the large vessels to the neck and arms.
- `trachea`, `esophagus`, `thyroid_gland`.
- Ribs one by one (`rib_left_1` to `rib_right_12`), `sternum`, `costal_cartilages`, `scapula_left`, `clavicula_left` and their right partners, vertebrae by level.

Not supported yet: chambers and walls of the heart, its own arteries, the airways beyond `trachea`, vessels inside the lungs, the breast, lymph nodes. If asked, say that the software cannot label them yet.

## Often partial

`liver`, `spleen`, `stomach`, the kidneys, `colon`, `aorta`, `inferior_vena_cava`, `spinal_cord`, the upper arm bones and the first and last vertebrae. This is what a chest scan does; it is not a fault. Present them as background or leave them out.

## Present first

The five lobes, `heart`, `aorta`, `trachea`, `sternum`, then the ribs as a group.

Views: `anterior` first. The ribs and `sternum` cover everything in front, so order a second picture with them hidden, and say that they are hidden. `left` and `right` show the lobes. `posterior` shows the shoulder blades and the spine.

## Traps

- **Sides.** With a whole `heart` the software can check its shape, the one check that exposed mirrored scans in the project's measurements (docs/accuracy-and-verification.md). If the heart is cut, the limit `sides_from_scanner_record` or `sides_unconfirmed` appears. Say it.
- **Rib numbers** are the software's labels. The reason `order` on a rib means that its number may be wrong. Never count ribs yourself. Rib ends near the spine and at the cartilage are known weak points of the segmentation model (docs/research/01-segmentation-models.md).
- **Breathing and heartbeat** blur edges. The software does not detect that. Do not offer it as the explanation of a rough surface; say that the reason is not known.
- **Lung surfaces** are the outer outline of a lobe. The model says nothing about the inside of the lung.

## Refuse or stop

If gate 2 stops the study, a person must check the orientation. Do not suggest that the heart may lie on the other side. If someone wants the heart's inside, the coronary arteries or the airways, decline: no class exists.

## Never say

- Anything about spots, nodules, shadows, fluid, scarring, emphysema or infection in the lungs, including that none is visible.
- That the heart is enlarged or normal, or that a vessel is wide, narrow or calcified.
- That the lungs look clear. The model has no information about what is inside them.
