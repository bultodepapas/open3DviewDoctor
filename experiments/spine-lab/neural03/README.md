# GOLD 03 Neural · Lumbar exit review

Companion to a sealed [GOLD 03](../gold03/README.md). Read the [anatomical and imaging review](../../../docs/research/19-neural/README.md) and [illustrated comparison](../../../docs/research/19-neural/index.html) first. This experiment adds optional guide meshes to a private copy in Blender. Their paths, calibre and endpoints are hypotheses. The original comparison, voxel labels, scanner inputs, measured GLB and application models remain separate.

## Reproduce a private review

Use the [local lab runtime](../README.md#runtime-and-inputs), including the offline macOS Blender Python environment. From the repository root set OLD to the sealed parent in the same private lab directory, VOLUMES to its verified NIfTI folder, and TAG to a new private folder name containing only ASCII letters, digits, underscores and hyphens. Use a fresh tag for each run. The commands create files exclusively. Keep all output private, including the HTML, which embeds original images and geometry.

```sh
set -eu
umask 077
P=.venv/bin/python
N=experiments/spine-lab/neural03
OUT="data/spine-lab/${TAG:?choose a new private tag}"
test ! -e "$OUT"
"$P" "$N/field.py" "$OLD" "$OUT" "$VOLUMES"
"$P" "$N/routes.py" "$OLD" "$OUT" "$VOLUMES"
"$P" "$N/bundles.py" "$OUT"
"$P" "$N/audit.py" "$OLD" "$OUT" "$VOLUMES"
"$P" "$N/sensitivity.py" "$OLD" "$OUT" "$VOLUMES"
for mode in build paths exits detail
do
    bash "$N/offline.sh" "$TAG" "$mode"
done
"$P" "$N/compare.py" pack "$OLD" "$OUT"
"$P" "$N/compare.py" render "$OLD" "$OUT"
```

Open **neural.blend** with embedded scripts disabled. Read START HERE. Use Root_view 0 to hide guides, 1 for paths with paired samples or 2 for all. Exit_level 0 includes all, 1–5 filter by exit and 6 isolates schematic caudal fragments. Neural_view controls the context. Model_view and Disc_view must be zero for the new paths. The staged gold.blend is the unchanged parent scene.

Open **index.html** in a browser with WebGL 2 and DecompressionStream. Select an exit and A or B. These are display labels. Inspect each pair in native sagittal images. Use Alinear to orient the camera like the current image and frame the focus in the close view. Only the right panel displays an actual section. Solo muestras hides interpolated spans and shows the accepted centres. Toggle Contornos, check neighbouring images and review axial crossings separately. Verify that changing the series moves the displayed marker, that the full acquisition can be inspected, and that no off-plane guide becomes evidence. A selected plane may cut a path away from the candidate exit. Compare the three renders with the previous pack.

Write the private review to README.md in OUT, including rejected options, losses, missing coverage, uncertainty, hardware and versions. Freeze the reviewed outputs and recheck them against the parent.

```sh
"$P" "$N/release_neural.py" seal "$OLD" "$OUT"
"$P" "$N/release_neural.py" check "$OLD" "$OUT"
"$P" -m pytest -q "$N"
```

The derivative uses neural-release.json. The staged release.json is the parent manifest. Never submit the derivative as a scored GOLD reference.

## Decisions and failure modes

1. **Constrain geometry.** Verify source hashes and registered planes. Use the disc short axis and canal centreline to orient a local coordinate system. Rasterise the parent solids on a 0.5 mm computational grid. This pitch is a numerical choice. It does not imply that the acquisition resolves such details. The coordinate frame, series names, exit priors, fan offsets and detail camera are tuned to the GOLD protocol. For a different field of view or protocol, recheck coverage and framing first.
2. **Explore five paths per corridor.** Dynamic programming searches a descending path from the canal towards the outside. Reward a vertebral roof and reject occupied positions. Compare geometry alone, two sagittal T1 weights, T1 with a brighter surround and combined sagittal T1/T2. A dark centre can also arise in vessels and other tissues. The search may miss a true course that lacks contrast or lies outside the narrow prior.
3. **Test acquired crossings.** Intersect the centreline with actual acquired planes. Use in-plane interpolation only. Normalise by the series' sampled 99th percentile. For each of 16 directions average two surrounding samples at 2.8 and 3.7 mm. Require median surround minus centre above 0.055 and at least ten directions above 0.035 in both sequences. Match each T1 crossing to the nearest eligible T2 crossing within 1.85 mm. Discard near-tangent crossings with an in-plane to through-plane step ratio above two. These thresholds are experimental. Local pairs do not imply continuous evidence between them.
4. **Keep failures visible.** Use geometry alone if signal-dependent options lack paired support. Stop if no admissible path exists. Only sagittal T1 and T2 enter the contrast score. Other stacks remain available to inspect. The selection and review share data. All upstream registration, prior geometry and earlier use of the same study limit independence.
5. **Build illustrative bundles.** Extend with staggered tapered strands and parallel transport of a cross-section. Cap each tube. Bound radii by disjoint midpoint balls, test signed distances, winding, self-intersections and containment of the proximal centreline. The deliberately separated geometry makes inference of clinical contact impossible. No labelled ganglion, sensory or motor subdivision, root count, nerve identification or side assignment follows from these guides.
6. **Review again.** Recompute pairs after smoothing, including any losses. The geometry-only baseline is recorded before the final sweep. Compare the zero offset with eight directions at three nominal radii, projected into the two native planes. Report both retained and new pairs. This measures sensitivity to the comparison point. It is neither a localisation error nor an accuracy estimate.
7. **Check the displayed artefacts.** Reopen Blender, compare world vertices and ordered triangles, test visibility and MR cards and use BVH collision checks. Only guide objects carry Guide, without Part. Render in separate processes. Cut the checked mesh arrays on native planes in the viewer. The release check verifies the position of every review point and its record, hashes and embedded payload. Passing these checks establishes consistency of the files. It cannot validate the anatomy.

The [synthetic tests](test_neural03.py) cover bounded routing, two-sequence contrast, obliquity, missing support, geometric veto, native-plane intersections, offset sensitivity, degenerate sweeps, close paths, orientation changes and figure provenance.
