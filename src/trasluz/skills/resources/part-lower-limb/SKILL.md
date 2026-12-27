---
name: part-lower-limb
description: The leg as a part of the body, from the hip to the toes, whatever kind of image shows it. Which bones there are, which of them the software can label, what a scan of a hip, knee or foot usually cuts and why the side of a single leg needs care. Use it when the images show a hip, a thigh, a knee, a lower leg, an ankle or a foot.
license: Apache-2.0
---

# The leg, from hip to foot

## How it is built

| Region | Bones | Shape to expect |
| --- | --- | --- |
| Hip | Hip bone and the head of the thigh bone | A ball that sits deep in a round socket. Only a thin gap lies between them. The hip bone is a wide, bent plate, thin in the middle of its wing and thick around the socket |
| Thigh | One bone | The longest bone of the body: a ball on a slanted neck, a slightly bowed shaft, two rounded ends side by side at the knee |
| Knee | The ends of the thigh bone and of the shin bone, and the kneecap | Two rounded ends on a nearly flat top. The kneecap lies in front, in a groove of the thigh bone. The calf bone does not take part in the joint |
| Lower leg | Two bones side by side | A thick shin bone at the inner side, a thin calf bone at the outer side |
| Ankle | The ends of both lower leg bones around the uppermost bone of the foot | A fork that grips a roller |
| Foot | Seven bones at the back, five in the middle, fourteen in the toes | An arch of blocks, then thin rods |

The numbers hold for most people. Small extra bones are common and say nothing by themselves.

## What the software can label

| Region | Labelled | Not supported yet |
| --- | --- | --- |
| Hip | `femur_left`, `hip_left` and their right partners, `sacrum`, the muscles of the buttock (`gluteus_maximus_left` and its group), `iliopsoas_left` and its partner | Cartilage, the rim of the socket, tendons |
| Thigh | `femur_left`, `femur_right` | The muscles of the thigh |
| Knee | The lower end of the thigh bone | Kneecap, both lower leg bones, menisci, ligaments, cartilage |
| Lower leg, ankle, foot | Nothing | Every bone |

This holds for CT and MR alike. For a knee, a single bone end may be the whole model:

> EN: Of the knee, the software can label only the lower end of the thigh bone.
>
> ES: De la rodilla, el programa solo puede identificar el extremo inferior del fémur.
 A scan of a lower leg, an ankle or a foot can end as `complete` with no structures. That is a correct result. If you know the region, tell the person before the build what will be missing. `read-series` says when to ask first.

> EN: These bones may be in the images, but the software cannot label them yet.
>
> ES: Es posible que estos huesos estén en las imágenes, pero el programa todavía no puede identificarlos.

## Usually cut by the scan

Almost everything. A scan of a joint cuts the long bones by design. A scan of a hip also holds pieces of the bladder and the bowel. Leave those out, and say the cut once for all bones.

## The side of a single leg

When only one leg is in the scan, there is no partner to compare with and no heart to check. The side in a name comes from the labels alone, and the warning `sides_from_labels_only` says so. A scan of both hips has partners, and the sides still need the warning that comes with the study. Never take a side from the position of the foot, from a letter in a picture or from what the person calls it. Give the warning before you use the side, and say:

> EN: A person must check the side on the original images.
>
> ES: Una persona tiene que comprobar el lado en las imágenes originales.

## Position

Legs are scanned lying down, often turned a little in or out, a knee often slightly bent. The model shows them without the load of standing. Do not describe the position as a property of the leg.

## The gap in a joint

The gap between two bones of the model is not the joint space. The cartilage in it was not labelled, so the gap only shows that nothing is drawn there. In a hip the gap is so thin that ball and socket may touch in the model. Both are the sentences that people with a joint scan most need to hear.

## Pieces

The reason `pieces` describes the label. It says nothing about the bone. Always add that, because this is the easiest sentence to misread here.

## Present first

The bones of the joint that was scanned, largest first, each with its partial mark. Then the muscles, for a hip.

Views: `anterior`, then `posterior` for a hip, then the side of the leg. The hip bone covers the ball of the thigh bone: hide it for a second view and say so.

## Refuse or stop

Decline lengths, angles, the axis of the leg, gaps in a joint and implant sizes. Decline a mirrored copy of the other leg as a stand-in for a missing part.

## Never say

- A fracture, a dislocation, a tear, wear, a loose piece, or that none is there.
- That a bone or a joint is normal, healed, short, bent or out of place, or fine because the state is "consistent".
- A side that no tool gave, or a side without its warning.
- That a leg can be loaded, trained or operated on, or that the model can be used for a plate, an implant, a cutting guide or a splint.
