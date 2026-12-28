# The agent as a modeller

[Task index](guide/index.md) · [Edit a copy](guide/edits.md) · [Test the audit handoff](guide/standin.md#test-a-modelling-handoff)

An AI agent inside the service can work on the shape of a model. It never decides what its work counts as. This page says how that is built. The rule behind it is [decision 28](decisions.md); the options that were weighed are in [research report 10](research/10-agent-as-modeller.md); what it achieves is measured in [experiments/agent-modeller](../experiments/agent-modeller/README.md).

```mermaid
flowchart LR
  R[Finished run: labels, measured model] --> W[Workspace: copies]
  M[Agent: modeller] -->|operations or a script| B[Box: Blender, no network]
  W --> B --> C{Checks}
  C -->|measured, modelled, illustration| K[Kept]
  C -->|rejected| X[Measured surface stays]
  K --> S[model_submit] --> C2{Checks again} --> A[model-agent.glb]
  U[Second agent: auditor] -->|can only take away| A
  R -.->|always kept beside it| A
```

## The parts

| Part | Where | Licence |
| --- | --- | --- |
| Evidence, checks, table of limits, workspace, sandbox, merge | `src/trasluz/modeler/` | Apache-2.0, no `bpy` |
| Library of operations and the runner inside Blender | `studio/modeler/` | GPL-3.0-or-later, only ever run as a separate program |
| The ten tools | `src/trasluz/tools/modelling.py` | Apache-2.0 |
| Working instructions | `skills/blender-modeller`, `skills/model-auditor` | Apache-2.0 |

## The evidence

The only witness is the label map on the scan's own grid.

- **On a slice** the outline is known to about one pixel.
- **Between two slices** it is not known, but it is bounded. A surface point is supported if it does not lie outside both neighbouring outlines and not deep inside both. The distance to that zone is what `added` and `removed` mean.
- **Past the first or last slice** there is no evidence.

A *pixel* here is the scan's pixel within a slice, or the grid the labels were made on where that is coarser: a label map made at 1.5 mm says nothing finer, however fine the scan is. The tools call it `reading_pixel_mm`, and the pixel of the scan `scan_pixel_mm`. An *interval* is the distance between slices.

Because the zone between two unlike outlines can be wide, a lump could hide in it. So a second kind of check compares each changed place with its surroundings: another way of filling a gap changes long stretches alike, a lump changes one spot.

The images are a second witness, and only ever a sceptical one: if they show a weaker edge at the new surface than at the measured one, the state becomes "check with care".

## What a part can count as

| Decision | Shown as | Tier | State |
| --- | --- | --- | --- |
| `measured` | Like the pipeline's own surface | Unchanged | Unchanged, or lowered |
| `modelled` | "Modelled by the AI", marked | C | `check_with_care` |
| `illustration` | Beyond the scan, marked, a separate object | D | `check_with_care` |
| `inferred` | Inside the scan, not confirmed by it, marked with what it rests on, a separate object ([below](#inferred-parts)) | D | `check_with_care` |
| `rejected` | Not shown. The measured surface stays | – | – |

### The table of limits

In `modeler/rules.py`, version 4 (3 added the inferred parts; 4 the [surface filled from a reference shape](#a-surface-filled-from-a-reference-shape)). `tests/modeler/test_modeler_rules.py` tries each limit just inside and just outside.

| Number | To count as measured | To be shown at all | Where the limit comes from |
| --- | --- | --- | --- |
| Closed, facing outwards | required | required | – |
| Triangles that cross others | – | those of the measured surface, plus 0.1 % | Choice |
| On another structure, or mirrored | never | never | – |
| Outside both outlines (`added_max_px`) | – | 1.5 pixels (tube: 2) | Just above the pipeline's own largest value on public data |
| Inside both outlines (`removed_max_px`) | – | 1.5 pixels (tube: 2) | As above |
| Depth of a voxel that was lost | – | 2 pixels | Choice |
| A piece lost or added | never | never | – |
| Volume against the voxels | 2 %, thin parts 5 % | 25 % | Gate 5; choice |
| Voxels inside against labelled ones | 2 %, thin parts 5 % | – | Gate 5 |
| Distance to the voxel boundary, 95 % / largest | 1 / 2 voxels | – | Gate 5 |
| Distance to the outline on the slices, 95 % | 1 pixel | – | Gate 5's voxel, on the slices |
| New departure from the slices (`*_new_px`) | 0.6 pixel | – | Just above the library's defaults on public data |
| Change at one place only (`change_alone_px`) | 1 pixel | 2 pixels | As above. It equals the height of a narrow lump |
| Distance to the measured surface | 2 pixels or half an interval, the larger | – | Choice |
| Shift within the slice / across slices | 0.25 pixel / 0.1 interval | 0.5 pixel / 0.25 interval | Choice |
| Bridge: gap, stray, reach | – | 3 intervals, 1 pixel, 1 interval | Choice |
| Ghost: into the scan, wider than the cut, length | – | 0.05 mm, 0.5 pixel, 40 mm | Choice |

The shift within the slice is the one sideways movement that best explains where the outlines on the slices ended up. The centre of the whole body would not do: another way of filling the gaps moves it although every outline stays in place, and an earlier version of the table rejected honest work for that.

### A surface filled from a reference shape

`fit_reference` cuts the fitted shape at the scan's slices, looks at what the pipeline's way of filling gets wrong about that shape, and corrects the person's surface by a share of it. On the slices it changes nothing. Between them it often goes past the limits of the table, although it is closer to the truth. So such a surface, if the table rejects it, is judged a second time (rules version 4, decision 35). It must be made by library operations alone, `fit_reference` among them, and its way of filling must come at least as close to hidden slices as the pipeline's.

| Where | Limit |
| --- | --- |
| On the slices | At most 1.5 pixels from the outline |
| Before the first and after the last slice that shows the structure | The limits of the table: 1.5 pixels added or removed, 2 at one place. No hidden slice tests this region |
| Between the slices | None for added, removed or one place only. But nowhere further from the measured surface than half an interval or 2 pixels, the larger: the limit that a measured part has already |
| Everything else in the table | As it is |

What passes only this way is `modelled`, tier C, with the reason `filled_from_reference`. Nothing becomes easier to call measured, and nothing that the table lets through is judged again.

**The test at hidden slices is weak here, and the ceiling does most of the work.** The test hides every second slice, so it judges gaps twice as wide as the real ones. A shape that knows a whole vertebra helps more in a wide gap than in a narrow one, so the test favours it. With perfect outlines on the development cases it preferred the reference in all 60 fits with the default settings, of which 55 were closer to the truth, and also in all 60 with the full correction (`share` 1), of which 27 were. The strong settings are kept out by the ceiling and by the limits past the last slices.

Measured on 2026-12-27 on public lumbar scans, five people who had no part in the choice ([method](../experiments/agent-modeller/README.md#surfaces-filled-from-a-reference-shape)):

| Held-out runs, default settings | Vertebrae | Closer to the truth than the pipeline's | Shown by the table alone (of these, worse) | Shown by version 4 (of these, worse) | Worse by more than 0.05 mm | Median error of those shown, pipeline's → theirs |
| --- | --- | --- | --- | --- | --- | --- |
| Perfect outlines, slices 4.5 and 5.5 mm apart | 100 | 97 | 16 (0) | 99 (3) | 0 | 0.41 → 0.34 mm |
| Segmentation's outlines, simulated 4.5 mm stack | 25 | 23 | 4 (1) | 23 (2) | 0 | 0.72 → 0.69 mm |
| Segmentation's outlines, real T2 series | 25 | 23 | 18 (2) | 21 (2) | 0 | 0.79 → 0.76 mm |
| Segmentation's outlines, real T1 series | 25 | 21 | 22 (4) | 22 (4) | 0 | 0.78 → 0.78 mm |

With the segmentation's own outlines 66 of 75 were shown instead of 44. 8 of them were further from the truth than the pipeline's, the worst by 0.02 mm. The gain there is small too: a median of 0.02 mm, against errors of about 0.75 mm that come mostly from the outlines, which this operation does not touch.

### What the checks do not see

Measured on 30 public surfaces with 2,730 deliberate falsifications ([experiment](../experiments/agent-modeller/README.md#red-team)). These still count as measured:

- a narrow lump or dent of up to 1 pixel, most easily a dent between two slices;
- a wide lump or dent of up to 0.75 pixel;
- the whole surface moved by 0.25 pixel within the slice or 0.1 interval across, or 0.25 pixel thicker or thinner.

A lump or dent of 1.5 pixels or more never counted as measured. Up to 2 pixels it can still be *shown*, marked as modelled, if somebody asked to keep such parts; between the slices a [surface filled from a reference shape](#a-surface-filled-from-a-reference-shape) may go further, but no script can use that way in. So "modelled by the AI" must be read as its sentence says: an estimate.

The first of these is what the auditor is pointed at, see [below](#what-a-script-says-about-a-change).

A number that could not be measured counts as not passed. Sizes and sides in the report never come from a candidate.

## Inferred parts

[Decision 34](decisions.md#34-anatomy-the-images-do-not-show-may-be-added-as-inferred). A process that thick slices miss can be added as a part of its own: `inferred`, tier D, in the file of the illustrations, never merged into a measured or modelled surface. Sizes, counts and sides in the report never come from it.

| `basis.kind` | Made by | Taken from | Refused when |
| --- | --- | --- | --- |
| `reference_shape` | `infer_reference` | The part of the fitted reference shape that the measured surface has not | It lies more than 2.5 mm from the outlines on average |
| `symmetry` | `infer_symmetry` | The structure's own mirror image. The mid-plane is found from the measured surface | The two sides lie more than 1.0 mm apart, or the structure is itself the left or right one of a pair |
| `neighbour` | `infer_neighbour` | The next vertebra above or below, turned, moved and scaled by 0.8 to 1.25 | The two lie more than 1.5 mm apart, or the next one is of another kind (neck C3–C7, chest, lower back) |
| `drawn` | `model_script` with `role="inferred"` | Nothing. A script that changes one of the others makes it `drawn` too | – |

The distances are means over the closest three quarters of the points: the rest may belong to what is missing.

**What a part must pass.** Every limit is one row of `INFERRED` and `INFERRED_BY` in `rules.py`.

| Number | Limit | Where it comes from |
| --- | --- | --- |
| Closed, one body, facing outwards | required | – |
| Gap to its own structure; depth inside the measured surface | 0.05 mm; 1.5 mm | Choice; the operations go 0.7 mm in |
| Depth in another structure; share on another | 1 pixel; 2 % | Choice |
| Past the edge of the images | 0.05 mm | Choice |
| Share that another inferred part holds already | 10 % | Choice |
| Volume against the measured structure, by basis in the order above | 20, 15, 15, 10 % | On three public cases the largest single process was 9 % of its vertebra and the largest right piece 11 % |
| Reach from the measured surface, likewise | 40, 30, 25, 15 mm | Choice |
| All inferred parts of a structure together | 30 % | Choice |
| Residual | 2.5, 1.0, 1.5 mm | Just above the largest of 15 public vertebrae (2.17, 0.92, 1.29 mm) |
| `unlike`: grey values inside the part, 0 as in the structure, 1 as around it | 0.8; 0.65 if no other basis can be asked | Three public cases, below |
| `other_unlike`: the same in another series that covers the part | 0.8 | As above |
| Share that the best and the second best agreeing other basis has not | 50 %, 75 % | Three public cases, below |

**Who agrees.** For every inferred part, a drawn one too, the library lays all bases over the structure that it can and asks how much of the part each would put there (`basis.agrees`). The mirror image is not asked about a part on the mid-plane; what counts is the whole missing piece that the basis offers, not the part of it that a smaller `reach` leaves over, so a short stump is asked no more than the long piece it was cut from. If no other basis can be asked, the images stand alone and have to say more; if neither can speak, the part is refused. Agreement is **not evidence from the scan**: all bases are shapes of vertebrae. It says that a part is not an accident of one of them.

**What the images can say.** On the slices that cut the part, only where the label map shows no structure, the grey values are compared with those inside the structure nearby and those around the part. On MR this is often a weak witness, above all at a thin rim: cortical bone, ligament, air and flowing blood can all be dark, marrow and fat both bright. It refuses, it never confirms.

**A second series.** Where the run registered another series (`fuse/`), the same comparison is made there. If that series, outlined on its own, holds at least half of the part as the same structure, the part says so (`outlined_in_another_series`) and stays inferred.

**Measured on 2026-12-27** on public lumbar scans ([method, all tables](../experiments/agent-modeller/README.md#inferred-parts)). The limits were set on three people and then frozen; the figures are from five others. *Right* is a part with more than half of its new volume inside the true vertebra, *wrong* one with less than a quarter.

| Outlines | Pieces offered | Right, shown | Between, shown | Wrong, shown | Right, refused |
| --- | --- | --- | --- | --- | --- |
| Perfect, but one whole process was taken away | 508 | 105 | 17 | 8 | 71 |
| The segmentation's own, on simulated thick slices and on real T2 and T1 series | 403 | 5 | 5 | 4 | 46 |

- **A missing process comes back.** With one process taken away from each of 75 vertebrae, at least a quarter of it came back in 49 and at least half in 27. The median part shown had 69 % of its new volume inside the true vertebra; its surface lay 1.0 mm from the true one (95th percentile 2.3 mm).
- **Deliberately wrong parts are refused.** Of 2,133 parts that were moved, enlarged, mirrored or put anywhere, and were less than a quarter right, none was shown; with the segmentation's own outlines none of 1,930.
- **With real outlines little is shown, and about 3 in 10 of that is wrong.** The pieces are small there, and their numbers too: 4 of 14 is anything from 12 to 55 %. Wrong parts lay 1.8 mm from the true surface, right ones 0.6 mm (medians).
- **With real outlines the images hardly help.** Where a whole process is missing, grey values and the other bases tell right from wrong pieces equally well (area under the curve 0.89 each). At the thin pieces that a real segmentation misses, the grey values are close to chance (0.54) and the best other basis is worth something (0.71).
- **Most of what a segmentation misses is not a piece.** On these scans it missed 10 % of the vertebrae's volume, but only 3 % lay further than 1.5 mm from its outline. The rest is an outline that runs a little too far in. That is work for the measured surface and not for inferred parts.

The basis `drawn` is not in these figures. No language model drew anything here: its stand-in was a copy of the reference shape's piece, with which the reference shape agrees by construction.

What other rules would show instead is a [table](../experiments/agent-modeller/README.md#other-rules-for-inferred-parts) from which a person can choose. The limits above are unchanged until somebody does. Without moving any, asking for every piece (`which` up to 6) and not only the two largest shows more right ones: the right pieces are the small ones.

**What the checks do not see.**

- Anatomy that is unusual. A vertebra without a process, with a very short one or an asymmetric one is what every basis gets wrong in the same way, and then they agree.
- A part that is right in place and wrong in form by a few millimetres. The limits are wide enough to let that through, and the figures above say by how much.
- Where a drawn part came from. A script that takes a piece from the reference shape and changes it counts as drawn, and the reference shape then agrees with it. It still needs a second basis.
- Whether something is really missing. A piece can be offered because the outlines are a little too narrow everywhere.
- The neck and the chest as well as the lower back: there is no reference shape for them, so one basis fewer can be asked. Nothing was measured there.

## Two agents

The **modeller** works in a workspace of copies: `model_open`, `model_operations`, `model_apply`, `model_script`, `model_verify`, `model_undo`, `model_submit`, `model_status`. Every step is judged at once. Only a result that counts as `measured` is kept. Any estimate, a `bridge` and a `ghost` included, is judged and then left out unless it was asked for with `keep_modelled`. `hold_out` hides every second slice and measures how well a way of filling the gaps predicts them; it needs no truth from outside.

The **auditor** works in a session of its own: `audit_get`, `audit_decide`. It gets the numbers, measured again from the files, their limits, the list of steps, what a script found better, the hold-out test if there was one, and the state of the other side of a pair. Of an estimate it sees that it was kept with `keep_modelled` (`kept_on_request`): that is the modeller's setting, which it may use only when a person asked, and not a record of the person's words. It gets no word from the modeller, so there is nothing to be persuaded by, and its own reasons are codes, so it cannot pass an instruction on. The session that opened a workspace cannot audit it.

| The auditor says | Effect |
| --- | --- |
| `no_objection` | None. It is not a confirmation |
| `care` | The state becomes "check with care" |
| `correct` | The measured surface is used until the part was changed. Possible in two rounds |
| `reject` | The measured surface is used until the part was changed **and** looked at again |

A disagreement needs no referee: the more careful side wins. A decision is about one mesh, known by its hash:

- After `correct`, a changed part that is handed in again counts as the scripts judge it, and the version as a whole as "not audited" until the auditor has looked. Whether the change was the one asked for is for the auditor to say; `asked_before` shows it what it had asked. A request that kept a corrected part out had the model report a correction as missing that it had made.
- After `reject`, a changed part stays out until the auditor has looked at it.
- `no_objection` and `care` lapse when the part changes.
- On a mesh that has not changed, a later decision counts only if it is more careful (`no_objection`, `care`, `correct`, `reject`, in that order). A milder one is not taken and the part is listed under `kept_earlier`. In the first live session a part came back unchanged after `correct` and the next audit let it through; an objection now ends only when the part was changed.
- A part that the auditor decided on and that is no longer in the version is listed under `withdrawn`, with that decision. There is nothing to decide on it.
- `audit_decide` is refused with `submission_changed` if another version was handed in since that auditor's `audit_get`.

`model_status` lists under `version` what the files on disk hold, part by part, and under `not_handed_in` what differs from them in the workspace. `audit_opened` says whether an auditor has read that version. The tools cannot say whether one is at work: only the application knows.

### What a step answers

- **Before and after.** Each reading has `value` (after the step), `before_step` (the same part before it) and `before` (the measured surface). So a limit that an earlier step used up can be told from one that this step broke. `edge_mean_mm` is the mean distance from the surface to the nearest edge in the image, over all slices, before and after. It has no limit and decides nothing.
- **Where the hold-out error lies.** For a vertebra `regions` splits it into `body`, `arch` (with the processes), `left` and `right`. The split comes from the label map alone: the front wall of the spinal canal and its middle. Without a canal label, or where the split is not clean, there are no regions.
- **What a script printed.** `printed` holds the last 2,000 characters, also when the script failed, was stopped or saved nothing, and says when something was cut.
- **Dry run.** `model_script` with `dry_run` runs the script and all checks and answers as usual, but the workspace stays as it was. It is no step and has a budget of its own (30 per workspace). It needs the same approval as any script.

Three operations act on what earlier steps left behind. `pull_back` moves only points that stand further than `beyond_px` outside (or inside) both neighbouring outlines, and only back to that distance. `close_notches` fills holes and notches in thin structures with a rolling ball, within the outlines; what a slice itself shows open is filled only with `on_slices` `close`. `fit_reference` can limit how far a point moves (`cap_px`) and fade the reference out where it had to be bent to fit (`bent_mm`); both are off by default.

**Measured on 2026-12-27** on the three development people of SPIDER (cases 142, 162 and 209): every fifth slice of thin public labels was kept and the result compared with the thin ones. Perfect outlines, so a real segmentation is not covered. Vertebrae: the 12 of L1 to L5 that every way was tried on.

| Way | Mean distance to the true surface | Largest `added_max_px` | Over the limit of 1.5 |
| --- | --- | --- | --- |
| Measured surface | 0.292 mm | – | – |
| `fit_reference` | 0.262 mm | 2.38 | 9 of 12 |
| `fit_reference` with `cap_px` 1 | 0.261 mm | 1.42 | 0 |
| `fit_reference`, then `pull_back` | 0.262 mm | 1.39 | 0 |
| `fit_reference` with `bent_mm` 1 | 0.271 mm | 1.87 | 3 |

So `cap_px` and `pull_back` make the fit acceptable to the checks at no cost in accuracy, and `bent_mm` gained nothing here. After `rebuild` and `fair` no point stood out further than 0.9 pixel, and `pull_back` changed nothing. `close_notches` on 24 sound discs led slightly away from the truth (0.196 against 0.187 mm): it is for a hole that somebody sees, not for every disc. It took up to 18 s per disc.

### What a script says about a change

The limits say what is *too much*. They do not say what a change is *good for*, so the words "gain" and "local" are given a meaning that a script can test (`rules.gains`, `rules.signs`):

| Gain | Condition |
| --- | --- |
| `smoother` | `roughness_deg` is at least 5 % lower than that of the measured surface |
| `predicts_better` | The hold-out error is at least 3 % lower than the pipeline's |
| `fewer_crossings` | Fewer triangles cross others |
| `fewer_triangles` | At least 10 % fewer triangles |
| `joins_pieces` | It is an accepted bridge |

`roughness_deg` is the mean angle between the surface at a place and the average surface within half an interval of it. It is read at evenly spread points, so that cutting the same surface into finer triangles does not change it. Terraces raise it. None of these gains means that a surface is closer to the body.

| Sign for the auditor | Condition |
| --- | --- |
| `looks_like_local_change` | `change_alone_px` is 0.4 or more and `changed_area_pct` 0.3 or less |
| `close_to_limit` | A number is at 0.9 of the limit that applies to the part, or more, before rounding |
| `no_benefit` | No gain. Never for a bridge or a ghost |
| `too_much_modelled` | A surface counts as modelled and the measured one was in one piece |
| `doubtful_join` | The scan has slices between the two ends of a bridge, and they show nothing of the structure |
| `pair_treated_differently` | The steps differ from those of the other side |
| `numbers_missing` | A number has no value |

A sign is where to look first. It changes nothing by itself. The first one was measured ([experiment](../experiments/agent-modeller/README.md#signs-for-the-auditor)): it finds narrow lumps that pass every limit, and it is blind when the same step also changed the rest of the surface. The other thresholds are choices.

Two numbers that look alike are not: `volume_change_pct` is the enclosed volume, the gaps between slices included; `voxel_change_pct` counts voxel centres, so it sees neither a change between slices nor one much smaller than a pixel. A surface that lies a few hundredths of a pixel further in everywhere loses a per cent of its volume and not one voxel ([example](../experiments/agent-modeller/README.md#why-a-volume-can-fall-while-the-additions-are-larger)). `added_new_px` and `removed_new_px` are distances at a single point and say nothing about volume.

Whether the two agents run on the same model or on two is the operator's choice. The separation is by session: the service must give the auditor its own.

### Findings of the second live session

On 2026-12-27 two stand-in models worked through the application on one public MRI study: a modeller (37 requests) and an auditor (12 requests in 4 audits). No tool call failed. It is one session, so it shows what can be misunderstood and not how often. What it says about the check on the modeller's words is in [agent.md](agent.md#the-second-live-session).

| Finding | What was done |
| --- | --- |
| The skill sent every part without a gain back, also a ghost that the person had asked for. A ghost never has a gain | The modeller's skill makes the exception, and the auditor's says what to check on a ghost |
| After `model_undo` the version on disk still held the change | Said in the tool's description and in the skill: the version follows with the next `model_submit` |
| On the discs, `rebuild` with `follow` 1 won the hold-out test (0.874 against 0.956 mm) and raised `roughness_deg` from 14.2 to 15.4. `fair` then brought it to 12.0 | The skill says to look at it |
| The auditor could not see that a bridge was asked for, nor what became of a part that it wanted corrected | `kept_on_request`, `withdrawn` |
| A reading at 0.898 of its limit had no sign | Nothing changed in the code: the rule is 0.9 or more. The skill now says so exactly |
| A new part first came in the last round, where `correct` is not possible | The skill says what to choose instead |
| `not_audited` did not say whether an audit had begun | `audit_opened` in `model_status` |
| Three structures were `partial` in the report and not `cut_by_scan` in the workspace | Both are right. `partial` counts all six faces of the image grid, `cut_by_scan` only the first and the last slice, where a ghost can start. The descriptions say so |

Not done: a ghost says only that it is at the first or the last slice, not which end of the body that is; and nothing compares the two ends of a bridge.

## The sandbox

The box of one step holds, under neutral ids: the measured surface, the mask of the structures concerned, their outlines, their affine and the parts as they stand. It never holds an image, a name, a path or the report.

`modeler/sandbox.py` builds the walls without root, from Linux namespaces (`unshare`, `pivot_root`, `setpriv`, `prlimit`) and, where there is one, a systemd user scope:

- no network interface but a loopback that is down;
- a root folder with `/usr`, Blender and the workshop, read-only, and the box; nothing else of the machine exists;
- no other process visible, no capability, no further user namespace;
- 300 s, 6 GB, 128 processes, 600 MB of results per step. A step that ends at one of them is refused with `time_limit`, `memory_limit` or `processor_limit` and with what it had used. The kernel does not say why it stopped a program, so the last two are told from what was used; `killed` is left for a stop that fits neither;
- only `result.json` and plain `.npz` files leave the box. They are read without `pickle` and with size limits.

**Not covered:** system calls are not filtered, so a fault in the kernel stays reachable. The GPU is not in the box.

`python -m trasluz.modeler.sandbox` says whether it works on a machine, and if not, why. Where it cannot be built, library operations still run (they are reviewed code) and **a script is refused**. `TRASLUZ_UNSAFE_SCRIPTS=1` lifts that for development with phantoms; never set it in the service. `TRASLUZ_BLENDER` names the Blender program if it is not on the path. Without Blender the operations that need it (`decimate`, `remesh`) are refused and the others work.

## Files

```text
RUN/agent/model-agent.glb                  every structure; accepted parts of the agent, measured surface elsewhere
RUN/agent/model-agent-illustrations.glb    tier D: what continues past the scan, and inferred parts; only if there is any
RUN/agent/agent-model.json                 what each part counts as and why, with ready text in English and Spanish
```

`RUN` is the folder with `model.glb`, which is not touched. Every file has a `.sha256` sidecar. Illustrations have a file of their own, as [design.md](design.md) asks: whoever opens a downloaded model in another program sees neither the words over an illustration nor that it is off by default. `AgentModel.load(folder)` reads and checks them.

In `agent-model.json` (schema 0.5; older files still load):

| Field | Use |
| --- | --- |
| `changed` | `false`: nothing was accepted, there is nothing to switch to |
| `note`, `audit_text` | Always show them with this version |
| `illustrations` | `file` and `sha256` of the file with the illustrations; `null` if there are none |
| `structures[].shown` | `measured` or `agent`: where the structure's own surface comes from |
| `structures[].parts[]` | Everything handed in, the rejected parts too: `node` (name in the GLB; `null` if the part is not used), `file` (which of the two GLB files holds it, or `null`), `decision`, `tier`, `state`, `modelled_by_ai`, `text`, `reasons`, `cautions`, `history`, `held_out`, `reference`, `basis` (of an inferred part: `kind`, `residual_mm`, `from_structure`, `people`, `source`, `licence`, `agrees`), `numbers` |

Each node of the GLB carries in `extras`, besides the fields of `model.glb`: `source` (`measured` or `agent`), `part_of` (key of the structure), `part`, `role`, `decision`, `modelled_by_ai`. An inferred part also carries `basis` (its kind) and the ready sentences `text_en` and `text_es`. A viewer must show it apart from an illustration, which lies beyond the scan; one that does not know `inferred` still finds `tier: "D"` and `modelled_by_ai: true` in the file that is off by default.

### Loading the two models together

For whatever draws the agent's version: a viewer or a picture job.

1. Read `agent-model.json`. If `changed` is `false`, draw the measured model and stop.
2. `model-agent.glb` is the model. It holds every structure and is complete without the second file.
3. If `illustrations` is not `null`, the second file is `illustrations.file`. Check it against `illustrations.sha256`, as the first against `model_sha256`. In a job of the studio these are `more` and `more_sha256`, beside `model` and `model_sha256` ([studio/README.md](../studio/README.md)).
4. Both files share one frame: the same units and axes and no node transforms of their own. Put the nodes of the second beside those of the first. Never move, scale or join them. Names do not collide: a part is called `KEY__PART`, a structure `KEY`.
5. For every node of the second file, `extras.decision` says how to draw it: `inferred` (inside the scan) or `illustration` (past its edge). Treat any other value as `illustration`. Tier and state are in the extras too. In both, every point has the value 2 (nothing seen) in the attribute `_EVIDENCE`.
6. A picture with an inferred part carries its mark. Its sentence is `extras.text_en` or `text_es`; `extras.basis` is for a finer distinction.
7. If the second file is missing or its hash differs, leave it out and say so. Do not draw the picture as if the version had no such parts.
8. Choosing `part_of` chooses the structure. Sizes come from the report by that key, and never from a node of the second file.

A picture that leaves the second file out must say so when `counts.inferred` is not 0: "Without the inferred parts".

## By hand

```bash
python -m trasluz.modeler.verify RUN CANDIDATE     # exit 0: nothing rejected, 1: something was, 2: could not judge
.venv/bin/python -m pytest tests/modeler
TRASLUZ_LAB=1 .venv/bin/python -m pytest tests/modeler/test_modeler_sandbox.py     # where Blender is
```

## Adding an operation

1. Describe it in `studio/modeler/operations.json`: what it does, its range, how far it can move a surface.
2. Write it in `operations.py` (numpy) or `blender.py`. It gets a `Piece` and returns points and triangles.
3. Test it against a shape whose answer is known, and that it keeps the bound it states.
4. Try it with `experiments/agent-modeller/sweep.py` before the skill recommends it.

A new operation needs no change to the checks: they look at the result, never at how it was made. The exceptions are operations that take a shape from elsewhere: they must be known to have done so (`REFERENCE_OPERATIONS`, and `basis` for those that make an inferred part).

## What the agents can look at in 3D

`model_look` and `audit_look` give a picture of a slice, and since 2026-12-27 also six of the [looks](design.md#looks) of the candidate they work on: `atlas`, `lantern`, `crystal`, `clay`, `apart` and `cutaway`, framed on the structures they name, or the whole model. Which one answers which question is in the skill `blender-modeller`.

- The agent picks from lists. The picture is made by the reviewed template, outside the sandbox and in the program's own turn at the graphics card. No script of an agent takes part.
- What is drawn is what a person would get if the candidate were handed in now: `merge` puts it together, so modelled, inferred and illustrated parts carry the marks that the scripts gave them, and a part that is not accepted is not drawn. The answer names it.
- The pictures hold no pixel of the scan. The one that does, `cutaway`, exists only if the person agreed to send pictures of the study to the provider.
- Nothing can be decided from such a picture. The answer says so, as it does for the others.
- An added part is drawn with the structure it belongs to, and the frame holds both. In an exam of the spine, what is around the spine is faint or left out, as in the viewer; the answer says so in `around_the_spine`.

### Where it went wrong

`worst` answers the question that a refusal leaves open: which spot? `modeler/places.py` asks each check for the point where it read its largest value; a test holds that value against the number of the verdict. The check that refuses the part comes first, then the one closest to its limit; `check` chooses another. One picture then shows

1. the contours at that place, cut at its exact height: this shape, the measured one, and the outline that was found. Between two slices these are the outlines of both, because the rule is about the room between them;
2. the surface around the place, from the standard side that sees it best, orange where it lies outside what the slices show by more than a pixel and blue where it lies inside. If no side sees the place, what stands before it is cut away and the answer says so;
3. the measured surface from the same place.

It needs no Blender. Pixels of the scan are in the first panel only with the consent, and only if the place lies on a slice.

The last result of a part that was not kept stays in the workspace, under `not-kept/`, until another one is kept or the part is taken back. It is in no candidate and in no version. `slice`, `montage` and `surface` show it with `version` `not_kept`, and the answer and the picture say that it was not accepted.

Checks of a whole shape have no place: a volume, a shift, how much other bases disagree. The answer names those that are over their limit.

### What changed since

`changed` is the studio's template `compare`: the version before, the one now, from the same camera, and the one now coloured by its distance from the one before. For the modeller "before" is what was handed in last; for the auditor it is the version that an auditor opened last (`submitted-before/`), and in the first round the measured model. Added parts beyond the scan and inferred parts are drawn and not compared.

### How many pictures

Every answer says `pictures_left`, `model_open` too, and the first look also `picture_budget`. The budget is `max_pictures` in the [policy](../src/trasluz/tools/policy.py). A look that has numbers still gives them when the pictures are used up.

## Not built

- **Pictures for the agent.** Both agents work from numbers. A picture path (outline over slice) would send pixels of a study to a provider, so it stays an explicit choice of the person (level L2 of the [tools](../src/trasluz/tools/README.md)) and is not implemented.
- **Looks for tiers C and D in the older studio templates.** `still`, `turntable` and `context` have none. `look` and `compare` do.
- **Review.** The sentences in `modeler/resources/phrases.json` await clinical, legal and translation review.
