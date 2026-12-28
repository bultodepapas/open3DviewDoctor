# Trace reconstruction passes

[Task index](./index.md) · [Model](./model.md) · [Recipe format](../recipes.md) · [Run record](../runs.md)

[The app](../../src/trasluz/app/job.py) binds the recipe to the runner. [`build_model`](../../src/trasluz/tools/schemas.py) takes a study ID and optional stack and task, never a recipe ID. Even `surface` alone retains [pipeline checks](../../src/trasluz/run.py) and standard [gap filling](../../src/trasluz/prepare/interpolate.py) for thick, anisotropic stacks. Filling must preserve labels on acquired slices.

In `run.json`, select each entry of `making.stages` by `name`. A missing stage may have been ineligible.

| Requested pass | Stage evidence |
| --- | --- |
| [`refine`](../../src/trasluz/prepare/refine.py) | `refine` fits eligible outlines to image edges when scan spacing is below 95% of model spacing on at least two axes. Supplied labels skip this step. |
| [`fusion`](../../src/trasluz/fuse/companions.py) | `fuse` records registration of complementary stacks. A structure uses their labels between slices only after agreement and better prediction of hidden slices. |
| [`prediction`](../../src/trasluz/fuse/own.py) | Check `prepare.structures[key].shape_between`. TotalSpineSeg’s finer prediction can guide vertebrae, discs and canal where fusion contributed nothing. It adds no measurements. |
| [`surface`](../../src/trasluz/mesh/build.py) | `mesh` uses bounded smoothing with `outline_iterations` when outlines exist and `iterations` otherwise. [Gate 5](../../src/trasluz/verify/roundtrip.py) checks volumes and surface distances against scan-grid labels. |

Fusion and prediction require refinement and gaps to fill. Compare `ingest.settings.planned_passes` with actual stages and per-structure decisions.

For example, run the [phantom](./quickstart.md) with the [sample recipe](../recipes.md#importable-example). Its plan includes `refine` and `fusion`. Supplied labels lack the required model spacing, so the run proceeds to surface generation without those stages. Check the [report](./verification.md) for the resulting limits.
