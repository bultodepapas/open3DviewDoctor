---
name: ct-bone-extremity
description: How to work on a CT of a shoulder, hip, arm or leg. Use it when the chosen series is CT and an upper arm or thigh bone was labelled without the organs of the trunk, or a person says that it is a limb or joint CT.
license: Apache-2.0
---

# CT of a limb or a large joint

CT shows bone very well. The software covers only a small part of the limbs, so the limit here is the software and not the scan. Say this early.

## What is supported

| Region | Labelled | Not supported yet |
| --- | --- | --- |
| Shoulder | `humerus_left`, `scapula_left`, `clavicula_left` and right partners | Cartilage, tendons, shoulder muscles |
| Hip | `femur_left`, `hip_left` and right partners, `sacrum`, the gluteal muscles, `iliopsoas_left` and its partner | Cartilage, the joint lip |
| Elbow | The lower end of the upper arm bone, if at all | Both forearm bones |
| Knee | The lower end of the thigh bone, if at all | Kneecap, both lower leg bones |
| Wrist, hand, ankle, foot | Nothing | Every bone |

The open segmentation tasks hold no classes for the missing bones. A model for them that allows commercial use is named in docs/research/01-segmentation-models.md and is not built in. No date can be given.

> EN: These bones may be in the images, but the software cannot label them yet.
>
> ES: Es posible que estos huesos estén en las imágenes, pero el programa todavía no puede identificarlos.

## Build

Leave `task` out; `total` runs for CT. If the person has told you that the region is a hand, wrist, foot, ankle, elbow or knee, tell them before the build what will be missing, and let them decide. A build can end as `complete` with no structures. That is a correct result.

## What the images can support

Tier `A` with small voxels, else `B`. The segmentation model works on a coarser grid of its own, so the surface does not reach the detail of the images. Thin edges of the shoulder blade may break up. Two bones that nearly touch in a joint may touch in the model.

## Often partial

Almost everything: a joint scan cuts the long bones by design. The cut is flat and lies where the images end. A shoulder scan also holds pieces of ribs and lung, and a hip scan pieces of the bladder and the bowel. Leave those out.

## Present first

The bones of the joint, largest first, with their partial mark. Then the muscles, for a hip.

Views: `anterior`, then `posterior` for a shoulder blade, then the side of the limb. If one bone covers the joint surface of another, hide it for a second order and say so.

## Traps

- **The side of a single limb.** When only one side is in the scan, there is no partner to compare with and no heart to check. The side in the name comes from the segmentation model alone. The warning `sides_from_labels_only` says so when the scan holds nothing to compare the sides with. Give it before you use the side, and say that a person must confirm the side on the images.
- **Position.** Arms can be raised and legs turned in the scanner. The model shows them as they lay.
- **Metal.** Screws, plates and artificial joints are not detected and not labelled, and they spoil the surfaces around them. If the person mentions metal, say so.
- **Pieces.** The reason `pieces` means that the label is in several parts. It says nothing about the bone. This is the easiest sentence to misread in this region, so always add that it describes the label.

## Refuse or stop

Decline lengths, angles, gaps, joint widths and implant sizes. Decline a mirrored copy of the other side as a stand-in for a missing part.

## Never say

- A fracture, a crack, a dislocation, arthritis, healing, or that none is visible.
- That a gap, a step or separate pieces in the model are gaps, steps or pieces of the bone.
- That the model can be used for a plate, a prosthesis, a cutting guide or a splint.
- That "the bone is fine" because the state is "consistent".
