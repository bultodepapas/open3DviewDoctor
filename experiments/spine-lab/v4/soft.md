# Axial muscle consensus

`soft.py` proposes one conservative, partial muscle fragment per label and paired stack. Each fragment comes from two predictions by the same model. Their agreement tests consistency across contrasts. Both can be wrong in the same way. The procedure does not infer root paths or full-length muscle anatomy.

## Inputs and command

Use a new private run folder with the masks from `muscle.py`. Keep the predictions and outputs out of Git. No weights, remote services or raw DICOM tags are needed here.

```sh
umask 077
.venv/bin/python experiments/spine-lab/v4/soft.py "$BASE" "$AXIAL_FIT" "$OUT"
.venv/bin/python -m pytest -o addopts='' -q experiments/spine-lab/v4/test_soft.py
```

The two registration records must share the same hashed source and native volumes. Pair each `axN` from BASE with `fitN` from AXIAL_FIT. Read `OUT/muscles/axN/mask.nii.gz` and `OUT/muscles/fitN/mask.nii.gz` only if both registrations were accepted. Each predicted volume must retain its acquisition grid and integer label values. Unpaired or rejected stacks and missing predictions are logged and skipped. A changed image, invalid transform or mismatched grid stops the run.

The eight MuscleMap labels cover paired thoracolumbar multifidus, erector spinae, psoas major and quadratus lumborum. See [tissue options and sources](tissues.md) for the dictionary, model scope and limitations.

## Geometry and acceptance

Each registration matrix R takes the shared base LPS frame to one acquisition's LPS frame. With the original index-to-LPS affine A, a mask's index-to-base affine is B = inverse(R) × A. For each T2 voxel centre, sample the T1 prediction at inverse(B1) × B2 × index. Nearest-neighbour interpolation preserves label values. The sampling footprint extends half a voxel beyond outermost centres and marks locations outside the footprint as unknown. This footprint approximates support using voxel spacing. It does not model scanner slice profiles or gaps.

For each label, compute Dice on the T2 grid over the common field only. Count coverage separately on both native grids as the fraction of that label falling inside the other acquisition. A high Dice on a tiny common field cannot pass the coverage gate. Report a null Dice if the denominator is zero.

The following are fixed experimental cutoffs. They carry no clinical interpretation.

- Require Dice of at least 0.65 and coverage of at least 0.60 in each direction.
- Require at least three T2 planes and 1,000 mm³ of voxel-grid intersection. The estimate uses grid-cell volume, including nominal inter-slice spacing.
- Retain the largest six-connected component only if it accounts for at least 80% of the intersection and independently meets the plane and volume limits. A missing plane splits components. Never join separate acquisition groups.
- Inset the in-plane mask with a 0.5 mm distance allowance plus half the smaller in-plane pixel dimension. Blur in plane with a Gaussian of 0.65 mm standard deviation. Resample linearly to approximately 0.72 mm while retaining native slice centres, then smooth by 0.32 mm and extract the 0.613 isosurface. The inset and elevated threshold promote a gap between neighbours. Tiny islands are discarded.
- Close the ends against a single exterior sample on the finer grid. End caps, smoothing and through-plane interpolation are modelling choices. Curved surfaces need not coincide with the exact voxel boundary. The resulting volume typically underestimates the original muscle volume and must not be used as a muscle measurement.
- Check closure, orientation, positive enclosed volume and non-degenerate triangles after float32 conversion. The caller must still test for self-intersection, intersection with the spine, and collisions with other candidate fragments before display.

## Outputs

`muscle_parts.npz` stores each eligible part as `axN_LABEL__v` in base LPS millimetres (float32) and `axN_LABEL__f` with zero-based triangle indices (int32). Convert coordinates to metres only once at the Blender boundary. An empty archive is valid if all proposals fail.

`muscle_parts.json` records thresholds, group status, prediction hashes and per-label results. A group's acceptance means it was evaluated. A part's acceptance makes it a candidate for the separate collision check. The component and plane indices are zero-based. Both output files receive SHA-256 sidecars.

For review, draw section contours on T2 and T1 independently. Inspect areas where just one model prediction extends to a field edge, artificial caps and label swaps. Keep isolated short fragments separate even when their labels agree. For quantitative testing, use independently drawn axial masks and report boundary error as well as overlap.
