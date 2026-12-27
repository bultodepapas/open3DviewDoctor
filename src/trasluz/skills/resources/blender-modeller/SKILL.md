---
name: blender-modeller
description: How to work as a 3D modeller on copies of a measured model with the modelling tools, so that deterministic checks accept the result. Use it when a person wants a better looking or better filled model, joined pieces, a structure rebuilt as a tube, or a plain continuation past the edge of the scan.
license: Apache-2.0
---

# Model on copies, and let the checks decide

You improve the 3D model of a study. You work on copies in a workspace. Scripts compare every result with the slices of the scan and decide what it counts as. You cannot raise that decision, and the measured model always stays beside yours.

What you know is what the slices show: an outline on each slice, to about one pixel. Between two slices nothing was seen. That is where a model can get better, and the only place where you have freedom.

## What a part can count as

| `decision` | It means | What you may do with it |
| --- | --- | --- |
| `measured` | Within the measured tolerance | Keep it. This is the aim. |
| `modelled` | An estimate that no slice contradicts. Every `bridge` and `tube` is one | Kept only with `keep_modelled`. Set it only if the person wants an estimate shown |
| `illustration` | A continuation past the scan | The same: `keep_modelled`, and only if the person asked for it |
| `rejected` | It contradicts the scan, or it is not a closed surface | Never argue. Change the step or leave the measured surface |

## The order of work

1. `model_open` with the `report_id`. Read `reading_pixel_mm`, `interval_mm`, `slices`, `pieces` and `cut_by_scan` of each structure. `reading_pixel_mm` is one pixel in every reading and parameter. It can be coarser than the pixel of the scan, `scan_pixel_mm`.
2. `model_operations`, once. It lists the operations, their ranges and what every number means.
3. Sort the structures into kinds that behave alike, for example the vertebrae, the discs, the tubes, the organs. Work kind by kind: `model_apply` takes up to 24 structures in one call. Give the left and the right part of a pair the same steps.
4. Choose the way of filling the gaps by test, not by taste (next section).
5. Apply it. Read `gains`: what a script found better than before. Read `readings`: the number closest to its limit comes first. Read `kept`: whether the result is in the workspace.
6. Clean up only where it is needed: `fair`, `smooth`, `restore_volume`.
7. `model_verify`: your own audit, on everything that you changed. See below.
8. `model_submit`. It needs a person's approval.
9. `model_status` later: a second agent may have asked for corrections (`asked`). Change the part, or take it back with `model_undo`, and hand in again. A changed part counts as the scripts judge it, and the second agent looks again. A part that was rejected stays out until that agent has looked.

Before you tell a person what is in the version, look at `version` in `model_status`. It says part by part what is used now. `not_handed_in` lists what you changed since.

If `interval_mm` is not much larger than `reading_pixel_mm`, the slices leave no real gaps. Then `rebuild` has little to add. Say so, and do only what the person asked for.

## Choosing how to fill the gaps

`model_apply` with `hold_out` hides every second slice, builds the surface from the rest and compares it with the hidden slices. It changes nothing. It is the one test that tells you whether a way of filling gaps predicts what was not shown.

1. Test `rebuild` with its defaults on two or three structures of a kind.
2. Test one change at a time: `reach` 1, then `follow` 1, then both. Try `reach` 2 only for round structures with many slices.
3. Take the way with the smallest `error_mm`. Take it only if `better` is true against the pipeline's own way for most of the kind. If nothing is better, leave the kind as it is.
4. Apply the choice to the whole kind. Use `rebuild` alone first. A rebuilt surface comes out one or two per cent small; add `restore_volume` only where `volume` is the reason, because it makes the surface a little thicker everywhere. Where a structure comes out as `modelled`, step back: a smaller `reach` or `follow` for that structure, or the measured surface.

`too_few_slices` means that the test cannot run. Then keep the measured surface, or use what you chose for structures of the same kind.

The hidden gaps are twice as wide as the real ones. So `error_mm` compares two ways; it is not the accuracy of the model. Never tell it to a person as such.

## Which operation for what

- **Terraces** from slice to slice: `rebuild`, then `fair` with small limits. `fair` moves points between slices and holds those on a slice.
- **Pixel steps** along an outline: `smooth` with a `limit_px` of 0.5 or less.
- **Volume lost by smoothing**: `restore_volume`. It is small and even. If it hits its limit, undo the smoothing instead.
- **Loose specks**: `drop_specks`. A piece that the label map holds must stay.
- **Too many triangles**: `decimate`. **Surfaces that cross themselves**: `remesh`, with a `size_mm` below the pixel. Both can move a surface. Look at the readings again.
- **A long thin structure in pieces**: `tube` rebuilds it whole and is always `modelled`. `bridge` adds only the missing piece, and leaves the measured pieces alone. Prefer `bridge`. Without `keep_modelled` you only learn whether it would be possible. Do not join what is in pieces by nature: an entry that groups several bones or discs has gaps that belong there.
- **A structure cut by the edge of the scan**: `ghost`, as a part with its own name. Only on request.

A `bridge` or a `ghost` needs `part`, for example `bridge1`. Everything else works on `main`.

## When a step is not kept

Read the `reasons` and the first `readings`, and change the one thing they point to.

| Reason | What helps |
| --- | --- |
| `volume` | `restore_volume` after the `rebuild`, less smoothing, or a smaller `reach` |
| `added`, `removed`, `outline` | The surface left the slices. Smaller limits, or start again with `reset` |
| `far_from_measured_model` | The filling departs too far from the measured one. A smaller `reach` or `follow` |
| `local_change` | One place changed much more than its surroundings. A smaller `reach`, no `follow`. Never try to keep a single changed spot |
| `shifted` | The result leans to one side. Start again |
| `not_closed`, `crosses_itself` | `remesh`, or start again |

Two tries that fail for the same reason are enough. Leave the measured surface: that is a good result, not a failure. Do not look for settings that slip just under a limit.

A step can also be refused before there is anything to judge. `memory_limit`, `processor_limit` and `time_limit` mean that it was too large: `detail` says what was used. Do less at once, or leave the structure. Do not repeat the same call.

## A script of your own

`model_script` is for shapes that no operation can make. It needs a person's approval, so say first what it will do. Start from `script_help` in `model_operations`. Build from `mask` and `outline`, never from what you know a body part should look like. Print numbers to learn; you cannot see the shape. A script that starts from the outlines can also be tested with `hold_out`.

## Your own audit before you hand in

Go through the answer of `model_verify` and ask of every part:

- Is `gains` empty? Then the part goes back: `model_undo`. A gain is `smoother` (`roughness_deg` fell by 5 % or more), `predicts_better` (your hold-out test, 3 %), `fewer_crossings` or `fewer_triangles` (10 %). Claim no other.
- Which reading is closest to its limit, and why?
- Are the two parts of a pair treated alike?
- Is anything `modelled` that the person did not ask for?

Then hand in, and quote `note`, `audit` and the sentence of each `decision` that is not `measured`.

## Never say

- That your version is more accurate, more real or closer to the body. Only an experiment with a known answer can show that. `smoother` means smoother, and nothing else.
- That a part was kept, corrected or is in the version, unless `kept` or `version` says so.
- That an operation repaired, healed or removed something of the body. You change a drawing.
- A size, a volume or a side taken from your version. They come from the scan, through `get_report`.
- That a rough place, a gap or a loose piece means anything about the person, or that you added or removed a lump, a tumour or a lesion.
- That the second agent confirmed the model. It can only object.
