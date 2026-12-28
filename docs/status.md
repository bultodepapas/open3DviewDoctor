# Status

Where the project stands, who works on what, and what comes next. Written on 2026-12-27 after an internal review; kept current by whoever finishes a piece of work. The reasons behind it are in [decisions.md](decisions.md) (the phase is decision 31), the long-term plan in [roadmap.md](roadmap.md).

## The phase

Experimental and private. Nothing is released. The effort goes into the tool: what it can build, how accurate it is, what the AI agents can do with it. Basic safeguards stay (the rules in [CLAUDE.md](../CLAUDE.md)); the larger security, licence and wording reviews wait until a public release is considered.

## The owner's verdict on the results (2026-12-27)

The models are not good enough: on a thick-slice spine MRI the result is blocky, the vertebrae are one fused mass, and the viewer draws it badly. "Faithful" has so far meant faithful to the segmentation's outline map, which is far coarser than the images. The product idea is the AI agent as modeller: it identifies and separates the structures, models them in detail, and checks the model against the original images with scripts (simulated slices, simulated radiographs, overlays), with inferred anatomy kept apart from what the images support. Quality comes first until this changes; the four workstreams at the top of the table below exist for it.

## What exists

One version number, `0.0.1`; a build is identified by its commit.

| Part | Command or place | State |
| --- | --- | --- |
| Pipeline: study to checked 3D model and fidelity report | `trasluz run` | Works on CT and MRI. Seven gates. Thick slices are filled in, the reach chosen per structure by a hold-out test. On spine MRI a spine model gives single vertebrae, discs, canal and cord; outlines are refined on the image's edges, other series of the session are used between slices, and a thick series is handed to the segmentation model filled along its slice axis ([accuracy-and-verification.md](accuracy-and-verification.md)) |
| Viewer | `trasluz serve`, and inside the application | Works. Levels of detail, slices beside the model |
| Pictures | Blender templates under `studio/`, ordered through a validated job | Stills, a turntable, nine looks of the model (from an atlas view to glass bones with the discs, canal and cord inside) and a picture of two versions side by side. Modelled, inferred and illustrated parts carry a pattern, a legend and a label. Two templates still want a person's review |
| Application: upload, queue, model, pictures, chat | `trasluz app` ([app.md](app.md)) | Works end to end in the lab container. Password, one installation. An inbox folder takes studies that are already on the server |
| Tool layer, skills and chat loop for an AI agent | `src/trasluz/tools`, `skills/`, `src/trasluz/agent` ([agent.md](agent.md), [skills.md](skills.md)) | Works with a stand-in provider and with DeepSeek (three modelling sessions through the application on a public study). Skills come in layers since decision 33: always, kind of image, part of the body, the pair, reader, work, work on a part; the agent first identifies the study. A ChatGPT plan can stand in for an API key (provider `openai_chatgpt_plan`), with the sign-in on the settings page or by a command: built and tested against a fake OpenAI on this machine, not yet tried with a real account |
| The modeller's bench: recipes, witnesses, held-back verdict | `src/trasluz/bench`, `experiments/agent-bench` ([bench.md](bench.md)) | Works on prepared public cases, not yet in the application or the tool layer. A review of a second line of experiments ([research/15-spine-lab-review.md](research/15-spine-lab-review.md)) found four faults in it: the spread of its witness is far too small, its points are unweighted mesh corners, an inconclusive result is kept, and the kept shape is rebuilt after the verdict. Being corrected |
| The agent as modeller, with a second agent as auditor | [modeller.md](modeller.md) | Works as an option per study. Measured: it adds about 1 % to the pipeline's accuracy, so it is an option, not the default (decision 30). Anatomy that the images do not show can be added as inferred parts, kept apart and marked (decision 34). A reference shape may fill a lumbar vertebra between slices and is then shown as modelled (rules version 4). Operations added after live sessions: pulling back points that stand out, a capped reference fit, closing a hole in a disc, a trial run of a script that keeps nothing, hold-out error by region of a vertebra |
| Output check on what a model writes in the modelling chat | `src/trasluz/agent/modelling_check.py` | Works. Corrected four times on recorded chats and on two DeepSeek readers of the skills; on those texts no true one is withheld any more, and the false versions written beside them are still caught. New texts will find new false alarms ([agent.md](agent.md)) |

