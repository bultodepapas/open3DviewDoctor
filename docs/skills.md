# Skills

Working instructions for an AI agent that uses the typed tools on an imaging study. They are small and specialised, and they come in layers: a few hold for every study, one for each kind of image, one for each part of the body, one for the pair where the pair needs it, and one for each kind of work. An agent first learns what a study is and then gets the layers that fit ([decision 33](decisions.md)).

## What a skill is

A skill is one Markdown file, `skills/<name>/SKILL.md`, in the public [Agent Skills format](https://agentskills.io/specification): a short header with a `name` and a `description` that says when to use it, then instructions. An agent that knows the format can load the folder as it is. For any other model, the same text goes into the system prompt.

A skill says how to work with the tools: in which order to call them, what this kind of scan can support, what the software can and cannot label, which structures a regional scan usually cuts, which views suit it, which misunderstandings are likely, and when to refuse. It holds no fact about a person.

| Layer | Skills | For |
| --- | --- | --- |
| always | `core-rules` | Order of the tools, tier, state, partial, sides, approvals, refusals, questions about health |
| always | `identify-study` | The first step: what kind of images, which parts of the body, who says so, and how the layers relate |
| kind | `kind-ct`, `kind-mr` | What follows from the kind of image, whatever it shows: what it can support, which checks rest on it, its traps |
| kind | `kind-xray` | Radiographs: no 3D model ([decision 12](decisions.md)); the flat drawing is planned, not built |
| kind | `kind-other` | Ultrasound, mammography, nuclear medicine, screenshots, photos of film |
| kind | `read-series` | Before a build, and for a CT or MR that matches nothing else: reading the stacks, the task, whether to call or to ask |
| part | `part-brain`, `part-head-neck`, `part-chest`, `part-abdomen-pelvis`, `part-spine`, `part-upper-limb`, `part-lower-limb` | A part of the body, whatever kind of image shows it: how it is built, what the software labels, what is thin, what a scan cuts, which views fit, what to refuse |
| kind and part | `ct-chest`, `ct-abdomen-pelvis`, `ct-trunk-whole-body`, `ct-head-neck`, `ct-spine`, `ct-bone-extremity`, `mr-chest`, `mr-spine`, `mr-abdomen-pelvis`, `mr-brain`, `mr-joint` | What holds only for this kind of image of this part |
| reader | `explain-patient`, `explain-clinician` | Who reads the explanation |
| work | `studio-blender`, `blender-modeller`, `model-auditor`, `model-eyes` | Pictures and videos; modelling on copies; auditing; looking at the work |
| work and part | `model-brain`, `model-head-neck`, `model-chest`, `model-abdomen-pelvis`, `model-spine`, `model-limb` | How to model this part: what the slices fix, the order of work, which operations help and which harm |

The parts are `brain`, `head_neck`, `chest`, `abdomen_pelvis`, `spine`, `upper_limb` and `lower_limb`. Each has a `part-…` skill and a `model-…` skill; arm and leg share `model-limb`. There is nothing finer, such as a skill for a wrist or a knee: the software labels only the large bones there, so the instructions would be the same. The two limb skills hold a table by region instead. An MR of the head or neck has no skill for the pair, because nothing holds only for it.

**A statement stands in one layer only.** What is true of every CT is in `kind-ct`, what is true of every spine in `part-spine`, and `ct-spine` holds only what needs both. Skills of the same layer may repeat a sentence, as `part-upper-limb` and `part-lower-limb` do, because most readers get one of them. Where two layers disagree, the later and more particular one holds; `core-rules` and every "Never say" hold over all.

`mr-brain`, `mr-joint` and part of `ct-bone-extremity` mostly say what is not supported yet. That is their purpose: an agent without them would promise too much. The modelling skills for the brain, the head and the limbs say that nothing was measured there.

## How skills are chosen

`trasluz.skills.identify(facts)` applies fixed rules and answers with the kinds of image (`CT`, `MR`, `xray`, `other`, or `unclear` for a file that does not say what it is), the parts of the body with the source of each, and the skills by layer; `select_skills(facts)` is the same as one list. The facts come from the records of ingest and triage and from the fidelity report: `facts_from_records(study, choice, report)`.

A part is named by the labelled structures (`labelled_structures`, after a build), by the scanner's coded body part (`scanner_code`, mapped through the table of `trasluz.ingest.about`; what is not in the table is dropped), or by what a person stated (`person`). Only where none of these names a part does the agent's own reading count (`agent`): it passes `part_seen` to `get_skills`. That reading chooses instructions and nothing else. It is meant for a part that a structure's name or a picture from a tool shows, not for a guess from the slices. It is the one place where a language model takes part, and `identify-study` tells the agent never to present it as something the software found.

1. `core-rules` is always first, then `identify-study`. A CT adds `kind-ct`, an MR `kind-mr`. Every part that was identified adds its `part-…` skill, and for an agent that models or audits its `model-…` skill. The steps below choose the remaining skills of the kind and those for a pair.
2. Before a build, a CT or MR study gets `read-series`. The region is not known then and is not guessed. Two things may add a regional skill early: a coded body part of spine from the scanner, or a region that a person stated, from a fixed list.
3. After a build, the region is read from the labelled structures. A scan always holds parts of its neighbours, so most rules count only structures that lie *whole* inside the images.

| Scan | Rule | Skill |
| --- | --- | --- |
| CT | Heart, or both upper lobes of the lungs, whole | `ct-chest` |
| CT | A kidney or the urinary bladder whole | `ct-abdomen-pelvis` |
| CT | Both of the above | `ct-trunk-whole-body` |
| CT | Skull or brain found (a whole brain also adds the part `brain`); or the thyroid gland whole and neither of the first two | `ct-head-neck`, in addition |
| CT | None of the first three, and two or more whole vertebrae | `ct-spine` |
| CT | None of the first three, and a thigh or upper arm bone found, or only shoulder or hip bones | `ct-bone-extremity` |
| MR | Liver, spleen, a kidney or the bladder whole | `mr-abdomen-pelvis` |
| MR | Otherwise, the brain whole | `mr-brain` |
| MR | Otherwise, the heart whole | `mr-chest` |
| MR | Otherwise, vertebrae, discs or spinal cord found | `mr-spine` |
| MR | Otherwise, part of the brain found | `mr-brain` |
| MR | None of the first three, and a thigh or upper arm bone found, or only shoulder or hip bones | `mr-joint` |

A coded spine from the scanner takes the place of this table. A region stated by a person is kept next to its result.

4. If no rule matches, `read-series` stays. It explains a report without structures.
5. DICOM kinds CR and DX add `kind-xray`. MG, US, PT, NM, XA and RF add `kind-other`. Screenshots and unknown kinds add it only when there is nothing else, because most studies contain a few.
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

Agents that use the typed tools get the same texts from `get_skills`, which calls these functions. Without arguments it gives the two skills that hold for every study, also at data level L0. With a study its answer starts with `identified`: `kinds`, `parts` with their sources, `part_unknown`, and the skills by layer in `layers`. With a study it applies the rules above to the stack and the task that the run used; `region` takes what a person stated, `part_seen` the agent's own reading while no part is known, `audience` the reader, `studio` a wish for pictures, and `modelling` the work on shapes. Each skill is sent once per session: `skills` holds the new ones, `already_sent` names the others that apply, and `resend` asks for them again. Where the render tools exist, `studio-blender` comes without its section on job files. The application's own chat puts `core-rules`, `identify-study` and the reader's skill into its system prompt, and they count as sent. The agent that audits has no `get_skills`; it gets `model-auditor`, and `model-eyes` if it can look.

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

## What was tried

The tests check form, names, word lists, selection, and that no longer sentence stands in two layers. They do not show that a model follows a skill.

[experiments/skill-evals](../experiments/skill-evals/README.md) puts a reader into 20 invented situations, one step each. With Opus 5.6 as the reader on 2026-12-27, the first round met every expectation, but the application's check of the words passed only 7 of 19 answers without a mark and would have withheld one. After changes to the texts it was 16 of 19 and none. The texts were changed because of these cases, so this is no result on unseen ones. No whole conversation was tried, and no smaller model.

## Waiting for review

The skills were written by a language model during development. The texts need clinical and legal review, and the Spanish a native medical translator, before anything reaches a patient. Above all:

- the refusal to read or summarise a report;
- the answer to someone who says that they feel unwell now;
- the sentences about X-rays and other unsupported images;
- "The flat face is where the images end. The body part itself goes on.";
- the warning that level names are estimates;
- the statement that a picture of a head stays on this computer;
- the sentences on the side of a single arm or leg, the inside of the lungs, the folds and halves of the brain, and what is not labelled in a joint, a knee or a spine;
- the anatomy in the seven `part-…` skills.
