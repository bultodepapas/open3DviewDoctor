# Studio: Blender templates

A separate component under GPL-3.0-or-later (decision 18). It runs Blender as a subprocess and never shares a process with the Apache-2.0 pipeline in `src/`.

Blender is the studio, not the reconstruction engine: it makes pictures of meshes the pipeline has already verified. It does not create or change geometry.

## How a template runs

```bash
blender -b --offline-mode --factory-startup --python-exit-code 1 \
  -P studio/templates/still.py -- job.json
```

A template is a fixed script that reads a job description and refuses anything it does not recognise. A language model may fill in a job description. It never writes a template.

## Templates

| Template | Output | Status |
| --- | --- | --- |
| `templates/still.py` | Orthographic stills of a GLB from named anatomical directions, with side markers and a scale bar computed from the coordinates | First version, 2026-12-26. Not reviewed yet |

## Job description for `still.py`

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

- `views`: any of `anterior`, `posterior`, `left`, `right`, `superior`, `inferior`. The name says where the camera stands, relative to the patient.
- `hide`: structure keys to leave out.
- Paths must be absolute. The script reads `model` and writes only inside `out_dir`.

The camera is orthographic, so sizes in the picture do not depend on depth. The "R" and "L" letters are placed from the model's coordinates (glTF +X is the patient's left), never by hand.
