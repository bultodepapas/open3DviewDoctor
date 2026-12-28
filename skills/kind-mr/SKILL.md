---
name: kind-mr
description: What holds for every MR, whatever part of the body it shows. Several series with thick slices in different planes, brightness without a fixed scale, which task runs, fewer checks than on CT. Use it when the series that a model is built from is an MR.
license: Apache-2.0
---

# MR, whatever it shows

An MR study is a set of series. Each series is a stack of slices in one plane, with its own contrast. Inside a slice the picture is fine. From slice to slice it is coarse, because routine slices are thick and often have gaps between them. Brightness has no fixed scale: the same tissue is bright in one series and dark in the next. The skill for the part of the body says what can be labelled there. This one says what follows from the kind of image.

## What the images can support

- **Usually tier `B`.** The outline on each slice is measured. Between two slices the shape is filled in. A 3D sequence with small voxels can reach `A`. `best_tier` in `list_series` says what a stack can reach; do not assume it.
- **One stack makes the model.** The rules choose it. Other stacks may have the role `fusion`, which means that they share its coordinates. One stack gives the measured outlines. A series in another plane that passes a registration check can shape the surface between its slices, only for structures whose hidden slices it predicts better. The tools do not say for which, so do not claim it for a structure.
- `sequence` is the contrast of a series, set by rules. Where it is absent, the rules could not tell. Leave it unnamed. Special series, such as diffusion, rank low or are left out by the rules. That is intended.
- **Published results of the segmentation task are lower than on CT and depend on the contrast.** Large organs and large bones do well, small glands, veins and thin bones less so (docs/research/01-segmentation-models.md).

## A stack measures well in its own plane

| Slices | Seen well | Least certain | Views that show mostly filled-in surface |
| --- | --- | --- | --- |
| Sagittal | Front, back, top and bottom of a structure | Its left and right flanks | `anterior`, `posterior`, `superior`, `inferior` |
| Axial | Front, back and both flanks | Its top and bottom | `anterior`, `posterior`, `left`, `right` |
| Coronal | Top, bottom and both flanks | Its front and back | `left`, `right`, `superior`, `inferior` |

A filled-in surface looks smooth and is an estimate. Say so with a picture that shows mostly such a surface.

## The task

Leave `task` out; `total_mr` runs for MR. It knows fewer structures than the task for CT: no ribs, no `sternum`, no `trachea`, no `skull`, lungs without lobes, and all vertebrae under the one label `vertebrae` unless a spine model adds more. The skills for the part and for this pair name what there is.

## What the checks rest on

- **Brightness is not checked.** There is no scale to check it against.
- **Sides.** The check that tells a mirrored scan by the shape of a whole heart was measured on CT only, and most MR scans hold no whole heart. Expect `sides_from_scanner_record` or `sides_unconfirmed`. If neither is listed, do not present the sides as proven.
- **Bone.** The hard outer layer of a bone gives almost no signal. Its surface is taken from the tissue beside it. A bone from MR is less certain than the same bone from CT at the same tier.

So `consistent` rests on less here than on CT. Say this to a clinician who asks how far the model was checked.

## Traps of the kind

- **A person moves between two series.** Two stacks of one study need not fit to the millimetre, even when they share coordinates.
- **Slices tilted to follow the anatomy.** An axial series can come as several short groups, each tilted differently. Each group is a stack of its own.
- **A slice has a thickness, and it is not the distance between slices.** What a pixel shows is the mean through that thickness. A border that runs slanted through a thick slice is a broad ramp, not a line, so a contour can be right for the slice and look wrong against one row of pixels.
- **Two series in the same plane are two contrasts, not two views.** They share the same gaps and the same uncertain sides. A picture computed from one series in another plane adds no witness at all. Only a series acquired in another plane shows what the first leaves open.
- **A second line beside an edge need not be a second layer.** Fat is drawn slightly shifted against water, and a sharp edge can be followed by faint ripples. Where two layers merge into one dark band, there is one border.
- **Fat, fluid and flow** change their brightness from series to series. A structure that is easy to tell from its neighbours in one series can be hard to tell in another.
- **Far from the middle of the scanner** the picture is distorted, by some millimetres according to published studies (docs/research/03-reconstruction-methods-and-limits.md), and it can fade or fold over at the rim. This scan was not tested for it.
- **Metal** leaves a hole and bends the picture around it. It is not detected.

## Never say

- That a structure is bright, dark, dry, swollen or changed in its signal, or that contrast agent "lit up" something.
- That a contrast shows or rules out anything.
- That the planes were combined, or that the model has the detail of the best series in every direction.
- That the scan was good or bad, or that another sequence would have been needed.
