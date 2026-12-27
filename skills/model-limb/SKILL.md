---
name: model-limb
description: How an agent models the bones of an arm or a leg on copies of the measured model. Shafts are easy, joint surfaces must keep their gap, thin plates must not vanish, and nothing may be added for bones the labels do not hold. Use it when you work on shapes of a shoulder, upper arm, elbow, hip, thigh or knee.
license: Apache-2.0
---

# Modelling the bones of an arm or a leg

`blender-modeller` and `model-eyes` hold the rules of the work. This skill adds what is particular to limbs: long simple shafts, joint ends where a pixel matters, and thin plates.

Nothing was measured on limbs with these tools, except that hip bones gained a little from a longer reach on public CT. Rely on the hold-out test and on your looks.

## Which bones you can have

`humerus_left`, `scapula_left`, `clavicula_left`, `femur_left`, `hip_left`, their right partners, and `sacrum`. No other bone of a limb has a label. No limb bone has a reference shape, so `fit_reference` and `complete` do not work here.

## Which way do the slices run

This decides what is open. Read it from the look at the series that the model was built from.

| Slices | Shaft | Joint |
| --- | --- | --- |
| Across the shaft (axial) | Round outlines, one under the other. Easy to fill | The top of a ball lies flat between two slices. Its height is uncertain |
| Along the shaft (sagittal, coronal), the usual case on MR | Front and back or the sides are seen; the other two flanks lie between slices | One pair of rims is seen well, the other lies between slices |

On a CT with small voxels nothing is open. Clean up and leave the shapes alone.

## The order of work

1. **Shafts.** Test `rebuild`, then `fair`. A shaft tolerates `smooth` with a `limit_px` of 0.5.
2. **Joint ends** belong to the same structure as the shaft, so they get the same steps. Choose the steps for the end and not for the shaft: what is harmless on a shaft can round a joint surface.
3. **Thin plates**: the flat part of a shoulder blade and the middle of the hip bone's wing. `remesh` removes walls thinner than its `size_mm`. Strong smoothing lets the two faces meet, and the reason `crosses_itself` or `removed` appears. Holes in a plate stay open.
4. **Muscles** only if the person asked.

## The joint

- **Look at a `slice` through the joint before the first step and after the last.** Two bones that are apart in the measured model must still be apart.
- If ball and socket already touch in the measured model, leave it. The labels hold no line between them, no operation separates two structures, and a gap that you make is a drawing. Say that they touch in the model because the gap is finer than its grid.
- The rim of a socket is sharp. `smooth` rounds it first. If `removed_new_px` is largest there, take the step back.
- To regain volume, `restore_volume` moves every surface outwards, also into the joint. Avoid it here. A smaller `reach` is the better answer to the reason `volume`.
- Never fill the gap, and never add cartilage, a rim or a tendon.

## Shafts that are cut

- `ghost` goes on past the first or the last slice only. With slices across the shaft, that is the direction of the shaft, and a straight continuation is a fair illustration of a shaft. Only on request.
- With slices along the shaft, the cut lies at the edge of the picture. No operation continues it.
- Do not put a `ghost` on a cut through a joint end or a plate. They do not go on straight.

## What must never be added

A bone that has no label: the forearm, the hand, the kneecap, the lower leg, the foot. Not with a script, not as an illustration, and not as a mirrored copy of the other side. If the person asks for the whole knee or elbow, say which bones the software cannot label yet.

Near metal the measured surface is not dependable. Smoothing hides that and does not help. If the person mentioned metal, leave that bone as it was measured.

## What to tell the person

Say which bones you changed and what the gain was, in the words of `gains`. Say that the gap in the joint was left as measured and is not the joint space.

## Never say

- That a bone is broken, healed, straight, bent or normal, or that a step or gap in the model is one in the bone.
- That a joint is worn, tight, wide or out of place.
- A length, an angle or a gap taken from your own version, or that it fits an implant, a plate or a guide.
