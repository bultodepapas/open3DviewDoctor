# Compare a stand-in with DeepSeek

[Task index](./index.md) · [Stand-in protocol](./standin.md) · [Provider setup](./agents.md#connect-the-app)

Use hosted DeepSeek only for authorized public or synthetic tests. [ChatSession](../../src/trasluz/agent/session.py) blocks DeepSeek hosts if the workspace offers any personal study, even through the compatible adapter.

From [experiments/skill-evals](../../experiments/skill-evals/README.md#files) with the project environment active, compare one invented scenario.

1. Give a fresh reader only the output of `python prompt.py arm-xray-first`. Save its answer as `arm-xray-first.json` in a temporary folder.
2. For an authorized paid test, [run.py](../../experiments/skill-evals/run.py) calls the endpoint directly. Set `SKILL_EVAL_URL` (base URL without `/chat/completions`), `SKILL_EVAL_MODEL` (`deepseek-flash` or `deepseek-v4-pro`) and `SKILL_EVAL_KEY` privately. Run `python run.py OTHER_FOLDER arm-xray-first`.
3. Run [`python check.py FOLDER`](../../experiments/skill-evals/check.py) on each folder. Read the printed verdict even on exit zero. Report simulated and live results separately.
