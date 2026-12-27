---
name: model-brain
description: How an agent models a brain on copies of the measured model. One large folded surface where most smoothing takes away what the scan shows, which gain does not count here, and when to leave it alone. Use it when you work on the shape of the brain.
license: Apache-2.0
---

# Modelling a brain

`blender-modeller` and `model-eyes` hold the rules of the work. This skill adds what is particular to a brain: it is the one structure where a smoother surface is most often a poorer one.

## What you have

One structure, `brain`, in one piece, with a folded surface. The outline is a general one and has already lost the fine folds (`part-brain`). What is left of ridges and grooves is all that the model knows of them. No operation brings a fold back.

Nothing was measured on brains with these tools. All tests of them were made on spines and on organs of the trunk. So rely on the hold-out test and on your looks, not on habits from other parts.

## First: is there anything to do

Compare `interval_mm` with `reading_pixel_mm` in `model_open`.

| Case | What to do |
| --- | --- |
| About equal or smaller, as in a 3D series | The slices leave no gaps. Leave the shape alone, and say so with the sentence below. That is a good result |
| Much larger, thick slices | The terraces between the slices are your only work |

> EN: The slices leave no gaps to fill, so the shape stays as it is.
>
> ES: Los cortes no dejan huecos por rellenar, así que la forma queda como está.

## Thick slices

1. In the same step as `model_operations`, one `model_look` with `montage` on the series that the model was built from, and read its answer. If its `series` lists one of another direction, a second `montage` with that id. The ids of `list_series` do not fit here.
2. Test `rebuild` with its defaults, with `hold_out`. Then `follow` 1, because a groove that runs slanted moves sideways from slice to slice. Do not try a `reach` above 1: a groove is a thin gap, and a long reach fills it.
3. Apply a way only if `better` is true. Then `fair` with its defaults, once. It moves points between the slices and holds those on a slice.
4. Look again: the same `montage`. If a groove that a slice shows has become shallower in the coloured contour than in the blue one, take the step back.

## The gain that does not count

`smoother` means that `roughness_deg` fell. On a vertebra that is mostly terraces. On a brain it can just as well be the folds. So:

- If `smoother` is the only gain, and you used `smooth`, use `model_undo`.
- If it came from `fair` or `rebuild` on thick slices and the outlines on the slices have not moved (`outline_mean_mm` stays a small part of a pixel), it is the terraces. Keep it.

## Operations to leave alone here

- `smooth` rounds ridges and fills grooves on every slice. There is no `limit_px` that takes only the steps. This holds here even if `blender-modeller` allows a small one, and also if the person asks for it.
- `remesh` closes gaps that are thinner than its `size_mm`. Grooves are such gaps. If a surface that crosses itself forces you to use it, take the smallest `size_mm`, and look at a `slice` before and after.
- `restore_volume` moves the walls of a groove towards each other.
- `sharpen` looks for the nearest edge. In a groove the next ridge is as near as the right one.
- `tube`, `bridge`, `fit_reference` and `complete` do not fit: the brain is one piece, no tube, and has no reference shape.

`drop_specks` and `decimate` are harmless in themselves. After `decimate`, read the readings: ridges lose their crest first.

## What must never be added

Grooves, ridges, a gap between the halves, the small brain as a part, chambers, or a stem that the label does not hold. A script that carves a pattern makes a picture of a brain and not this one. If the person asks for a brain "with real folds", say that the software has no outline that holds them.

If the top or the base of the brain is cut, leave the cut. A `ghost` goes straight on and does not close a dome.

## What to tell the person

Say whether you changed anything, in the words of `gains`. With every version, add the sentence about the folds from `part-brain`.

## Never say

- That your version shows the folds, the halves or a region of the brain.
- That a smoother brain is a better one, or that the brain is smooth, shrunken or normal.
- That a groove is wide, shallow or missing.
