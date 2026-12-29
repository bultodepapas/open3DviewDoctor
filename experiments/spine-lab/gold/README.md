# GOLD · Frozen Blender comparison reference

To refine a sealed reference and compare its vertebrae, discs and neural context across complementary native planes, follow [GOLD 02](GOLD02.md).

For a peripheral contour search, cutaway illustrations and a fixed-centre signal control, see [GOLD 03](../gold03/README.md).

To compare illustrative lumbar exit paths with acquired MR sections, see [GOLD 03 Neural](../neural03/README.md).

For a source-linked review with optional local signal, camera-matched Blender sections and independent audits, see [GOLD 04](../gold04/README.md).

For a bounded posterior surface proposal with a switchable parent and native contrast checks, see [GOLD 05](../gold05/README.md).

For per-face coverage, missing-region checks, alignment sensitivity and paired MRI review, see [GOLD 06](../gold06/README.md).

To simulate MR signal from its Blender meshes and compare registered planes, see [Virtual MRI](../mrscan/README.md).

Use this lab protocol to build a **private, versioned geometric reference** and score other illustrations in the same patient frame. GOLD is the experiment name. Clinical accuracy has not been established. The reference inherits biases from the starting segmentation, registration, smoothing and prior study of the images. Its mesh files are separate from the application, label map, measured surfaces, default reconstruction and selectable recipe history.

The intended comparison unit is the **whole disc** at a corresponding level. Schematic body illustrations do not have the same scope as complete vertebrae. Surrounding anatomy provides context, including inferred sheets and partial surfaces. No automatic label, diagnosis, tissue classification or measurement follows from a contour or its colour.

## Build one edition

