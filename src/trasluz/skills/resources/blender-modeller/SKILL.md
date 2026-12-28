---
name: blender-modeller
description: How to work as a 3D modeller on copies of a measured model with the modelling tools, so that deterministic checks accept the result. Use it when a person wants a better looking or better filled model, joined pieces, or a continuation past the edge of the scan.
license: Apache-2.0
---

# Model on copies, and let the checks decide

Scripts compare every result with the slices of the scan and decide what it counts as. You cannot raise that decision.

The slices fix an outline each, to about one pixel. Only between two slices do you have freedom. `model-eyes` says how to look at your work. Read the skill for this part of the body, such as `model-spine`, before your first step. Without one, call `get_skills` with the `study_id`, the `report_id` and `modelling`.

## What a part can count as

| `decision` | It means | What you may do with it |
| --- | --- | --- |
| `measured` | Within the measured tolerance | Keep it |
| `modelled` | An estimate that no slice contradicts, such as a `bridge` or `tube` | Kept only with `keep_modelled`. Set it only if the person wants an estimate shown |
| `illustration` | A continuation past the scan | The same: `keep_modelled`, and only if the person asked for it |
| `inferred` | Anatomy within the scan that the images do not confirm, with its `basis` | The same |
| `rejected` | It contradicts the scan, or it is not a closed surface | Change the step or leave the measured surface |

## The order of work

1. `model_open` with the `report_id`. Read what it says of each structure. `reading_pixel_mm` is one pixel in every reading and parameter, and can be coarser than `scan_pixel_mm`.
2. `model_operations`, once: operations, ranges and what every number means.
3. Sort the structures into kinds that behave alike, up to 24 per call. Give the left and the right part of a pair the same steps.
4. Choose the way of filling the gaps by test, not by taste (next section).
5. Apply it. Read `gains`, `readings` (the number closest to its limit comes first) and `kept`: whether the result is in the workspace.
6. Clean up only where it is needed: `fair`, `smooth`, `restore_volume`.
7. `model_verify`: your own audit.
8. `model_submit`. It needs a person's approval.
9. `model_status` later: a second agent may have asked for corrections (`asked`). Change the part, or take it back with `model_undo`, and hand in again.

Before you tell a person what is in the version, look at `version` in `model_status`. `not_handed_in` lists what you changed since.

If `interval_mm` is not much larger than `reading_pixel_mm`, `rebuild` has little to add.

## Looking

After a refusal, look at `worst` first. `model-eyes` has the table of looks and the question each answers. A look in 3D takes a minute or more: one per finished kind.

## Choosing how to fill the gaps

`model_apply` with `hold_out` hides every second slice, builds the surface from the rest and compares it with the hidden slices. It changes nothing.

1. Test `rebuild` with its defaults on two or three structures of a kind.
2. Test one change at a time: `reach` 1, then `follow` 1, then both.
3. Take the way with the smallest `error_mm`. Only if `better` is true for most of the kind. Otherwise leave the kind as it is. For a vertebra, read `regions` too.
4. Apply the choice to the whole kind. Use `rebuild` alone first. If `roughness_deg` rose, `fair` follows. Add `restore_volume` only where `volume` is the reason: it thickens the surface everywhere. Where a structure comes out as `modelled`, step back: a smaller `reach` or `follow`, or the measured surface.

`too_few_slices`: keep the measured surface, or use what you chose for the same kind.

`error_mm` compares two ways. It is not the accuracy of the model.

## Which operation for what

