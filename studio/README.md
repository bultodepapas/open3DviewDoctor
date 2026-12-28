# Studio: Blender templates

A separate component under GPL-3.0-or-later (decision 18). It runs Blender as a subprocess and never shares a process with the Apache-2.0 pipeline in `src/`.

Blender is the studio, not the reconstruction engine: it makes pictures of meshes the pipeline has already verified. It does not create or change geometry, and every template proves that before it reports success.

A template is a fixed script that reads a job description and refuses anything it does not recognise. A language model may fill in a job description. It never writes a template. Why it is built this way, with sources and measurements: [research report 08](../docs/research/08-blender-studio.md).

## Templates

| Template | Output | Status |
| --- | --- | --- |
| `templates/still.py` | Orthographic stills from named directions, with side letters and a scale bar | First version, 2026-12-26. Not reviewed by a person |
| `templates/turntable.py` | One turn around the head-foot axis: PNG frames and, on request, an MP4 | First version, 2026-12-27. Not reviewed by a person |
| `templates/context.py` | Chosen structures at full strength, the rest as a faint ghost around them | First version, 2026-12-27. Not reviewed by a person |
| `templates/look.py` | Stills in a named look: `atlas`, `crystal`, `lantern`, `through`, `cutaway`, `apart`, `levels`, `layers`, `clay` | First version, 2026-12-27. Not reviewed by a person |

The review list is section 11 of the report.

## Run a job

```bash
python studio/validate_job.py job.json --files      # no Blender needed

blender -b --offline-mode --factory-startup --disable-autoexec --python-exit-code 1 \
  -P studio/templates/context.py -- job.json
```

Tested with Blender 5.2.6 LTS. Success is exit code 0 **and** a `render.json` in `out_dir`. After a failure, pictures may be left in `out_dir`; without `render.json` they must not be used.

## Job description for `turntable` and `context` (version 2)

```json
{
  "template": "context",
  "version": 2,
  "model": "/path/to/model.glb",
  "model_sha256": "<64 hexadecimal digits>",
  "labels": "/path/to/labels.nii.gz",
  "out_dir": "/path/to/new-folder",
  "focus": ["kidney_left", "kidney_right"],
  "views": ["anterior", "left"],
  "language": "en",
  "theme": "light"
}
```

`turntable` takes `start`, `frames` and `fps` in place of `focus` and `views`. Every field, range and default: section 9 of the report. The code that decides is `validate_job.py`. An unknown field is an error.

- `views`: `anterior`, `posterior`, `left`, `right`, `superior`, `inferior`. The name says where the camera stands, relative to the patient.
- `labels`: only the header is read, to know where the scan ends and how its slices lie. Required when a structure drawn at full strength is partial.
- `out_dir`: new or empty.

## Job description for `look` (version 2)

```json
{
  "template": "look",
  "version": 2,
  "model": "/path/to/model.glb",
  "model_sha256": "<64 hexadecimal digits>",
  "labels": "/path/to/labels.nii.gz",
  "out_dir": "/path/to/new-folder",
  "look": "lantern",
  "focus": ["vertebrae_L3"],
  "views": ["anterior_left", "left"]
}
```

- `look`: a preset under `look.preset` in `design/tokens.json`. What each is for: [docs/design.md, "Looks"](../docs/design.md#looks).
- `views`: the six sides, and `anterior_left`, `anterior_right`, `posterior_left`, `posterior_right` (38° around, 12° from above). Default: `anterior_left`.
- `focus`: 1 to 24 structures. Required for `lantern`, refused in every other look.
- `image`: only for `cutaway`: the prepared image (`.nii.gz`) the model was made from. Without it the cut faces are plain.
- `marks`: `words` (default) says tier and state in the picture; `drawn` adds the lines, dashes and hatching of `context`.
- `theme`: default is the one the look was made for.
- `layers` draws columns side by side, so it wants a picture wider than high.

`look` is the only template that takes tiers C and D and inferred parts, because it has a look for them.

Measured on 2026-12-27, one run each on a shared RTX 3060 Ti with Blender 5.2.6: a public lumbar study with 27 structures, three views of 1200 × 1600 (`layers` 1600 × 1200), 32 samples. Rendering took 12 to 28 seconds per picture, and the whole job 24 to 43 seconds per picture. `clay` was the fastest and `lantern` the slowest. The rest of the job is loading, checking the geometry, preparing the marks and joining the layers.

## What the pictures promise

- **Same geometry.** Every vertex is compared with the file after import (limit 0.001 mm), and a SHA-256 of all meshes is compared again after the last render. A difference stops the job.
- **Sides and size from coordinates.** The "R" and "L" letters and the scale bar are computed from the camera and the model's axes (glTF +X is the patient's left). When the letters would overlap, only the side facing the viewer is named. The camera is orthographic, so the bar holds at any depth.
- **Colours from the file**, shaded by a light fixed to the camera, with the view transform "Standard".
- **Marks of trust** on structures at full strength, as in [docs/design.md](../docs/design.md): dashed outline for "check with care", hatching where the scan ends, lines for filled-in gaps (tier B). Tiers C and D are refused, except by `look`.
- **The ghost carries no marks.** `render.json` lists the structures this concerns under `context_marks_not_drawn`.
- **The notice** is in every picture and in the PNG metadata.

`render.json` also holds the model's hash, the settings, the state of each structure, the letters and scale of each picture, and the times.

## Job description for `still.py` (version 1)

```json
{
  "template": "still",
  "version": 1,
  "model": "/path/to/model.glb",
  "out_dir": "/path/to/renders",
  "views": ["anterior", "left"],
  "width": 1600,
  "height": 1600,
  "samples": 64,
  "hide": []
}
```

It has the geometry check, but not the marks, the model hash or the refusals of version 2: a key in `hide` that is not in the model is ignored. It is to be replaced by a version 2 with the look of `context`.

## Code and tests

- `validate_job.py`: the job contract. Standard library only.
- `kit/`: shared by the templates. `geometry.py` reads the GLB and the scan grid without Blender, `marks.py` draws the marks with numpy, `looks.py` joins the layers of a look, also with numpy. `scene.py` and `stage.py` are the parts that use `bpy`. `words.py` holds the fixed sentences.
- `tests/studio/`: runs without Blender. The tests marked `lab` render the phantom and damage it on purpose; they need `blender` on the path and, on the lab server, `TRASLUZ_GPU_RUN` set to the GPU queue command.
