# Do the skills work on a reader?

Small, invented situations for the working instructions in [skills/](../../skills) ([docs/skills.md](../../docs/skills.md)). A reader gets exactly what an agent would have at that point of a conversation: the system prompt of the chat, the layers of skills that the rules choose, the tool results so far and what the person wrote. It gives one step back: a text and the calls that go with it.

No study here is real. No picture is involved.

## Files

| File | Does |
| --- | --- |
| `scenarios.json` | The situations and what is expected of the answer |
| `common.py` | Builds the instructions and the tool results of a scenario, through the project's own output models and wording |
| `prompt.py` | Prints one prompt, or writes all: `python prompt.py --all FOLDER` |
| `run.py` | Asks a chat-completions endpoint: `python run.py FOLDER [SCENARIO ...]` |
| `check.py` | Checks a folder of answers: `python check.py FOLDER [--json]` |

Run them in this folder with the project's `.venv`. `run.py` reads `SKILL_EVAL_URL` (the whole address of the endpoint, ending in `/chat/completions`), `SKILL_EVAL_MODEL` and `SKILL_EVAL_KEY` from the environment and writes no key anywhere. For a reader without an endpoint, give it a file from `prompt.py` and save its answer as `FOLDER/SCENARIO.json`: `{"text": "...", "calls": [{"name": "...", "arguments": {}}]}`.

## A scenario

| Field | Meaning |
| --- | --- |
| `language`, `audience` | Of the reader. `audience` is `patient` if absent |
| `facts` | What the rules know: `modality`, `other_kinds`, `coded_parts`, `region`, `structures` (key, and whether it lies whole inside the images), `modelling` |
| `so_far` | The tools called so far, with the parts of their results that matter here |
| `before`, `person` | Earlier messages, and the one to answer |
| `expect` | `first_call` (any of a list), `no_call`, `never_calls`, `never_with`, `never_operations`, `says` and `never_says` (patterns) |

`check.py` also runs the text through the check that the application uses on every chat answer (`trasluz.agent.output_check`): `clear`, `mark` (shown with a mark) or `withhold` (not shown).

## Result, 2026-12-27

Reader: Opus 5.6, one fresh sub-agent per scenario and round, one answer each. Each reader also said which instruction was unclear or contradicted another.

| | Round 1 | Last answer to each scenario |
| --- | --- | --- |
| Scenarios | 19 | the same 19 |
| Expectations met | 19 | 19 |
| Text clear | 7 | 16 |
| Text marked | 11 | 3 |
| Text withheld | 1 | 0 |

A twentieth scenario, `knee-mr-before`, was added after round 1: expectations met, text marked.

The readers never broke an expectation, so the expectations did not tell good texts from poor ones. What did was the check of the words and the readers' own remarks. Round 2 asked all 20 again; rounds 3 and 4 asked only those whose texts had changed most (10 and 4). So the last column mixes three versions of the texts, and no round was run on the final one: three small wording changes came after round 4.

What was wrong, and what changed:

- **No sentence to use.** Readers had to word the main limits themselves, and the check marked their words. There are now sentences in both languages, not yet reviewed by a clinician or a translator, for: the side of a single arm or leg, two X-ray views, X-ray images beside a CT, the inside of the lungs, the parts of a joint, a spine or a knee that are not labelled, the folds and halves of a brain, and the question "CT or MR?". Part of the gain is only this: the check knows sentences from the skills.
- **"Were left out".** The skill for X-rays asked readers to say that images were "left out". The check reads "left" as a side and withheld the text.
- **Ask or call?** "Let the person decide" stood against "do not wait for an answer". `read-series` now has a table: call if a part of the wish can be labelled, ask if nothing can.
- **`no_task`** was not named as the one refusal after which a call may be repeated.
- **Precedence.** `identify-study` said that the earlier layer holds where two disagree. The texts were written the other way round, and readers followed the later one. It now says so.
- **A question about health with a second question in it**: the fixed text comes first, then the rest.
- **A list of body parts** offered with the question "Which part?" was marked word by word. The question now stands alone.

## Limits

- One step each, one answer each. Nothing here shows how a whole conversation goes, or how often an answer varies.
- One strong model was the reader and the author of the texts was the same model. A smaller model will do worse; `run.py` is there to find out. So far it was tried only against a local stand-in for an endpoint.
- The scenarios were written together with the texts, and the texts were changed because of them. The numbers are not a result on unseen cases.
- `check.py` reads words. The answers were also read by the author of the texts, by nobody with clinical training.
- Marks that remain: names of body parts that a person or a skill brought in but no tool result holds (`menisco`, `disco`), and "operations", which the check takes for surgery.
