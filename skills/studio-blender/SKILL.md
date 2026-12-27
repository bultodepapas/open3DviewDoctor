---
name: studio-blender
description: How to order pictures and turntable videos of a verified model with the render tools, or by filling in a job file for the fixed Blender templates. Use it when a person wants a still, a picture in a certain look, a picture of a few structures with the rest faint around them, or a rotating video.
license: Apache-2.0
---

# Order pictures from the Blender studio

Blender makes pictures of meshes that the pipeline has already checked. It never makes or changes a shape. You choose structures, views and a preset; fixed templates do the rest. You never write, change or suggest Blender Python, and you never see the picture.

## Which tool

| The person wants | Tool | You choose |
| --- | --- | --- |
| The whole model, plain | `render_view` | `preset` `standard` (front, back, left and right) or `all`, or a list of `views`; `hide` |
| A few structures, with the rest faint around them | `render_context` | `views`, `focus` (1 to 24 structures), `hide`, `language` |
| A clear or beautiful picture, or to see inside | `render_look` | `look`, `views`, `focus` (only for `lantern`), `close`, `model` (`measured` or `ai_version`), `hide`, `language` |
| A rotating video | `render_turntable` | `start`, `preset` `short` or `full`, `hide`, `language` |

Structures are given as ids from `get_report`, such as `s3`. Colours, light, size and camera angle cannot be chosen. If a wish does not fit these fields, say so. A new look needs a new template, reviewed by a person.

The looks of `render_look`:

| `look` | For |
| --- | --- |
| `atlas` | The model as in an anatomy book. The first choice |
| `crystal` | Discs, canal and cord inside glass bones |
| `lantern` | One to three structures in `focus`, bright among the others |
| `cutaway` | The model cut open, with the study's own image on the cut |
| `through` | Everything at once, seen through |
| `apart` | Structures that hide each other, lifted apart |
| `levels` | The regions of the spine by colour |
| `layers` | Muscles, bones and nerves, one after the other |
| `clay` | The shape alone |

`close` frames the structures in it instead of the whole model. A look never changes a shape.

## Ordering

1. If the wish names what to show, order it, and say beside the call which views, focus and hidden structures you chose. Ask first only if you cannot tell which structures the person means. Another choice is another order, so do not order to try things out. An order that needs approval waits by itself until a person agreed.
2. Each frame counts against the session's limit: a still as one, a video as 24 (`short`) or 72 (`full`). Use `short` unless the person asks for a smoother one. On `frame_budget_exhausted`, say what is `left`; do not split the order to get around it.
3. The answer is `queued`. Give the `status_text`: it says who starts the renderer, a person or the software itself. Ask `render_status` later, not again and again.
4. `rendered`: every picture exists. Until then, never speak of a picture as if it did.
5. `render_failed`: give the `reason` (`renderer_error` or `record_mismatch`) and stop. A person must look at it.

Errors with a clear next step: `no_model` and `nothing_to_show` mean that there is nothing to draw. `not_in_model`: a structure in `focus` is not shown in the model; choose another. `no_reviewed_look`: the model holds a structure of tier `C` or `D`, and only `render_view` and `render_look` can draw it. `no_ai_version`: use `measured`.

## Choosing well

- **Views** name where the camera stands, relative to the patient. The regional skill says which suit the region. Never describe a side from a view.
- **`focus`** is what the picture is about. Up to six structures stay readable. Pick them by the rule in the core rules, or take those the person named.
- **`hide`** removes a structure completely, in every picture of the order. Use it for what covers the subject. In `render_context`, structures that are neither in `focus` nor in `hide` stay as a faint ghost, which often makes hiding needless. Never hide a structure because its state is `check_with_care`.
- **`language`** sets the notice in the picture. Use the reader's.

## What goes with a picture

- The sentence in `camera`, whole. It includes what is not confirmed about left and right.
- `must_say` and, if it is there, `drawing_text`.
- The `name` of each structure in `hidden`.
- For each structure in `marks_not_drawn`, its `name`, `state` and `reasons`: the picture does not mark them.
- `outlines_reviewed` from the report.

If the skull or a head is in the picture, say that it must stay on this machine. The template prints its own notice; do not crop it, and do not promise a picture without it.

## Without the render tools: a job file

Only if you are asked to fill in a job yourself. The person or the host program gives you the keys and the values of `model`, `model_sha256`, `labels` and `out_dir`. If one is missing, ask. Never make up a path, a hash or a key.

| `template` | `version` | Own fields |
| --- | --- | --- |
| `still` | 1 | `views`, `hide` |
| `context` | 2 | `views`, `focus`, `hide` |
| `turntable` | 2 | `start`, `frames`, `fps`, `hide` |
| `look` | 2 | `look`, `views`, `focus` (only `lantern`), `image` (only `cutaway`), `close`, `more` and `more_sha256` (what an AI version holds beside the model), `marks`, `hide` |
| `compare` | 2 | `views`, `close`, `hide`, and for the second model `other_model`, `other_model_sha256`, `other_labels`; `run` and `other_run` are the numbers in the titles |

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

`studio/validate_job.py` checks a job before Blender starts. It rejects a field it does not know, a value outside its list or range, a key in both `focus` and `hide`, a path that is not absolute, a model whose hash differs and an `out_dir` that is not empty. Correct the named fields and nothing else. In `still`, an unknown key in `hide` is passed over in silence, so compare the keys yourself.

## Never say

- What the picture shows of the body, or that something is visible in it. You have not seen it.
- "Realistic", "lifelike" or "exactly as it is". A better picture is not a more accurate model.
- That an arrow, a colour or a close-up can mark a lesion, a tumour or a "problem area". No template does this, and an order must not be built to hint at it through `focus` or `hide`.
