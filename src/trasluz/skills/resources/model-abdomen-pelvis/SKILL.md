---
name: model-abdomen-pelvis
description: How an agent models organs of the belly and pelvis on copies of the measured model. Which organs gain from another way of filling the gaps and which do not, why touching organs are filled alike, and how to treat vessels and bowel. Use it when you work on the shapes of organs, vessels or bowel of the belly or pelvis.
license: Apache-2.0
---

# Modelling the belly and the pelvis

`blender-modeller` and `model-eyes` hold the rules of the work. This skill adds what is particular here: soft organs whose edges are weak where they touch, and thin vessels. This is the part of the body on which the tools were tested most, so it is known where the work pays.

## Where the work pays

From tests on public CT with a known shape and slices far apart (`experiments/agent-modeller/README.md`, `experiments/thick-slice/README.md`):

| Structure | What another way of filling did | So |
| --- | --- | --- |
| `liver` | The clearest gain, small | Test it first. `reach` 1 is the one to try, 2 only with many slices |
| `spleen`, `stomach`, `colon` | Gained from a longer reach, which the pipeline now chooses by itself | Test once. Expect nothing more |
| `kidney_left`, `kidney_right`, `duodenum` | Nothing | Leave them |
| `pancreas`, `gallbladder`, `esophagus` | Next to nothing, in either direction | Leave them |
| `aorta`, `inferior_vena_cava`, iliac vessels | Nothing in the shape | `fair` for the terraces |

These are results on other scans. They tell you where to start, not what this scan will give. The hold-out test decides.

If nothing wins, hand in nothing or only cleaned terraces, and say so. That is the usual honest result.

## Organs that touch

- `liver`, `stomach`, `pancreas`, `duodenum`, the kidneys and the `spleen` lie against each other. Two neighbours that are filled in different ways can open a gap or grow into each other. If you change one, look at one `slice` where it meets its neighbour.
- **Do not use `sharpen` where two soft organs touch.** The clearest edge nearby is then often the far side of the neighbour or the fat behind it. On the free surface of the `liver` it may help; look before and after.
- `smooth` with a `limit_px` of 0.5 suits round organs. The thin front edge of the `liver` and the tail of the `pancreas` get shorter with it: read `removed_new_px`.

## Bowel

`colon` and `small_bowel` are folded tubes that lie against themselves, and pieces of them can carry the wrong name. So:

- Never `bridge` or `tube` a piece of bowel. You cannot know which loop goes on into which.
- Do not `remesh` it with a large `size_mm`: neighbouring loops merge.
- Pieces stay pieces.

## Vessels

- They are thin tubes. With thick slices they lose volume, and in the plane of the slices most. No operation gives back what no slice showed.
- `bridge` for `iliac_artery_left`, `iliac_vena_left`, their partners and `portal_vein_and_splenic_vein`, on request, over a gap of a slice or two.
- `tube` fits `aorta` and `inferior_vena_cava` between their branches. It is always `modelled`. `portal_vein_and_splenic_vein` is two vessels that meet, so `tube` does not fit it.
- Both sides get the same steps.
- A vessel cut by the edge of the scan can go on as a `ghost`, on request.

## Hollow organs

`stomach`, `urinary_bladder` and `gallbladder` are drawn as one filled shape, with no wall. Do not make a wall. Their form is that of the moment of the scan: do not make them rounder.

## Bones of the pelvis

For the hip bones and the thigh bones, call `get_skills` with `region` `lower_limb` if the person asked for them.

## What to tell the person

Say which organs you changed and what the gain was, in the words of `gains`, and which you left because nothing predicted the hidden slices better. Name every part that is `modelled` or an `illustration`.

## Never say

- That an organ is smooth, enlarged, small or normal, or a volume taken from your version.
- That a bridge shows that a vessel is open, or a gap that it is blocked.
- That an uneven place on the surface was a cyst, a lump or a lesion, or that you removed one.
