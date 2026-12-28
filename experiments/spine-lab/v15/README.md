# V15 · Isolated Blender modelling trials

The [five application recipes](../../../src/trasluz/app/spine_trials.py) share the standard reconstruction engine. They change the bilingual brief, views, collection layout and studio settings. Use **Process again** for separate app snapshots. The [manual draft](../../../docs/guide/lab.md) starts no session by itself.

This experiment runs the English briefs independently through the local [stand-in provider](../../../src/trasluz/agent/STANDIN.md). A shared [drawing skill](SKILL.md) defines the coordinate vocabulary. The agent controls both interfaces of each disc, footprint, lateral curvature, taper and intervening body shape. The application supplies only a deterministic tessellator and the checked Blender exporter. Agent-authored Python never runs. A shared end face is a construction choice. It cannot establish a physical attachment. All outputs are tier D illustrations with no voxel authority.

| Variant | Additional information or capability |
| --- | --- |
| A | Supplied image sheet only, with no callable tools |
| B | A single signed image-gradient sampler restricted to the supplied sections |
| C | Oblique control cage and projected image contours for reversible edits |
| D | A frozen draft and five separate reviews using projections of the preceding geometry |
| E | Additional contrast and orthogonal images, MR signal and anatomy guides and disc boundary references, with no callable tools |

## Private protocol

The lab adapter requires a verified V14 directory, matching registered volumes, the existing local Blender runtime, Pillow and the vendored viewer modules. It targets a full lumbar field including the thoracolumbar and lumbosacral junctions. The coordinate sheet is fixed for the experiment. Review the source orientation, central field and level correspondence before use. For other grids or anatomical targets, change the crop, transform, prompts and evaluation mapping together in a new version. The portable app recipes do not carry this crop. Avoid using this adapter for other exams unchanged.

1. Use an unused, ignored private directory adjacent to the V14 directory named `canonical`. Inspect the rendered instructional pictures locally for burned-in text. Never give agents original files, labels, overlays from prior versions, reports, other agents' work or credentials.
2. From the repository root, run the first command separately for each code A through E. Start a fresh stand-in for each open request. Use only the protocol in [STANDIN.md](../../../src/trasluz/agent/STANDIN.md), the absolute path to the code's `standin` folder and a wait limit. Start each without inherited conversation. Keep the file provider and pictures local. There is no hosted call.
3. After the individual sessions have closed, run the remaining commands in order. The exporter replays the recorded replies against regenerated requests and images. It checks face orientation, closed surfaces, contacts and the GLB round trip before Blender reopens and verifies the saved scene. Failed attempts stay in their own folder. Keep the full package private.

~~~bash
umask 077
PY=.venv/bin/python
LAB=experiments/spine-lab/v15
# Set BASE, VOLUMES and OUT to private paths. Repeat for A, B, C, D and E.
"$PY" "$LAB/session.py" "$BASE" "$OUT" A
# After completing all five independent conversations
"$PY" "$LAB/produce.py" "$BASE" "$VOLUMES" "$OUT"
"$PY" "$LAB/produce.py" "$BASE" "$VOLUMES" "$OUT" --checkpoints
"$PY" "$LAB/evaluate.py" "$BASE" "$VOLUMES" "$OUT"
"$PY" "$LAB/pack15.py" "$BASE" "$OUT"
~~~

Open `index.html` offline in a WebGL 2 browser. Compare any two final models, the reference subset or an intermediate D checkpoint with the same camera and MR slice. Solid and dashed lines are cuts of the two disc sets. The full reference and the five independent proposals remain separate. The GLB and Blender links for the reference lead to its complete original assembly.

## Evaluation

The [image judge](../../../src/trasluz/bench/judge.py) samples native slice intensities normal to each mesh contour. Subtract displaced controls and report percentage points. Use reserved sagittal sections and whole withheld axial acquisitions. Compare only level and section pairs available in every member of the comparison. Weight levels equally after averaging their common sections. Separately compare the checkpoints on their own common support. Inspect changes after moving the sampled plane a quarter of a slice thickness. Restrict to the same pairs across depths before comparing ranks. Report coverage alongside scores.

Dice is overlap with the reference segmentation on the withheld sagittal grid. The reference had access to the study. It is not independent anatomical truth. Nearby edges, shared voxels, through-plane motion and different input coverage can affect rankings. A single trial per arm cannot isolate a prompt effect. Preserve the original canonical result. Never promote a candidate from this comparison.

Use `.venv/bin/python -m pytest experiments/spine-lab/v15 tests/app/test_spine_trials.py` for the synthetic checks. The app tests use localhost.
