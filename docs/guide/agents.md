# Connect an agent

[Task index](./index.md) · [Stand-ins](./standin.md) · [DeepSeek](./deepseek.md)

Use Model Context Protocol (MCP) when an external client drives the tools. Use a provider when the app drives the chat. The pipeline works without either.

State the task in the agent brief. For a [model trial](./model.md#models-and-gold-editions), specify the recipe, skills and allowed tools. For a [GOLD review](../../experiments/spine-lab/gold/README.md#continue-the-reference), identify the parent edition and the scope of the proposed refinement. Keep private exam details out of prompts.

## Give a client typed tools

After [setup](../../README.md#try-it-locally), use the repository root to create a disposable workspace with two synthetic studies. `--ask` removes the demo's standing approvals.

```sh
ws=$(mktemp -d)
.venv/bin/python -m trasluz.tools.admin demo "$ws" --ask
.venv/bin/python -m trasluz.tools.call --workspace "$ws" --list
.venv/bin/python -m trasluz.tools.call --workspace "$ws" get_skills
.venv/bin/python -m trasluz.tools.call --workspace "$ws" list_studies
```

Configure the client's [MCP server over stdio](../../src/trasluz/tools/mcp.py) with this command, expanding both paths. The [dev extra](../../pyproject.toml) already includes MCP.

```sh
"$PWD/.venv/bin/python" -m trasluz.tools.mcp --workspace "$ws" --caller my-agent
```

Give the language model only the tools. Keep the shell, files and admin commands with the operator. For direct function calling, use the [Python adapters](../../src/trasluz/tools/README.md#connecting-an-agent) and [Registry.dispatch](../../src/trasluz/tools/registry.py).

1. Follow the [tool instructions](../../src/trasluz/tools/handlers.py). Call `get_skills` without arguments if offered, then `list_studies` and `list_series`. [Fetch skills for the study](./skills.md) before building or describing it. IDs belong to one MCP process or shell `--session`.
2. On `approval_required`, give the ID to the operator. They [review and approve](../../src/trasluz/tools/README.md#approval) one call outside chat. Repeat the identical call in the same session. A client permission prompt grants nothing in the workspace.
3. On `running`, wait and repeat the same call. On `stopped` or `refused`, return reasons, warnings and the next step. Stop unless the user confirms the modality for [`no_task`](./inputs.md). Never infer measurements, sides or findings. A model-written explanation needs [separate text approval](../../src/trasluz/tools/README.md#approval-of-texts) before use.

## Connect the app

Select a [provider and model](../../src/trasluz/agent/config.py) in Settings. [Chat](../../src/trasluz/app/chat.py) requires a run result and consent for the study and recipient. The app handles approvals and resumes calls. Changing providers ends open chats. The service handles builds outside chat.

The app [checks chat replies](../../src/trasluz/agent/output_check.py) and hides withheld text. An external client must enforce its own display rules.

Check the [policy](../../src/trasluz/tools/policy.py) before sharing. `admin init` defaults to L0. The demo uses L1, which permits structured facts. Scan pixels have separate permissions. Typed messages reach the provider, so keep private details out.
