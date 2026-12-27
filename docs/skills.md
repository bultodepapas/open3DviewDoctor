# Skills

Working instructions for an AI agent that uses the typed tools on an imaging study. One skill per kind of image, and a few that hold for every study.

## What a skill is

A skill is one Markdown file, `skills/<name>/SKILL.md`, in the public [Agent Skills format](https://agentskills.io/specification): a short header with a `name` and a `description` that says when to use it, then instructions. An agent that knows the format can load the folder as it is. For any other model, the same text goes into the system prompt.

A skill says how to work with the tools: in which order to call them, what this kind of scan can support, what the software can and cannot label, which structures a regional scan usually cuts, which views suit it, which misunderstandings are likely, and when to refuse. It holds no fact about a person.

| Skill | For |
| --- | --- |
| `core-rules` | Always loaded: order of the tools, tier, state, partial, sides, approvals, refusals, questions about health |
| `read-series` | Before a build, and for a CT or MR that matches no other skill |
| `ct-chest`, `ct-abdomen-pelvis`, `ct-trunk-whole-body`, `ct-head-neck`, `ct-spine`, `ct-bone-extremity` | CT by region |
| `mr-spine`, `mr-abdomen-pelvis`, `mr-brain`, `mr-joint` | MR by region |
| `xray-2d` | Radiographs: no 3D model ([decision 12](decisions.md)); the flat drawing is planned, not built |
| `unsupported-modalities` | Ultrasound, mammography, nuclear medicine, screenshots, photos of film |
| `explain-patient`, `explain-clinician` | Who reads the explanation |
| `studio-blender` | Pictures and videos: the render tools, and the job files behind them |

`mr-brain`, `mr-joint` and part of `ct-bone-extremity` mostly say what is not supported yet. That is their purpose: an agent without them would promise too much.

## How skills are chosen

`trasluz.skills.select_skills(facts)` applies fixed rules. No language model takes part. The facts come from the records of ingest and triage and from the fidelity report: `facts_from_records(study, choice, report)`.

1. `core-rules` is always first.
2. Before a build, a CT or MR study gets `read-series`. The region is not known then and is not guessed. Two things may add a regional skill early: a coded body part of spine from the scanner, or a region that a person stated, from a fixed list.
3. After a build, the region is read from the labelled structures. A scan always holds parts of its neighbours, so most rules count only structures that lie *whole* inside the images.

| Scan | Rule | Skill |
| --- | --- | --- |
| CT | Heart, or both upper lobes of the lungs, whole | `ct-chest` |
| CT | A kidney or the urinary bladder whole | `ct-abdomen-pelvis` |
| CT | Both of the above | `ct-trunk-whole-body` |
| CT | Skull or brain found; or the thyroid gland whole and neither of the first two | `ct-head-neck`, in addition |
| CT | None of the first three, and two or more whole vertebrae | `ct-spine` |
| CT | None of the first three, and a thigh or upper arm bone found, or only shoulder or hip bones | `ct-bone-extremity` |
| MR | Liver, spleen, a kidney or the bladder whole | `mr-abdomen-pelvis` |
| MR | Otherwise, the brain whole | `mr-brain` |
| MR | Otherwise, vertebrae, discs or spinal cord found | `mr-spine` |
| MR | Otherwise, part of the brain found | `mr-brain` |
| MR | Not abdomen or whole brain, and a thigh or upper arm bone found, or only shoulder or hip bones | `mr-joint` |

A coded spine from the scanner takes the place of this table. A region stated by a person is kept next to its result.

4. If no rule matches, `read-series` stays. It explains a report without structures.
5. DICOM kinds CR and DX add `xray-2d`. MG, US, PT, NM, XA and RF add `unsupported-modalities`. Screenshots and unknown kinds add it only when there is nothing else, because most studies contain a few.
6. The audience adds `explain-patient` or `explain-clinician`. A wish for pictures adds `studio-blender`.

Structures in the state `not_reliable` are ignored. The rules choose advice only. A wrong choice costs the agent some guidance, and nothing a user sees depends on it. The rules were tested on invented cases, not yet on a collection of real scans.

## How they relate to the rule about language models

Rule 3 of [CLAUDE.md](../CLAUDE.md) and [decision 1](decisions.md) say that a language model never produces geometry, measurements, sides or findings. A skill does not enforce that. The tools, the output whitelist and the checker of the explanations do ([src/trasluz/tools/README.md](../src/trasluz/tools/README.md)). A skill makes the agent waste fewer calls and gives it honest sentences for the places where the tools have none. **The product must stay safe with an agent that ignores every skill.**

So a skill may say "the software can label the kidneys". It may never say "the kidneys are …".

## In code

```python
from trasluz.skills import facts_from_records, select_skills, system_prompt

names = select_skills(facts_from_records(study, choice, report, audience="patient"))
prompt = system_prompt(names)   # plain text for a provider without skills
```

`list_skills()` gives names and descriptions, `load_skill(name)` the instructions without the header.

Agents that use the typed tools get the same texts from `get_skills`, which calls these functions. Without arguments it gives the core rules, also at data level L0. With a study it applies the rules above to the stack and the task that the run used; `region` takes what a person stated, `audience` the reader, and `studio` a wish for pictures. Each skill is sent once per session: `skills` holds the new ones, `already_sent` names the others that apply, and `resend` asks for them again. Where the render tools exist, `studio-blender` comes without its section on job files. The application's own chat puts `core-rules` and the reader's skill into its system prompt, and they count as sent.

`skills/` is the only source. The installed package needs the texts too, so `python skills/build.py` copies them into `src/trasluz/skills/resources/`. A test fails when the copy is out of date. Never edit the copy.

## Adding or changing a skill

1. Check in the code or the documents that what you describe exists. If it does not, write "not supported yet".
2. Write `skills/<name>/SKILL.md`, at most 1,500 words. The header has `name`, `description` and `license`, each a plain value on one line.
3. Put names from the code in backticks: tools, fields, reason codes, structure keys. The tests reject one that does not exist.
4. Do not write a sentence for something a tool already says. Where one is needed, write it as a pair, `> EN: …` and `> ES: …`, and check for an approved phrase in `src/trasluz/explain/resources/phrases.json` first.
5. End with the section `## Never say`. It is the only place that may name disease, and only to forbid it.
6. Cite the document for every measured or published statement. No example from a private study.
7. Add the rule to `src/trasluz/skills/select.py` and a case to `tests/skills/test_skill_selection.py`.
8. Run `python skills/build.py`, then `python -m pytest tests/skills`.

## What the tests do not show

They check form, names, word lists and selection. They do not show that a model follows a skill, or that a skill improves its answers. That needs recorded sessions with real models, and none have been run for these texts.

## Waiting for review

The skills were written by a language model during development. The texts need clinical and legal review, and the Spanish a native medical translator, before anything reaches a patient. Above all:

- the refusal to read or summarise a report;
- the answer to someone who says that they feel unwell now;
- the sentences about X-rays and other unsupported images;
- "The flat face is where the images end. The body part itself goes on.";
- the warning that level names are estimates;
- the statement that a picture of a head stays on this computer.
