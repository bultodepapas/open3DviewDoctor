---
name: mr-joint
description: How to work on an MR of a knee, hip, shoulder or another joint. Use it when the chosen series is MR and a thigh or upper arm bone or a shoulder or hip bone was labelled without whole trunk organs, or a person says that it is a joint or limb MRI.
license: Apache-2.0
---

# MR of a joint

**The parts that joint MR is made for are not supported yet**: cartilage, menisci, ligaments and tendons. The software labels some of the large bones around a joint. Say this before a build if the person has told you the region.

> EN: The software can label some large bones here. It cannot label cartilage, menisci, ligaments or tendons yet.
>
> ES: El programa puede identificar aquí algunos huesos grandes. Todavía no puede identificar el cartílago, los meniscos, los ligamentos ni los tendones.

## What is supported

| Joint | Labelled | Not supported yet |
| --- | --- | --- |
| Hip | `femur_left`, `hip_left` and right partners, `sacrum`, the gluteal muscles, `iliopsoas_left` and its partner | Cartilage, the joint lip, tendons |
| Shoulder | `humerus_left`, `scapula_left`, `clavicula_left` and right partners | Cartilage, tendons, shoulder muscles |
| Knee | The lower end of the thigh bone | Kneecap, lower leg bones, menisci, ligaments, cartilage |
| Elbow | The lower end of the upper arm bone, if at all | Everything else |
| Wrist, hand, ankle, foot | Nothing | Everything |

A knee model is listed as a candidate in docs/research/01-segmentation-models.md with an unconfirmed licence, so it cannot be used. No date can be given.

## Build

Leave `task` out; `total_mr` runs for MR. If the region is a wrist, hand, ankle or foot, advise that nothing will be labelled. For a knee, that a single bone end may be the whole model. The person decides whether that is worth a run.

## What the images can support

Routine joint series have thick slices in three planes: tier `B`. The stack that is chosen measures well in its own plane only, and the planes are not combined yet. A 3D sequence can reach `A`.

The outer layer of bone gives almost no signal on MR. Its surface is inferred from the tissue beside it, so a bone from MR is less certain than the same bone from CT, at the same tier.

## Often partial

Every bone. A joint scan cuts them by design, with a flat face where the images end. Say it once, for all of them:

> EN: The flat face is where the images end. The body part itself goes on.
>
> ES: La cara plana indica dónde terminan las imágenes. Esa parte del cuerpo continúa.

## Present first

The bones of the joint, whole ones first, then larger ones. One or two structures are enough.

Views: `anterior` and the side of the joint. The joint surfaces themselves are not described by the model.

## Traps

- **The side of a single joint.** Only one side is in the scan, so there is no partner to compare with and no heart to check. The side in the name comes from the segmentation model alone. The warning `sides_from_labels_only` says so when the scan holds nothing to compare the sides with. Give it before you use the side, and say that a person must confirm the side on the images.
- **The gap between two bones** in the model is not the joint space. The cartilage in it was not labelled, so the gap only shows that nothing is drawn there. This is the sentence people most need to hear with a joint model.
- **Fewer checks than on CT.** Brightness is not checked on MR. `consistent` rests on less.
- **Weak bones.** Published results of this task are clearly lower for the shoulder blade than for the thigh bone (docs/research/01-segmentation-models.md).
- **`pieces`** describes the label and not the bone.

## Refuse or stop

If the person came for a meniscus, a ligament, a tendon or cartilage, say that the model does not contain it and that the images and the report do. Offer the bones as orientation only. Decline joint widths, angles and thickness.

## Never say

- A tear, a rupture, wear, arthritis, fluid, swelling, or that none is visible.
- That a structure is intact. The model does not hold it.
- That the gap between two bones is narrow, wide or normal.
- That the joint can be loaded, trained or operated on.
