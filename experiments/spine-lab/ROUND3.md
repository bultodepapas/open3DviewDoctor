# Slice-guided modelling in Blender

This extension starts from the frozen, scored output of the [parallel spine lab](README.md). All source and output folders stay local. It leaves earlier experiments and application runs intact. The example names below are relative to a private lab directory. A previous model must have been made from the same source, labels and registration. Mesh hashes alone cannot prove that connection.

## What the modeller can do

* Ask the local stand-in for a bounded search radius, per-view weights, disc weight and one or three parallel intensity profiles. A second call chooses between three fixed regularisation settings and keeping the existing geometry. The calls use [the stand-in protocol](../../src/trasluz/agent/STANDIN.md). They supply no images, source identifiers or raw geometry. The second call includes aggregate development metrics. Use a private exchange folder and a local agent. No new remote API request is needed.
* Guide a shared displacement by exact intersections with acquired planes. A triangle that cuts a plane supplies a segment, its midpoint, the projected face normal and a length weight. Along the projected normal, a centre-weighted gradient peak proposes a shift in millimetres. Two optional tangential neighbours suppress isolated peaks. End peaks, strongly oblique normals, missing pixels and inconsistent gradients lose weight. No new intermediate MR planes are invented.
* If the in-plane offset is d and the in-plane projection of the unit face normal n has length p, the fitted condition is n · u = p d. The unknown u is a trilinear 3D displacement shared by all pieces. A sparse least-squares objective adds a six-neighbour difference penalty and a tether to zero. The translation bound is enforced at the lattice nodes. Interpolation is a convex combination. The exported triangles still require explicit checks.
* Compare three volume modes. `fit-free` is the ablation with no volume constraint. `fit` projects the solve onto displacements with zero first derivative of enclosed volume per piece, then clips each node. Clipping and finite steps can change actual volume. `fit-strict` alternates projection and clipping, followed by a final projection and common scaling. It preserves the linear constraint up to numerical error. None of these guarantees exact finite-volume conservation. Reject any candidate with a flipped face or a relative volume change of 4% or more in a piece. This is a modelling budget, with no clinical interpretation.
* Review displacements by vertex in the offline viewer, in Blender with relative shape keys, or against the original plane locations. The surface viewer and the [contour viewer](review/README.md) serve different purposes. One shows how far corresponding vertices moved. The other shows how contours changed on actual slices. Near tangency, a small normal displacement can move a planar intersection much further.

## Reproduce a run

Use the environments in the lab README. The input folders contain the precomputed registrations, masks and image volumes described there. Keep intermediate files, exchanges and screenshots under ignored private storage. The public simulation requires the SPIDER data described in the lab README. Start from a new output directory for each experiment.

```sh
set -eu
umask 077
P=.venv/bin/python
L=experiments/spine-lab
D=data/spine-lab
R="$D/new-experiment"
mkdir "$R"
export VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
$P "$L/round3_agent.py" plan "$R" "$R/exchange-plan"
$P "$L/round3_fit.py" fit "$D/base" "$D/axial-fit" "$D/round2" "$R" data/public/spider
$P "$L/round3_agent.py" select "$R" "$R/exchange-select"
$P "$L/round3_fit.py" choose "$R"
bash "$L/blender_local.sh" "$R" inspect
$P "$L/score.py" "$D/base" "$R" final
$P "$L/round3_compare.py" "$D/base" "$R"
$P "$L/round3_linecheck.py" "$D/base" "$R"
$P "$L/deliver.py" publish "$D/base" "$R"
$P "$L/round3_map.py" "$R"
bash "$L/blender_local.sh" "$R" render 1560 20 final-three_quarter final-posterior final-detail
bash "$L/blender_local.sh" "$R" reopen
bash "$L/round3_blender.sh" "$R"
$P "$L/review/pack.py" "$D/base" "$R"
$P "$L/round3_planes.py" "$D/base" "$R"
bash "$L/round3_blender.sh" "$R" planes
```

The two agent commands wait for responses. For offline replay on the same case, copy the saved `plan.json` and `select.json` into the new directory in place of those two commands. To compare volume modes, change only the fit command, keep the same plan and stop at `development.json`. Keep the selection and the evaluation separate. The render command above assumes the previous finish chose the three-quarter camera. When replaying another finish, include its matching `final-VIEW` in the render list. The previous finish is used for the camera. No second smoothing pass is applied.

## Inspect and edit

* `v2-v3.html` has linked cameras, isolation, a displacement map and a blend control. The map always encodes the full endpoint difference in mm, including at intermediate blends. `comparar.html` instead compares the upstream reference against the selected model.
* `columna.blend` holds the final geometry. `columna-editable.blend` adds a shared scene property **Ajuste V3** from 0 (previous) to 1 (final). The **Cambio V3** vertex group is normalised by the largest vertex displacement. **Apoyo local** is a relative density of nearby weighted profiles, scaled by the 95th percentile. Neither tells how confident one should be. The point attribute **delta_mm** gives the unscaled distance. Use a duplicate when editing. Intermediate blends are previews. Blender checks for self-contact between non-neighbouring faces and for intersections between objects at 0, 0.5 and 1 after reopening.
* `columna-con-cortes.blend` is private and embeds image data. Its scene property **Corte RM** selects a single registered plane, with 0 hiding all planes. Use solid shading with texture colour. Read the Blender text block **LEEME · Cortes privados** for the index ranges. The planes are excluded from rendering. Image cards include all accepted planes of the listed stacks. The offline contour viewer skips empty intersections. The origin is the centre of pixel zero, so the card extends half a pixel beyond the outermost centres. Rows run down the PNG and up the UV coordinate system. After reopening, the verifier checks corner coordinates, image bytes, dimensions, UVs and every selector state. This checks file geometry, independent of possible registration errors.
* The Blender subprocess runs offline with original study files outside its readable workspace. Derived slices, `planes.json`, viewer files and Blender work files can contain sensitive data. Do not share them as public examples.

## Reading the evidence

`observations.json` counts accepted segments. `development.json` reports geometry, a development T1 comparison and the artificial displacement control. The latter uses six cropped vertebrae from three public [SPIDER masks](https://doi.org/10.5281/zenodo.10159290) by van der Graaf and colleagues, [Scientific Data](https://doi.org/10.1038/s41597-024-03090-w), CC BY 4.0. The mask supplies both the target and noisy simulated images with one contrast reversed. The known offset is [0.45, −0.40, 0.35] mm. Dice measures recovery in that favourable setting. It cannot predict error on a real scan.

`paired.json` repeats surface-area sampling at five seeds, with a common subset of pieces across all models and repeats within each series. `linecheck.json` separately samples exact planar sections by length and checks undirected gradient peaks with a different filter. Its coverage can differ. The ±1.5 mm control indicates how often nearby positions also coincide with contrast. A peak can belong to a different tissue. There is no manual ground truth here. Previously examined views carry development history, even when excluded from the current solve. Inspect per-piece losses, not only averages.

The approach draws on [multisurface spine segmentation](https://pmc.ncbi.nlm.nih.gov/articles/PMC7035880/) for coupled image forces, [Laplacian Surface Editing](https://igl.ethz.ch/projects/Laplacian-mesh-processing/Laplacian-mesh-editing/laplacian-mesh-editing.pdf) for regularised changes and [relative shape keys](https://docs.blender.org/manual/en/5.0/animation/shape_keys/shape_keys_panel.html) for reversible editing. The lattice and volume projection are experimental implementations. The cited papers do not validate this pipeline.

Run synthetic tests with `.venv/bin/python -m pytest -o addopts='' -q experiments/spine-lab`.
