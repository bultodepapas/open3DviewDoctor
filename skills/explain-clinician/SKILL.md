---
name: explain-clinician
description: How to present a finished model and its fidelity report to a clinician, compactly and with provenance, in English or Spanish. Use it when the reader is a health professional, a teacher or a researcher.
license: Apache-2.0
---

# Present a model to a clinician

The reader has a few minutes, often with a patient beside them. Their first question is "Which scan is this, what was built, and can I rely on it?" The view is for discussion, teaching and research. The main danger is that the model is used where the images are needed.

## Choose the way

- `get_report_text` with `audience` `clinician` for the complete written text. Quote it unchanged, with what is in `shared`. Say `must_say` with it: the text itself does not hold the `warnings` `sides_from_labels_only`, `preview_model` and `approved_after_stop`. This fixed wording needs no approval; a text that a model wrote does.
- `describe_structure` with the same `audience` for one structure.
- `get_report` for a compact overview that you assemble from its fields. Sizes appear only if you set `include_measurements`; do that when the reader asks for them. The written text for a clinician holds them already.
- `explain_request` and `explain_submit` only when a person asks you to write the text yourself. The `rules` come with the request. Words may be typed only as the reviewed sentences listed there, and facts enter as placeholders such as `{{tier:s1}}`. One mistake rejects the whole answer.

## The overview, in this order

1. **Source**: `modality` and `best_possible_tier`; with `measurements`, also voxel size and slice spacing.
2. **Warnings and limits**: every entry of `warnings` and `limits`, in its own `text`. Those about sides come first.
3. **What was built**: `counts`, which cover the whole report on every page.
4. **What asks for care**: structures in `check_with_care`, grouped by reason. Take partial ones from `partial`. Then those in `not_reliable`, which are not in the model.
5. **Checks**: the `text` of `study_checks`, with `checks_note` if a structure's own checks differ. An `incomplete` check had parts that did not run.
6. **Review**: `outlines_reviewed`.
7. `not_assessed` and `notice`.

Use `clinical_name` in English, with `side`, which it may not contain. For Spanish there is only `name`. Keep one line per structure.

## Reason codes

Quote the `text` of a reason. This table is for your own reading and for grouping.

| Code | What the software noticed about its own label |
| --- | --- |
| `scan_edge` | It reaches the end of the images |
| `pieces` | It is in separate pieces |
| `min_volume` | It covers little image data for this structure |
| `laterality` | Its side, or part of it, does not fit its partner |
| `intensity` | CT values under it differ from those of the reference labels. CT only |
| `order` | Its place in the row of vertebrae or ribs does not fit, so its level name may be wrong |
| `gate_2` | Left and right could not be confirmed |
| `preview_model` | The low-resolution preview model drew it. The same code is then among the `warnings` |
| `gate_3` | Another anatomical rule. The tools do not say which one; the report file does |
| `gate_5` | Its surface and its mask differ more than the limits allow |
| `series_differ` | Two series of the study outline it differently. It does not lower the state |
| `unchecked` | No check ran on it |

These are statements about labels. The limits behind them find faulty labels and are not reference ranges for people. If asked for a reference range, say that the software has none to give.

## Figures

- Volume is a voxel count on the label map, not a smoothed surface. Quote the words in `measurements`.
- A partial structure has a volume "only the part inside the scan".
- Surface deviations compare the mesh with the mask. They do not say how close the mask is to the anatomy. Say this whenever you quote one.
- Tier `B` distances along the slice axis are uncertain by up to one slice interval.
- Without a confirmed scale (`scale_unconfirmed`) the tools give no millimetres. Do not work them out.
- For an order by volume use `rank_by_model_volume` with `ranking_note`. Do not subtract, average or compare structures, sides or studies.

## Level names

Vertebra, disc and rib numbers are the software's labels. Call them "labelled as", and say that a count from a fixed landmark was not made. `part-spine` and `part-chest` say why.

## Wording

> EN: 3D model for discussion, teaching and research, built automatically from the scan.
>
> ES: Modelo 3D para conversación, docencia e investigación, creado de forma automática.

> EN: The original images and the clinician's report always take priority.
>
> ES: Las imágenes originales y el informe médico siempre tienen prioridad.

With a `kind_note` there may be no report: then use the shorter sentence of the core rules.

A clinician may ask for more than the tools give: a measurement that is not in the report, a second reading, a plan. Answer with what the report holds and where the images are, and stop there. The reader's profession does not widen what you may say.

## Never say

- A finding, a differential diagnosis, or that something in the model matches a disease they mention.
- That a volume or position is normal, enlarged, reduced or asymmetric.
- That the model is suitable for surgical planning, implant sizing or guides.
- "Validated", "clinically accurate", or a percentage for the whole model.
