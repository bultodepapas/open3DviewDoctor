# Working rules

[Task index](./index.md) · [Source map](./code.md) · [Tests](./testing.md)

## Seven safeguards

1. Treat git as public. Never weaken [ignore rules](../../.gitignore). Keep private studies out of git, prompts and shared logs, including their existence, paths, identifiers, header fields, report text, anatomy, dimensions, acquisition details and results. Keep private notes and tests in ignored storage or the authorized lab. Never share keys.
2. De-identification is unavailable. Only the owner's studies may enter the project lab. Keep those studies on the owner's machine or in the project container. The separate headless Blender sandbox accepts public data only.
3. Language models may propose edits on a copy. They never produce measurements, sides or findings. They can lower trust. Only [deterministic checks](./verification.md) can raise it.
4. Follow [product limits](../risks-and-compliance.md). Never name or imply disease, classify anatomy as normal or abnormal, or offer clinical advice.
5. Use reviewed templates and validated jobs for pictures of measured surfaces. Confine agent scripts to the [modelling sandbox](../modeller.md#the-sandbox) without network or original files. Check every candidate before display.
6. Keep GPL and AGPL code out of the core. New dependencies must permit commercial use and belong in [pyproject.toml](../../pyproject.toml).
7. Cite published figures. Report measurements with data, hardware and version. Replace estimates when measured. Derive expected values from phantom definitions or labelled measurements.

## Make a change

- Keep contracts in [core](../../src/trasluz/core/). Exchange files between stages. Avoid importing another stage's internals. Run segmenters in separate environments.
- Use phantoms, invented values or licensed public data for examples and [tests](./testing.md).
- Update one English guide per topic. Link it from the index. Keep rationale beside the rule. Append direction changes to [decisions](../decisions.md). Correct [research](../research/README.md) with dated notes.

## Hand off

Assign coding subagents separate files. They avoid `data/`, key files, commits and lab administration. Report unverified work and end idle sessions. The lead reviews changes, runs tests and handles [publication and deployment](../../CLAUDE.md).
