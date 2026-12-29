# Choose a check

[Task index](./index.md) · [Working rules](./contributing.md) · [Synthetic run](./quickstart.md)

Run from the checkout after [setup](../../README.md#try-it-locally). Use `.venv/bin/python -m pytest` followed by the paths below.

| Change | Tests | Check |
| --- | --- | --- |
| Docker packaging | `python3 deploy/smoke.py` directly, with a local Docker engine | [Edition settings, access control, synthetic GLB, persistence and restore](./self-hosting.md#verification) |
| Input or anatomy | `tests/ingest tests/triage tests/skills` | Refusals, ambiguous kinds, skill selection |
| Geometry or export | `tests/run tests/verify tests/export tests/studio` | Asymmetric phantom, source grid, round trip, orientation |
| Model or app | `tests/app tests/compare` | Imported recipe, repeat, snapshot, bilingual UI, comparison |
| Agent | `tests/tools tests/agent tests/modeler` | Policy, approvals, output checks, rejected edits |
| Viewer | `tests/web tests/design` | Source alignment, visual states, tokens |

[Browser tests](../../tests/conftest.py) need Playwright, Pillow and Google Chrome. For the [scene integration test](../../tests/app/test_app_scenes.py), set `TRASLUZ_BPY_PYTHON` to a trusted absolute Python path with bpy 5.2. Missing dependencies can silently reduce coverage, so check the skip summary.

Run the whole suite after changing a shared contract.

```sh
.venv/bin/python -m pytest -rs
.venv/bin/ruff check src tests
```

Report skipped checks. The `lab` marker covers tests with local dependencies such as weights or a GPU. A [stand-in](./standin.md) checks the request path. Keep live provider tests within the authorized scope. For accuracy claims, use [held-out data](../bench.md) and report failures alongside improvements.
