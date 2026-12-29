# GOLD 05 · Local posterior comparison

This private experiment compares an uncertain surface extension with [GOLD 04](../gold04/README.md). It changes one mesh on a copy. It never replaces the source segmentation, enters the measured surfaces or inherits the parent reviewers' verdict. Results require visual review. Neither a gap nor an apparent connection establishes tissue identity or anatomy.

## Read the comparison

Open the local `index.html`. The posterior preset shows the updated assembly and a native coronal slice. The 3D ochre region includes the estimated extension and its blended seam. The two views can face opposite directions. Align the camera with the image before comparing locations. The previous-version button switches the 3D sacrum and adds dashed pink sections to the current lines. The archived neural guides are optional illustrations.

Open `gold05.blend` with automatic execution disabled. In Scene Properties, set **MR_card** to zero and use **Model_view** to alternate between the current and previous assemblies. The changed vertices are in the sacrum's local proposal group. With **Model_view** zero, positive **MR_card** values select packed planes. In camera view or F12, **Section_view** zero shows a clean slice, one shows the current sections and two substitutes the previous sacrum for the bone layer. This avoids obscuring coincident lines. Recompute the intersections after any mesh edit.

## Decision rule

1. Review a registered coronal pixel against the native planes. A bounded ellipsoid tapers a companion label prediction near the review boundary. This is an explicit spatial prior. A tip can reflect the taper or acquisition limits. The original fusion rule remains unchanged.
2. Optionally weight the proposal using the difference between broad and narrow in-plane smoothing of sagittal T2 intensity. Interpolation transports a weight between slices. It provides no new observations. Low signal alone cannot classify a structure.
3. Extract the connected component at the seed at three levels. Require overlap with the parent. Blender uses its Manifold union solver in an offline workspace. Restore original coordinates at unchanged vertices, fair the seam locally, and reject open surfaces, islands, degenerate triangles and intersections.
4. Estimate occupancy at three depths per acquired slab. Compare added pixels with an adjacent outside ring. Normalise the difference in median intensity by the series' 99th percentile. Require a positive difference above 0.025 in at least two slices and a median above that threshold in each of coronal T2, sagittal T2 and sagittal T1. Rank eligible proposals by mean of those medians. Report STIR separately. An empty selection stops the run. A narrower trial needs a fresh review window and a new output folder.
5. Verify protected triangles, other parts, the full contact inventory and the retained signal regions. Recompute sacral plane intersections. Reopen the packed file, compare evaluated meshes to both archives, and test the clean, current and previous layers on every registered card.
6. Look for conflicting planes and for a misleading implication of continuity. Inspect the four camera renders and the original images with outlines disabled. Keep all trials private. The selected region, score and thresholds reuse the same images and cannot establish independent accuracy.

## Reproduce locally

Use the [lab runtime](../README.md#runtime-and-inputs) and the same sealed GOLD 03 root, GOLD 04 parent, Neural package and registered volumes as the prior run. BASE supplies the corresponding registration record and raw companion prediction using the TotalSpineSeg label map. REVIEW is a private checksummed JSON document containing the reviewed scene digest in `scene`, BASE registration digest in `registration`, one-based coronal `slice`, zero-based `pixel` pair, three physical window `radii` and `gate` set to `sagittal` or `none`. The window is a modelling parameter. Work from the repository root. Use a fresh TAG and keep reports and all input files outside git.

```sh
set -eu
umask 077
A=experiments/spine-lab/gold05
P=.venv/bin/python
OUT=data/spine-lab/$TAG
mkdir "$OUT"
"$P" "$A/local05.py" "$ROOT03" "$PARENT04" "$VOLUMES" "$BASE" "$REVIEW" "$OUT"
bash "$A/offline.sh" "$TAG" union
"$P" "$A/finish05.py" "$OUT"
"$P" "$A/check05.py" "$ROOT03" "$VOLUMES" "$OUT"
"$P" "$A/assemble05.py" "$ROOT03" "$PARENT04" "$OUT"
for action in build previous posterior section baseline
do
  bash "$A/offline.sh" "$TAG" "$action"
done
"$P" "$A/viewer05.py" pack "$ROOT03" "$PARENT04" "$NEURAL" "$OUT"
```

After visual inspection, write a private README.md and review.html describing the selected trial, discrepancies and limitations. The release records their hashes. Sidecars confirm file identity for a trusted local producer.

```sh
"$P" "$A/viewer05.py" render "$OUT"
"$P" "$A/release05.py" seal "$ROOT03" "$PARENT04" "$OUT"
"$P" "$A/release05.py" verify "$ROOT03" "$PARENT04" "$OUT"
"$P" -m pytest "$A" experiments/spine-lab/gold04
```

For a local [gallery](../gallery.py), supply both `GOLD 04` and `GOLD 05` paths in the choices file with the matching GOLD 03 reference. The generic preview includes surfaces only. Check the dedicated viewer or Blender for proposal colours, registration and limits.
