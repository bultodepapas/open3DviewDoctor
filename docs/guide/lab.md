# Choose a preset

For desktop comparison, free cuts and layer controls, see the [viewer guide](./viewer.md). Display settings stay separate from saved presets.

[Task index](./index.md) · [Model](./model.md) · [Recipes](../recipes.md) · [Blender](./blender.md)

All [built-ins](../../src/trasluz/app/recipes.py) use the installed engine. **Adaptive reconstruction** requests all four passes. **Original outlines** (`a927bba`) requests only `surface`. **Multi-series** (`33e3598`) requests `refine`, `fusion` and `surface`. Revision labels identify pass selections. Reproducing an old run also depends on its code, dependencies, weights and inputs.

**Spine Lab V4–V22** all use Adaptive reconstruction. Choose one for its studio settings and optional review draft. Enable modelling for the run and use **Insert instructions as a draft** in chat. Check anatomy, modality and available acquisitions before sending. The app runs none of the linked [lab programs](../../experiments/spine-lab/README.md).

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

[V17 I–K](../../experiments/spine-lab/v17/README.md) compare three proposals on synthetic blocks with a thin middle layer. The app provides bilingual review instructions and studio settings. Importing or selecting a recipe never edits a mask or runs the experimental algorithms.

| Review | What the agent may propose | When to keep the original |
| --- | --- | --- |
| [I · Temporary mask correction](../../src/trasluz/app/resources/v17i.json) | Compare a small boundary correction with the unchanged mask rebuilt the same way. | Weak contrast, unclear identity or a protected interface. |
| [J · Anchored profiles](../../src/trasluz/app/resources/v17j.json) | Adjust the shape between consecutive contours while keeping the sampled planes fixed. | Split profiles, missing anchors or a change in connectivity. |
| [K · Multiplanar agreement](../../src/trasluz/app/resources/v17k.json) | Compare complementary native planes and inspect the changed area with its neighbours. | Missing or unstable registration, including local disagreement away from plane intersections. |

[V18L · Local alignment check](../../src/trasluz/app/resources/v18l.json) combines these three reviews. Save a primary-only copy after I and J. Before accepting K, inspect the boundaries between plane intersections. Where several move together or a supported interface disappears, keep the primary-only copy in that region and check neighbouring sections. The [two synthetic trials](../../experiments/spine-lab/v18/README.md) show the cost of rejecting useful changes. The more selective variant M remains a lab comparison.

[V19O · Single interface review](../../src/trasluz/app/resources/v19o.json) addresses an isolated disagreement between two internal contours. Check the alignment of each image with its own mask as well as the registration between views. Compare both proposed positions with the original complementary image. If contrast or alignment is uncertain, preserve both alternatives and record the unresolved region. The [paired synthetic experiment](../../experiments/spine-lab/v19/README.md) shows how geometry alone can erase a genuine feature. Selecting this guide never runs the lab algorithm.

### V20 · Review several structures

Choose the [V20 experiment](../../experiments/spine-lab/v20/README.md) by the question you want to test. Each guide starts from its own copy. Keep the original contours visible for review and omit structures without source support.

| Guide | What to compare |
| --- | --- |
| [P · One family at a time](../../src/trasluz/app/resources/v20p.json) | Start with bones alone. Save and lock each layer before adding discs, nerves, muscles and finally visible organs. |
| [Q · Thin paths first](../../src/trasluz/app/resources/v20q.json) | Check continuity of narrow paths first and then inspect the surrounding surfaces. Leave uncertain spans open. |
| [R · Rival views](../../src/trasluz/app/resources/v20r.json) | Compare reconstructions from two registered views and inspect only their disagreements. |
| [S · Simultaneous contour review](../../src/trasluz/app/resources/v20s.json) | Compare competing labels and empty space together. Check for isolated fragments after resolving the borders. |

The lab uses geometric stand-ins with known labels. The guide settings add no segmentation capability. The exported V20 scenes have matched cameras and materials for comparison.

### V21 · Review one piece at a time

The [V21 experiment](../../experiments/spine-lab/v21/README.md) saves a separate step for every supported object. Each recipe has a localized title. Its agent instructions stay in English in both interface languages.

| Guide | Review sequence |
| --- | --- |
| [T · One piece per step](../../src/trasluz/app/resources/v21t.json) | Start with a bone. Review the adjacent cartilage, one disc, the other cartilage layer and the next bone separately. Repeat at the next level. |
| [U · Thin structures first](../../src/trasluz/app/resources/v21u.json) | Trace each supported nerve and tendon first. Inspect each cartilage sheet before adding individual discs and larger pieces. |
| [V · Strongest evidence first](../../src/trasluz/app/resources/v21v.json) | Rank pieces by support in the sampled sections, keeping the disc sequence fixed. Inspect both interfaces for each disc. |

Save a copy after each step. Leave gaps open when support runs out. The experiment uses labelled geometric proxies. Its viewer can isolate a piece, step through the assembly and compare the overlay with the simulated image.

### V22 · Revisit one disc at a time

Start each [V22 comparison](../../experiments/spine-lab/v22/README.md) from a separate copy of the same V21T assembly. Keep sampled labels and all other masks fixed. Review the rim and both faces of one supported disc. Save the decision before starting the next disc. Keep the original if evidence is missing. Agent instructions stay in English in both interface languages.

| Guide | What to compare |
| --- | --- |
| [W · Disc rim and faces](../../src/trasluz/app/resources/v22w.json) | Compare the transverse outline with profiles across it. Check each face against the adjacent cartilage where contact is supported. |
| [X · Local contrast at disc edges](../../src/trasluz/app/resources/v22x.json) | Compare the observed signal with a blurred prediction. Skip edges where the samples suggest displacement or unreliable contrast. |
| [Y · Disc contour votes](../../src/trasluz/app/resources/v22y.json) | Split the crossing sections into two sets. Check each set against the other and keep changes only where both agree. |

In the offline example, choose a disc and switch methods to keep the same camera and axial section. The overlay shows omissions and additions relative to synthetic truth. Shared smoothing can change neighbouring surface vertices even when their masks stay fixed.

For lab work, use fresh private output folders. Preserve the original labels and report. V14 switches entire assemblies. Its GLB exports only the default display. Local repairs remain illustrative. Never mix parts across assemblies or substitute a lab export for an app result.

## Compare against GOLD

The [GOLD Standard](../../experiments/spine-lab/gold/README.md) is a manually curated Blender reference for one exam. Each numbered edition builds on earlier work. For a recipe trial, hold the edition fixed and compare the resulting reconstructions on matching structures and source images. Keep any proposed correction to GOLD for a separate [reference review](../../experiments/spine-lab/gold/README.md#continue-the-reference).
