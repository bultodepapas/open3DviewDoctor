---
name: read-series
description: How to read the series of a CT or MR study before a model is built, how to start the build, and what to say when nothing can be built, the kind of scan is not known, or a report holds no structures. Use it after list_series and before build_model.
license: Apache-2.0
---

# Read the series, then build

## When this applies

A study has a CT or MR volume and no model yet. Or a model exists and nothing in it shows which part of the body it is. Before a build the part may be unknown. Do not guess it from the number of slices, their direction or anything a person did not say.

## What `list_series` tells you

| Field | Read it as |
| --- | --- |
| `modality` | The kind of image, with its name in `text`. `not_stated`: the file does not say it |
| `chosen_stack_id` | The stack the rules picked. If it is absent, nothing can be built |
| `role` | `primary` gives the measured outlines. `fusion` shares coordinates with it. `alternative` could be used alone. `rejected` cannot be used |
| `best_tier` | The ceiling for every structure from that stack. A build never exceeds it |
| `voxel_size_mm`, `slice_spacing_mm` | Three sides of a voxel, and the distance between slices. The largest side decides the tier |
| `reasons`, `next_step` | Finished sentences. Quote them |

The score behind the choice ranks stacks inside one study. It says nothing about the quality of the study.

## Which ceiling, and why

A reason named after a check, such as `lossless_pixels`, means that the check was not met.

- Every voxel side up to 1.25 mm: tier `A` is possible (`voxels_small_enough`).
- A larger side, most often the distance between slices: tier `B` (`voxels_too_large`). The top and bottom of a structure can lie anywhere within one slice interval.
- Small voxels with lossy compression, derived images or gaps: `B` (`lossless_pixels`, `original_images`, `slices_contiguous`).
- Scale not confirmed: `B` at best (`scale_not_confirmed`), and no sizes in millimetres.
- A NIfTI file: `B` at best (`no_dicom_facts`), because it does not say how the images were made.

The limit is a starting value of the project (docs/accuracy-and-verification.md). Present the tier as "what these images can support", never as a grade.

## Start the build

1. Find in the table below whether to call or to ask.
2. To call, use `build_model` with the `study_id` alone. The kind of scan decides the task.
3. Beside the call, in the same step, write a few short sentences: which kind of scan was chosen (if `modality` is `not_stated`, the sentence in the next section), which tier it can reach and the reason, what the person asked for that cannot be labelled, and that a build takes minutes. Do not wait for an answer to them. If the build needs approval, it stops by itself until a person agreed.
4. If a person asks for another stack, pass its `stack_id`. A `rejected` stack stays rejected.

Name no part of the body unless a source in `identified` named it. If one did, its skill says what cannot be labelled there. That decides whether you call or ask:

| What the person wants | What to do |
| --- | --- |
| At least a part of it can be labelled | Say beside the call what will be missing. Make the call |
| Nothing of it can be labelled, such as the bones of a hand | Say so, make no call, and ask with the sentence below |
| You do not know which study or stack they mean | Ask |

What counts is what they want to see and not what lies around it: a knee for the sake of the meniscus is the second row.

> EN: Do you want the build to start all the same?
>
> ES: ¿Quiere que se inicie la creación del modelo de todos modos?

## A file that does not say what it is

A NIfTI file does not say whether it is CT or MR. Call `build_model` all the same: if outlines were supplied with the study, they are used, no task is needed, and `labels_from` says `supplied_label_map`. No tool shows this beforehand. Otherwise the call starts nothing and gives the reason `no_task`. That is the one refusal after which you may call again. Say beside the first call:

> EN: The file does not say which kind of scan it is.
>
> ES: El archivo no dice qué tipo de estudio es.

After `no_task`, this question takes the place of `next_step`:

> EN: Which kind of scan is it, CT or MR?
>
> ES: ¿Qué tipo de estudio es, TC o RM?

Pass the answer as `task`: `total` for CT, `total_mr` for MR. Do not infer it from the voxel size or the file. If they do not know, stop.

## When the result holds no structures

This section is for after a build. A build can end as `complete` with nothing labelled. That is a correct result. Neither task can label the forearm, hand, lower leg, kneecap and foot, cartilage, menisci, ligaments and tendons, nerves other than `spinal_cord`, the inside of the brain or the heart, or the teeth. Say:

> EN: The software cannot label this part of the body yet, so there is no 3D model of it.
>
> ES: El programa todavía no puede identificar esta parte del cuerpo, así que no hay un modelo 3D de ella.

## When nothing can be built, or a run was stopped

`chosen_stack_id` is absent, or the build is `refused`. Give the `reasons` and `next_step`. What lies behind the common ones:

- `localizer`: a planning view, not a volume.
- `reformat`, `not_computed_images`: computed from other images. The original slices may exist; ask whether the person has the full set of files.
- `slice_step_along_normal`: the slices are shifted, as with a tilted gantry. The pipeline does not straighten them, because that would mean computing new images.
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
