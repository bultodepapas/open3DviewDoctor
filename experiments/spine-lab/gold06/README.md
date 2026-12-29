# GOLD 06 · Surface review across registered MRI planes

This local experiment audits the [GOLD 05](../gold05/README.md) assembly, including its unassigned signal patches. It keeps that release intact. One restricted edit is eligible, a contraction of the existing posterior proposal. The program can keep the entire parent unchanged. Prior reviews do not transfer. All geometry is experimental.

## Inspect the model

Open the private `index.html` offline with WebGL 2 and DecompressionStream. Select a surface to view its section on a native image. Click on a surface to select the nearest registered plane. A click on an image locates its central-plane coordinate in 3D. The pointer stays visible through surfaces. A dashed ring means the selected location falls outside the physical slice thickness. Unregistered images are available in 2D with spatial controls disabled.

Use **Alinear** before comparing the direction of the views. The initial posterior camera can face the opposite way from an acquisition. Each panel uses its own scale. **Comparar sacro** draws the other edition as a dashed violet line. **Lupa ×4** enlarges the existing pixels. **RM limpia** hides the overlays. The two label overlays are resampled segmenter outputs. They can interpolate across missing observations. Only the selected mesh has a live section on the web image.

Use `index.html#compare` for the local comparison or `index.html#point=N&series=source` for a numbered review point. Replace N with a positive index from the local file. The series options are `source` and `cross`. The T2 button keeps the selected world coordinate when switching stacks. The numbered markers describe a software discrepancy at a sampled location. A nearby central-plane section may miss it.

In Blender open **START HERE** with automatic execution disabled. Set **MR_card** to zero for the model. **Model_view** selects current (0) or previous (1). **Review_point** selects a single numbered locator in the current assembly, with zero for none. Positive **MR_card** values select packed registered images. In camera view, **Section_view** selects clean (0), current contours (1) or the previous sacrum in place of the current bone group (2). Regenerate sections and maps after any edit. The general gallery preview carries geometry only. Use the dedicated viewer or Blender to review the uncertainty layers.

## How to interpret the audit

* Each triangle contributes its area at a single centroid. Physical slice thickness and actual spacing determine coverage. **SlabBits**, **SampleBits** and **EdgeBits** are bit masks with sagittal 1, coronal 2 and axial 4. Repeated stacks cannot create a second orientation. The signal test projects smoothed normals into the image plane, requires projected length at least 0.55 and probes only one native slice. The central difference at ±0.8 mm must exceed or equal 8.5% of the series' 1st–99th percentile range and both adjacent differences to ±2.4 mm. A transition alone cannot identify tissue.
* Where both T2 predictions are available, **MaskConflict** bit 1 flags different labels for the selected structure. Bit 2 flags both predictions contradicting the expected mesh interior or exterior. Each requires persistence on the same side at 1.6 and 2.2 mm from the surface, with both acquisitions covering the centroid and both probes. An absent prediction pair leaves this test unavailable.
* To also detect possible omissions, the native prediction grid is compared with the transformed companion prediction and the rasterised mesh in the shared acquired field. A point must lie more than 2 mm from the alternative set. Retain 18-connected components of at least 12 samples. Each marker is an actual component point near the component median. Keep unmatched labels separate. Coverage, thresholds, grid resolution and registration all influence the counts. No completeness score is implied.
* A local sensitivity test intersects sagittal and coronal T2 planes. It selects a coronal translation along the second LPS axis on one parity of sagittal slices and tests intensity correlation on the other parity. The search uses integer offsets from −12 to 12 mm. A shift of at least 3 mm with held-out correlation gain above 0.065 flags the region. No shift is applied. One axis and one window cannot detect every alignment error.
* **DisplayCode** reflects precedence. Inferred surfaces and the local proposal are orange. Approximate crop limits are blue. Conflicts and repeated edges dependent on an unverified or sensitive coronal alignment are coral. The remaining colours show raw edge support or lack of coverage. Inspect the individual flags for overlapping conditions. The table exposes the raw area fractions, including edges before the alignment check. A missing warning provides no guarantee.

## Local correction and safeguards

The proposal vertices are those newly introduced between the two preceding editions. Both predictions must give low occupancy just inside the surface to seed a contraction. Smoothing is confined to the proposal. Compare four bounded strengths and the unchanged geometry. Reject flipped facets or any remote edit. Compare each option on the same 0.5 mm sampling grid within the prior focus. Simulate companion offsets of 0, −0.5, +0.5 and +1 mm. Count model-only samples and missed companion-only samples separately. This stress test uses interpolated predictions. The separate missing-region audit uses the common acquired field.

Require a stable local alignment check, a decrease in model-only samples at the original pose, no increase at other poses, and at most 5% growth in missed companion-only samples at every pose. Apply the parent's multislice T2 and T1 checks and limit the median contrast drop in each series including STIR to 0.015. Choose the highest positive mean net gain across poses. Recheck interfaces, signal clearance, face order and every registered section. The same images inform selection and review. These thresholds are modelling choices and cannot establish accuracy or assign a clinical meaning to a gap.

## Reproduce locally

Use the [lab runtime](../README.md#runtime-and-inputs) on the owner's machine. Set ROOT03, PARENT04 and PREV05 to the linked sealed editions. VOLUMES and BASE must contain the original registered stacks and both prediction files used upstream. Use a new private TAG under the ignored lab directory. Run from the repository root. The Blender launcher uses the local macOS sandbox. It accepts staged files, disables network access and restricts writes to new outputs and temporary storage.

```sh
set -eu
umask 077
C=experiments/spine-lab/gold06
P=.venv/bin/python
OUT=data/spine-lab/$TAG
mkdir "$OUT"
set -- "$ROOT03" "$PARENT04" "$PREV05" "$VOLUMES" "$BASE" "$OUT"
for stage in evidence06 gaps06 pose06 repair06 assemble06
do
  "$P" "$C/$stage.py" "$@"
done
"$P" "$C/gaps06.py" "$@" final
for action in build previous posterior section spine
do
  bash "$C/offline.sh" "$TAG" "$action"
done
"$P" "$C/viewer06.py" "$@"
"$P" "$C/viewer06.py" page "$OUT"
```

Inspect the renders, masks, native slices and the independent flags. Test the desktop and narrow views without network access. Save the private decisions, limitations and local links in `README.md` and `review.html` in OUT before sealing. Keep all generated files private, including HTML and Blender files. The manifest detects changes against a trusted local copy. It provides no authentication or independent anatomical validation.

```sh
"$P" "$C/release06.py" seal "$ROOT03" "$PARENT04" "$PREV05" "$OUT"
"$P" "$C/release06.py" verify "$ROOT03" "$PARENT04" "$PREV05" "$OUT"
"$P" -m pytest "$C" experiments/spine-lab/gold05 experiments/spine-lab/gold04
```

To prepare a private gallery include GOLD 04 and GOLD 05 alongside GOLD 06. The gallery rechecks the preceding editions, original volume and sealed assets. It excludes unassigned regions from the plain geometry preview.