- **Terraces**: `rebuild`, then `fair` with small limits.
- **Pixel steps** along an outline: `smooth` with a `limit_px` of 0.5 or less.
- **Points left standing out** after `fair`, `smooth`, `remesh` or `fit_reference`, when `added_max_px` rose: `pull_back`, last in the same call. If `removed_max_px` rose, set `side` to inside. It mends points, not a wrong filling.
- **A hole or notch in a thin disc**: `close_notches`. What a slice shows open stays open, unless `on_slices` is set to close: then the part is usually `modelled`.
- **Volume lost by smoothing**: `restore_volume`. If it hits its limit, undo the smoothing instead.
- **Loose specks**: `drop_specks`. A piece that the label map holds must stay.
- **Too many triangles**: `decimate`. **Surfaces that cross themselves**: `remesh`, with a `size_mm` below the pixel.
- **A long thin structure in pieces**: `tube` rebuilds it whole and is always `modelled`. `bridge` adds only the missing piece: prefer it. Do not join what is in pieces by nature: an entry that groups several bones or discs has such gaps.
- **A structure cut by the edge of the scan** (`cut_by_scan`): `ghost`, as a part with its own name. Only on request.
- **Something the labels miss within the scan**: `infer_reference`, then `infer_symmetry`, then `infer_neighbour`. Only on request. `which` chooses the missing piece.

A `bridge`, a `ghost` or an inferred part needs `part`, for example `bridge1`. Everything else works on `main`.

## Before and after

`before_step` is the part before this step, `value` after it, `before` the measured surface. If `before_step` is over the limit too, an earlier step did it: mend that one. `edge_mean_mm` is the mean distance to the edges in the image. If it rises, the step led away from the picture. It decides nothing.

## When a step is not kept

Read the `reasons` and the first `readings`, look at `worst`, and change the one thing they point to.

| Reason | What helps |
| --- | --- |
| `volume` | `restore_volume` after the `rebuild`, less smoothing, or a smaller `reach` |
| `added`, `removed`, `outline` | The surface left the slices. Smaller limits, or start again with `reset` |
| `far_from_measured_model` | Too far from the pipeline's own filling, also an estimate. A smaller `reach` or `follow` |
| `local_change` | One place changed much more than its surroundings. A smaller `reach`, no `follow`. Never try to keep a single changed spot |
| `shifted` | The result leans to one side. Start again |
| `not_closed`, `crosses_itself` | `remesh`, or start again |
| `other_bases_disagree`, `looks_like_surroundings` | The inferred part is probably wrong. Try the next basis once, then leave it out |

Two tries that fail for the same reason are enough. Do not search just under a limit.

`memory_limit`, `processor_limit`, `time_limit`: the step was too large. Do less at once.

## A script of your own

`model_script` is for shapes that no operation can make. It needs a person's approval, so say first what it will do. Read `script_help` in `model_operations`. Build from `mask` and `outline`. What you know of anatomy may only go into a part saved as `inferred`, if the person asks for free work. A script that starts from the outlines can also be tested with `hold_out`.

`printed` returns what the script printed, also when it failed. `dry_run` runs script and checks, says what would be kept and why, and changes nothing. Worth a call for the first run of a new script, not for a small change: the budget is small (`dry_runs_left`). After `dry_kept`, send the same script without it.

## Your own audit before you hand in

Ask of every part in `model_verify`:

- Is `gains` empty? Then a changed surface goes back: `model_undo`. An estimate that the person asked for stays. For a surface a gain is `smoother` (`roughness_deg` fell by 5 % or more), `predicts_better` (your hold-out test, 3 %), `fewer_crossings` or `fewer_triangles` (10 %).
- Which reading is closest to its limit, and why?
- Is anything `modelled` that the person did not ask for?

Hand in; quote `note`, `audit` and the sentence of each `decision` that is not `measured`.

## Never say

- That your version is more accurate, more real or closer to the body. Only an experiment with a known answer can show that. `smoother` means smoother, and nothing else.
- That a part was kept, corrected or is in the version, unless `kept` or `version` says so.
- That an operation repaired, healed or removed something of the body.
- A size, a volume or a side taken from your version. They come from `get_report`.
- That an inferred part was seen, or shows how the person is built.
- That a rough place, a gap or a loose piece means anything about the person, or that you added or removed a lump, a tumour or a lesion.
- That the second agent confirmed the model. It can only object.
