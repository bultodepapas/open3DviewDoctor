# Source map

[Task index](./index.md) · [Working rules](./contributing.md)

The package is `trasluz`. Start at the owner of the behavior.

| Change | Entry points |
| --- | --- |
| Command or HTTP route | [CLI](../../src/trasluz/cli.py) · [app server](../../src/trasluz/app/server.py) · [job](../../src/trasluz/app/job.py) |
| Agent action, permission or reply | [registry](../../src/trasluz/tools/registry.py) · [policy](../../src/trasluz/tools/policy.py) · [session](../../src/trasluz/agent/session.py) · [skills](./skills.md) |
| Input selection | [ingest](../../src/trasluz/ingest/) → [triage](../../src/trasluz/triage/) → [segment](../../src/trasluz/segment/) |
| Reconstruction pass | [runner](../../src/trasluz/run.py) → [prepare](../../src/trasluz/prepare/) · [fuse](../../src/trasluz/fuse/) · [mesh](../../src/trasluz/mesh/) |
| Evidence and output | [checks](../../src/trasluz/verify/) · [report](../../src/trasluz/core/report.py) · [export](../../src/trasluz/export/) · [explanations](../../src/trasluz/explain/) |
| Browser | [exam library](../../web/app/js/) · [3D viewer](../../web/js/) · [design tokens](../../design/README.md) |
| Blender and edits | [studio](../../studio/README.md) · [modeler](../../src/trasluz/modeler/) · [simulation](../../src/trasluz/simulate/) |
| Compare results | [runs](../../src/trasluz/compare/) · [experiments](../../experiments/) · [bench](../../src/trasluz/bench/) |

The CLI and app share the runner. A fix there reaches both. Use [core](../../src/trasluz/core/) for shared contracts and [tests](../../tests/) for each stage's expected behavior.
