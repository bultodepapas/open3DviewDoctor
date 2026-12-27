---
name: studio-blender
description: How to order pictures and turntable videos of a verified model from the fixed Blender templates, by filling in a job description and nothing else. Use it when a person wants a still, a picture with faded context, or a rotating video.
license: Apache-2.0
---

# Order pictures from the Blender studio

Blender makes pictures of meshes that the pipeline has already checked. It never makes or changes a shape. You choose from fixed fields; fixed scripts do the rest. You never write, change or suggest Blender Python, and you never see the picture.

## Which door

- **You have the typed tools**: use `render_view` with a `report_id` and either a `preset` (`standard`: front, back and both sides; `all`: also from above and below) or a list of `views`, and optionally `hide` with structure ids such as `s3`. It fills in the job for you and makes plain stills only. One call can order several pictures, but `hide` holds for all of them.
- **You are asked to fill in a job file**: use the templates below. The person or the host program gives you the structure keys and the values of `model`, `model_sha256`, `labels` and `out_dir`. If one is missing, ask for it. Never make up a path, a hash or a key.

`job_written` means that a person still has to run the renderer. Ask `render_status` with the `job_id` later. Do not say that a picture exists until the `status` is `rendered`. On `render_failed` or `render_incomplete`, give the `status_text` and stop. Give `warnings` and the text in `camera` with every picture.

## Templates

| `template` | `version` | Makes | Own fields |
| --- | --- | --- | --- |
| `still` | 1 | One plain picture per view | `views`, `hide` |
| `context` | 2 | Chosen structures at full strength, the rest faint around them | `views`, `focus` (1 to 24 keys), `hide` |
| `turntable` | 2 | The model turned once around the head-foot axis, as frames | `start`, `frames`, `fps`, `hide` |

A job for `context`, with invented values:

```json
{
  "template": "context",
  "version": 2,
  "model": "/example/run/model.glb",
  "model_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "labels": "/example/run/labels.nii.gz",
  "out_dir": "/example/renders/context-1",
  "views": ["anterior", "left"],
  "focus": ["kidney_left", "kidney_right"],
  "hide": ["skull"],
  "language": "es",
  "theme": "light"
}
```

## Choosing well

- **Views** name where the camera stands, relative to the patient: `anterior`, `posterior`, `left`, `right`, `superior`, `inferior`. The regional skill says which suit the region. In `anterior`, the patient's left is on the right of the picture. The template draws the letters R and L from the coordinates. Never describe a side from a view.
- **`focus`** is what the picture is about. Up to six structures stay readable. Pick them by the rule in the core rules.
- **Context** is every structure that is neither in `focus` nor in `hide`. It is drawn as a faint ghost, one layer deep. Its marks for state and partial are not drawn, so say in the caption that the faint parts carry no marks.
- **`hide`** removes a structure completely. Use it for what covers the subject. A key must not be in both lists. Whenever you hide something, say so next to the picture. Never hide a structure because its state is `check_with_care`.
- **`start`** is `anterior`, `posterior`, `left` or `right`. A turntable of `frames` 72 has a step of 5 degrees. With `fps` a video is written as well; without it, only the frames.
- **`language`** sets the notice and the legend. Use the reader's.
- Leave `width`, `height`, `samples` and `seed` out unless the person asks.

## What the validator rejects

`studio/validate_job.py` checks a job before Blender starts, and the template checks it again. It rejects:

- a field it does not know, including any for colour, text, light, camera position or code;
- a `template` and `version` that do not belong together;
- a path that is not absolute or holds `..`; a `model` that is not a `.glb`; `labels` that are not `.nii.gz`;
- a view, language or theme outside the lists; a number outside its range; an odd `width` or `height` in version 2;
- a repeated entry in a list, and a key in both `focus` and `hide`;
- with the files at hand: a model whose hash differs, or an `out_dir` that is not empty.

In version 2 the template also refuses a key that the model does not have, and a partial structure without `labels`, because the cut face could not be marked. In `still` version 1 an unknown key in `hide` is passed over in silence, so compare the keys yourself.

When a job is rejected, correct the named fields. If the wish cannot be said with these fields, say so to the person. A new look needs a new template, reviewed by a person.

## What goes with a picture

The `warnings`, the notice, what was hidden, whether anything is partial, and whether a person has reviewed the outlines. If the skull or a head is in the picture, say that it must stay on this machine.

The template prints its own notice in the picture, in the `language` of the job. Do not crop it, and do not promise a picture without it.

## Never say

- What the picture shows of the body, or that something is visible in it. You have not seen it.
- "Realistic", "lifelike" or "exactly as it is". A better picture is not a more accurate model.
- That an arrow, a colour or a close-up can mark a lesion, a tumour or a "problem area". No template does this, and a job must not be built to hint at it through `focus` or `hide`.
