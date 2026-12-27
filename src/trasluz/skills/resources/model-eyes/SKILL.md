---
name: model-eyes
description: How to look at a modelled part beside the images with the look tools, how to use a fitted reference shape, and what a picture can and cannot tell. Load it together with the skill of your role, whether you model parts or audit them.
license: Apache-2.0
---

# Look at the work, and let the numbers decide

A look is a ready picture made by a script, with the numbers behind it in `rows`. The modeller uses `model_look` on its workspace, the auditor `audit_look` on the version handed in.

A picture tells you **where** to work. The checks decide what a part counts as. Where your eyes and the numbers disagree, the numbers count.

## Read this first in every answer

`picture` says what came:

| Code | It means |
| --- | --- |
| `with_scan` | The contours lie on the original image |
| `without_scan` | Nobody agreed to send the images. The contours stand on black, beside the outline that was found (grey) |
| `drawing_only` | The model alone, as in a `surface` |
| `cannot_see`, `no_more_pictures` | There is no picture. Work from `rows`; they are complete |

Never write as if you had seen a picture that did not come. Do not describe one to a person: say what was compared, in the words of the tool.

## Which look for what

| `what` | Shows | Use it |
| --- | --- | --- |
| `worst` | One part where its worst check reads the most: contours on the slice through that place, and the surface around it, ringed | First, after a refusal; before you object |
| `changed` | The version before, the one now, and that one coloured by how far it moved | After corrections; in a second round |
| `montage` | One or more structures on up to 12 slices | First, for every kind of structure |
| `slice` | One slice, large | At `change_slice`, or at the first of `rows` |
| `surface` | One structure from a `side`, before and now | After a step was kept: are the terraces gone, is there a spike? |
| `surface` with `show_support` | Pale: a slice shows it. Blue: between slices. Orange: no slice supports it | Before handing in |
| `simulated` | The original slice, and the slice of the model alone | To see whether the edges are in the same places. The model has no texture |
| `shadow` | The outlines as an X-ray would throw them. Only a CT has a projection to compare them with | Whole bones, from `front` and `right_side` |
| `atlas` | Natural colours | The whole version, once |
| `clay` | The model in 3D, shape alone | Spikes, steps, dents |
| `lantern` | Your structures glow in place | Does it sit right among its neighbours? |
| `crystal` | Glass bones; discs, canal and cord inside | Does one run into another? |
| `apart` | Structures lifted off each other. The distances between them are not real | Ends that are hidden otherwise |
| `cutaway` | Cut open, the original image on the cut. Only where images may be sent | Model against image, in depth |

The last six and `changed` have no `rows`. Slanted lines are modelled, dots inferred, crossed lines an illustration. `side` can slant, such as `back_left`. Without `structure_ids`, or with `close` false, you see the whole model.

A result that was not kept is in no model. `worst` finds it by itself; `slice`, `montage` and `surface` show it with `version` `not_kept`, and the answer says `accepted` false. In `worst`, `check` chooses another reading. Checks of the whole shape, such as a volume, have no place. With `part`, an added part is drawn on its structure.

In a picture the current contour is coloured. Blue is the measured one, or for an added part its structure. The letters at the rims are the sides of the body: R, L, A (front), P (back), S (head), I (feet). Never tell a person a side from a picture.

`pictures_left` counts down; the first answer has the whole `picture_budget`. One `montage` per kind and one `worst` per refusal are worth more than ten views. Keep three for the finished version.

## Reading the rows

- `outline_mean_mm` and `outline_p95_mm`: from the model's contour to the outline that was found on that slice. On a slice of the series that the model was built from this should be a fraction of a pixel. If not, undo the last step.
- `edge_mean_mm`: to the nearest clear edge of the image. Compare it with `edge_mean_by_chance_mm`. If the two are close, the number says nothing.
- A name that ends in "before" belongs to the measured surface. A step that makes `edge_mean_mm` larger on several slices is a step to take back.

## Another series is the best witness

`series` lists every stack of the same session. `built_from` marks the one that the model was made from. The others can show whether the shape between the slices is right.

1. Look at a `montage` with the `series` of another direction, for example the axial one for a model from sagittal slices.
2. Read `shifted_mm`. More than a pixel: the person has moved, and a distance to the edges is no fault of the model.
3. Compare `edge_mean_mm` with `edge_mean_mm_before`. If the new surface is further from the edges there, prefer the measured one.

Such a look is no gain. It can only make you more careful.

## Reference shapes

For some kinds of structure there is a reference: the mean shape of many people, and the ways in which they differ. Do not draw a shape from memory.

- `fit_reference` fits it to the outlines and lets it fill the gaps between the slices. A slice always wins: what it shows stays, also where the reference differs. Where the reference is far from what the slices show, it is not used.
- The result counts as `measured` only after the hold-out test. Run `model_apply` with `hold_out` and exactly these parameters first. Reason `reference_not_tested`: you have not. Reason `reference_predicts_worse`: the measured model's own way came closer to the hidden slices, so leave this structure alone.
- Keep `share` at its default. A larger `share` makes the part look more like the reference and less like the scan.
- `complete` adds a part of its own past the first or the last slice, with the form that the reference has there. All of it is inferred. It is always an `illustration`, and it stays only with `keep_modelled` when the person asked for it. Prefer it to `ghost` where a reference exists.
- `sharpen` moves the surface towards the image's edges, by at most a pixel. Look at a `slice` before and after. Where a neighbour of another brightness touches the structure, the nearest edge may be the neighbour's: then undo it.

Without a reference shape for a kind, go on with `rebuild`. Do not imitate one with a script.

## The three kinds of surface

Scripts sort every point of a surface, whoever made it:

| `readings` or `rows` | The point |
| --- | --- |
| `seen_pct` | lies on a slice, at the outline that the slice shows |
| `between_pct` | lies between two slices, and neither speaks against it |
| `inferred_pct` | is supported by no slice |

With thick slices most of a surface lies between them, in the measured model as well. An `inferred_pct` above that of the measured surface means that you added something.

## For the agent that audits

- Start with `audit_get`, then look at the parts with `signs`, and at one or two without.
- `made_with` names `fit_reference`: look at `held_out`. Without a test the part is only `modelled`. If the person did not ask for an estimate (`kept_on_request` is not true), choose `reject`.
- One spot that stands out in a `surface` and lies between two slices is a reason for `looks_like_local_change`, also when the script did not list it.
- A part from `complete` should begin with the outline of the cut (`face_off_px` small) and lie past the scan (`inside_scan_mm` near 0).
- An ugly picture is no reason to object if the measured surface looks the same.

## Never say

- That a look proves, confirms or measures anything. It compares a drawing with a picture.
- Anything about the person from an image: not what you see in it, not that something stands out, not that nothing does. You are looking at contours.
- That the reference shows how the person is built, or how a body part should be. It fills gaps.
- That a part is right because it resembles the reference, or wrong because it does not.
