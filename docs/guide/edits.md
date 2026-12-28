# Edit a copy with an agent

[Task index](./index.md) · [Connect an agent](./agents.md) · [Blender](./blender.md) · [Detailed limits](../modeller.md#the-table-of-limits)

In the app, enable **Let the AI agent work on copies of this model** on the target run before starting chat. Changing the switch ends the current conversation.

1. [Open a copy](../../src/trasluz/tools/modelling.py) with `model_open`. Read `model_operations` for parameters and limits. Use `model_apply` for ordered [operations](../../studio/modeler/operations.json). Only `decimate` and `remesh` require Blender in this library. A custom `model_script` needs approval and the [Linux sandbox](../../src/trasluz/modeler/sandbox.py) for real data.
2. Set `hold_out: true` on an operation to test gap filling without editing. Inspect via `model_look` if permitted. Undo unwanted changes with `model_undo`. Run `model_verify` before requesting approval for `model_submit`. Check `model_status` after [audit](../modeller.md#two-agents).
3. [Check each verdict](../../src/trasluz/modeler/rules.py) in `agent-model.json`. Measured parts retain their original tier. Keeping estimates requires explicit intent and `keep_modelled`.

## Find the result

[Merge](../../src/trasluz/modeler/merge.py) writes accepted surfaces, including tier C estimates, to `model-agent.glb`. Rejected replacements revert to the originals. Tier D inferred parts and illustrations go to `model-agent-illustrations.glb`.

[Versions](../../src/trasluz/modeler/versions.py) live in `agent-versions/N/` alongside the current `agent/` folder. The original scene export still uses the run's `model.glb`. Use `render_look` for pictures of a checked agent version.
