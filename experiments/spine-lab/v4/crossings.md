# Comparing two MR stacks at their intersections

This audit asks whether an image pair is internally consistent before a modeller changes a surface. It reads voxel values from the acquired planes and does not load any mesh. It never modifies a registration or makes a rejected pair eligible.

## Run locally

Use the registrations and voxel volumes prepared by `align.py`. The two input folders must use the same reference. Their NIfTI grids must put the acquired slice axis last, with one affine per stack. Split groups with different orientations upstream. The optional third directory adds the second set of axial stacks.

```sh
.venv/bin/python experiments/spine-lab/v4/crossings.py BASE OUT AXIAL_FIT --audit-rejected
.venv/bin/python -m pytest -o addopts='' -q experiments/spine-lab/v4/test_crossings.py
```

`OUT/crossings.json` and its checksum are private run outputs. Without `--audit-rejected`, rejected pairs appear with the status `skipped_rejected`. With that flag the audit uses the rejected candidate pose when one exists, otherwise the original header geometry. The fields `pose_a` and `pose_b` identify this distinction. `eligible` only reports whether the upstream registrations were accepted. Even an eligible pair can have too little common signal to evaluate.

## Geometry

The [DICOM image plane specification](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.2.html) defines pixel positions, directions and centre spacing separately from nominal slice thickness. The audit starts from the corresponding LPS voxel-centre affines. Each image's registration maps a location from the common reference into that image's LPS frame. Multiplying by the inverse voxel affine gives a physical-to-index map. Setting the third index of each image to an integer gives two plane equations. Their common solutions form a line when the normals are independent.

For each slice pair the code chooses the point on that line closest to the unperturbed centre of stack B. The cross product of the plane normals gives a unit line direction. The comparison window extends 50 mm on either side and uses 0.5 mm samples. Only the two intersecting images are read, using bilinear interpolation in each plane. An oblique plane is handled by its affine. No through-plane interpolation is used.

Lumbar MRI has an established precedent for [projecting axial planes onto sagittal images](https://cse.buffalo.edu/cadi/papers/2010/2010_2.pdf). [Kim and colleagues](https://pmc.ncbi.nlm.nih.gov/articles/PMC3328314/) explored motion estimation by matching intensity profiles at slice intersections. [Later work](https://pubmed.ncbi.nlm.nih.gov/40112563/) used multiple optimisation starts for difficult slice motion. Those motion studies concern fetal brain imaging. The present thresholds, filters and perturbations are experimental choices for a sensitivity audit. Their ability to identify spatial errors on clinical spine images has not been established.

## Interpretation

* Pair keys take the form `source__cross`, `source__axN`, `cross__axN` and, with the optional directory, `t1__fitN`. Compare acquisitions of like contrast. A line can pass through many tissues. It cannot locate a specific nerve root or identify a lesion.
* Stack B is virtually moved by ±0.5, ±1 and ±2 mm along each LPS axis. Positive values move the image in the reference frame, so the lookup subtracts the displacement. All 18 probes recompute the exact intersection. Each shares the same slice-pair IDs and along-line abscissae as the baseline. Locations can move perpendicular to the line as the planes move.
* `coverage` counts possible slice pairs, baseline intersections in the window, pairs retaining at least 25 mm across every position, and pairs retaining enough contrast. `common_support_mm` sums spans over the retained pairs. It can include nearby or repeated anatomical locations. The effective sample size is smaller than the number of line samples.
* Each profile is clipped to its own 5th–95th percentiles. It must span more than 3.5% of the stack's 1st–99th percentile range before clipping. The test must pass in both images at all positions. The geometric cutoff excludes stacks less than 15 degrees apart. Empty results are explicit rather than encoded as zero agreement.
* `baseline.median_ncc` is the median Pearson correlation of the two smoothed profiles over usable lines. The smoothing Gaussian has a 0.65 mm standard deviation. `median_detail_ncc` removes a 5 mm Gaussian background from the fine profile before computing the correlation. `detail_iqr` reports the 25th and 75th percentiles. The sign is retained. The number is a similarity score, with no interpretation as a probability or a distance.
* `strongest_probe` is the nonzero displacement with the highest median line-by-line change in detail correlation. This value can be negative. `fraction_improved` shows how many lines support that sign of displacement. Inspect the complete `probes` sweep and `by_slice_b` coverage before interpreting a peak. A small maximum can reflect an insensitive comparison. A large maximum may reflect partial volume, signal differences or local motion. The maximum of many trials overstates evidence for an improvement.
* A line intersection does not account for each sequence's slab profile. Registered slices can average different tissue even at identical spatial coordinates. Intensity differences do not uniquely distinguish incorrect registration from blur, acquisition changes or anatomy.

## Six further experiments

1. **Predict the third view.** Estimate a translation from sagittal–axial crossings, freeze it, then measure the change on coronal–axial lines. Compare with the original pose using common support. Keep the third view out of fitting.
2. **Test local instead of whole-stack motion.** Divide each line into fixed-length physical windows. Estimate displacement separately in each window and plot disagreement against the whole-line result. A broad plateau should remain unresolved.
3. **Estimate a rotation envelope.** Apply small positive and negative rigid rotations about the stack centre. Require evidence on multiple nonparallel crossings before interpreting a rotation. Use numerical phantoms with known rotations and decoy translations.
4. **Propagate slice thickness.** Use the measured in-plane pixels of a crossing view to approximate the other view's slab response. Compare box and Gaussian profiles with the centre-line baseline on an analytic 3D phantom. Check that obliquity changes the projected kernel width correctly.
5. **Stress-test outlier handling.** Insert a corrupted strip, regional intensity drift or one blank slice. Compare clipped correlation, ranks and weighted robust residuals under the same perturbation schedule. Report the fraction of supported lines lost.
6. **Turn disagreement into a review aid.** Draw the physical intersection line in both source images with linked cursor positions and synchronised intensity profiles. Expose the accepted pose and trial pose as separate overlays. Keep excluded acquisitions visually distinct and unavailable to the modelling step.
