# Test with stand-ins and DeepSeek

[Task index](./index.md) · [Connections and approvals](./agents.md)

For routine development, prefer fresh subagents with **no inherited conversation** to reduce paid API calls. The [stand-in provider](../../src/trasluz/agent/providers/standin.py) exchanges files locally. The developer starts each subagent and limits its access.

## Run a chat

1. [Start the app](../app.md#start-it) with a separate temporary `--data DIR`. Select **Stand-in** in Settings, build the synthetic example and give chat consent. For edits, enable [modelling](./edits.md) first. Changing this switch ends the current chat.
2. Send the question through the app. Once the first request is open, start a fresh subagent for the session. Give it only [STANDIN.md](../../src/trasluz/agent/STANDIN.md), the absolute path to `DIR/standin/` and a wait limit. Omit repository context, expected answers, old exchanges and credentials.
3. The subagent reads only the open `request-NNNN.json` and pictures it names. The request supplies instructions, tools and conversation. Return text or tool calls. The app handles execution and approvals.
4. Write one JSON object with matching `request_id` and a `content` array to `response-NNNN.json.part`. Rename it atomically to the filename in `answer_in`. Ignore expired requests and leave `.lock` alone. Allow 900 seconds per reply by default. Stop at `SESSION-FINISHED` with no open request. Keep the exchange out of Git.

## Test a modelling handoff

After an approved `model_submit` with changed parts, the [app](../../src/trasluz/app/auditor.py) starts an independent audit session. When a request opens in `DIR/standin-auditor/`, assign a fresh stand-in without the modeller's chat. The auditor uses `audit_get`, optional `audit_look` and `audit_decide` until `not_yet` is empty. Only scripts can raise trust. The modeller checks `model_status`.

[Compare with DeepSeek](./deepseek.md) using an invented scenario.
