# V6 · Do separate views support the same edge?

Run from the repository root on an already staged model. Keep all arrays and reports in the private run directory.

```sh
umask 077
V=experiments/spine-lab/v6
.venv/bin/python "$V/support_map.py" "$BASE" "$AXIAL_FIT" "$MODEL_NPZ" "$OUT"
.venv/bin/python -m pytest -o addopts='' -q "$V/test_support_map.py"
.venv/bin/python "$V/test_support_map.py"  # optional synthetic sensitivity sweep
```

The model must have an SHA-256 sidecar and LPS millimetres in the staged reference frame. The two input folders must agree on the reference image and segmentation digests. The [V4 development loader](../v4/refine.py) opens the primary T2, accepted coronal T2 and accepted axial T1 images. Sagittal T1, STIR and axial T2 remain outside this calculation. A matching digest cannot prove that a separately supplied mesh was built from this study. Check its provenance before use.

## Reading the result

For every original mesh key, `support.npz` holds a uint8 code at each vertex and a float32 array named `key__shift`. The latter contains the signed edge residual along the mesh normal in mm **only for code 2**. All other entries are zero placeholders. Keep the original vertex order. Bind the arrays only after comparing the supplied model hash with `support.json` and checking both output sidecars.

| Code | Meaning | What to do |
|---|---|---|
| 0 | Insufficient coverage, weak signal or ambiguous peak | Keep the model estimate visible as uncertain. |
| 1 | At least one accepted edge, without a qualifying independent orientation | Review the corresponding image. |
| 2 | Edge offsets agree across orientations | Inspect the residual. An agreed peak may be far from the current surface. |
| 3 | Offsets from qualifying orientations span more than 0.45 mm | Check registration, nearby boundaries and slice thickness before considering an edit. |

The JSON includes raw vertex counts and surface area fractions. One third of each triangle's area contributes to each corner. Mean absolute residual and the fraction within 0.5 mm use only corroborated area. Both are null if no area qualified. Zero corroborated area is informative about the test's coverage. It cannot establish the absence of a structure.

## Implementation

[Greve and Fischl](https://pmc.ncbi.nlm.nih.gov/articles/PMC2733527/) used normal samples across a surface for boundary-based registration. [Haber and Modersitzki](https://pubmed.ncbi.nlm.nih.gov/17354837/) investigated gradient-based multimodal registration. These methods inspired a separate read-only check. All thresholds below are experimental.

1. Transform points, normals and slice axes using proper rigid registration and the voxel affine. Respect physical pixel spacing and plane centres as described by [DICOM](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.2.html). Accept only vertices within the smaller of 0.85 mm and one quarter of the centre spacing. Require an in-plane normal length g of at least 0.75.
2. Shift the profile origin to the local tangent's intersection with the nearest plane. If the signed plane displacement is h and the through-plane component of the normal is w, the in-plane correction along the projected unit normal is −hw/g. Multiply the detected in-plane peak offset by g to express its normal component. Curvature can invalidate this local plane approximation.
3. Compute physical gradients on one acquired plane at a time with Gaussian scales 0.40 and 0.65 mm. Search ±2.4 mm at 0.20 mm increments. Interpolation happens only within that plane. Reject out-of-field profiles, low gradient alignment, competing peaks and peaks beyond 1.5 mm. Require the same slope polarity across scales in each image. Different images may have opposite contrast. A quadratic peak estimate interpolates the samples without increasing acquisition resolution.
4. Compare signed offsets across distinct orientation families whose plane normals differ by at least 40° up to sign. Axial stacks cannot corroborate each other. Compute the midrange of all participating offsets if the total span is within 0.45 mm. Otherwise flag a conflict. No mesh is changed.

Repeated edges can reflect repeated artefacts, neighbouring anatomy, a common registration bias or partial volume. Input views already used for fitting cannot validate that fit independently.

## Sensitivity experiment

V6 synthetic control on macOS arm64, Python 3.12.16, NumPy 2.5.5 and SciPy 1.18.1. Two orthogonal views of an analytic smooth step used reversed contrast, 0.3 × 0.5 mm pixels, 4 mm plane spacing, random subpixel phase and independent Gaussian noise with standard deviation 2. The first sweep (seed 837) retained 600 of 600 strong steps across four known offsets. One of 150 pure-noise pairs also passed. The result motivates a second sweep with weaker steps.

The second sweep (seed 431) used the same 160 random pairs for each filter setting at each contrast. The gradient floor takes the maximum of the 80th percentile, 20% of the 99th percentile and the median plus a multiple of the median absolute deviation. Only that multiple was varied. The table shows the weakest nonzero contrast, a step of 3.75 intensity units, and a separate noise control.

| Multiplier | Weak steps corroborated | 95th percentile absolute error on retained steps | Noise pairs with only one orientation | Noise pairs corroborated |
|---|---:|---:|---:|---:|
| 1.5 | 113 / 160 | 0.240 mm | 20 / 160 | 0 / 160 |
| 2.5 | 112 / 160 | 0.241 mm | 11 / 160 | 0 / 160 |
| 3.5 | 97 / 160 | 0.216 mm | 3 / 160 | 0 / 160 |

The stricter setting discarded more weak edges. Every setting retained 160 of 160 steps at full contrast and 158 of 160 at quarter contrast. The production-independent CLI keeps the original 1.5 setting. These two sweeps describe idealized interfaces. No anatomical accuracy follows from them.
