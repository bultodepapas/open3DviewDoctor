# Reuse a model on another exam

[Task index](./index.md) · [Inputs](./inputs.md) · [Recipe format](../recipes.md) · [Blender](./blender.md) · [Spine Lab](./lab.md)

The reusable **model** is a versioned [modelling recipe](../../src/trasluz/core/recipe.py). Select it when adding an exam or choosing **Process again**. Carry over reconstruction passes, Blender settings and review instructions. Keep geometry, registrations and decisions with the source run.

| Term | Scope |
| --- | --- |
| Segmentation model | A separate program with weights that labels the chosen stack. The pipeline also accepts supplied labels and their table. |
| Chat model | A provider's language model. It selects tools and proposes edits. Switching it leaves the reconstruction intact. |
| [Bench recipe](../../src/trasluz/bench/recipe.py) | A per-structure [experiment](../bench.md). Its fields differ from the app import format. |
| Run | One execution on one exam. A new app run preserves earlier results. The CLI needs a fresh output directory to preserve them. |
| Canonical result | `segment/labels.nii.gz` on the scan grid and `segment/structures.json`. Match by structure key across runs. Integer labels are local. Volumes come from these voxels when scale is confirmed. |
| Display model | Reference meshes follow voxel faces. Display meshes can include gap filling and smoothing. [`model.glb`](../../src/trasluz/export/glb.py) omits `not_reliable` structures. |
| [Agent](./agents.md) version | An optional copy of a run's display with independently checked edits. A chat model can propose changes. Only deterministic checks assign fidelity. |

`Recipe.id` identifies the whole portable definition. [`making.recipe_sha256`](../../src/trasluz/core/making.py) fingerprints the program, images, stages and checks for this reconstruction. `making.run_id` identifies the execution.

## Choose what changes

- Different geometry → **Process again**, then [trace the passes](./passes.md) and [compare runs](../runs.md#comparing-two-runs).
- Different camera or material → [export the scene](./blender.md) with another recipe.
- Proposed correction → [work on a copy](./edits.md). Preserve the original.
