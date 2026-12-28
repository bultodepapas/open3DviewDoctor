---
name: model-spine
description: Use it to model vertebrae, discs, canal and cord on copies of the measured surface. Check boundaries, compare views and separate inference from measurements.
license: Apache-2.0
---

# Modelling a spine

Read `blender-modeller` and `model-eyes` first.

## What the slices fix, and what they leave open

Check slice direction and thickness. Compare `interval_mm` with `reading_pixel_mm` in `model_open`.

| Surface | From sagittal slices | Your freedom |
| --- | --- | --- |
| Front and back wall of a body, its upper and lower plate, near the middle | Seen on several slices, to about a pixel | None. Do not move them |
| Left and right flank of a body | Between slices, or past the last one that shows the bone | Much. This is where filling the gaps decides the shape |
| Rim of a disc at the sides | The same | Much |
| Arch and processes | On one or two slices each, if at all | None on the surface itself. What is missing can be added apart, as `inferred` |
| Canal and cord | Seen well in the middle slices | Little needed |

On a CT with small voxels nothing is open. Only clean up.

## The order of work

1. **Sort.** The bodies with their arches are one kind, the discs another, canal and cord a third, the `sacrum` a fourth.
2. **Look first.** Use `model_look` with `what` `montage` on the source vertebrae and another direction if available.
3. **Test filling** with `hold_out` on three vertebrae at different heights following `blender-modeller`. Split the kind if winners differ. Read `regions`. A gain in the `body` with a loss in the `arch` is inconclusive.
4. **Discs after bodies.** Match the neighbouring bodies’ fill. Reserve `close_notches` for visible holes or notches. Elsewhere it reduced accuracy.
5. **Canal and cord last.** Use gentle `smooth` with a small `limit_px`. Reserve `tube` for fragmented structures the person requests whole.

## Which witness to believe

- **Check an accepted axial series** after each kind. Look at body flanks and disc rims left uncertain by sagittal slices.
- **Read `shifted_mm` first.** People move between the series of a spine exam. A distance to the edges that is no larger than the shift says nothing.
- **Avoid score chasing.** Small conflicting gains are inconclusive. On public scans a plain fill with another series matched a long search, which sometimes worsened the measured model. Try two or three options per kind.
- Tilted axial groups often cover discs and little of their neighbouring bodies.

## A second look at a disc

- Inspect original grey images first. Low signal, unassigned voxels and gaps between meshes differ. Darkness alone establishes neither empty space nor disc extent.
- Check opposing faces and the outer rim separately on adjacent slices and another acquired plane. Reformats add no independent evidence.
- Recheck the exact disc against both bodies and canal after substitution. Keep incompatible assemblies separate.
- Retain the measured reference when slight alignment or depth changes reverse a ranking. Edge contrast cannot identify tissue. Exclude illustrative attachments from measurements.

## Reference shapes

A reference exists for the five vertebrae of the lower back only. For them:

- `fit_reference` may fill the flanks better than `rebuild` when the slices are far apart. Keep `share` and `reach` at their defaults: with more of the reference the hidden slices still say "better", and against a known truth it often was not. Run `hold_out` with the same parameters first.
- A surface with the reason `filled_from_reference` is shown as `modelled`, never as measured. It needs `keep_modelled`. Say so when you hand it in.
- If it is refused for `added`, set `cap_px` to 1: the reference then moves no place by more than a pixel.
- Look at the result on the axial series. If it lies further from the edges there than the measured surface, leave the vertebra as it was, whatever the hold-out test said.
- `complete` adds what lies past the first or last slice, with the form of the reference. It is an `illustration`, only for a person who asked to see whole vertebrae.

For the neck, the chest, the discs and the `sacrum` there is no reference. Do not imitate one. There `complete` with `basis` `symmetry` helps if the scan shows the other side further out. Use the plain `ghost` last.

## Arches and processes

They can be helped least. With thick slices a process is two or three steps of pixels. `smooth` and `fair` make it look better and no more true.

- Remove the terraces with small limits, then `pull_back` if `added_max_px` rose, and stop.
- Do not join a process to its vertebra with `bridge` unless the label map shows one structure in two pieces with a gap of a slice or two.
- Never build a process, an arch or a small joint into the surface of a vertebra. What the labels do not hold stays out of it, and you say that the images did not show it.

### Adding what the images do not show

Only if the person asked to see whole vertebrae. Each addition is its own part, with `keep_modelled` and its own `part` name. It counts as `inferred`, is drawn apart from the model and never counts as measured. Work from the strongest basis to the weakest, and take each missing place from the first one that is accepted:

1. `infer_reference`. For the lower back only.
2. `infer_symmetry`. For a process that is there on one side and not on the other. It cannot help with what lies on the middle, such as the spinous process.
3. `infer_neighbour`, from the vertebra above and then from the one below. Not where one kind of vertebra ends and another begins.
4. A script of your own that saves a part as `inferred`, last, and only if the person asked for free work. It has the smallest limits, and its sentence says that it was drawn without a reference.

`which` 1 is the largest missing piece. **Ask for all of them**, `which` 1 to 6, each under a `part` name of its own, until the answer says that there are no more. The pieces that are right are often the small ones, and the checks sort them out. A place that is filled already is refused as `inferred_already`. Expect many refusals (`other_bases_disagree`, `looks_like_surroundings`): on a vertebra that is nearly complete most pieces are wrong. Do not try to get one through with other numbers. If `steps_left` runs short, finish the first basis for every vertebra before the second.

Look at the result on another series if there is one. Treat neighbours alike: if one vertebra gets its spinous process, ask the same for the others, and say for which ones it was refused.

## Neighbours

- Inspect the disc and its neighbours together on a central `slice` and the adjacent slices. Reject penetration. Never expand a disc solely to close a visible gap.
- Two bodies never touch each other in the model unless they did in the measured one. If they do after a step, undo the step.
- Treat all vertebrae of one region alike, and the discs between them alike. One vertebra with its own settings stands out and needs a reason from the readings.

## What to tell the person

Say which kinds you changed and what the gain was, in the words of `gains`. Say that the flanks of the bodies lie between slices and are estimates in the measured model as well. Name every part that is `modelled`, `inferred` or an `illustration`, and for an inferred one quote the sentence of its `decision`, which says what it rests on.

## Never say

- That a shape you made shows how the vertebra, the disc or the canal really is.
- That a vertebra, a disc or the canal is normal, worn, narrow, flat, slipped or broken, or that your model shows no such thing.
- That a process or an arch is missing in the person. It is missing in the model.
- That an inferred process is this person's, or that agreement with a reference shape proves it.
- A height, a width or an angle taken from your own version.
