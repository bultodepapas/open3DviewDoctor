# Import a modelling recipe

[Task index](guide/index.md) · [Model](guide/model.md) · [Passes](guide/passes.md) · [Built-ins](guide/lab.md) · [Blender](guide/blender.md)

In **Settings → Modelling recipes**, download a template or choose **Import JSON**. Both views share the catalogue. Keep patient information out. The quick editor uses the same words in both languages. JSON allows separate translations.

## Importable example

```json
{
  "format": "trasluz.recipe/1",
  "name": {"en": "Two views", "es": "Dos vistas"},
  "version": "1.0",
  "reconstruction": {
    "passes": ["refine", "fusion", "surface"],
    "iterations": 100,
    "outline_iterations": 40
  },
  "blender": {
    "layout": "groups",
    "material": "clay",
    "frame_percent": 120,
    "views": ["anterior", "left"],
    "slices": 2,
    "looks": ["atlas", "cutaway"]
  },
  "instructions": [
    {"en": "Review a copy against the available images.", "es": "Revisa una copia con las imágenes disponibles."}
  ]
}
```

## Validation

[Schema](../src/trasluz/core/recipe.py) · [Catalogue](../src/trasluz/app/recipes.py) · [Tests](../tests/app/test_app_recipes.py)

- Use plain text. Names allow 56 characters per language. Use one to three numeric version components within 16 characters. Change the version when reusing a name with different settings.
- Select unique passes in order `refine`, `fusion`, `prediction`, `surface`. End with `surface`. Fusion and prediction require refinement. Smoothing limits are 1–150 iterations or 1–60 with outlines. Mandatory checks always run.
- The optional `blender` block accepts layouts `parts`, `groups`, `state` and materials `atlas`, `clay`, `glass`. Choose 105–180% framing, 0–3 slices, 1–6 distinct directions and up to three distinct looks. Empty looks preserve automatic rendering defaults.
- Supply `instructions` as an empty list or up to ten bilingual steps of 300 characters per language. They become an editable chat draft only on request. Sending is separate. No code runs on import.

## API

Use an [authenticated session](app.md#addresses) and `X-CSRF-Token` for changes. Paths below start at `/api/`.

| Request | Meaning |
| --- | --- |
| `POST recipes` | Send the definition above, up to 64 KiB. Save the returned `id`. Limit of 100 custom recipes. |
| `GET recipes` | Read `recipes[]`. Download the inner `recipe` object for import. |
| `POST studies/example` | Send `{"recipe_id": "<id>"}` for a synthetic run. |
| `POST studies` | Add `recipe_id` to the upload request. Supply `kind` and the user's explicit `allowed: true` statement. |
| `POST studies/<id>/again` | Choose `recipe_id`. After a stop or refusal, obtain confirmation before sending `after_stop: true`. |
| `POST studies/<id>/runs/<n>/scene` | Override presentation with `recipe_id`. Packing pixels requires `include_images: true`. |
| `DELETE recipes/<id>` | Remove a custom entry. Existing snapshots still allow repeats on that study. |

Omitting `recipe_id` on a new run selects Adaptive reconstruction. The [CLI](guide/quickstart.md) applies only reconstruction settings. Older runs can lack a snapshot. Never infer their recipe from the current default.
