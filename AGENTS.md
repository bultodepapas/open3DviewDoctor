# open3DviewDoctor

This tool turns uploaded medical images into anatomical views for the browser and Blender. People explore their own exams. Clinicians organize patients and explain anatomy. Never diagnose, suggest treatment or infer findings, measurements or laterality.

## Models and GOLD Standard

- **Model** means a [reusable recipe](docs/guide/model.md). It defines passes, settings, prompts and review instructions. Experiments can vary the skills and tools available to the agent, including giving it no tools. Running a model on an exam produces a reconstruction.
- **GOLD Standard** is the [best reference reconstruction we can build for one exam](experiments/spine-lab/gold/README.md). Refine it by hand in Blender with the strongest available AI assistance, permitted tools, independent reviews and as many passes as needed. GOLD 01, GOLD 02 and later editions preserve the history of one evolving reference.
- **Next GOLD** means [continue from a copy of the latest accepted edition](experiments/spine-lab/gold/README.md#continue-the-reference). Retain verified work, add supported detail and correct earlier mistakes against the original images. Recheck affected structures, record uncertainty and save a new edition alongside its parent. Keep builds from scratch separate as experiments.
- **Compare models** by checking their outputs against the same fixed GOLD edition and the original images for that exam. Record the edition and any disagreements. GOLD is an experimental reference with no implied clinical validation.

## Working rules

The [input](docs/guide/inputs.md) determines what is possible, from CT or MRI surfaces to a flat X-ray reference.

- Connect [external agents](docs/guide/agents.md) through typed tools. Select [skills](docs/guide/skills.md) by modality, anatomy and task. Only deterministic checks can raise trust.
- Test with [fresh subagents](docs/guide/standin.md) without inherited context to reduce API costs. Reserve [DeepSeek](docs/guide/deepseek.md) for approved public or synthetic tests.
- On the owner's M1 Mac, keep only the repository and light work. Run heavy computation in the [remote project container](CLAUDE.md#where-to-compute).
- Before editing, read [working rules](docs/guide/contributing.md). Keep private data and keys out of prompts and git.

[Choose one task](docs/guide/index.md).
