# Tools for an AI agent

Eight typed tools through which a language model (Claude, DeepSeek, an OpenAI model, a local model) can operate the pipeline. The pipeline does not need them: it finishes with no language model ([decision 1](../../../docs/decisions.md), [the language-model layer](../../../docs/architecture.md#the-language-model-layer)).

The agent plans and explains. The software measures.

## What an agent can and cannot do

| It can | It cannot |
| --- | --- |
| See which studies the operator offers, by random id | Learn a path, a file name, a patient identifier, a date or any text stored in the images |
| See technical facts of each stack and why the rules chose one | Use a stack that the rules rejected, or get past a gate that stopped a study |
| Start the pipeline, with a person's approval | Pass free text to a command line: tasks and views are enumerations |
| Read the L1 facts and the checked template texts | Receive pixels, meshes, coordinates or a rendered picture |
| Order a picture and hide structures in it | Write or change a Blender script |
| Write an explanation from placeholders, which a checker accepts or rejects | State a number, a side, a body part or a finding of its own in it |

The checker covers text handed in with `explain_submit`. What an agent says in its own chat is outside the software's control: the rules are stated to it (`INSTRUCTIONS` in `handlers.py`), and nothing it says there enters the product.

These limits hold for an agent that has only these tools. An agent that also has a shell on the same machine can read the workspace folder. Give it one or the other.

## The tools

Run `python -m trasluz.tools.call --workspace DIR --list` for the rules, the full descriptions and the schemas, as an agent receives them.

| Tool | Arguments | Returns | Level | Approval |
| --- | --- | --- | --- | --- |
| `list_studies` | none | Study ids, kind, latest report id | L0 | no |
| `list_series` | `study_id` | Technical facts per stack, role, best tier, reasons | L1 | no |
| `build_model` | `study_id`, `stack_id?`, `task?` (`total` or `total_mr`) | `complete`, `stopped`, `refused` or `running`; report id; counts by state; reasons | L1 | **yes**, when a run would start |
| `get_report` | `report_id`, `structures?`, `page?` | The facts of `trasluz.explain.build_facts`, 25 structures per page, and approved wording for each number | L1 | no |
| `describe_structure` | `report_id`, `structure_id`, `language`, `audience` | Checked template text, what was not assessed, the notice | L1 | no |
| `render_view` | `report_id`, `view`, `hide?` | Job id, opaque image id, status | L1 | no |
| `explain_request` | `report_id`, `audience`, `languages?` | Rules, segments, placeholders, allowed words | L1 | **yes** |
| `explain_submit` | `report_id`, `exchange_id`, `response` | Accepted, or rejected with reasons and templates in use | L1 | no; accepted text needs a person's approval before it is shown |

Every answer is `{"ok": true, "result": …}` or `{"ok": false, "error": {"code", "message", "details"?}}`. The codes and their fixed sentences are in `errors.py`. An exception's own text goes to `private/errors.jsonl`, never to the agent.

`build_model` is safe to repeat: the same input and arguments return the finished result, or `running` while a run is going. Over MCP it answers `running` after 45 seconds (`--build-wait`); from a shell it waits to the end.

`render_view` writes a job for [`studio/templates/still.py`](../../../studio/README.md) into `private/runs/<run>/jobs/<job_id>/job.json`. It does not start Blender unless a renderer is passed to `Registry`.

## The workspace

```
DIR/workspace.json   the operator's: studies and policy
DIR/private/         made by the tools: sessions, ingest records, runs, approvals, logs
```

```bash
python -m trasluz.tools.admin init DIR --data-level L1
python -m trasluz.tools.admin add DIR /path/to/study --data-class public
python -m trasluz.tools.admin demo DIR      # two synthetic studies, to try it out
```

A study can name a ready label map and its table (`--labels`, `--table`), which then stand in for the segmentation model.

### The policy

`policy` in `workspace.json`. The defaults let nothing about a study out.

| Field | Default | Meaning |
| --- | --- | --- |
| `data_level` | `L0` | `L0`: only `list_studies` works. `L1`: structured facts may go to the agent. **Every result goes to whoever runs the agent's model**, so `L1` is the operator's consent to that provider. L2 (pictures) is not built |
| `data_classes` | `synthetic`, `public` | Kinds of study offered. `personal` must be added by hand. Without it, personal studies are not listed at all |
| `enabled` | all tools | Tools offered |
| `preapproved` | none | Tools with a standing approval, so nobody is asked per call |
| `max_calls` | 80 | Calls per session. Refused calls count |
| `max_builds` | 5 | Pipeline runs started per session |

### Approval

A tool that needs approval answers `approval_required` with an `approval_id`. A person looks at it and grants it outside the conversation; the grant is good once, for exactly the same call:

```bash
python -m trasluz.tools.admin pending DIR
python -m trasluz.tools.admin approve DIR 1a2b3c4d5e6f
```

In Python, `Registry(..., approver=callback)` takes any function from `ApprovalRequest` to `bool`. The default denies. Only `True` grants.

## Connecting an agent

### MCP

```bash
pip install 'mcp>=2.4,<3'
claude mcp add trasluz -- /path/to/.venv/bin/python -m trasluz.tools.mcp --workspace DIR --caller claude-code
```

`--caller` is the label in the audit log. One server process is one session: its ids stop working when it ends, and `list_studies` gives new ones, with the reports that already exist. The MCP client may ask its own permission question for each call; that is separate from the approval above.

### Anthropic and OpenAI-compatible function calling

```python
from trasluz.tools import FileApprovals, Registry, Workspace
from trasluz.tools import anthropic_result, anthropic_tools, openai_result, openai_tools

workspace = Workspace("DIR")
registry = Registry(workspace, caller="my-agent", approver=FileApprovals(workspace))
tools = anthropic_tools(registry)  # or openai_tools(registry)
text = registry.dispatch(name, arguments_json)
block = anthropic_result(tool_use_id, text)  # or openai_result(tool_call_id, text)
```

Definitions and results are plain data. Nothing here opens a network connection.

### A shell

```bash
python -m trasluz.tools.call --workspace DIR list_studies
python -m trasluz.tools.call --workspace DIR build_model '{"study_id": "st_0123456789abcdef"}'
```

Exit code 0: the tool answered. 1: it gave an error code. 2: the command line or the workspace is wrong. Ids belong to `--session` (default `shell`), kept on disk between calls.

## Text from a study never reaches the agent

- Series descriptions and other header text are not copied into any record by ingest. Fields that could still hold a header value (the modality) pass only if they are a known value.
- Reasons are derived again from technical fields and said with sentences from `reasons.py`. Messages in the records are not repeated.
- Structure names are looked up by key in the approved list. Any other name becomes "unnamed structure", in the copy of the report that all tools read (`agent-report.json`).
- Last of all, a result that holds a local path is withheld (`result_blocked`).

## The audit log

`private/audit.jsonl`, one JSON object per call, appended and flushed before the result is released. If it cannot be written, the result is withheld (`audit_unavailable`).

| Field | Content |
| --- | --- |
| `time`, `session`, `caller` | UTC time, session name, label given by the operator |
| `tool`, `arguments` | As received. Above 4,000 bytes: size and SHA-256 |
| `data_level` | Level of the tool |
| `approval` | `not_needed`, `standing`, `granted` or `denied` |
| `ok`, `result` | Success: scalars of the result, and sizes of its lists. Failure: the error |
| `result_bytes`, `result_sha256` | Of the compact JSON answer |
| `ms` | Duration |

`private/explain-audit.jsonl` holds every explanation request and answer in full (`trasluz.explain.audit`).

The log is append-only by how it is opened, not by enforcement: whoever owns the folder can edit it.
