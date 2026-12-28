# Skill directory

[Task index](guide/index.md) · [Select or edit a skill](guide/skills.md) · [Selector](../src/trasluz/skills/select.py)

Use `get_skills` for the active exam. Open a source file below only to inspect or change its instructions. Put each rule in its narrowest applicable layer. A skill can guide a tool call. It cannot authorize an action, certify a structure or establish a finding.

## Route the study

- Start with [core rules](../skills/core-rules/SKILL.md) and [identification](../skills/identify-study/SKILL.md).
- Check [series selection](../skills/read-series/SKILL.md) and the applicable modality — [CT](../skills/kind-ct/SKILL.md), [MR](../skills/kind-mr/SKILL.md), [X-ray](../skills/kind-xray/SKILL.md) or [other](../skills/kind-other/SKILL.md).
- Add the matching regional guidance. A dash means there is no dedicated pair. A skill may describe limits even when no label is available.

| Anatomy | CT | MR | Modelling |
| --- | --- | --- | --- |
| [Brain](../skills/part-brain/SKILL.md) | [Head](../skills/ct-head-neck/SKILL.md) | [Brain](../skills/mr-brain/SKILL.md) | [Brain](../skills/model-brain/SKILL.md) |
| [Head and neck](../skills/part-head-neck/SKILL.md) | [Head and neck](../skills/ct-head-neck/SKILL.md) | — | [Head and neck](../skills/model-head-neck/SKILL.md) |
| [Chest](../skills/part-chest/SKILL.md) | [Chest](../skills/ct-chest/SKILL.md) | [Chest](../skills/mr-chest/SKILL.md) | [Chest](../skills/model-chest/SKILL.md) |
| [Abdomen and pelvis](../skills/part-abdomen-pelvis/SKILL.md) | [Abdomen and pelvis](../skills/ct-abdomen-pelvis/SKILL.md) | [Abdomen and pelvis](../skills/mr-abdomen-pelvis/SKILL.md) | [Abdomen and pelvis](../skills/model-abdomen-pelvis/SKILL.md) |
| [Spine](../skills/part-spine/SKILL.md) | [Spine](../skills/ct-spine/SKILL.md) | [Spine](../skills/mr-spine/SKILL.md) | [Spine](../skills/model-spine/SKILL.md) |
| [Upper](../skills/part-upper-limb/SKILL.md) or [lower limb](../skills/part-lower-limb/SKILL.md) | [Bone](../skills/ct-bone-extremity/SKILL.md) | [Joint](../skills/mr-joint/SKILL.md) | [Limb](../skills/model-limb/SKILL.md) |

[Trunk CT](../skills/ct-trunk-whole-body/SKILL.md) covers combined chest and abdominal work. Scanner-coded spine exams narrow the regional selection because neighboring organs can also appear in the images.

## Choose the task

- **Explain** — [Individual](../skills/explain-patient/SKILL.md) · [Clinician](../skills/explain-clinician/SKILL.md) · [Explanation prompt](../src/trasluz/explain/PROVIDER_PROMPT.md)
- **Present or edit** — [Studio](../skills/studio-blender/SKILL.md) · [Modeller](../skills/blender-modeller/SKILL.md) · [Visual checks](../skills/model-eyes/SKILL.md) · [Independent auditor](../skills/model-auditor/SKILL.md)

## Review before release

These AI-authored texts require clinical, legal and native medical translation review. Check refusal wording, urgent requests, privacy promises, laterality, truncated structures, level estimates, regional anatomy and unsupported inputs. [Scenario evaluations](../experiments/skill-evals/README.md) test selected responses. Cases used to tune wording cannot establish performance on unseen cases.
