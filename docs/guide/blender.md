# Choose the Blender task

[Task index](./index.md) · [Model](./model.md) · [Recipes](../recipes.md) · [Agents](./agents.md) · [Spine Lab](./lab.md)

[Studio](../../studio/) runs separately from reconstruction. Keep all study derivatives private. Packed images can contain identifying text in the pixels.

## Export an editable scene

Use **Blender** on an existing run. The [scene builder](../../src/trasluz/app/scenes.py) accepts a trusted absolute `TRASLUZ_BPY_PYTHON` with bpy 5.2, a Blender executable (`TRASLUZ_BLENDER` or PATH), or the trusted checkout fallback `data/spine-lab/blender/bin/python` when neither variable is set.

| [Run](../../src/trasluz/app/server.py) | What `scene.blend` contains |
| --- | --- |
| Complete with 3D | Original checked `model.glb` even when an agent version exists. Choose any recipe for collections, materials, framing and camera markers. Optional slices from the source stack appear in the hidden **Image references** collection. |
| Failed with `segmentation_unavailable` | One centre slice in its original plane if the source volume is unambiguous. |
| Refused or failed [single CR/DX](./inputs.md) | One flat projection preserving aspect ratio. Requires one 8- or 16-bit monochrome DICOM frame up to 32 million pixels and 128 MiB. No depth or patient scale. |

Both reference-only exports require image inclusion and use a single camera facing the plane. Image cards use per-image contrast and at most 2048 samples on the longest side.

The [exporter](../../studio/scene_export.py) reopens the scene to check mesh positions and triangle order, camera directions and framing, and packed image dimensions and placement. Later edits stay outside the run. Patient LPS millimetres map to [glTF](../../src/trasluz/core/coords.py) metres as `(x,z,-y)/1000` and [Blender](../../studio/kit/geometry.py) metres as `(x,y,z)/1000`.

## Render pictures

[Automatic pictures](../../src/trasluz/app/job.py) require the Blender executable. The app orders each preset in `looks` from all recipe `views`. An empty list keeps the standard atlas and, when source images are available, cutaway. Scene materials and framing have no effect on these pictures.

[Picture tools](../../src/trasluz/tools/pictures.py) order fixed templates. Use `render_view` for stills, `render_context` for focus, `render_turntable` for rotation and `render_look` for presets or a checked AI version. Accept a [render](../../src/trasluz/tools/studio_run.py) only after exit zero and `renders/render.json`.

For geometry changes, [work on a checked copy](./edits.md).
