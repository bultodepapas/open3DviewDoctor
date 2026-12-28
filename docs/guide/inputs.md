# Route an imaging study

[Task index](./index.md) · [Select skills](./skills.md) · [Model and recipe](./model.md)

After [agent setup](./agents.md), get `study_id` from `list_studies`. Call `list_series` and `get_skills` even for refused studies. Check `chosen_stack_id`. An `unclear` result can mean a volume of unknown kind or no usable CT or MR.

In app chat, the service handles builds. For an external tool client, reuse an existing report. For a new build, pass only `study_id` to [`build_model`](../../src/trasluz/tools/handlers.py) unless the person requests another stack or task.

| Input | What to do |
| --- | --- |
| DICOM CT | Defaults to `total`. In PET/CT only CT contributes to reconstruction. |
| DICOM MR (MRI) | Defaults to `total_mr`. The primary supplies outlines. A `fusion` candidate may help between slices after further [checks](../../src/trasluz/fuse/stage.py). [Spine helpers](../../src/trasluz/segment/totalseg.py) may add individual levels. |
| NIfTI, one 3D volume per file | Tier B at best. Omit the task first. A matching label map and structure table can replace segmentation. On `no_task`, ask CT or MR. Retry with the corresponding task only if confirmed. |
| X-ray (CR, DX) | No 3D reconstruction from one or more views. With explicit image inclusion, [one monochrome DICOM frame](../../src/trasluz/app/scenes.py) can serve as a flat Blender reference without physical scale. Check [frame limits](./blender.md#export-an-editable-scene) before export. |
| US, MG, PT, NM, XA, RF, screenshots or photos | No reconstruction from these images. For a CT or MR screenshot, request the original DICOM files. |

For local segmentation, [configure the subprocess](../../src/trasluz/segment/settings.py) with `TRASLUZ_TOTALSEG_BIN`, `TRASLUZ_SEG_PYTHON` and `TOTALSEG_HOME_DIR`. Require `"send_usage_stats": false` in `$TOTALSEG_HOME_DIR/config.json` before launch.

## Check a refusal

Without a chosen stack, give `reasons` and `next_step`, then stop. Never override a rejection. Even a completed run can have `has_3d_model` false.

For a local check, run `.venv/bin/python -m trasluz ingest SOURCE OUT` on a file, folder or ZIP. [Ingest](../../src/trasluz/ingest/pipeline.py) writes `study.json` and usable volumes. [Triage](../../src/trasluz/triage/rules.py) rejects localizers, reformats and failed stacks. Automatic selection requires at least 10 slices and 10 mm depth. Read `OUT/triage.json` for the decision.
