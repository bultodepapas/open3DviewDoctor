# Tools for an AI agent

Typed tools through which a language model (Claude, DeepSeek, an OpenAI model, a local model) can operate the pipeline. The pipeline does not need them: it finishes with no language model ([decision 1](../../../docs/decisions.md), [the language-model layer](../../../docs/architecture.md#the-language-model-layer)).

The agent plans and explains. The software measures. The agent states only what a tool returned, so every place where it would have to compose, compare, translate or paraphrase is a defect of this layer.

## What an agent can and cannot do

| It can | It cannot |
| --- | --- |
| See which studies the operator offers, by random id | Learn a path, a file name, a patient identifier, a date or any text stored in the images |
| See technical facts of each stack and why the rules chose one | Use a stack that the rules rejected, or get past a gate that stopped a study |
| Start the pipeline, with a person's approval | Pass free text to a command line: tasks, views, presets and regions are enumerations |
| Read the L1 facts and the checked template texts | Receive pixels, meshes, coordinates or a rendered picture |
| Order pictures or a turntable: which structures, which views | Write or change a Blender script, or choose colours, light, camera angle or captions |
| Write an explanation from placeholders, which a checker accepts or rejects | State a number, a side, a body part or a finding of its own in it |

The checker covers text handed in with `explain_submit`. What an agent says in its own chat is outside the software's control: the rules are stated to it (`instructions()` in `handlers.py`; the version for the application's own chat differs from the one for other clients in who hands out the first skills and who asks for approvals; the second agent of a modelling session, which talks with nobody, has `AUDITOR_INSTRUCTIONS` instead), and nothing it says there enters the product.

These limits hold for an agent that has only these tools. An agent that also has a shell on the same machine can read the workspace folder. Give it one or the other.

## The tools

Run `python -m trasluz.tools.call --workspace DIR --list` for the rules, the full descriptions and the schemas, as an agent receives them.

| Tool | Arguments | Returns | Level | Approval |
| --- | --- | --- | --- | --- |
| `list_studies` | none | Id, neutral label, kind, how the latest run ended or `never_run`, earlier runs | L0 | no |
| `list_series` | `study_id` | Technical facts per stack, kind of scan, role, best tier, reasons | L1 | no |
| `build_model` | `study_id`, `stack_id?`, `task?` (`total` or `total_mr`) | `complete`, `stopped`, `refused` or `running`; report id; warnings; counts by state; reasons; next step | L1 | **yes**, when a run would start |
| `get_report` | `report_id`, `structures?`, `page?`, `include_measurements?` | Names, project key, side, `partial`, tier, state, reasons, checks, rank by volume; 25 structures per page | L1 | no |
| `get_report_text` | `report_id`, `language`, `audience` | The whole explanation, ready to quote, with its approval state | L1 | no; see [texts](#approval-of-texts) |
| `describe_structure` | `report_id`, `structure_id`, `language`, `audience` | The part of that text about one structure | L1 | no; the same |
| `render_view` | `report_id`, `preset` or `views`, `hide?` | A job for plain stills | L1 | **yes** |
| `render_context` | `report_id`, `views`, `focus`, `hide?`, `language?` | A job for stills with some structures solid and the rest faint | L1 | **yes** |
| `render_look` | `report_id`, `look`, `views?`, `focus?` (only `lantern`), `close?`, `model?` (`measured` or `ai_version`), `hide?`, `language?` | A job for stills in one of nine [looks](../../../docs/design.md#looks) | L1 | **yes** |
| `render_turntable` | `report_id`, `start?`, `preset?` (`short` or `full`), `hide?`, `language?` | A job for a video of one turn | L1 | **yes** |
| `render_status` | `job_id` | `queued`, `rendered`, or `render_failed` with a fixed reason | L1 | no |
| `explain_request` | `report_id`, `audience`, `languages?`, `resend_rules?` | Segments, placeholders and, once per session, the rules | L1 | **yes**, for a new request |
| `explain_submit` | `report_id`, `exchange_id`, `response` | Accepted or not; the final text, filled in; which text is in use for whom | L1 | no; see [texts](#approval-of-texts) |
| `get_skills` | `study_id?`, `report_id?`, `region?`, `part_seen?`, `audience?`, `studio?`, `modelling?`, `resend?` | The first step on a study: what was `identified` (kinds of image, parts of the body and who named them), the [working instructions](../../../docs/skills.md) that this session was not sent yet, and the names of the others that apply. Without a study: the two skills that always apply | L0; with a study L1 | no |

Ten more tools let one agent work on a copy of the model and another one audit it. They are described in [docs/modeller.md](../../../docs/modeller.md), all at level L1, and exist only where `studio/modeler/` does.

| Tool | For whom | Approval |
| --- | --- | --- |
| `model_open`, `model_operations`, `model_apply`, `model_verify`, `model_undo`, `model_status` | the modeller | no |
| `model_script` | the modeller, for a script of its own, in the sandbox | **yes** |
| `model_submit` | the modeller, to hand in | **yes** |
| `model_look` | the modeller; a ready picture beside the images, and its numbers; also the last result that was refused, at the place where it failed | no; the picture holds pixels of the study only if the policy or the study's entry allows it |
| `audit_look` | the auditor; the same of the version handed in | as `model_look` |
| `audit_get`, `audit_decide` | the auditor, in a session of its own | no; it can only take away |

`get_skills` exists only where `trasluz.skills` does, and the render tools only where `studio/validate_job.py` does.

Every answer is `{"ok": true, "result": …}` or `{"ok": false, "error": {"code", "message", "text", "details"?}}`. `message` tells the agent what to do, in English; `text` is the sentence for a person, in English and Spanish. The codes are in `errors.py`, the sentences for a person under `error` in `phrases.json`. An exception's own text goes to `private/errors.jsonl`, never to the agent. An empty field is left out; there is no `null`.

### Ready text

- Every code comes as `{"code", "text": {"en", "es"}}`. The text is the explain stage's where that stage has one. The rest is in `resources/phrases.json` of this package and **awaits clinical, legal and translation review**.
- `warnings` go with every result about a model: `build_model`, `get_report`, `get_report_text`, `describe_structure` and the render tools. Limits that hold for every model are in `limits`. A run that made no model gets neither `thick_slices` nor `small_detail`: both speak about the shape of a model.
- `must_say` lists the entries of `warnings`, and `kind_note`, that this session was not asked to say yet about this run. Each comes once, so that a conversation does not repeat the same notices in every answer. An entry that a text or a `camera` sentence of the same result already holds is not listed and counts as said. The agent is told to say one again when the answer depends on it: those about sides before it names a side, all of them when the person asks about limits or somebody else reads. Nothing checks that it does.
- `approved_by` says that a person approved this call, or that a standing approval covers it.
- `sides_from_labels_only` is this layer's own warning: structures have a side, and the scan holds nothing to compare left and right with, as in a scan of one joint.
- **Wording that fits the study.** The explain stage writes to the owner of a scan ("your scan", "your clinician") about a model. For a synthetic or public study, and for a run that made no model, `wording.fit` replaces the phrases listed under `fit` in `phrases.json`. A test fails if one of them no longer matches the explain stage.
- A reason named after a check means that the check was not met. `no_dicom_facts` is the check `dicom_facts_available`, renamed because its name said the opposite.
- A label of the low-resolution preview model has the reason `preview_model` instead of the general one of gate 3.
- Numbers are left out unless `include_measurements` is set, and then they are rounded text. The technical facts of `list_series` (voxel size, spacing) are the exception.
- `rank_by_model_volume` orders structures by voxel volume, so that the agent need not compare. Equal volumes share a rank. Without a confirmed scale there is no rank. `ranking_note` says that this is no statement about the body.
- `kind_note` says that a synthetic or public study is not the reader's.
- `key` is given only for the project's own keys. Any other key could be text from a file.

### A stop holds

After a run was stopped or refused, `build_model` with other arguments starts nothing. It returns the earlier result with the note `already_stopped` or `already_refused`. A standing approval does not cover a new attempt: a person approves it with `admin approve`, and `admin pending` shows them when the earlier run stopped and why. The new result then carries the warning `approved_after_stop`, and `list_studies` keeps the earlier run in the list. A study whose files changed is a new input. A stack that the rules reject is refused on every call, without a run.

`build_model` is safe to repeat: the same input and arguments return the finished result, or `running` while a run is going. Over MCP it answers `running` after 45 seconds (`--build-wait`); from a shell it waits to the end.

### Pictures

An order becomes `private/runs/<run>/jobs/<job_id>/job.json`, a job for one of the [studio templates](../../../studio/README.md). The agent gives ids and choices from lists. The rest (model, hash, labels, folder, size, samples, frames, speed) is filled in here ([decision 25](../../../docs/decisions.md)).

- **Check.** Every job goes through `studio/validate_job.py --files` before it counts. That program runs as a subprocess: the studio is GPL-3.0-or-later and shares no process with this package. A refused job is deleted and answered with `job_refused`.
- **Quota.** `max_frames` per session. A still counts as one, a turntable as 24 (`short`) or 72 (`full`).
- **Running it.** Nothing here starts Blender unless a renderer is passed to `Registry`. `python -m trasluz.tools.admin jobs DIR` prints the command for each open order. The texts of an order that waits say who starts the renderer, and only the program around the tools knows that: `Registry(..., rendered_by="service")` if it does so itself, `"person"` (the default) if somebody has to. With a `renderer` the default is `"service"`. Whoever gives up a job puts an empty file `pictures.FAILED_FILE` beside it.
- **Status.** `rendered` needs a `render.json` that matches the order: template, model hash, structures, focus, every file, and the statement that no vertex moved. Otherwise `render_failed` with the reason `record_mismatch`. Without a `render.json` the status stays `queued`, also when the renderer was run by hand and failed: pictures without a record are not usable.
- **Sides.** When left and right are not confirmed, one sentence that says so is part of `camera` for every view and for turntables, not a separate field that could be dropped: every picture prints R and L. We mark such pictures and do not ask the agent to acknowledge the limit: a model would acknowledge it by itself, with no person involved. The person sees the order when approving it. A job has no field for a warning, so the text is also kept in `order.json` beside it, for whoever runs the renderer.
- **What a picture does not mark.** `marks_not_drawn` names the structures whose state or cut edge the picture leaves unmarked, with name, state and reasons, and `drawing_text` says it in a sentence. For `render_view` that is every such structure. `hidden` holds names too.
- Models with a structure of tier C or D get no `context` and no `turntable`: these two templates have no look for them.

### Writing the explanation

`get_report_text` needs no model. An agent writes its own text only when a person wants that: `explain_request`, then `explain_submit`. The rules are sent once per session under a `rules_id`; `resend_rules` sends them again. Its placeholders are shown in the words that fit the study; the reviewed sentences are listed unchanged, because the checker compares with them, and the finished text is fitted again. Repeating a request that was not answered returns the same one. `explain_submit` returns the final text with the facts filled in by the checker's code, and `texts_in_use` for both audiences and languages.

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

`admin studies DIR` lists the studies with their folders. `admin alias DIR SOURCE ALIAS` (or `add --alias`) gives one a neutral name for the agent: lower-case letters, digits and hyphens, at most three digits, and no word from the file's name. Without one the label is a number, the kind of study and, at level L1, the kind of scan and the number of stacks.

A study can name a ready label map and its table (`--labels`, `--table`), which then stand in for the segmentation model.

**Moving it.** The folder can be moved as a whole, or be reached under another path, and keeps its reports, pictures and approvals. `private/paths.json` holds the full path that each path of `workspace.json` had on first use; the keys of studies and runs are made from it. This needs three things:

- Paths inside the workspace are relative in `workspace.json`. `admin add` writes them so.
- The copy keeps the times of the files (`mv`, `cp -a`, `rsync -a`). A study whose files have another time is a new input.
- A workspace made by an earlier version is opened once in its old place, for example with `admin studies DIR`. That writes the table.

An order for pictures that was not rendered before the move names the old folder and has to be made again.

### The policy

`policy` in `workspace.json`. The defaults let nothing about a study out.

| Field | Default | Meaning |
| --- | --- | --- |
| `data_level` | `L0` | `L0`: only `list_studies` and the two skills of `get_skills` that always apply work, and nothing about the content of a study is told. `L1`: structured facts may go to the agent. **Every result goes to whoever runs the agent's model**, so `L1` is the operator's consent to that provider. L2 (pictures) is not built |
| `data_classes` | `synthetic`, `public` | Kinds of study offered. `personal` must be added by hand. Without it, personal studies are not listed at all |
| `enabled` | all tools | Tools offered. A workspace that lists them by hand does not get new tools until they are added |
| `preapproved` | none | Tools with a standing approval, so nobody is asked per call |
| `max_calls` | 80 | Calls per session. Refused calls count |
| `max_builds` | 5 | Pipeline runs started per session |
| `max_frames` | 200 | Pictures ordered per session. Each frame of a video counts |

### Approval

A tool that needs approval answers `approval_required` with an `approval_id`. A person looks at it and grants it outside the conversation; the grant is good once, for exactly the same call:

```bash
python -m trasluz.tools.admin pending DIR
python -m trasluz.tools.admin approve DIR 1a2b3c4d5e6f
```

The agent learns of a grant by repeating the call.

In Python, `Registry(..., approver=callback)` takes any function from `ApprovalRequest` to `bool`. The default denies. Only `True` grants. Whoever writes one must show `earlier_stop`.

### Approval of texts

A text is approved on its own, by the hash of what it says, for one audience and one language:

| Text | Needs a person |
| --- | --- |
| Fixed wording, for a patient or a clinician | no; it carries `shared.draft_note` until the phrase set was reviewed ([decision 29](../../../docs/decisions.md)) |
| Written by a model, for anyone | **yes** |

`get_report_text`, `describe_structure` and `explain_submit` say in `approval` whether the text is `not_needed`, `waiting` or `approved`, and in `what_to_do`, in both languages, what that means. `admin pending` lists the waiting texts, `admin show DIR ID` prints one, `admin approve DIR ID` approves it. The agent learns of it by calling `get_report_text` again. A model's approved text then replaces the fixed wording for that audience and language. The approval of `explain_request` is something else: permission for a model to write, not a judgement of the text.

These rules reach the agent as an instruction. An application must check the state itself and must not show a text that is `waiting`, except to the person who approves it.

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
