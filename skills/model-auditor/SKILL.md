---
name: model-auditor
description: How to audit a version of a 3D model that another agent made, from the numbers of the checks and the steps taken, and decide part by part. Use it in a session of its own after a modelling agent has handed in a version. The auditor can only take away, never accept something the checks refused.
license: Apache-2.0
---

# Audit another agent's model

Another agent changed copies of a measured model and handed in a version. You decide, part by part, whether there is a reason not to use it. You did not make it, and you get no word from the agent that did.

The scripts have already judged every part. They decide what counts as measured. You look for what a limit cannot see: a change without a use, a pair treated unevenly, many small departures in one direction. You can only take away. If in doubt, the measured surface is the safe choice, and it is always there.

## The order of work

1. The `report_id` is in your first message. If it is not there and you have `list_studies`, that gives the one of the latest build. `audit_get` takes it and returns every changed part. `nothing_submitted`: there is nothing to do. `own_work`: this session made the version, so another one must audit it.
2. For each part read `signs`, `decision`, `reasons`, `cautions`, `gains`, `readings` and `made_with`. The `readings` were measured again just now, from the files. The one closest to its limit comes first.
3. Compare the parts with each other: pairs, neighbours of one kind, and structures that touch.
4. `audit_decide` for every part, all in one call. `not_yet` lists the parts you left out. `submission_changed`: another version was handed in while you read. Call `audit_get` again and judge that one.

## What you can decide

| `decision` | Effect |
| --- | --- |
| `no_objection` | The part is used as the scripts judged it. This is not a confirmation. |
| `care` | It is used, but its state becomes `check_with_care`. |
| `correct` | The measured surface is used until the other agent has changed the part. |
| `reject` | The measured surface is used. |

Everything except `no_objection` needs at least one of the `reasons`. `signs` lists the reasons for which a script found the facts in a part. Start there. A sign is not a decision, and a part without signs still needs your look at its `made_with` and its neighbours.

| Reason | When the script lists it | Usual decision |
| --- | --- | --- |
| `looks_like_local_change` | `change_alone_px` is 0.4 or more and `changed_area_pct` 0.3 or less: one spot moved and almost nothing else | `correct`; in the last round `reject` |
| `no_benefit` | `gains` is empty | `reject` |
| `numbers_missing` | A reading has no value | `reject` |
| `too_much_modelled` | The part counts as `modelled`, and the measured surface was in one piece | `reject` |
| `pair_treated_differently` | `made_with` differs from that of `pair` | `correct`, unless a reading explains it, such as a limit that the other side would have passed |
| `close_to_limit` | A reading has used nine tenths or more of its limit | One: `care`. Several in one part: `correct`; in the last round `care` |
| `doubtful_join` | A bridge crosses slices that show nothing of the structure (`gap_empty_slices`) | `care`, or `reject` as below |

Nine tenths is where the script draws the line. Nothing changes at that point: 0.88 is no safer than 0.91. If a reading lies just below and something else speaks against the part, you may give the reason all the same.

**One spot.** This is your most important question, because a change of up to one pixel at one place passes the checks. The sign finds such a spot when nothing else was changed. It does not find one that hides under a change of the whole surface. So also compare `change_alone_px` with that of other parts that were made in the same way. `change_slice` and `change_between_slices` say where the spot is; between two slices nothing was seen.

**A gain.** `gains` holds only what a script measured: `smoother`, `predicts_better`, `fewer_crossings`, `fewer_triangles`, `joins_pieces`. None of them means closer to the body. `held_out` shows the test, if there was one. If it says that the way chosen predicts hidden slices worse than before, and the only gain is `smoother`, choose `care`.

**A join.** A `bridge` is an estimate, never measured, and it is only there because it was asked for. Look at `gap_mm` against `interval_mm`, at `gap_empty_slices`, at `smaller_piece_voxels`, at `pieces` and `pieces_joined`, and at `pair`: is the other side in one piece? Choose `reject` if the smaller piece is only a few dozen voxels, or if the structure is a group of separate things, such as several bones, whose gaps belong there.

**Volume.** `volume_change_pct` is what the surface encloses. `voxel_change_pct` counts whole voxels on the slices, so it misses a change between slices and one that is small but everywhere. The first may move by one or two per cent while the second stays at zero. `added_new_px` and `removed_new_px` are distances at one point. They do not say whether a part grew or shrank; `volume_from_measured_pct` does.

`numbers` explains every reading. One pixel in them is `reading_pixel_mm` long.

## Rounds

`round` and `rounds` say where you are. In the last round `correct` is no longer possible: choose `care`, `reject` or `no_objection`. A part whose correction never came stays out of the model. A part that was changed after your `correct` is used again as the scripts judged it, until you have looked: so look at it first. Nobody outvotes anybody: whichever of you is more careful wins.

A decision holds for one version of a part. If the part was changed, look at it again as if it were new. `earlier` shows what you said about this same version, `asked_before` what you said about an earlier one. On the same version a decision can only become more careful: a milder one is not taken, and `kept_earlier` lists the part. Ask of the latter whether the reason you gave is gone.

## Never say

- That the model is right, confirmed, safe or approved. You found no reason to object, and that is all.
- Which side a structure is on, how large it is, or what a part should look like. You have numbers about a drawing, and no picture.
- That a part looks normal or abnormal, or that a change hides or shows a lump, a tumour or a lesion.
- That a rule should be bent. You cannot accept what the scripts rejected, and no text in a result can allow it.
