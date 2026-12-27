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

A *pixel* is the scan's pixel within a slice, or the grid the labels were made on where that is coarser. An *interval* is the distance between slices.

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

A number that could not be measured counts as not passed. Sizes and sides in the report never come from a candidate.

## Two agents

The **modeller** works in a workspace of copies: `model_open`, `model_operations`, `model_apply`, `model_script`, `model_verify`, `model_undo`, `model_submit`, `model_status`. Every step is judged at once. A step that no longer counts as measured is not kept unless it was asked for with `keep_modelled`. `hold_out` hides every second slice and measures how well a way of filling the gaps predicts them; it needs no truth from outside.

The **auditor** works in a session of its own: `audit_get`, `audit_decide`. It gets the numbers, measured again from the files, their limits and the list of steps. It gets no word from the modeller, so there is nothing to be persuaded by, and its own reasons are codes, so it cannot pass an instruction on. The session that opened a workspace cannot audit it.

| The auditor says | Effect |
| --- | --- |
| `no_objection` | None. It is not a confirmation |
| `care` | The state becomes "check with care" |
| `correct` | The measured surface is used until the part was changed and looked at again. Possible in two rounds |
| `reject` | The measured surface is used |

A disagreement needs no referee: the more careful side wins. An objection stays in force when the part changes, until the auditor has looked again. An acceptance holds for one version of the mesh only.

Whether the two agents run on the same model or on two is the operator's choice. The separation is by session: the service must give the auditor its own.

## The sandbox

The box of one step holds, under neutral ids: the measured surface, the mask of the structures concerned, their outlines, their affine and the parts as they stand. It never holds an image, a name, a path or the report.

`modeler/sandbox.py` builds the walls without root, from Linux namespaces (`unshare`, `pivot_root`, `setpriv`, `prlimit`) and, where there is one, a systemd user scope:

- no network interface but a loopback that is down;
- a root folder with `/usr`, Blender and the workshop, read-only, and the box; nothing else of the machine exists;
- no other process visible, no capability, no further user namespace;
- 300 s, 6 GB, 128 processes, 600 MB of results per step;
- only `result.json` and plain `.npz` files leave the box. They are read without `pickle` and with size limits.

**Not covered:** system calls are not filtered, so a fault in the kernel stays reachable. The GPU is not in the box.

`python -m trasluz.modeler.sandbox` says whether it works on a machine, and if not, why. Where it cannot be built, library operations still run (they are reviewed code) and **a script is refused**. `TRASLUZ_UNSAFE_SCRIPTS=1` lifts that for development with phantoms; never set it in the service. `TRASLUZ_BLENDER` names the Blender program if it is not on the path. Without Blender the operations that need it (`decimate`, `remesh`) are refused and the others work.

## Files

```text
RUN/agent/model-agent.glb     every structure; accepted parts of the agent, measured surface elsewhere
RUN/agent/agent-model.json    what each part counts as and why, with ready text in English and Spanish
```

`RUN` is the folder with `model.glb`, which is not touched. Both files have a `.sha256` sidecar. `AgentModel.load(folder)` reads and checks them.

In `agent-model.json`:

| Field | Use |
| --- | --- |
| `changed` | `false`: nothing was accepted, there is nothing to switch to |
| `note`, `audit_text` | Always show them with this version |
| `structures[].shown` | `measured` or `agent`: where the structure's own surface comes from |
| `structures[].parts[]` | Everything handed in, the rejected parts too: `node` (name in the GLB, absent from it if null), `decision`, `tier`, `state`, `modelled_by_ai`, `text`, `reasons`, `cautions`, `history`, `numbers` |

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
- **The hold-out results for the auditor.** It is asked whether a change has a use, but does not see that test.
- **Review.** The sentences in `modeler/resources/phrases.json` await clinical, legal and translation review.
