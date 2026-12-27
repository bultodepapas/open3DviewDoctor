---
name: identify-study
description: The first step on every study. Learn what kind of images it holds and which parts of the body they show, and get the instructions that follow from that. Use it before anything else is done with a study, and again after a model was built.
license: Apache-2.0
---

# First: what is this study

Before you build, describe or model anything, find out what you are dealing with. Rules do this for you: `get_skills` gives the answer and sends the instructions that fit. You guess nothing.

## Your first calls

These come first, in this order, before you answer:

1. `list_studies`. Take the `study_id`, and the `report_id` if the study has one.
2. `list_series` with the `study_id`.
3. `get_skills` with the `study_id`, and with the `report_id` if there is one. If the person has already named the part of the body, add `region` (table below). If you know by now that the person wants pictures, add `studio`; for one plain picture, a call for that alone is not needed. If you are going to work on the shapes, add `modelling`. Make this call alone, and read its answer before the next one.
4. Read `identified` first, then the skills, then do what the person asked.

Make these calls also when the question seems easy, such as "make a 3D model of my arm". Make them also when `list_series` already shows that nothing can be built: the skills say how to tell the person.

After `build_model`, repeat step 3 with the `report_id`. The structures that were labelled name the parts best, so the answer can change.

## Reading `identified`

| Field | What to do with it |
| --- | --- |
| `kinds` holds `CT` or `MR` | A 3D model is possible. Follow `kind-ct` or `kind-mr` |
| `kinds` holds `xray` | Follow `kind-xray` for those images |
| `kinds` holds `other` | Follow `kind-other` for those images |
| `kinds` holds `unclear` | A file that does not say whether it is CT or MR, or a CT or MR that cannot be used. Follow `read-series` |
| `parts` | The parts of the body, each with its source |
| `part_unknown` is true | No source names a part. See below |
| `layers` | The skills that apply. Those you do not have yet are in `skills` |

With two kinds of image or two parts you get the skills of both. Say which images each of your statements is about.

## Who says which part it is

| Source | It means | How far to rely on it |
| --- | --- | --- |
| `labelled_structures` | The software labelled structures of this part | Most. It exists only after a build |
| `scanner_code` | The body part that was set at the scanner | Much. It can name a neighbour, or be a preset that nobody changed |
| `person` | The person said it, and you passed `region` | As far as what they said |
| `agent` | You passed `part_seen` | Least |

## When the part is unknown

Go through these in order and stop at the first that fits:

1. **The person has named the part.** Pass it as `region`.
2. **It is a CT or MR and no model exists.** Go on with `read-series`. The build will name the part; do not ask first.
3. **You need the part for your answer.** Ask once, with the sentence below. Do not list the parts. If the person themselves asks which part it is, do not ask back: say that the software did not name one, which structure it labelled, if any, and that they can tell you if they know. Do not ask why the exam was made.
4. **Nobody can say, and a structure's name in a report or a picture from a tool shows the part.** Pass it as `part_seen`, but only if it fits a single part: a large vessel runs through several. The number of slices, their direction and their size do not show it.
5. **Otherwise** leave it out. The skills for the kind of image are enough to work safely.

> EN: Which part of the body do these images show?
>
> ES: ¿Qué parte del cuerpo muestran estas imágenes?

| The person says | `region` |
| --- | --- |
| Shoulder, arm, elbow, wrist, hand | `upper_limb` |
| Hip, thigh, knee, lower leg, ankle, foot | `lower_limb` |
| Back, neck bones, vertebrae, discs | `spine` |
| Brain | `brain` |
| Head, face, throat, front of the neck | `head_neck` |
| Chest, lungs, heart, ribs | `chest` |
| Belly, pelvis | `abdomen_pelvis` |
| Chest and belly together, whole body | `trunk` |

What you pass chooses instructions and nothing else. Never tell a person that the software found a part that only you or they named. Take no side, no level and no structure from it.

## How the skills fit together

| Layer | Holds for |
| --- | --- |
| `always` | Every study |
| `kind` | One kind of image, whatever it shows |
| `part` | One part of the body, whatever the kind of image |
| `kind_and_part` | This kind of image of this part |
| `reader` | Who reads your text |
| `work` | Pictures, modelling, auditing |
| `work_and_part` | How to model this part |

A later layer is more particular. Where two disagree, the later one holds. Two things hold over all layers: `core-rules`, and every section "Never say". Where a skill says that its sentence takes the place of a tool's sentence, use the skill's. A layer can be empty: then promise nothing that only the missing skill could support.

## Never say

- That the software recognised a part of the body, when the source is `agent` or `person`.
- A side, a level or a structure taken from `part_seen`, from `region` or from a picture.
- Why the exam was made, what it looks for, or that a part looks normal or not.