Not built: de-identification, accounts for several people, a 2D overlay for radiographs (a radiograph study is refused with an explanation), anything that measures or names disease (by design).

## Measured so far

On public data only; hardware and data are named where each figure is first reported.

- Fill between thick slices, reach chosen by hold-out: mean surface error 0.334 to 0.324 mm, 0.405 to 0.383 mm and 0.291 to 0.287 mm on three public sets; 26 of 28 patients better.
- The agent as modeller on 10 held-out patients: pipeline 0.342 mm, agent 0.338 mm mean surface error ([research/10-agent-as-modeller.md](research/10-agent-as-modeller.md)).
- Red team of the modeller's checks: 0 of 720 invented lumps or dents of 1.5 pixels or more passed as measured; one pixel can pass.
- Application in the lab: a public CT can be opened after about 12 minutes, a public lumbar MRI after about 1 minute (before the levels were made 3 to 4 times faster).
- Two live sessions with stand-in language models as modeller and auditor: the files on disk matched what the modeller said in both; the output check's false alarms are being worked on.
- The same modelling session with an Opus 5.6 stand-in, deepseek-v4-pro and deepseek-flash through the application on a public lumbar MRI: 34, 28 and 44 tool calls, the same kinds of result, no failed hand-in. The four texts withheld from deepseek-v4-pro were all true (false alarms on Spanish words, corrected since).
- Spine MRI, vertebrae against truth on two public sets (mean surface distance, means over vertebrae): the spine model 1.11 mm on 42 vertebral bodies of one set and 0.41 mm on 34 vertebrae of the other, which it was trained on; the fused vertebrae of the first model alone were 7.1 mm off there, because most arches were missing. RTX 3060 Ti, 6 and 5 cases ([research/11-spine-segmentation.md](research/11-spine-segmentation.md)).
- A reference shape in place of the fill between slices, on five held-out patients of a public lumbar MR collection with the segmentation's own outlines: of 75 fits the rule shows 66; 8 of them are worse than the pipeline's fill, none by more than 0.05 mm; the median error of the shown parts goes from 0.76 to 0.73 mm. The gain is small.
- Agents at the bench on three development cases of a public lumbar MR collection: a fixed recipe takes 8 to 17 % off the vertebrae's error against a fine truth segmentation, agents end within a few hundredths of a millimetre of it, and twice an agent that searched for a high witness number kept discs worse than the measured model ([experiments/agent-bench/README.md](../experiments/agent-bench/README.md)).

## Where things run

- **The lab container** is the proving ground. The owner's instance of the application runs there, reached privately; finished work is deployed to it so that results are seen in the tool itself. A second, test instance there serves sessions with stand-in models on a public study. Segmentation, Blender and the GPU are there.
- **A developer's machine** is for writing code, unit tests with phantoms, and quick experiments. Tests that need the GPU, model weights or a study carry the `lab` marker and skip elsewhere.
- Nothing about the lab's network is in this repository.

## How the work is organised

One lead and several sub-agents, each with its own files so that they can work at the same time.

