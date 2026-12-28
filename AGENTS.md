# open3DviewDoctor

This tool turns uploaded medical images into anatomical views for the browser and Blender. People explore their own exams. Clinicians organize patients and explain anatomy. Never diagnose, suggest treatment or infer findings, measurements or laterality.

A [model](docs/guide/model.md) is a versioned recipe of passes, tool settings and review instructions. Reuse it on another exam. The [input](docs/guide/inputs.md) determines what is possible, from CT or MRI surfaces to a flat X-ray reference.

- Connect [external agents](docs/guide/agents.md) through typed tools. Select [skills](docs/guide/skills.md) by modality, anatomy and task. Only deterministic checks can raise trust.
- Test with [fresh subagents](docs/guide/standin.md) without inherited context to reduce API costs. Reserve [DeepSeek](docs/guide/deepseek.md) for approved public or synthetic tests.
- Before editing, read [working rules](docs/guide/contributing.md). Keep private data and keys out of prompts and git.

[Choose one task](docs/guide/index.md).
