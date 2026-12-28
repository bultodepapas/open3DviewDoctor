# Select and maintain agent skills

[Task index](./index.md) · [Route inputs](./inputs.md) · [Skill directory](../skills.md)

Call [`get_skills`](../../src/trasluz/tools/handlers.py) with `study_id` after `list_series`. Include an existing `report_id` or repeat the call with it after a build. Read `identified.kinds`, `parts`, `part_unknown` and `layers`. Skills in `already_sent` still apply. Use `resend` to recover the text.

## Trace a selection

[`facts_from_records`](../../src/trasluz/skills/facts.py) uses the run's stack and task when available. [`identify`](../../src/trasluz/skills/select.py) chooses layers in order.

| Layer | Selection |
| --- | --- |
| Always | `core-rules` and `identify-study`. Core rules and every **Never say** section take precedence. |
| Kind | `kind-ct`, `kind-mr`, `kind-xray` or `kind-other`. Mixed studies can add several. `read-series` covers volumes before a build and unclear cases. |
| Part | `part-*` covers brain, head and neck, chest, abdomen and pelvis, spine, upper limb and lower limb. |
| Kind and part | A matching pair adds specific limits. An MR identified as a lower limb can load `mr-joint` even when the task cannot label menisci. |
| Reader | `audience` selects `explain-patient` or `explain-clinician`. |
| Work | `studio` adds `studio-blender`. `modelling` selects `blender-modeller` or `model-auditor`, plus `model-eyes`. |
| Work and part | Modelling a volume adds applicable `model-*` skills. Both limbs share `model-limb`. |

For each part, prefer labelled structures, then scanner codes, then the person's `region`. Ignore `not_reliable` structures. Use `part_seen` only when `part_unknown` is true and a tool result identifies a single part. It selects advice and establishes no anatomy, side or measurement.

The [app auditor](../../src/trasluz/agent/session.py) receives `model-auditor` directly and `model-eyes` with `audit_look`. It cannot call `get_skills`.

## Add or change a skill

1. Edit [`skills/<name>/SKILL.md`](../../skills/) at the source. Never edit the [generated copies](../../src/trasluz/skills/resources/). Match the folder name. Include `name`, `description` with “Use it” or “Load it”, and `license`. Keep within 1,500 words.
2. Use real tool names in backticks. Reuse tool text where available. Pair new wording as `> EN:` and `> ES:`. Cite the source of measured or published claims. End with `## Never say` and confine prohibited disease terms to that section.
3. Wire new rules into `select.py`. Add a matching case and a counterexample to [selection tests](../../tests/skills/test_skill_selection.py).
4. Regenerate the package copies and check text, routing and delivery.

```sh
.venv/bin/python skills/build.py
.venv/bin/python -m pytest tests/skills tests/tools/test_tools_skills.py
```