| Role | Owns | Now |
| --- | --- | --- |
| Lead | Review, commits, deployment to the lab, anything that needs root there, [decisions.md](decisions.md), this file | |
| Viewer | `web/js`, `web/css/viewer.css`, `web/index.html`, colours | Done and deployed (decision 32): no dashes and stripes over everything, materials, light, framing. Open: a level of detail between 0.2 and 7 million triangles for CT |
| Anatomy | `src/trasluz/segment`, the structure table, spine skills | Done and deployed: on spine MRI a spine model adds single vertebrae and discs, sacrum, canal and cord ([research/11-spine-segmentation.md](research/11-spine-segmentation.md)). Open: bones of a lower arm, a lower leg, a hand or a foot (no model that may be used commercially was found for MRI); a run that finds no structure still ends as complete; names of the wrong body part on a hand |
| Resolution | `src/trasluz/prepare`, `src/trasluz/mesh`, a new `src/trasluz/fuse` | Outlines refined on the image's own grid; sagittal, axial and coronal series fused; surfaces without voxel steps; a first number that compares the surface with the image |
| Modeller with eyes | `src/trasluz/modeler`, `studio/modeler`, a new `src/trasluz/simulate` | Simulated slices and radiographs of the model compared with the originals; pictures the agent can look at; reference shapes fitted to the scan, with supported, in-between and inferred surface kept apart |
| Application | `src/trasluz/app`, `web/app`, `tests/app`, [app.md](app.md) | Done and deployed: two kinds of user, names for studies, every processing run of an exam kept, shown and comparable, choice of the AI model. Open: the viewer opening on the AI version; the agent's pictures (`model_look`) with a consent per study |
| Runs and comparison | `src/trasluz/run.py`, `src/trasluz/compare`, `src/trasluz/core` | Done ([runs.md](runs.md)): a run records how it was made; `trasluz compare` measures two runs against each other. Now: the record of which provider and model worked on an AI version |
| Modelling chat | `src/trasluz/agent`, `src/trasluz/tools/modelling.py`, `skills/`, [agent.md](agent.md), [modeller.md](modeller.md) | Round six done: the six false alarms of the second live session are gone on the recorded texts. These files now belong to "Modeller with eyes" |
| Stand-ins | Nothing in the repository: they play a provider's model in a live session | Started per session, then end |
| Bench | `src/trasluz/bench`, `tests/bench`, `experiments/agent-bench`, [bench.md](bench.md) | The lead's own work: what a modeller would want on the bench, and what agents do with it |
| Skills | `skills/`, `src/trasluz/skills`, `tests/skills`, `experiments/skill-evals`, [skills.md](skills.md) | The layers and the first texts are the lead's; an agent splits the pair skills, writes the missing parts and tries them on readers |
| Research | [research/13-outlines-surfaces-and-agent-tools.md](research/13-outlines-surfaces-and-agent-tools.md) | Done: five topics, a reading list with verdicts |
| Spine lab | `experiments/spine-lab` (a second developer's ten experimental rounds), [research/15-spine-lab-review.md](research/15-spine-lab-review.md), `experiments/spine-select` | Reviewed. Its checking and inspection tools are being taken over (section judge, freeze and replay, ranking stress, local maxima, the slice's thickness drawn in the viewer); its surfaces are not. An experiment on public data with a truth tests which script may choose between candidate surfaces |

Rules for sub-agents: they do not commit, do not touch the lab's system, never read `data/` or key files, and report what they could not do. The lead reads the changes, runs the tests, commits and deploys. An agent that has reported is finished; nothing is left running without a task.

## Next

1. Quality first: finish the four quality workstreams, measure each against truth on public data, and show the result in the lab instance on real spine MRI. Then the other three pieces in the table.
2. In the application: keep every processing run of a study; show for each run how it was made (tool build, settings, and for an AI version which provider and model modelled and which audited); compare two runs side by side with `trasluz compare`.
3. Compare AI agents on the same studies, judged by the scripts, never by the models themselves. First results are in: with the old operations the models did the same thing; with real choices at the bench they differ, and the differences are not gains. So the next step is better material for them, not more freedom alone: confidence per outline point, a check of how far the planes disagree, one surface fitted to the outlines of all series, recipes for one region (research 13, items 1 to 8).
4. Accuracy: the next measured gains are expected from thick-slice MRI (the fill between slices) and from flagging structures seen on a single slice. A 2D view for radiographs (decision 12) so that such a study shows something instead of being refused.
5. Speed: gate 5 on the mesh levels rebuilds each mask's surface; reusing it is the next saving.
6. From the review of the spine lab (research 15): no image score in either line knows whose edge it found. Until one does, an image score may lower trust and may not raise it.

Waiting until a public release is considered: the open items of the two audits in [audits/](audits/), de-identification (still required before anyone else's study enters the lab, decision 17), the review of the fixed wording by a clinician, a lawyer and a translator (decision 29), the project's name (decision 19).
