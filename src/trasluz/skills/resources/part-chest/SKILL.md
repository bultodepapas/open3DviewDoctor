---
name: part-chest
description: The chest as a part of the body, whatever kind of image shows it. How ribs, lungs, heart and large vessels are arranged, what the software can label, why rib numbers and rib ends are uncertain, and which views show the organs. Use it when the images show the lungs, the heart or the rib cage.
license: Apache-2.0
---

# The chest

## How it is built

- **The cage.** Twelve pairs of ribs start at the twelve vertebrae of the chest and run slanted, down and forward. The upper seven pairs reach the `sternum` through a piece of cartilage each. The next three join the cartilage above them. The last two end free. Collarbones and shoulder blades lie on top of the cage.
- **The lungs** fill most of it. The right one has three lobes, the left one two. The lobes lie against each other along thin, slanted clefts.
- **Between the lungs** lie the `heart` with its four chambers, the large vessels, the `trachea`, which divides into one airway for each lung, and the `esophagus` behind it, in front of the spine.
- **The large vessels.** The `aorta` rises from the heart, bends over in an arch, gives off the arteries to the head and arms, and runs down along the spine. Large veins lead to the heart from above and from below.
- **The floor** is the dome of the breathing muscle. `liver`, `spleen` and `stomach` lie under it, so the lower lobes and the upper organs of the belly appear at the same height.

The numbers hold for most people. Some have a rib more or fewer.

## What the software can label

On CT and on MR: the lungs, the `heart` as one piece, the `aorta`, the `esophagus`, the spine, the shoulder blades and the collarbones. On CT only: the ribs one by one, the `sternum`, the cartilage of the ribs, the lobes of the lungs, the `trachea` and the other large vessels.

Not supported yet, on any kind of image: the chambers and walls of the heart, the heart's own arteries, the airways beyond the `trachea`, the vessels inside the lungs, the breast, lymph nodes. If asked, say that the software cannot label them yet.

## Thin and hard parts

- **Ribs** are thin, curved tubes that run slanted through the slices. With thick slices they come in pieces and lose volume. Their ends near the spine and at the cartilage are known weak points of the segmentation model (docs/research/01-segmentation-models.md).
- **The shoulder blades** have a flat part that is thin and can show holes.
- **The clefts between the lobes** are thin. Where two lobes meet, the border is less sure than at the outside of the lung.
- **The heart moves** during the scan. Its outline is a blend of moments.

## Rib numbers

They are the software's labels. The reason `order` on a rib means that its number may be wrong, and a wrong one often shifts its neighbours. Speak about the ribs as a row. Never count ribs yourself.

## Usually cut by the scan

`liver`, `spleen`, `stomach`, the kidneys, `colon`, `aorta`, `inferior_vena_cava`, `spinal_cord`, the upper arm bones, and the first and last vertebrae. This is what a scan of the chest does; it is not a fault. Present them as background or leave them out.

## Sides

This is the one part where a whole `heart` is often in the scan. Whether its shape confirms left and right depends on the kind of image: see the skill for that. If the heart is cut, expect a warning about the sides. If a check stops the study because of the sides, a person must look at the orientation. Do not suggest that the heart may lie on the other side.

## Present first

The lungs, `heart`, `aorta`, `trachea`, `sternum`, then the ribs as a group.

Views: `anterior` first. The ribs and `sternum` cover everything in front, so make a second order with them hidden, and say that they are hidden. `left` and `right` show the lungs from the side. `posterior` shows the shoulder blades and the spine.

## Traps

The surface of a lung is its outer outline. The model says nothing about the inside of the lung. Someone who had a chest scan most often wants to know exactly that, so say it early, right after the text about health if that is due:

> EN: The model shows the outside of the lungs. It says nothing about the inside.
>
> ES: El modelo muestra el exterior de los pulmones. No dice nada sobre el interior.

## Refuse or stop

Decline questions about the inside of the heart, its own arteries, the airways or the lung tissue: no structure holds them. Decline to compare the two lungs.

## Never say

- Anything about spots, nodules, shadows, fluid, scarring, emphysema or infection in the lungs, including that none is visible.
- That the heart is enlarged or normal, or that a vessel is wide, narrow or calcified.
- That the lungs look clear. The model has no information about what is inside them.
- That a gap in a rib of the model is a gap in the rib.
