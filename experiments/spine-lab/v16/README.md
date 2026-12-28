# V16 · Three hybrid modelling trials

The [application recipes](../../../src/trasluz/app/spine_trials.py) add three bilingual modelling briefs and studio configurations to the catalogue. **Process again** preserves separate snapshots. Inserting a draft is a manual action. The [lab](../../../docs/guide/lab.md) runs the corresponding English trials through a local file provider. It never replaces an application surface.

## What varies

| Trial | Ingredients from [V15](../v15/README.md) | Decision to inspect |
| --- | --- | --- |
| F | A's independent drawing, B's signed profiles and D's projected reviews | Freeze the freehand design before probing. Test the revised contours against neighbouring sections and allow local reversions. |
| G | The original control designs, C's oblique cage, D's previous revision and a reading guide | Choose end faces, transverse extent and body walls separately. Keep the profile donors fixed across the first two proposals. The final choice can restore individual components. |
| H | The same candidate pool, a reading guide, projected contours and a median control shape | Replace the donor names with a separate permutation for every level. Compare direct choices with partial moves toward a candidate from the median. Use median walls throughout. |

All three see the same sagittal and lower axial T2 sheets, two projections of their own proposals and local intensity differences. They receive no reference segmentation or benchmark results. G receives identified controls without donor notes. H receives only masked options, contours and local evidence. X is the penultimate D proposal. Z is the coordinate-wise median of A through E, giving D only one vote. All proposals use the same [control vocabulary](../v15/SKILL.md), paired interfaces and deterministic tessellation. The agents return data only.

## Private run

Use a fresh ignored directory, the verified V14 package, the matching V15 package including the D checkpoints, and the same registered source volumes. Keep sibling directories named `canonical` and `v15` for the offline download links. The fixed crop, level order and view mapping belong to the original experiment. Check orientation, coverage, correspondence and all displayed images locally before starting. Use a new adapter for other grids. The portable app recipes contain no crop.

Follow the [stand-in protocol](../../../src/trasluz/agent/STANDIN.md) with one new agent per session, no inherited conversation and no hosted provider. Give the stand-in only the protocol, its own exchange path and the wait limit. Keep all data and outputs private. Set the same local Blender environment as [V15](../v15/README.md).

~~~bash
umask 077
PY=.venv/bin/python
LAB=experiments/spine-lab/v16
# Define BASE, PREVIOUS, VOLUMES and OUT locally.
# Launch this separately for F, G and H. Each waits for its own stand-in.
"$PY" "$LAB/hybrid.py" "$BASE" "$PREVIOUS" "$OUT" F
# When each session has finished, replay and export its three stages.
for CODE in F G H
do
    "$PY" "$LAB/export16.py" "$BASE" "$PREVIOUS" "$VOLUMES" "$OUT" "$CODE" || exit 1
done
"$PY" "$LAB/score16.py" "$BASE" "$PREVIOUS" "$VOLUMES" "$OUT"
"$PY" "$LAB/pack16.py" "$BASE" "$PREVIOUS" "$OUT"
~~~

The exporter rebuilds requests and instructional images from the saved dialogue. It checks recipe identity, registration, control reconstruction, triangle winding, intersections, GLB round trip and Blender reopening. It keeps first, second and final stages even when two stages happen to agree. The outputs are tier D illustrations. The interfaces are shared by construction and cannot establish physical contact.

Open `index.html` locally in a WebGL 2 browser. Compare two linked cameras and cut both meshes at the same MR plane. The first set uses solid contours and the second uses dashed contours. Use a level button to isolate one disc in 3D and zoom into its image. The pale line in 3D shows its intersection with the image plane, including hidden segments. **Alinear con RM** aligns the camera with the two image axes. The shortcuts choose central sections among the common pairs. The level bars show a series average while the current section has its own score when available. Keep the complete package together for downloads.

## Evaluation

* Freeze the designs before running the [native image edge check](../../../src/trasluz/bench/judge.py). Use sagittal T1, sagittal STIR and coronal T2 as a separate evaluation. Exclude the supplementary pictures shown to E. Report the earlier sagittal T2 and axial T1 comparisons separately. The earlier evaluation influenced the choice of methods.
* For each acquisition take the intersection of available level and slice pairs across all stages and controls. Subtract the displaced response and express the difference in percentage points. Average within a level, then weight the acquisitions and levels equally. Report body scores separately. Dice measures agreement with an existing segmentation on reserved sagittal sections.
* Compare G with tied profile and footprint donors in both directions. Compare H with Z and a version with all nonzero votes at full weight. Keep the walls unchanged in each comparison.
* Inspect each level, repeat the comparison after dropping each level and perturb the plane by a quarter of slice thickness on a fixed intersection. Check selected pairs on their own shared sections. An absent contour has no score. Inspect coverage as well as rank.
* Neighbouring slices are correlated. Prior registration uses the study, so the unseen sections are not an independent exam. A stronger neighbouring edge or the opposite side of a dark rim can win the image test. Agreement with an application mask is not anatomical validation. A single session per recipe cannot isolate a prompt effect.

Run `.venv/bin/python -m pytest experiments/spine-lab/v15 experiments/spine-lab/v16 tests/app/test_spine_trials.py` for the modelling and catalogue checks. The application snapshot test needs localhost.
