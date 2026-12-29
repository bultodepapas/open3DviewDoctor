# Spine surface experiment

To improve the manually curated Blender reference for one exam, [continue the GOLD Standard](gold/README.md#continue-the-reference). To test [modelling recipes](../../docs/guide/model.md#models-and-gold-editions), compare their outputs against the same preserved GOLD edition and the source images.

To test combinations against the five original designs, see the [V16 hybrid trials](v16/README.md).

For a controlled comparison of independent modelling instructions, start with the [V15 stand-in trials](v15/README.md).

For the combined pipeline and lab display, start with the [V14 canonical package](v14/README.md). The [V13 guide](v13/README.md) explains how to prepare its experimental alternatives.

A parallel, file-based modeller for a completed sagittal MR run. It shares the ingest geometry, segmenter outputs, registration, image-edge check and GLB writer with Trasluz. It never writes into an existing application run. All output belongs under ignored `data/spine-lab/`. No image, measurement, identifier or result of a private run belongs in Git.

## What changes

1. Start from TotalSpineSeg's original 1 mm isotropic *prediction*. The spacing describes the prediction grid. It cannot restore information missing between acquisitions.
2. Compare three copies. **Native** contours a Gaussian occupancy field with a lower threshold against background and a higher threshold against competing tissue. **Fusion** mixes the second registered segmentation when the part has at least 55% coverage and overlap Dice of 0.75 or more. At a clipped flank it tapers toward the second mask. **Anchored** also moves along surface normals toward locally coherent gradients in the available views, up to 0.42 mm. The surface extractor filters islands below 80 vertices except for the largest component. That heuristic can remove real details. All thresholds here are experimental.
3. Use the existing agent adapters to request bounded parameters and to select one method per family. Only aggregate development scores enter the selection step. The optional DeepSeek finishing call has a fixed, study-independent schema and prompt. No provider supplies geometry, measurements or executable code. The lab does not change the chat or default pipeline.
4. Blender applies bounded BMesh relaxation, backs off colliding recipes, and checks triangle intersections and self-contact between nonadjacent faces with BVH trees. A second check voxelises the result, counts connected components and checks its winding and closure. These tests cannot exclude every defect. The optional follow-up in `axial.py` uses one common, smoothed vector field for all surfaces, based on registered axial T1 contrast. Maximum displacement is 0.35 mm. Run the Blender checks again on this copy.
5. Compare registered images using the same physical sample spacing criteria as the repo, area-stratified sampling, a displaced control, and five random seeds. Compare only common evaluable pieces. Never select a winner by visual smoothness alone. A score indicates edge contrast, not distance to anatomical truth.
6. Open the offline HTML with WebGL 2. Each piece can be isolated and the two models share a camera. Shading by distance from the primary plane centres is a sampling aid only. Values 0, 1, 2 in the Blender point attribute `corte` denote within 0.5 mm of a centre, between centres, and outside the span of sample centres. GLB carries estimated tier C and caution flags. The canal and cord are separate objects, initially hidden in the Blender scene. Material grain is shading only.

## Runtime and inputs

Run from the repo root with the existing editable Python environment including dev dependencies. The render helper targets this project's Apple Silicon lab workstation. Blender's Python wheel is separate from the project environment. For a new environment with uv available, create `data/spine-lab/blender` with Python 3.13, then use `uv pip install --python data/spine-lab/blender/bin/python bpy==5.2.6`. No system Blender install is needed. The macOS helper denies network access and read access to study folders for the Blender process. Use a dedicated output folder containing only derived artefacts, never original imaging.

Start with a completed MR run containing `segment/spine-1mm.nii.gz`, a coronal `fuse/*/spine-1mm.nii.gz`, saved images, a sagittal T1 development series, and per-part display meshes. A single radiograph cannot supply those inputs. The experiment does not segment new DICOMs by itself.

```bash
umask 077
P=.venv/bin/python
E=experiments/spine-lab
D=data/spine-lab
"$P" "$E/stage.py" /path/to/completed/run "$D/input"
ls "$D/input"
# Use the names that were staged, without the extension. Only t1 is mandatory.
"$P" "$E/align.py" "$D/input" t1 stir ax1 ax2 ax3 fit1 fit2 fit3
```

`source` is the primary image, `native` its label volume, `cross` the second image and `other` its independent label volume. Names starting with `ax` are axial T2 checks. Those starting with `fit` are axial T1 inputs for the optional second experiment. Keep `stir` and the axial T2 checks out of fitting. The register step skips rejected views. For the selection contrast, require a successful registration before starting the agent. Only compare named vertebrae and discs when their numbering agrees across both segmentations. Overlap is a safeguard against disagreement, never proof of a correct level.

## Replay without a key

A plan directory contains the three validated decisions `sculpt.json`, `assemble.json` and `finish.json`. Supply a new destination every time. Omit `--axial` to retain the two-view result alone. If using a separate folder for axial fitting, it needs matching hashes for the source and native volumes and its own registration record.

```bash
"$P" "$E/replay.py" "$D/input" "$D/plans" "$D/new-run" --axial "$D/input"
"$P" "$E/sections.py" "$D/input" "$D/new-run/pass2"
```

The optional contact sheets assume the first two image axes are in-plane. They are private. The score files contain full per-part metrics. Reopening the saved scene checks face indices and coordinates. A render can differ slightly across hardware. Use the mesh hashes to compare reruns.

## Ask agents for new plans

Answer the first two exchanges using the protocol in `src/trasluz/agent/STANDIN.md`. Use one empty private exchange folder per stage, outside Git. The caller supplies the actual model behind the file exchange. A recorded name alone cannot attest to the model used. The last command calls the external provider only when explicitly run with its key in the environment. Reuse a saved finishing decision to stay offline.

```bash
mkdir -m 700 "$D/plans"
"$P" "$E/operator_api.py" sculpt "$D/plans" --exchange "$D/exchange-sculpt"
"$P" "$E/surface.py" "$D/input" "$D/plans"
"$P" "$E/score.py" "$D/input" "$D/plans"
"$P" "$E/operator_api.py" assemble "$D/plans" --exchange "$D/exchange-assemble"
"$P" "$E/operator_api.py" finish "$D/plans"
```

## Checks

```bash
.venv/bin/python -m pytest experiments/spine-lab
.venv/bin/ruff check experiments/spine-lab
.venv/bin/python experiments/spine-lab/retention.py data/public/spider data/spine-lab/control.json
```

The public control isolates resampling loss. It creates ideal 1 mm labels from fine masks and compares direct extraction against decimation to 4 mm sagittal spacing followed by repo interpolation. Both paths use the same surface extractor. It cannot measure segmentation accuracy or establish superiority over an end-to-end run.

Public data credit — J. W. van der Graaf, M. L. van Hooff, C. F. M. Buckens et al., [Lumbar spine segmentation in MR images](https://doi.org/10.1038/s41597-024-03090-w), Scientific Data (2024). [SPIDER masks](https://doi.org/10.5281/zenodo.10159290), CC BY 4.0. The control resamples masks and reports aggregate comparisons.
