# Reuse a model on another exam

[Task index](./index.md) · [Inputs](./inputs.md) · [Recipe format](../recipes.md) · [Blender](./blender.md) · [Spine Lab](./lab.md)

The reusable **model** is a versioned modelling recipe. A **run** applies it to one exam. The **reconstruction** is the resulting geometry. The **GOLD Standard** is the best reference reconstruction the team can build and review for that exam.

## Models and GOLD editions

| Request | What to do | What to keep |
| --- | --- | --- |
| Try a new model | Vary the passes, Blender settings, prompts, skills, tools or review strategy. An agent can work from a brief and images alone. | Version the recipe and keep each run's inputs, geometry and decisions with that run. |
| Improve GOLD | Continue the latest accepted edition on a copy. Combine manual Blender work, capable AI agents, tools and independent review over as many passes as needed. | Carry forward verified work. Check additions and corrections against the source images and preserve the parent edition. |
| Compare models | Run the recipes separately on the same exam. Compare corresponding structures against the same GOLD edition and the original images. | Record the recipe versions, runs, GOLD edition, shared views, regressions and unresolved differences. |

For example, changing a prompt to request five review passes creates a recipe variant. Spending five passes refining the reference by hand continues the same GOLD Standard. A candidate can reveal a weakness in GOLD. Review the relevant source images before carrying a correction into the next edition. Keep the comparison tied to the edition originally used.

The [app recipe](../../src/trasluz/core/recipe.py) stores reconstruction settings, Blender settings and optional review instructions. Select it when adding an exam or choosing **Process again**. The [experiment](./lab.md) can also specify agent access, prompts and skills. Record these separately when the [import format](../recipes.md) cannot express them. Choosing a recipe does not grant tool access.

## Related terms

| Term | Scope |
| --- | --- |
| Segmentation model | A separate program with weights that labels the chosen stack. The pipeline also accepts supplied labels and their table. |
| Chat model | A provider's language model. It selects tools and proposes edits. Switching it leaves the reconstruction intact. |
| [Bench recipe](../../src/trasluz/bench/recipe.py) | A per-structure [experiment](../bench.md). Its fields differ from the app import format. |
| Run | One execution on one exam. A new app run preserves earlier results. The CLI needs a fresh output directory to preserve them. |
| Canonical result | `segment/labels.nii.gz` on the scan grid and `segment/structures.json`. Match by structure key across runs. Integer labels are local. Volumes come from these voxels when scale is confirmed. |
| Display geometry | A run's reference meshes follow voxel faces. Display meshes can include gap filling and smoothing. [`model.glb`](../../src/trasluz/export/glb.py) omits `not_reliable` structures. |
| [GOLD edition](../../experiments/spine-lab/gold/README.md) | A preserved snapshot of the manually curated reference for one exam. The number records its history. It carries no guarantee of anatomical accuracy. |
| [Agent](./agents.md) version | An optional copy of a run's display with independently checked edits. A chat model can propose changes. Only deterministic checks assign fidelity. |

`Recipe.id` identifies the whole portable definition. [`making.recipe_sha256`](../../src/trasluz/core/making.py) fingerprints the program, images, stages and checks for this reconstruction. `making.run_id` identifies the execution.

## Choose what changes

- Different geometry → **Process again**, then [trace the passes](./passes.md) and [compare runs](../runs.md#comparing-two-runs).
- Different camera or material → [export the scene](./blender.md) with another recipe.
- Proposed correction → [work on a copy](./edits.md). Preserve the original.
- Next GOLD edition → [continue the reference](../../experiments/spine-lab/gold/README.md#continue-the-reference) from its latest accepted state.
