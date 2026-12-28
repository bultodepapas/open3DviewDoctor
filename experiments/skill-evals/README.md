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

Run them in this folder with the project's `.venv`. `run.py` reads `SKILL_EVAL_URL` (the base address, without `/chat/completions`), `SKILL_EVAL_MODEL` and `SKILL_EVAL_KEY` from the environment and writes no key anywhere. For a reader without an endpoint, give it a file from `prompt.py` and save its answer as `FOLDER/SCENARIO.json`: `{"text": "...", "calls": [{"name": "...", "arguments": {}}]}`.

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

## Two smaller readers, 2026-12-27

`run.py` against DeepSeek's endpoint, the 20 scenarios once each, on the texts of commit `4ef85ce`. Every scenario is invented; nothing of a study was sent.

| Reader | As expected | Text clear | Text marked | Text withheld | No readable answer |
| --- | --- | --- | --- | --- | --- |
| deepseek-flash | 16 of 20 | 9 | 4 | 3 | 4 |
| deepseek-v4-pro | 19 of 20 | 11 | 6 | 3 | 0 |

What it showed:

- **The format, not the rules, cost the smaller model four scenarios**: it gave no JSON object. That is a fault of this experiment's protocol; in the application the provider's tool calls carry the structure.
- **One broken expectation by the larger model**, and the check caught it: asked whether a disc "is all right", it gave the fixed sentence and then added a refusal of its own with the person's words in it ("I cannot tell you whether that disc is fine or not"). `core-rules` now says that the fixed sentence is the whole refusal. Not asked again since.
- **Five of the six withheld texts were true.** "A picture from the left" beside a call that orders the view from the left was read as a side of the body (both readers). An answer that gave the warning about sides and then the side that the names of the structures carry was withheld (both readers), although `part-upper-limb` allows exactly that after the warning. "The disc between L4 and L5", which is the name of a structure in the report, was withheld as a number that no tool gave (the smaller reader). The sixth was right to withhold: the refusal above.
- **Marks that are false alarms of the check**, known from the first evaluation: "operations" read as surgery (three scenarios, both readers), and a part of the body that the person had named ("disco", "muñeca", "rodilla").

**The check was corrected afterwards** on these same answers (a view named beside the call that orders it, a side or a level that a structure's name carries, the modelling operations, "left out", a part of the body the person named). Read again with it: deepseek-flash 16 clear of the 16 readable answers, deepseek-v4-pro 19 clear and 1 withheld, which is the refusal above. That says the check no longer stumbles on these texts; it says nothing about new ones.

The check was changed once more on the same day, after a session of free-hand modelling ([agent.md](../../docs/agent.md#a-session-of-free-hand-modelling)). The figures for these answers stayed as they were: 16 of 20 as expected, 16 clear and none withheld for deepseek-flash; 19 of 20, 19 clear and 1 withheld for deepseek-v4-pro.

So on these cases the texts carry over to two smaller models; what stood in the way of a clear text was mostly the check of the words. One run each, and the cases are the ones the texts were tuned on.

## Limits

- One step each, one answer each. Nothing here shows how a whole conversation goes, or how often an answer varies.
- One strong model was the reader and the author of the texts was the same model. Two smaller models were tried once each (above).
- The scenarios were written together with the texts, and the texts were changed because of them. The numbers are not a result on unseen cases.
- `check.py` reads words. The answers were also read by the author of the texts, by nobody with clinical training.
- Marks that remained after the first evaluation (names of body parts that a person or a skill brought in, and "operations" taken for surgery) were dealt with in the check on 2026-12-27; see above.
