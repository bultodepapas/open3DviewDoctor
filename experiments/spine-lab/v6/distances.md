# Measure separation between mesh versions

Use this audit when a Blender edit changes vertices or triangulation. It compares two representations of a surface. An agreement score gives no assurance that either model matches the scan.

## Agent workflow

1. Export each version to the lab mesh archive in the **same LPS millimetre frame**, with object transforms applied. Check registration, units, part names and clipping first. Comparing Blender metres directly with LPS millimetres invalidates the result. Do not align the models to minimise the error before an audit of their placement.
2. Use an output directory dedicated to this comparison. The CLI checks the SHA-256 sidecars of both archives. It writes private `distances.json`, `distances.npz` and their sidecars. Repeat `--partial PART` for truncated pieces whose end caps make them appear closed.

```sh
umask 077
V=experiments/spine-lab/v6
.venv/bin/python "$V/distances.py" "$OLD_NPZ" "$NEW_NPZ" "$OUT"
.venv/bin/python "$V/distances.py" "$OLD_NPZ" "$NEW_NPZ" "$OUT/finer" --step-mm 0.5
.venv/bin/python "$V/distances.py" --controls "$OUT"
.venv/bin/python -m pytest -o addopts='' -q "$V/test_distances.py"
```

3. Read `old_only` and `new_only` first. Unmatched labels have no distance. Check `partial_warning` per piece. It flags an open or inconsistently oriented mesh or a partial label declared by the caller. It cannot detect an artificial end cap. Both directions include all supplied faces. Compare a common field of view or flag the discrepancy for review before interpreting a missing patch.
4. Inspect both directions, the sampled maximum and surface coverage alongside HD95. Re-run with a smaller step where results could change an editing decision. A high forward distance and small reverse distance can mean missing coverage on the new model. A local spike can leave the 95th percentile unchanged.
5. The NPZ maps each matched part name to a float32 array with one unsigned millimetre value per **new** vertex in the original archive order. Verify the mesh and array digests against `inputs.new` and `field_sha256` before assigning a Blender POINT attribute. Heatmap values between vertices are interpolated. Run the reverse comparison to colour the old model, including patches absent from the new one.

## Definitions and limitations

The existing [project sampler](../../../src/trasluz/mesh/distance.py) subdivides source triangles to a maximum edge length, 1 mm by default. Each subtriangle assigns equal quarters of its area to its three corners and centre. The project queries the [VTK implicit polygonal distance](https://vtk.org/doc/nightly/html/classvtkImplicitPolyDataDistance.html) at each sample and takes the magnitude. The closest point may be inside a target face or on an edge. The comparison baseline instead finds the closest target **vertex** to each source vertex and counts vertices equally. It is sensitive to vertex placement.

The two directed `p95_mm` values are area-weighted quantiles. Their larger value is `hd95_mm`. Each coverage is the fraction of that direction's source area within a tolerance. Surface Dice divides the sum of covered areas in both directions by the sum of the surface areas. These conventions follow [DeepMind's surface metrics](https://github.com/google-deepmind/surface-distance/blob/master/surface_distance/metrics.py), applied here to triangle quadrature. The 0.1, 0.25, 0.5 and 1 mm thresholds are geometric probes. Coverage admits an extra 1e-9 mm for double-precision arithmetic at equality. This cannot recover precision discarded at export.

`max_mm` is the largest distance found at the samples in either direction. [CGAL's comparison of sampled and bounded-error Hausdorff metrics](https://doc.cgal.org/latest/Polygon_mesh_processing/group__PMP__distance__grp.html) explains the distinction. With identical indexed faces, `correspondence_bound_mm` adds a conservative upper bound. A point with fixed barycentric coordinates moves by a convex combination of its three vertex displacements. Its distance to the closest target point is therefore bounded by the largest corresponding vertex displacement. This bound may be loose for tangential motion. It is omitted when the triangle arrays differ.

## Synthetic experiments

The V6 controls run on generated planes on macOS arm64 with Python 3.12.16 and VTK 9.7.3. The default sampling step was 1 mm. All four inputs are deliberately open.

| Synthetic change | Vertex HD95 (mm) | Triangle HD95 (mm) | Sampled triangle maximum (mm) |
| --- | ---: | ---: | ---: |
| Retriangulate an 8 × 8 mm square from two triangles to a 1 mm grid | 5.000 | 0 | 0 |
| Same remeshing and 0.4 mm normal translation | 5.016 | 0.400 | 0.400 |
| Remove half the field | 4.000 | 3.500 | 4.000 |
| Lift one central vertex in a 20 × 20 mm grid by 1.5 mm | 0 | 0 | 1.500 |

Three checks led to the current procedure.

- A vertex comparison alone reports 5 mm of spurious HD95 after remeshing. Triangle queries correctly return zero.
- In the cropped example the reverse maximum is zero. The forward maximum is 4 mm. The analytic forward 95th percentile is 3.6 mm. Steps of 2, 1, 0.5 and 0.25 mm returned 3.667, 3.500, 3.667 and 3.611 mm. Sampling error can oscillate across refinements.
- At an exact 0.1 mm offset the first implementation counted only 96.53% combined coverage. Floating-point noise in the subdivided grid made the inclusive threshold unstable. With the rounding allowance the control reaches 100%, while a 0.100001 mm offset yields 0% at that threshold. The focal bump still has HD95 of zero even at the finer step, which makes the separate maximum essential.
