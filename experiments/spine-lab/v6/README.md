# V6 · MR review tools for Blender and modelling agents

This experimental toolkit is separate from the app, its bundled skills and the [V5 workflow](../v5/README.md). The scene is a review copy of the V5 baseline. New candidates are evaluated on copies. The scripts never promote them into the saved baseline. All study outputs are private, including screenshots, meshes, derived coordinates, comparisons, logs and image cards.

## Use the scene

Open `review.blend`. Scene properties include **MR_plane**, **MR_outlines** and **MR_markers**. Index zero hides the images. Read **START HERE** in the Text Editor for the numbered slice list. The outline is a mathematical section through the centre plane. Signal rings have no tissue identity.

For the interactive sidebar, select the embedded **mr_review.py** in the Scripting workspace. Inspect the source before running it with **Alt-P** inside the Text Editor. Return to Layout and open **N → MR Review**. The script is manual. The file does not enable automatic script execution. Alternatively, install the project file `mr_review.py` locally as a Blender add-on. Either method is sufficient.

1. Select an unchanged core mesh in Object Mode. Use **Find largest vertex gap** or position the 3D cursor and choose **Nearest vertex to 3D cursor**. Review the snap distance. To revisit a point from `inspect.html`, select the same mesh, enter its zero-based ID and click **Locate web vertex ID**.
2. **Distance to V4** gives the unsigned distance from each V5 vertex to the closest V4 triangle of that part. **Edge evidence** shows categorical support. Interpolated colours inside triangles are illustrative. Use the inspector to read a vertex.
3. Jump to a covering plane. A point must be inside both the field and the nominal slab. Switch outlines off to inspect the underlying MRI. **Restore 3D materials** restores mesh visibility after a jump. Tracing follows the unchanged V5 model only.
4. For editing, use a separate copy. Move vertices of one mesh, return to Object Mode and choose **Measure edit against V5**. The cursor moves to the vertex with the largest indexed motion. This check includes signed orientation changes, surface intersection tests and an inclusive 0.18 mm movement limit for the experiment. Topology changes and multiple edited meshes require batch review. Recheck after each edit. Original colour attributes and contours are frozen snapshots. A passing geometry check does not validate anatomy.

## Build in this repository

Use the same Apple Silicon lab setup, Python environment, offline Blender runtime, registered images, vendored JavaScript and verified prior run as V5. The source kit is a copy of the V6 experiment directory and relies on the rest of this repository. The baseline and source volumes must belong to the same study. The staged acquisition and registry digests are checked. Do not substitute different source or reference files. Run the commands from the repository root.

```bash
umask 077
V=experiments/spine-lab/v6
P=.venv/bin/python
bash "$V/run.sh" all fresh-six
OUT=data/spine-lab/fresh-six
"$P" "$V/review_agent.py" "$OUT" triage
"$P" "$V/review_agent.py" "$OUT" vertex intervertebral_disc_L2_L3
"$P" "$V/review_agent.py" "$OUT" vertex intervertebral_disc_L2_L3 --id 17
"$P" "$V/review_agent.py" "$OUT" skill mr-candidate-audit
"$P" -m pytest -q -o addopts='' experiments/spine-lab
.venv/bin/ruff check "$V"
```

Replace the example mesh and vertex with entries from your run. The stages `prepare`, `validate_scene`, and `publish` can also be called separately with the same new tag, in order. Each Blender step runs through the isolated macOS launcher. Its process has no network and reads the staged derivatives. Publication creates a local file and an offline WebGL page. No upload, server or API key is required.

## Six experiments

1. **Coordinates.** [DICOM image plane geometry](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.2.html) defines a position at the first pixel centre. We contrast this convention against a corner-origin mistake at five points per card, check texture orientation and verify saved world vertices using the [Blender dependency graph](https://docs.blender.org/api/current/bpy.types.Depsgraph.html). The sidebar's cross-plane navigation takes inspiration from [3D Slicer crosshairs](https://slicer.readthedocs.io/en/latest/developer_guide/script_repository/gui.html). `review.json` holds two deliberately injected displacements and a stale-object check, all on unsaved changes after reopening.
2. **Surface separation.** [Triangle distance](distances.md) includes area-weighted HD95, surface Dice at multiple tolerances, maximum sampled discrepancy and a vertex-only baseline. `distance_controls.json` covers remeshing, translation, omission and a focal spike. The [Blender BVH](https://docs.blender.org/api/current/mathutils.bvhtree.html) checks intersections between parts and between nonadjacent faces of a part. Triangle overlap cannot exclude every defect, including complete containment.
3. **Edge evidence.** [Physical normal profiles](support_map.md) compare acquired orientations and distinguish conflict from missing observations. To repeat the threshold sweep run `python experiments/spine-lab/v6/test_support_map.py` in the project environment. Results depend on the gradient model, scale, slab sampling and alignment.
4. **Shape preservation.** [Fairing](fairing.md) compares uniform and feature-aware recipes against perturbed and untouched synthetic surfaces, then exports separate candidate meshes. `quality.json` includes volume drift, motion, overlap and per-part mask consistency.
5. **Correction and registration sensitivity.** Proposals use corroborated disc profiles to drive a shared smooth field. The paired variant allows up to 0.18 mm. Damped uses 0.09 mm and stationary targets at conflicts. Both may affect neighbours. Freeze all candidates before comparing surface cuts on matched native planes. Each contrast is edge hit fraction minus the mean of inward and outward 1.5 mm controls. Compare the original pose and ±0.5 mm along each reference LPS axis. The paired change is candidate minus V5 at the same pose. These seven samples do not form a statistical confidence interval. T1 is a development check. Accepted T2 axial groups and STIR are retrospective checks from the same study, reserved for scoring in this iteration. `triage` checks common disc sections per series, holds mixed gains and cannot establish local coverage or protect against all image confounders.
6. **Prompt behaviour.** See [the prompt study](prompts.md). Synthetic cases exercise a rubric. A model never determines measurements or whether a candidate is validated.

## Agent entry points

Load one skill at a time from `skills/` or the read-only JSON CLI. Use [review](skills/mr-blender-review/SKILL.md) to locate a point, [editing](skills/mr-surface-edit/SKILL.md) to propose bounded alternatives, and [audit](skills/mr-candidate-audit/SKILL.md) to challenge a selection. [Initial prompts](prompts/) are English text. The main application's discovery registry remains unchanged. Use the experimental loader explicitly. The local web report and screenshots for a specific run are separate from the automated build.
