# open3DviewDoctor

A self-hosted tool that turns a medical imaging study into a 3D model of the patient's own anatomy, shows it in a browser next to the original images, and says for every structure how far it can be trusted.

**Status: early code.** The design and research are written. A first command-line pipeline (ingest, checks, segmentation runner, meshes, GLB, fidelity report, template explanations) runs on test phantoms and on real studies in the lab. No viewer yet. The package name `trasluz` is provisional.

> open3DviewDoctor is research and educational software. It is not a medical device, has not been cleared or approved by any authority, and must not be used for diagnosis, treatment or any clinical decision.

## The idea in five lines

- **Local models measure.** Segmentation networks and deterministic code on your own server produce the geometry.
- **Every structure has a tier**, from "measured from your scan" to "illustration, not your anatomy". The tool may refuse to build what the input cannot support.
- **Verification is part of the product.** Each model ships with a fidelity report, and its outline can be checked against the source slices.
- **Language models explain; they do not perceive.** They work from structured facts, and by default nothing leaves the server.
- **Blender is the studio.** It makes the images, video and AR files, and never touches the measured geometry.

## Documents

| Read this | To learn |
| --- | --- |
| [docs/concept.md](docs/concept.md) | What the project is, who it is for, and how the original brief changed |
| [docs/architecture.md](docs/architecture.md) | The pipeline, the components and the chosen stack |
| [docs/design.md](docs/design.md) | Colours, trust marks and the two views of the interface |
| [docs/skills.md](docs/skills.md) | The instructions an AI agent loads for each kind of study, and how they are chosen |
| [docs/agent.md](docs/agent.md) | The chat loop behind the user's API key: providers, what is sent to them, the stand-in for tests |
| [docs/app.md](docs/app.md) | The web application: upload, the automatic job, the result page, the chat, what it protects and what it does not |
| [docs/modeller.md](docs/modeller.md) | The modelling workspace for an AI agent: sandbox, tools, the rules that decide what counts as measured |
| [docs/runs.md](docs/runs.md) | What a run records about its own making, and how two runs of the same exam are compared |
| [docs/accuracy-and-verification.md](docs/accuracy-and-verification.md) | What each input can support, the fidelity tiers and the verification gates |
| [docs/status.md](docs/status.md) | Where the project stands now, who works on what, what comes next |
| [docs/roadmap.md](docs/roadmap.md) | The phases, their exit criteria and what happens next |
| [docs/decisions.md](docs/decisions.md) | Each direction-setting choice, its reason, and what is still open |
| [docs/risks-and-compliance.md](docs/risks-and-compliance.md) | Safety, privacy and regulatory limits, and the wording used |
| [docs/infrastructure.md](docs/infrastructure.md) | The lab server and what must be true before results are trusted |

### Research behind them

Each report is dated and lists its sources. Reports 01 to 05 cite published figures only. Later reports also hold figures measured in the lab; those say that they were measured, on what and with which version.

| Report | Topic |
| --- | --- |
| [01](docs/research/01-segmentation-models.md) | Segmentation models, licences, and what fits in 8 GB of VRAM |
| [02](docs/research/02-prior-art-and-ecosystem.md) | Existing open and commercial tools, and what to reuse |
| [03](docs/research/03-reconstruction-methods-and-limits.md) | What CT, MRI, X-ray and degraded inputs can honestly support |
| [04](docs/research/04-pipeline-blender-and-viewers.md) | Ingestion, meshing, Blender, export formats and web viewers |
| [05](docs/research/05-llm-roles-verification-compliance.md) | What language models can do here, verification, datasets, privacy and regulation |
| [06](docs/research/06-naming.md) | A new name for the project: shortlist and collision checks |
| [07](docs/research/07-public-data.md) | Public exams for testing: what exists, licences, what was fetched |
| [08](docs/research/08-blender-studio.md) | Blender as the studio: MCP servers, headless practice, what a template may and may not do |
| [09](docs/research/09-more-public-data.md) | More public test data: what was fetched, licences, and what the ingest stage did with each kind |
| [10](docs/research/10-agent-as-modeller.md) | The agent as a modeller: what it can add, how scripts judge it, the experiment and the red-team round on public data |
| [11](docs/research/11-spine-segmentation.md) | Spine MRI level by level: the models that can be used, their licences, and what each measured on public sets |
| [13](docs/research/13-outlines-surfaces-and-agent-tools.md) | Outlines, surfaces from several series, and tools for a modelling agent: a reading list with verdicts |
| [14](docs/research/14-chatgpt-plan-as-provider.md) | A ChatGPT plan in place of an API key: what OpenAI allows, the route that was built, and what was verified |
| [15](docs/research/15-spine-lab-review.md) | A review of the ten experimental rounds in `experiments/spine-lab`: what to take (section judge, freeze and replay, ranking stress, local maxima, slab projection), what failed and why, and four faults it exposed in our own bench |

## Medical images never enter this repository

Test data comes from public datasets, fetched into `data/`, which git ignores along with every common medical image, mesh and model-weight format. Do not weaken [.gitignore](.gitignore).
