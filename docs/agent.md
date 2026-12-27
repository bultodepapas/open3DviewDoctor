# The agent loop

A person can talk about their model in a chat panel. A language model, reached with the person's own API key, chooses among the [typed tools](../src/trasluz/tools/README.md) and passes on what they return. This page describes the code in `src/trasluz/agent/`. What a language model may do at all is settled in [decision 1](decisions.md) and in [the language-model layer](architecture.md#the-language-model-layer); the pipeline finishes without any of this.

**State on 2026-12-27.** The loop, the stand-in and both HTTP adapters are tested offline. No request has been sent to a real provider: there was no key. The adapters fit the documentation listed [below](#providers); whether the services agree is unverified.

## The loop

```python
from trasluz.agent import ChatSession, ProviderConfig, test_provider

config = ProviderConfig("anthropic", "claude-opus-5-6", api_key=key)
test_provider(config)  # {"ok": bool, "detail": str, "reason": str}
chat = ChatSession(registry, config, language="es", audience="patient", audit_path=path)
for event in chat.send("¿Qué incluye mi modelo?"):
    ...
```

1. The system prompt is put together once: the rules of the tool layer, the rules of the chat, and two [skills](skills.md), `core-rules` and `explain-patient` or `explain-clinician`. The model fetches the regional skills itself with `get_skills` when it knows the study.
2. The model answers with text, with tool calls, or with both.
3. Each call goes through `Registry.dispatch`, one after the other, also when the model asks for several at once. All results go back in one message.
4. This repeats until the model answers without a call, a call needs a person, or `max_tool_rounds` is used up.

The history is only added to, and the rules and the tool list never change within a session. Current Claude models sign their reasoning together with everything before it and refuse a conversation that was edited. The one exception is cutting the end off after a failure, which leaves everything before it as it was.

A session lives in memory. It is lost when the process ends.

### Events

`send(text)` and `resume(approved=True)` are blocking generators. `data` holds only what JSON can hold, and `done` is always last.

| Event | `data` |
| --- | --- |
| `assistant_text` | `text`; `final` (false when tool calls follow); `cut_off`; `checked`, see [below](#the-check-on-the-models-words) |
| `tool_call` | `id`, `name`, `arguments` (`null` if they were no JSON) |
| `tool_result` | `id`, `name`, `ok`, `result` or `error` as the registry gave them, `bytes`, `passed_on` (false when it was too large for the model) |
| `approval_needed` | `id`, `name`, `arguments`, `approval_id`, `error` as the registry gave it |
| `error` | `reason`, `text` in English and Spanish, `retry`, and `status` and `code` when a provider sent them |
| `done` | `outcome`: `answered`, `approval`, `max_rounds` or `error`; `requests`; `reason` |

The sentences for every `reason` are fixed, in `events.py`. The provider's own error text is never passed on, because it can repeat part of a key.

### Approvals

A call that answers `approval_required` ends the turn. The model does not hear of it. After the person has decided:

- `resume()` runs the same call again. The registry's approver decides, not this argument: without a grant, `approval_needed` comes again.
- `resume(approved=False)` tells the model that a person declined.
- `send(text)` tries the call once more. Without a grant, the model gets the registry's error and the message.

`pending_approvals` lists what is waiting. A build that needs approval because an earlier run was *stopped* is not an error in the tool layer: it arrives as a normal `tool_result` with `new_run_approval_id`.

Approval of a *text* is separate. `get_report_text` says in `approval` whether a person has approved the text for this reader. The model is told to respect it; an application that shows texts to patients must check it itself.

### Limits

| Limit | Default | When it is reached |
| --- | --- | --- |
| Rounds of tool calls per turn | 12 | `max_tool_rounds`; `resume()` goes on with a new allowance |
| One tool result | 60,000 bytes | Nothing is cut. The model gets `too_large_for_chat`, which names the narrower call to make |
| One request | 1,000,000 bytes | `context_too_long`, before sending |
| One message | 8,000 characters | `message_too_long` |
| Waiting for an answer | 300 s; stand-in 900 s | `timeout` |

Bytes stand in for tokens: no tokenizer is used. The registry has its own budget of calls, builds and pictures per session.

### Errors

With `retry` true (rate limit, overload, timeout, no connection, a malformed, empty or cut-off answer) everything unsent is kept and `resume()` sends it again. With `retry` false (key, credit, model, refusal, conversation too long) the turn is taken back, so the next message does not repeat the failure. Studies built meanwhile stay built.

The adapters retry a rate limit or an overload twice by themselves, and follow `retry-after` up to 20 seconds. They do not retry a timeout: the provider may have done the work and billed it.

## What may be sent

This is the privacy boundary of the product. A request holds:

- the system prompt, the same for everybody with the same language and audience;
- what the person typed;
- the tool definitions, and tool results at the level that the workspace's [policy](../src/trasluz/tools/README.md#the-policy) allows;
- the model's own earlier replies.

How it is kept to that:

1. **By construction.** A user turn (`messages.UserTurn`) has fields for result texts and typed text, and none for a picture, a file or a path. The tools withhold paths, names, dates and header text before that.
2. **A last look at the bytes.** The loop inspects the encoded request before the adapter may send it. If it holds the API key, the home folder, the workspace folder or the path of a study, nothing is sent (`private_text`). That covers a person who pastes one of them.
3. **DeepSeek's hosted API** gets nothing while the workspace offers a personal study ([decision 6](decisions.md)). The host decides, so the generic adapter pointed at `deepseek.com` is refused too.
4. **The key** is in the adapter's headers only. It is left out of `repr`, refused at the start if it holds a character that would make the HTTP library quote it in an error, and never sent over plain HTTP outside the local network. Redirects are not followed and proxy variables are ignored.

What it cannot do: recognise a name, a diagnosis or a report that a person types or pastes. That text goes to the provider. The application should say so next to the input field.

A test asserts that `providers/_http.py` is the only module in the package that can open a connection to a language model, and that the pipeline runs without loading it.

### The audit log

One JSON line per turn at `audit_path`, mode 0600: time, session, kind of provider, model, number of requests, tool names, bytes and tokens in both directions, verdicts of the text check, outcome, reason. No message, result or argument. If the file cannot be written, nothing is sent. The registry's own log (`private/audit.jsonl`) holds each call with its arguments under the same session name.

## The check on the model's words

What the model writes in the chat did not go through the [explanation checker](accuracy-and-verification.md). `output_check.py` applies that checker's word rules, through its public function, and puts the result into the event:

```json
{"verdict": "withhold", "problems": [{"rule": "forbidden_normality", "detail": "'normal'", "level": "withhold"}]}
```

Everything that a tool returned in this session, word for word, is set aside first, as are the sentences that the skills give for literal use. The rest is judged.

| Verdict | Rules |
| --- | --- |
| `withhold` | A word for disease, normality, reassurance or alarm; a side outside a name that a tool gave; a figure that no tool returned |
| `mark` | A body part that no tool named; a number word or unit; comparison; advice; claims of certainty; kind of scan; dates; a negation next to quoted text |
| `clear` | None of these |

The loop does not change or hold back anything. The application decides: we recommend showing a fixed sentence in place of a text with the verdict `withhold`.

**It is a word check, and `clear` does not mean correct.** It does not see:

- a hint without a listed word ("the surface looks sunken");
- a true figure or name used for the wrong thing: a figure counts as given if any tool returned it in this session;
- a quoted sentence attached to the wrong structure, or in a context that turns its meaning;
- something left out, such as a warning that should have been said;
- languages other than English and Spanish.

**It also stops harmless text.** "I cannot say whether this is normal" is withheld because of one word, and "there are two studies" is marked. The system prompt tells the model to use the approved wording instead. How often a real model runs into this has not been measured.

The word lists await clinical and legal review, as those of the explain stage do.

## Providers

| Kind | Interface | Address | Default model | Others offered |
| --- | --- | --- | --- | --- |
| `anthropic` | Messages API, version `2026-10-21` | `https://api.anthropic.com/v1/messages` | `claude-opus-5-6` | `claude-sonnet-5-6`, `claude-haiku-5-5`, `claude-fable-5-2` |
| `openai` | Chat Completions | `https://api.openai.com/v1/chat/completions` | `gpt-6-luna` | none, see below |
| `deepseek` | Chat Completions | `https://api.deepseek.com/chat/completions` | `deepseek-flash` | `deepseek-v4-pro` |
| `openai_compatible` | Chat Completions | `base_url` + `/chat/completions` | none | |
| `standin` | Files | a folder | | |

No streaming in this version: a text appears when it is complete.

- **Anthropic.** `claude-opus-5-6` and `claude-fable-5-2` need an account with 30-day data retention; under zero retention use one of the other two. The current version of the API refuses `temperature`, `top_p` and `top_k`, so none is sent. Thinking blocks go back unchanged. Prompt caching is on.
- **OpenAI.** Chat Completions takes tools only with `reasoning_effort` set to `none`. By OpenAI's pages, `gpt-6.1-terra` calls tools only through the Responses API, `gpt-6.2-sol` refuses `none`, and `gpt-6.3-astra` does not list it. They are refused here with `model_needs_other_api`, without a request. Using them needs an adapter for the Responses API, which does not exist yet. `store` is set to `false`.
- **DeepSeek.** `reasoning_content` goes back with every later request; the service answers 400 otherwise. For the limit on personal studies see [above](#what-may-be-sent).
- **Compatible servers.** The server must support function calling. A key is optional. Plain HTTP is allowed only to a host in the local network.

### Sources

Read on 2026-12-27.

| Provider | Pages |
| --- | --- |
| Anthropic | [versions](https://platform.claude.com/docs/en/api/versioning), [migration to 2026-10-21](https://platform.claude.com/docs/en/api/migration-2026-10-21), [errors](https://platform.claude.com/docs/en/api/errors), [stop reasons](https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons), [models](https://platform.claude.com/docs/en/about-claude/models/overview) |
| OpenAI | [create a chat completion](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create), [function calling](https://developers.openai.com/api/docs/guides/function-calling), [migration to Responses](https://developers.openai.com/api/docs/guides/migrate-to-responses), [errors](https://developers.openai.com/api/docs/guides/error-codes), [models](https://developers.openai.com/api/docs/models) and the page of each model named above |
| DeepSeek | [create a chat completion](https://api-docs.deepseek.com/api/create-chat-completion), [thinking mode](https://api-docs.deepseek.com/guides/thinking_mode), [tool calls](https://api-docs.deepseek.com/guides/tool_calls), [errors](https://api-docs.deepseek.com/quick_start/error_codes), [models](https://api-docs.deepseek.com/quick_start/pricing) |

### Adding a provider

Write one module in `src/trasluz/agent/providers/` with a class that has:

- `tool_format`: `"anthropic"` or `"openai"`, for the tool definitions;
- `encode(request) -> bytes`: the exact body, from a `messages.Request`. It must not contact anything;
- `send(body) -> Reply`: posts it with `_http.post_json` and reads the answer. It raises `ProviderError` with a reason from `events.REASONS`, and nothing else.

Then add the kind to `config.py` and a branch to `providers/__init__.py`. Keep in `Reply.native` whatever the provider wants back. The loop stays as it is.

## The stand-in

`kind="standin"` replaces the network with a folder, so that a sub-agent, or a person, can play the model without a key. Its instructions are in [STANDIN.md](../src/trasluz/agent/STANDIN.md).

- The loop writes `request-0001.json`: `request_id`, `answer_in`, and in `request` the body that the Anthropic adapter would send, without the caching field.
- It waits for `response-0001.json` with the same `request_id` and a list `content` of text and tool calls.
- Numbers go up and never repeat in a folder. The id is new for each request, so an old answer cannot be taken for a new one. Files are written under another name and renamed.
- A lock keeps a second session out while a request is open.
- After the time limit the request is renamed to `request-0001.expired.json`, and the turn ends with `timeout`.

The folder then holds the conversation and the tool results. Treat it like the workspace. A stand-in that can read other files on the machine is not a test of the privacy boundary; the request files are.

## Known weaknesses

- Never run against a real provider.
- OpenAI works only with the smallest current model, without reasoning.
- No streaming, so a long answer looks like a pause.
- No session survives a restart, and none is shortened: at the size limit the person starts a new one.
- A refusal by Anthropic's safety filter ends the turn. The API can fall back to another model by itself; that is not used, because the log would then name a model that did not answer.
- The model can ignore every instruction in the system prompt. What holds is what the registry refuses and what the application does with `checked`.
- Text typed by the person is not examined for names or findings.
- "Prompt is too long" is recognised by its wording where the provider gives no code. If the wording changes, the reason becomes `rejected_request`; the turn is taken back either way.
