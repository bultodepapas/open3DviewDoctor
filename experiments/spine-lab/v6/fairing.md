# Bounded mesh fairing before Blender

Use this experiment to compare smoothness, apparent loss of a small prominence and displacement against the unchanged mesh. Run it on signed-off candidate archives using closed, outward-oriented triangle surfaces in physical LPS millimetres. This tool does not open the scan. It cannot determine whether a ridge is anatomical or an artefact.

```bash
umask 077
.venv/bin/python experiments/spine-lab/v6/fairing.py "$MODEL_NPZ" "$OUT"
.venv/bin/python -m pytest -o addopts='' -q experiments/spine-lab/v6/test_fairing.py
```

Verify the input and each output against its SHA-256 sidecar. Keep all archives private. Each method writes its own file only if every piece passes its geometry checks. Use an unused destination for these filenames. The command refuses to overwrite a result.

| Output | Content |
| --- | --- |
| `fair_uniform.npz` | Two passes of graph-neighbour averaging at gain 0.38. |
| `fair_feature.npz` | Four pairs of opposing normal updates at gains +0.54 and −0.54 with a bilateral weight. |
| `fairing.json` | Development sweep, simulated controls, output digests, per-piece motion in mm, signed volume change in percent, backoffs, normal roughness, projected area ratios and failures. |

Both model files contain only the original labels with `__v` positions in mm and `__f` triangle indices. Recompute sampling flags from the new positions and actual scan grid when needed. The old flags could be stale.

## Method

[Taubin's two-step filter](https://www.cs.jhu.edu/~misha/Fall07/Papers/Taubin95.pdf) motivates the opposite signs. [Fleishman, Drori and Cohen-Or](https://www.cs.ucf.edu/courses/cap6412/2003/bmd03.pdf) motivate smoothing along normals and weighting by local surface height. The combination here is experimental. Its fixed weights and topology differ from those algorithms.

For each directed edge, take the component of the edge vector along the starting vertex's area-weighted normal. Use a Gaussian with height scale 0.55 mm and a second weight based on the dot product of its endpoint normals, scaled by 1 − cos(24°). Freeze these weights and normals for all passes. Low total weight damps movement across a sharp change. Restrict neighbours to one mesh edge, so unrelated nearby objects cannot influence the update. The filter operates at a resolution tied to local tessellation.

Clip each candidate's total displacement to 0.18 mm with a float32 round-off allowance. Check the actual exported coordinates against the original. For every face the dot product of new and old oriented areas divided by the original squared area must remain at least 0.25. If needed, halve the proposal for that piece up to eight times. Reject nonpositive volume. These guards cannot exclude intersections between objects or folds between nonadjacent triangles.

The roughness diagnostic is the RMS normal component of the vector from each vertex to its one-ring centroid. It can drop when a useful feature is erased. Compare only corresponding meshes with unchanged connectivity. Keep the original whenever image support or collision checks fail.

## Controlled experiment

Synthetic V6 run on Apple Silicon, Darwin 27.2.0, Python 3.12.16, NumPy 2.5.5 and SciPy 1.18.1. A star-shaped ellipsoid of radii 10, 8 and 6 mm carries a smooth 1.2 mm protrusion. The noise model rounds the projection onto an axis to the nearest simulated plane and retains the normal component of that error. It is a test of residual terracing, without an MR signal or segmentation stage.

Development used 4,100 vertices, angular width 0.15 radians, a 0.34 mm quantization step, two principal axes and three phases. A sweep combined 2, 3, 4 and 6 pairs with height scales 0.20, 0.30 and 0.55 mm. The objective added global radial RMS to half the sum of perturbed and clean prominence RMS. Four pairs at 0.55 mm minimized this development score at 0.04743 mm. The six-pair option reduced global residual further and distorted the clean prominence more.

The subsequent table uses 5,600 vertices, width 0.105 radians, a 0.42 mm step, two oblique axes and three different phases. An initial three-pair recipe had already been tried on this geometry before the sweep. Treat it as a sensitivity check. Each row is the arithmetic mean of the six trial statistics except for the clean column, which uses the unperturbed geometry once.

| Method | Global radial RMS, mm | Prominence RMS, mm | Signed prominence bias, mm | Absolute volume error, % | Clean prominence RMS, mm |
| --- | ---: | ---: | ---: | ---: | ---: |
| Unchanged | 0.07749 | 0.10187 | −0.02290 | 0.03713 | 0.00000 |
| Uniform | 0.03609 | 0.09338 | −0.08240 | 0.39994 | 0.07360 |
| Feature-aware | 0.03371 | 0.05838 | −0.04331 | 0.04682 | 0.03339 |

Error is radial at the resulting vertex directions. Prominence samples lie within one angular width of the pole. The reference volume is the signed volume of the clean triangulated phantom. The feature-aware method reduced radial error on the quantized control and still changed the clean prominence. Its absolute volume error exceeded that of the unmodified perturbed surface. No phantom number establishes an accuracy bound on anatomy.

## Prompt for the Blender operator

> Compare both fairing candidates with the untouched mesh. Report each object's maximum movement and signed volume change. Check inter-object intersections, nonadjacent self-intersections and native slice overlays before accepting any edit. Inspect the smaller features from two orientations. Record losses as well as improvements. If the independent views contradict the edit, keep the original and save the candidate separately.
