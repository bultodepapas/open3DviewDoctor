---
name: read-series
description: How to read the series of a CT or MR study before a model is built, and what to say when nothing can be built, the region is not known, or a report holds no structures. Use it after list_series and before build_model.
license: Apache-2.0
---

# Read the series of a CT or MR study

## When this applies

A study has a CT or MR volume and no model yet, or a model exists and its region matches no other skill. The region is unknown at this point. Do not guess it from the number of slices, the plane or anything a person did not say. After the build, the labelled structures show which region it is.

## What `list_series` tells you

| Field | Read it as |
| --- | --- |
| `modality` | The kind of image, with its name in `text`. `not_stated`: the file does not say it |
| `chosen_stack_id` | The stack the rules picked. If it is absent, nothing can be built |
| `role` | `primary` is used. `fusion` shares coordinates with it. `alternative` could be used alone. `rejected` cannot be used |
| `best_tier` | The ceiling for every structure from that stack. A build never exceeds it |
| `voxel_size_mm`, `slice_spacing_mm` | Three sides of a voxel, and the distance between slices. The largest side decides the tier |
| `sequence` | The MR contrast, set by rules. If it is absent, the rules could not tell. Do not fill it in |
| `reasons`, `next_step` | Finished sentences. Quote them |

**Only the primary stack is used today.** Stacks with the role `fusion` are recognised and not yet combined with it. Do not say that several series were merged.

The score behind the choice ranks stacks inside one study. It says nothing about the quality of the study.

## Which ceiling, and why

A reason named after a check, such as `lossless_pixels`, means that the check was not met.

- Every voxel side up to 1.25 mm: tier `A` is possible (`voxels_small_enough`).
- A larger side, most often the distance between slices: tier `B` (`voxels_too_large`). Outlines on the slices are measured and the shape between them is filled in. The top and bottom of a structure can lie anywhere within one slice interval.
- Small voxels with lossy compression, derived images or gaps: `B` (`lossless_pixels`, `original_images`, `slices_contiguous`).
- Scale not confirmed: `B` at best (`scale_not_confirmed`), and no sizes in millimetres.
- A NIfTI file: `B` at best (`no_dicom_facts`), because it does not say how the images were made.

The limit is a starting value of the project (docs/accuracy-and-verification.md). Present the tier as "what these images can support", never as a grade.

> EN: The image slices are thick or far apart, so the shape between them was filled in.
>
> ES: Los cortes de la imagen son gruesos o están separados, así que la forma entre ellos se rellenó.

## Choosing the task

Leave `task` out. The kind of scan decides: `total` for CT, `total_mr` for MR. A NIfTI file does not say which it is. Call `build_model` all the same: if outlines were supplied with the study, they are used, no task is needed, and `labels_from` says `supplied_label_map`. No tool shows this beforehand. Otherwise the call starts nothing and gives the reason `no_task`: then ask the person which kind of scan it is. Do not infer it from the voxel size. If they do not know, stop.

If a person asks for another stack, pass its `stack_id`. A `rejected` stack stays rejected.

## What the two tasks can label

- `total` (CT): trunk organs, large vessels, single vertebrae and ribs, `skull`, `brain`, shoulder and hip bones, `humerus_left`, `femur_left` and their right partners, some trunk and hip muscles.
- `total_mr` (MR): fewer classes. All vertebrae share the one label `vertebrae`, the lungs are not divided into lobes, and there are no ribs, no `sternum` and no `skull`. It adds `intervertebral_discs`.

Not supported yet, in either: forearm, hand, lower leg, kneecap and foot bones; cartilage inside joints, menisci, ligaments and tendons; nerves other than `spinal_cord`; parts of the brain; chambers of the heart; teeth and jaw. A scan of one of these can end as `complete` with no structures. Say:

> EN: The software cannot label this part of the body yet, so there is no 3D model of it.
>
> ES: El programa todavía no puede identificar esta parte del cuerpo, así que no hay un modelo 3D de ella.

## Beside the call of `build_model`

Write two or three sentences in the same step as the call: which kind of scan was chosen, which tier it can reach and the reason, and that a build takes minutes. Do not wait for an answer to them. If the build needs approval, it stops by itself until a person agreed. Ask first only if you do not know which study or stack the person means. Name no body region unless they named it.

## When nothing can be built, or a run was stopped

`chosen_stack_id` is absent, or the build is `refused`. Give the `reasons` and `next_step`. What lies behind the common ones:

- `localizer`: a planning view, not a volume.
- `reformat`, `not_computed_images`: computed from other images. The original slices may exist; ask whether the person has the full set of files.
- `slice_step_along_normal`: the slices are shifted, as with a tilted gantry. The pipeline does not straighten them.
- `no_missing_slices`, `slice_spacing_uniform`, `slice_positions_unique`: slices are missing, uneven or doubled. A complete copy of the study may solve it.
- `one_person` or `several_people`: images of more than one person. Stop. Do not offer to pick one.
- `second_reader_geometry`, `second_reader_pixels`: two independent readers disagree. A person must look at it.
- `second_reader_ran`: no second reader confirmed what was read. A person must look at it.
- `not_fluoroscopy`: repeated pictures of a few slices, not a volume.
- `not_a_mosaic`: a whole volume laid out in one picture. A person can export it again as single slices.

A copy with all original DICOM files is the only improvement you may suggest. A person must look at the files; repeating the call does not help.

## Never say

- That a scan was badly made, or that it should be repeated.
- That more or thinner slices would show or rule out a disease.
- Which diagnosis the scan was made for, or what a contrast or plane is "used to look for".
