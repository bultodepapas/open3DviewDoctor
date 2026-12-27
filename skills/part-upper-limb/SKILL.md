---
name: part-upper-limb
description: The arm as a part of the body, from the shoulder to the fingers, whatever kind of image shows it. Which bones there are, which of them the software can label, what a scan of an arm usually cuts and why its side needs care. Use it when the images show a shoulder, an upper arm, an elbow, a forearm, a wrist or a hand.
license: Apache-2.0
---

# The arm, from shoulder to hand

## How it is built

| Region | Bones | Shape to expect |
| --- | --- | --- |
| Shoulder | Shoulder blade, collarbone, the head of the upper arm bone | A thin, flat triangle with a ridge and two hooks; an S-shaped rod; a ball on a shaft. The ball lies against a shallow socket on the blade and is much larger than it |
| Upper arm | One bone | A long shaft, a ball at the top, a wide flat end at the elbow |
| Elbow | The end of the upper arm bone and the heads of both forearm bones | A hinge. One forearm bone grips the upper arm bone from behind with a hook |
| Forearm | Two bones side by side | They lie parallel with the palm forward and cross when the hand is turned. The model shows them as the arm lay |
| Wrist | Eight small bones in two rows | Small and close together, with little room between them |
| Hand | Five bones in the palm, fourteen in the fingers and the thumb | Thin rods in a fan |

The numbers hold for most people. Small extra bones are common and say nothing by themselves.

## What the software can label

| Region | Labelled | Not supported yet |
| --- | --- | --- |
| Shoulder | `scapula_left`, `clavicula_left`, `humerus_left` and their right partners | Cartilage, tendons, the muscles of the shoulder |
| Upper arm | `humerus_left`, `humerus_right` | The muscles of the arm |
| Elbow | The lower end of the upper arm bone, if at all | Both forearm bones |
| Forearm, wrist, hand | Nothing | Every bone |

This holds for CT and MR alike. A scan of a forearm, a wrist or a hand can end as `complete` with no structures. That is a correct result. If you know the region, tell the person before the build what will be missing. `read-series` says when to ask first.

> EN: These bones may be in the images, but the software cannot label them yet.
>
> ES: Es posible que estos huesos estén en las imágenes, pero el programa todavía no puede identificarlos.

## Usually cut by the scan

Almost everything. A scan of a joint cuts the long bones by design. A shoulder scan also holds pieces of ribs and of a lung. Leave those out, and say the cut once for all bones.

## The side of a single arm

Only one arm is in most scans. Then there is no partner to compare with and no heart to check. The side in a name comes from the labels alone, and the warning `sides_from_labels_only` says so. Never take a side from the position of the arm, from a letter in a picture or from what the person calls it. Give the warning before you use the side, and say:

> EN: A person must check the side on the original images.
>
> ES: Una persona tiene que comprobar el lado en las imágenes originales.

## Position

An arm is scanned as it fits: raised over the head, at the side, bent or straight, palm up or down. Do not describe the position as a property of the arm, and do not compare a model with a textbook picture.

## Thin parts

The flat part of the shoulder blade is thin. It breaks up or shows holes when the voxels are large.

## The gap in a joint

The gap between two bones of the model is not the joint space. The cartilage in it was not labelled, so the gap only shows that nothing is drawn there. Say this with every joint.

## Pieces

The reason `pieces` describes the label. It says nothing about the bone. Always add that, because this is the easiest sentence to misread here.

## Present first

The bones of the joint that was scanned, largest first, each with its partial mark. Views: `anterior`, then `posterior` for a shoulder blade, then the side of the arm. If one bone covers the joint surface of another, hide it for a second view and say so.

## Refuse or stop

Decline lengths, angles, gaps in a joint and implant sizes. Decline a mirrored copy of the other arm as a stand-in for a missing part.

## Never say

- A fracture, a dislocation, a tear, wear, a loose piece, or that none is there.
- That a bone or a joint is normal, healed, short, bent or out of place, or fine because the state is "consistent".
- A side that no tool gave, or a side without its warning.
- Anything that links the model to pain, strength, movement or a treatment, or that it can be used for a plate, an implant, a cutting guide or a splint.
