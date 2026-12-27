# The agent as a modeller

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
| `rejected` | Not shown. The measured surface stays | – | – |

### The table of limits

In `modeler/rules.py`, version 1. `tests/modeler/test_modeler_rules.py` tries each limit just inside and just outside.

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

### What the checks do not see

Measured on 30 public surfaces with 2,730 deliberate falsifications ([experiment](../experiments/agent-modeller/README.md#red-team)). These still count as measured:

- a narrow lump or dent of up to 1 pixel, most easily a dent between two slices;
- a wide lump or dent of up to 0.75 pixel;
- the whole surface moved by 0.25 pixel within the slice or 0.1 interval across, or 0.25 pixel thicker or thinner.

A lump or dent of 1.5 pixels or more never counted as measured. Up to 2 pixels it can still be *shown*, marked as modelled, if somebody asked to keep such parts. So "modelled by the AI" must be read as its sentence says: an estimate.

The first of these is what the auditor is pointed at, see [below](#what-a-script-says-about-a-change).

A number that could not be measured counts as not passed. Sizes and sides in the report never come from a candidate.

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
RUN/agent/model-agent-illustrations.glb    what continues past the scan (tier D); only if there is any
RUN/agent/agent-model.json                 what each part counts as and why, with ready text in English and Spanish
```

`RUN` is the folder with `model.glb`, which is not touched. Every file has a `.sha256` sidecar. Illustrations have a file of their own, as [design.md](design.md) asks: whoever opens a downloaded model in another program sees neither the words over an illustration nor that it is off by default. `AgentModel.load(folder)` reads and checks them.

In `agent-model.json` (schema 0.2):

| Field | Use |
| --- | --- |
| `changed` | `false`: nothing was accepted, there is nothing to switch to |
| `note`, `audit_text` | Always show them with this version |
| `illustrations` | `file` and `sha256` of the file with the illustrations; `null` if there are none |
| `structures[].shown` | `measured` or `agent`: where the structure's own surface comes from |
| `structures[].parts[]` | Everything handed in, the rejected parts too: `node` (name in the GLB; `null` if the part is not used), `file` (which of the two GLB files holds it, or `null`), `decision`, `tier`, `state`, `modelled_by_ai`, `text`, `reasons`, `cautions`, `history`, `numbers` |

Each node of the GLB carries in `extras`, besides the fields of `model.glb`: `source` (`measured` or `agent`), `part_of` (key of the structure), `part`, `role`, `decision`, `modelled_by_ai`.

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

A new operation needs no change to the checks: they look at the result, never at how it was made.

## Not built

- **Pictures for the agent.** Both agents work from numbers. A picture path (outline over slice) would send pixels of a study to a provider, so it stays an explicit choice of the person (level L2 of the [tools](../src/trasluz/tools/README.md)) and is not implemented.
- **Looks for tiers C and D in the studio templates.** They refuse such a model. The viewer has to mark them.
- **Review.** The sentences in `modeler/resources/phrases.json` await clinical, legal and translation review.
