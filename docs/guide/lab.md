# Choose a preset

For desktop comparison, free cuts and layer controls, see the [viewer guide](./viewer.md). Display settings stay separate from saved presets.

[Task index](./index.md) · [Model](./model.md) · [Recipes](../recipes.md) · [Blender](./blender.md)

All [built-ins](../../src/trasluz/app/recipes.py) use the installed engine. **Adaptive reconstruction** requests all four passes. **Original outlines** (`a927bba`) requests only `surface`. **Multi-series** (`33e3598`) requests `refine`, `fusion` and `surface`. Revision labels identify pass selections. Reproducing an old run also depends on its code, dependencies, weights and inputs.

**Spine Lab V4–V16** all use Adaptive reconstruction. Choose one for its studio settings and optional review draft. Enable modelling for the run and use **Insert instructions as a draft** in chat. Check anatomy, modality and available acquisitions before sending. The app runs none of the linked [lab programs](../../experiments/spine-lab/README.md).

| Preset | Portable review task | Original experiment needs |
| --- | --- | --- |
| [V4](../../experiments/spine-lab/v4/README.md) | Check sections and cut edges | Matched V3 scene, meshes, registered images and masks |
| [V5](../../experiments/spine-lab/v5/README.md) | Compare disc contours across acquisitions | V4 geometry, image planes and a selection decision |
| [V6](../../experiments/spine-lab/v6/README.md) | Test one proposed edit on a copy | A V5 baseline and review workspace |
| [V7](../../experiments/spine-lab/v7/README.md) | Verify registration before overlay | V6 manifest, registered volumes and matched runs |
| [V8](../../experiments/spine-lab/v8/README.md) | Review tissue coverage | Fixed V7 geometry and separate reading prompts |
| [V9](../../experiments/spine-lab/v9/README.md) | Check reversible edits and contact | Corresponding V8 vertices and registered images |
| [V10](../../experiments/spine-lab/v10/README.md) | Compare alternatives per part | Earlier indexed motions and reserved slices |
| [V11](../../experiments/spine-lab/v11/README.md) | Recheck against an independent series | Frozen first pass and [independent review](../../experiments/spine-lab/v11/skills/mr-two-pass/review_prompt.md) decision |
| [V12](../../experiments/spine-lab/v12/README.md) | Separate spine and context layers | V11 first pass and vetted tissue proposals |
| [V13](../../experiments/spine-lab/v13/README.md) | Inspect whole discs across planes | Two matching V12 assemblies and per-disc decisions |
| [V14](../../experiments/spine-lab/v14/README.md) | Compare display, context and contact | Complete pipeline run, matching V13 review and registered volumes |

[V15 A–E](../../experiments/spine-lab/v15/README.md) compare visual design, column sampling, Blender control cages, five feedback rounds and structured reading across MR sequences. Each is a separate [bilingual recipe](../../src/trasluz/app/spine_trials.py). **Process again** stores an independent snapshot. Changing the selection does not grant tools, attach pictures or start an agent. The isolated lab runner supplies the pictures, restricts the tools and exports illustrations separately.

[V16 F–H](../../experiments/spine-lab/v16/README.md) compare a probed freehand draft, independent choices for profiles and depth, and anonymous votes per level. They reuse the V15 control vocabulary. In the lab, keep two proposals and a final decision for each recipe. Compare each stage with the five originals on paired sections. The app stores each brief separately and never imports a lab mesh into a clinical run.

For lab work, use fresh private output folders. Preserve the original labels and report. V14 switches entire assemblies. Its GLB exports only the default display. Local repairs remain illustrative. Never mix parts across assemblies or substitute a lab export for an app result.

## Compare against GOLD

The [GOLD Standard](../../experiments/spine-lab/gold/README.md) is a manually curated Blender reference for one exam. Each numbered edition builds on earlier work. For a recipe trial, hold the edition fixed and compare the resulting reconstructions on matching structures and source images. Keep any proposed correction to GOLD for a separate [reference review](../../experiments/spine-lab/gold/README.md#continue-the-reference).
