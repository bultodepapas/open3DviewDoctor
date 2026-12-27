---
name: model-spine
description: How an agent models a spine on copies of the measured model. Which surfaces the slices fix and which they leave open, in what order to work, which witness to believe, where a reference shape helps and what must never be added. Use it when you work on the shapes of vertebrae, discs, canal or cord.
license: Apache-2.0
---

# Modelling a spine

Read `blender-modeller` and `model-eyes` first. They hold the rules of the work. This skill adds what is particular to a spine: where the slices leave you freedom, and where they leave none.

## What the slices fix, and what they leave open

Most spine exams are MR with thick sagittal slices. Take that as the usual case and check it in `model_open`: `interval_mm` against `reading_pixel_mm`.

| Surface | From sagittal slices | Your freedom |
| --- | --- | --- |
| Front and back wall of a body, its upper and lower plate, near the middle | Seen on several slices, to about a pixel | None. Do not move them |
| Left and right flank of a body | Between slices, or past the last one that shows the bone | Much. This is where filling the gaps decides the shape |
| Rim of a disc at the sides | The same | Much |
| Arch and processes | On one or two slices each, if at all | Little can be known. Do not complete them by hand |
| Canal and cord | Seen well in the middle slices | Little needed |

On a CT with small voxels nothing is open. Clean up and leave the shapes alone.

## The order of work

1. **Sort.** The bodies with their arches are one kind, the discs another, canal and cord a third, the `sacrum` a fourth. Muscles and vessels are not your work unless a person asks.
2. **Look before you change.** One `model_look` with `what` `montage` for the vertebrae on the series that the model was built from, and one on a series of another direction if `series` lists one.
3. **Test the filling on three vertebrae** from different heights, with `hold_out`, as `blender-modeller` says. Bodies in the neck are small and those in the lower back are large: what wins for one need not win for the other. If the winners differ, split the kind.
4. **Discs after the bodies.** A disc lies between two plates. Fill the discs in the same way as the bodies beside them, so that the two do not grow into each other.
5. **Canal and cord last**, and lightly. They are tubes: `smooth` with a small `limit_px` is usually all they need. Do not use `tube` on them unless they are in pieces and the person wants the whole shown.

## Which witness to believe

- **An axial series is the judge of a model from sagittal slices.** It shows the flanks of the bodies and the rims of the discs, which the sagittal slices leave open. Look at it after every kind (`model-eyes`: another series is the best witness).
- **Read `shifted_mm` first.** People move between the series of a spine exam. A distance to the edges that is no larger than the shift says nothing.
- **Do not hunt for the best number.** A way of filling that wins by little on one witness and loses on another is not better. In tests of this software on public spine scans with a known shape, the plain way with the other series was as good as a long search, and the long search sometimes ended worse than the measured model. Two or three tests of a kind are enough.
- **Axial groups tilted to the discs** cover the discs and little of the bodies. They judge discs well and bodies hardly at all.

## Reference shapes

A reference exists for the five vertebrae of the lower back only. For them:

- `fit_reference` may fill the flanks better than `rebuild` when the slices are far apart. Test it with `hold_out` and the same parameters first. Keep `share` at its default.
- Look at the result on the axial series. If it lies further from the edges there than the measured surface, leave the vertebra as it was, whatever the hold-out test said.
- `complete` at the first or last slice adds the missing side of a body with the form of the reference. It is an `illustration`. Use it only when the person asked to see whole vertebrae, and name it as such.

For the neck, the chest, the discs and the `sacrum` there is no reference. Do not imitate one.

## Arches and processes

They are the parts that look worst and can be helped least. With thick slices a process is two or three steps of pixels. `smooth` and `fair` make it look better and no more true.

- Remove the terraces with small limits, and stop.
- Do not join a process to its vertebra with `bridge` unless the label map shows one structure in two pieces with a gap of a slice or two.
- Never build a process, an arch or a small joint that the labels do not hold. A vertebra without its arch stays without it, and you say that the images did not show it.

## Neighbours

- Bodies and discs touch. After your steps, a disc must not reach into a body. Look at one `slice` through the middle of the row before you hand in.
- Two bodies never touch each other in the model unless they did in the measured one. If they do after a step, undo the step.
- Treat all vertebrae of one region alike, and the discs between them alike. One vertebra with its own settings stands out and needs a reason from the readings.

## What to tell the person

Say which kinds you changed and what the gain was, in the words of `gains`. Say that the flanks of the bodies lie between slices and are estimates in the measured model as well. Name every part that is `modelled` or an `illustration`.

## Never say

- That a shape you made shows how the vertebra, the disc or the canal really is.
- That a vertebra, a disc or the canal is normal, worn, narrow, flat, slipped or broken, or that your model shows no such thing.
- That a process or an arch is missing in the person. It is missing in the model.
- A height, a width or an angle taken from your own version.