Run at the repository root on the [lab workstation](../README.md#runtime-and-inputs). Use the existing project environment and the local Blender Python environment. Set `BASE` to a verified [V14](../v14/README.md) folder and `VOLUMES` to the original derived stacks with sidecars matching its registration. Set `V15` and `V16` to the corresponding completed [original](../v15/README.md) and [hybrid](../v16/README.md) experiments. Choose an unused private `TAG` using letters, digits, underscores and hyphens. Keep everything under ignored local storage.

```sh
umask 077
P=.venv/bin/python
K=experiments/spine-lab/gold
OUT="data/spine-lab/${TAG:?choose a new edition}"
"$P" "$K/reference.py" "$BASE" "$OUT" "$VOLUMES"
"$P" "$K/propose.py" "$OUT" "$VOLUMES"
"$P" "$K/decide_gold.py" "$OUT" "$VOLUMES" fit
"$P" "$K/panel.py" "$OUT"
```

1. **Register.** Check V14 file digests, inventory, accepted plane positions, rigid transforms and volume digests. Match physical coordinates to every native plane before allowing it into the common scene. Unlinked cards can be opened separately in Blender.
2. **Propose.** Compare the indexed original with a multi-contrast normal displacement, a moderate junction adjustment and an outer adjustment. The latter two consider nearby bone and local signal support. Darkness alone cannot distinguish a tissue boundary. Never use a requirement to fill every opening. The displacement field is smoothed in physical space and limited by clearance. Protect shared points, damp triangle reversals and self-intersections, then inspect the entire assembly with V14 contact checks. This search favours expansion and can miss both overextensions and omitted anatomy.
3. **Review.** Use three fresh isolated sessions with the [file stand-in](../../../src/trasluz/agent/STANDIN.md). Start one command per terminal with the same variables. Each reviewer may see only its request and referenced sheet images. Hide all method names, code, results, other votes, scores and audit-only images. The request contains the English brief. Abstention is allowed. Do not send local studies to external providers.

```sh
"$P" "$K/panel.py" "$OUT" sag
"$P" "$K/panel.py" "$OUT" echo
"$P" "$K/panel.py" "$OUT" rim
```

4. **Decide.** Compare sagittal T2, sagittal T1 and the available lower axial T2 stacks. Keep only slices shared by all options for each level and series. Average within a series, then equally across available series. Exclude voted options losing more than two edge points to the original. Rank eligible ballots by count then by score. A single vote requires a gain above two points. Exact ties and unresolved levels retain the original. Agents sharing a model and overlapping images can share errors. Save all choices before examining the audit set. V15 and V16 surfaces are withheld from this step.
5. **Challenge the choice.** Run a separate audit on sagittal STIR, coronal T2 and available lower axial T1. Pair slices at the plane centre. Also check the intersection of available slices at the centre and at ±¼ slice thickness. The paired edge score can follow adjacent edges or the other side of a dark rim. Changing which slices are evaluable can change the average. This is a within-study audit. Upstream registration and earlier experiments may have seen the same series. Keep regressions visible.
6. **Check shape.** Reproduce every ballot and compare every vertex and triangle with the selected option. Compute the original face area weighted mean distance from disc cap triangle centroids to the adjacent bone mesh. Hold face indices and weights fixed. Select each cap by signed face-normal projection on the disc short axis above 0.68 in magnitude. The distances describe the drawn meshes only.

```sh
"$P" "$K/decide_gold.py" "$OUT" "$VOLUMES" freeze
"$P" "$K/decide_gold.py" "$OUT" "$VOLUMES" test
"$P" "$K/interfaces.py" "$OUT"
bash "$K/blender.sh" "$TAG" build
bash "$K/blender.sh" "$TAG" render
"$P" "$K/publish.py" "$OUT"
"$P" "$K/publish.py" "$OUT" "$BASE" "$V15" "$V16"
"$P" "$K/browser.py" "$OUT" "$BASE" "$V15" "$V16"
"$P" "$K/browser.py" "$OUT"
```

## Inspect and freeze

- In `gold.blend`, open the **START HERE** text. Switch the complete assembly with **Model_view** (0 for GOLD, 1 for V14), use **Show_context** for the surrounding layers and show a registered plane or volume with **MR_card** or **MR_volume**. No script execution is required. The builder reopens the saved scene, checks visibility in all four states, reads back every surface, verifies packed images and compares transformed coordinates. The display GLB carries experimental tier D and explicit non-measured metadata.
- Open `index.html` locally in a WebGL 2 browser. Compare a chosen level, toggle contours, orient the 3D camera to the image plane and inspect the adjacent native images. The image and 3D panes have independent screen scales. The audit table opens the least favourable paired change per level. Preview the original, candidates, distance colours and context layers. Keep the sibling Blender and GLB files for downloads.
- Write a local `README.md` in the output folder with review decisions, disagreements, limitations and interpretation. The seal binds the deliverables, ballots, source, original files and comparison data with SHA-256 sidecars. Keep a separate copy of the printed release digest. The seal detects changed files against the saved manifest. It provides neither identity authentication nor a backup. Save subsequent revisions in new folders.

```sh
"$P" "$K/seal_gold.py" "$OUT" --seal "$BASE" "$V15" "$V16"
"$P" "$K/seal_gold.py" "$OUT" --verify
```

## Score another run

Use a new output JSON path outside the sealed file set. The checked candidate folder must contain a reopened Blender scene and the project GLB. The V15-style `checked.json` binds both files to the source volume. For staged V16-style exports, `edition.json` also binds the stage and parent. The wrapper reads these digests from the run. It rejects conflicting frames, changed files and different source hashes. Local manifests require a trusted producer.

```sh
"$P" "$K/seal_gold.py" "$OUT" --compare "$CANDIDATE" --save "$REPORT"
```

The default scope is `discs`. Add `--scope spine` to require whole vertebrae and sacrum too, or `--scope all` for the entire reference inventory including context. Use the original V14 directory or a second sealed edition with the same parent for a full comparison. Compare like scopes only. An aggregate dominated by unchanged surfaces obscures local edits.

The comparator converts the project GLB back to LPS millimetres with no new alignment. It samples both surfaces with area weights and queries the closest triangle in the other mesh. ASSD pools both directions by area. HD95 takes the larger of the two directed weighted 95th percentiles. Coverage pools the surface within 1 mm. Each disc contributes equally to the reported means. The tolerance is a display comparison convention. Missing keys disable aggregation. Inspect partial warnings. The viewer colours GOLD vertices by the one-way distance to the candidate, saturated at 3 mm.

For a stronger reference, collect masked independent expert annotations on native slices, record uncertainty and adjudicate disagreements before comparing any candidates. Use separate studies for external testing. The distinction between a documented reference standard and external testing follows [CLAIM 2024](https://pmc.ncbi.nlm.nih.gov/articles/PMC11304031/).

Synthetic controls can run without Blender, requests or private data.

```sh
.venv/bin/python -m pytest experiments/spine-lab/gold experiments/spine-lab/v6/test_distances.py
```
