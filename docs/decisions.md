# Decision log

The choices that set the project's direction, each with its reason and what was rejected. Add new entries at the end; do not rewrite old ones. When a decision changes, add an entry that supersedes it.

Status: **accepted** (in force), **proposed** (recommended, awaiting the owner), **open** (needs evidence from Phase 1).

| # | Decision | Status |
| --- | --- | --- |
| 1 | Geometry is measured locally; language models never produce it | Accepted |
| 2 | The voxel label map is the canonical result | Accepted |
| 3 | Every structure carries a fidelity tier | Accepted |
| 4 | Verification gates are mandatory and their result is shown | Accepted |
| 5 | Blender is the studio, not the reconstruction engine | Accepted |
| 6 | Local first; cloud is opt-in and never receives original images | Accepted |
| 7 | TotalSegmentator is the primary model, with independent second opinions | Accepted, sizing open |
| 8 | A plain pipeline of file-in, file-out stages on PostgreSQL and a hashed store | Accepted |
| 9 | NiiVue for slices, three.js for the 3D model | Accepted, to verify |
| 10 | A dedicated lab container on Uranio; CT 611 is a sandbox only | Accepted; partly superseded by 17 |
| 11 | Not a medical device: a fixed list of excluded features | Accepted |
| 12 | X-ray input gives a 2D overlay, not a 3D model | Accepted |
| 13 | Build on 3DScan, or stay independent | Open |
| 14 | Project licence | Accepted (see 18) |
| 15 | Project name | Rename agreed; name pending (see 19) |
| 16 | No third-party LLM gateway in the first version | Accepted |
| 17 | The host's memory does not gate the work; the owner's studies may be used in the lab | Accepted (owner) |
| 18 | Apache-2.0 core, GPL studio; every default must be usable commercially | Accepted |
| 19 | The project will be renamed | Accepted; name pending |
| 20 | Code starts now; the package is provisionally `trasluz` | Accepted |
| 21 | A structure cut off by the scan is shown as partial, not hidden | Accepted |
| 22 | The first viewer has no build step | Accepted |
| 23 | Voxels of an excluded class stay part of the organ they lie in | Accepted |
| 24 | For scanner DICOM, left and right rest on the scanner's record | Accepted; a known residual risk |
| 25 | No Blender MCP server in the product; the studio is driven by typed tools | Accepted |
| 26 | Which study-level warnings lower a structure's state | Accepted |
| 27 | One self-hosted service: web page, automatic pipeline and Blender in the same environment | Accepted (owner) |
| 28 | The AI agent may model in Blender; scripts decide what counts as measured | Accepted (owner); supersedes parts of 1, 5 and 25 |
| 29 | The fixed wording is reviewed once, not per study; a text written by a language model still needs a person | Accepted; the review itself is open |
| 30 | The agent as modeller is an option a person switches on, not a way to a more accurate model; its one measured gain moves into the pipeline | Accepted |

---

## 1. Geometry is measured locally; language models never produce it

**Decision.** Surfaces, measurements, left/right and pass/fail come from deterministic code and local specialist models. Language models plan within fixed tools, explain structured results and translate.

**Why.** General vision-language models scored a mean IoU of 0.05–0.24 on medical grounding, and answer left/right questions on rotated CT slices at chance. Agents given a detector's findings scored 0.69–1.00 on a radiology benchmark; the same agents reading pixels scored 0.00–0.25. The three largest vendors state that their models are not for interpreting CT or MRI.

**Rejected.** Letting a cloud model reconstruct or correct anatomy directly, as the original brief suggested.

## 2. The voxel label map is the canonical result

**Decision.** The integer label map on the scan's grid, with a table mapping each label to a code and name, is the result. Meshes, scenes and exports are rebuilt from it. Structures are identified by name and SNOMED CT code.

**Why.** It can be checked against the source voxels. Volumes computed from it do not depend on smoothing. TotalSegmentator renumbers classes between major versions.

**Rejected.** The mesh, or a Blender file, as the source of truth.

## 3. Every structure carries a fidelity tier

**Decision.** Four tiers per structure, A (measured) to D (illustration). The lowest tier of any step wins; tiers only fall automatically; refusing is a valid outcome.

**Why.** Inputs differ by an order of magnitude in what they support, and one scene can mix them. Without a label, an interpolated or inferred surface looks exactly like a measured one.

**Rejected.** One confidence percentage per model: it implies a calibration that does not exist.

## 4. Verification gates are mandatory and their result is shown

**Decision.** Seven gates, some of which stop the pipeline. A person signs off the contour overlay before a model is shared. Each structure shows one of three states with its reason.

**Why.** Segmentation is the largest error source. A mirrored scan is segmented without any error message. Checking the final mesh outline against the source images is the published practice of the RSNA 3D printing group. No open project reviewed documents a per-structure report, which makes this the project's clearest contribution.

**Rejected.** Treating agreement between models as proof: models trained on the same data share errors.

## 5. Blender is the studio, not the reconstruction engine

**Decision.** Blender 5.2 LTS runs as a subprocess with fixed, reviewed templates driven by a validated job description. It produces stills, video, raw-volume images and AR files. The product works with it switched off. Anything it writes is compared vertex-by-vertex with the approved mesh.

**Why.** Blender adds presentation quality, not accuracy. Each extra conversion can rescale, rename or mirror. Its organ shading does not survive export to the web format. Blender's own page warns that its MCP server runs generated code without guards.

**Changes the brief.** The brief asked for reconstruction "using Blender". Blender stays central to what the user sees and takes away, and leaves the path that produces measured geometry.

**Rejected.** A language model writing Blender scripts in production; Blender as a Python module inside the application process.

## 6. Local first; cloud is opt-in and never receives original images

**Decision.** Default level L0: nothing leaves the server. L1 (structured facts) and L2 (de-identified renders, never a head) are opt-in with a preview of the payload. L3 (original images) is not supported. Providers are on an allow-list. DeepSeek's hosted API is limited to public and synthetic data. Free tiers are blocked.

**Why.** Health data is a sensitive category in Colombia, the EU and elsewhere; in Colombia the household exemption ends when data is supplied to a third party. DeepSeek's policy places data in China and says not to send sensitive data. A rendered head re-identifies its owner. Structured facts carry most of the value.

**Rejected.** Sending de-identified slices to a vision model for triage or quality control by default.

## 7. TotalSegmentator is the primary model, with independent second opinions

**Decision.** TotalSegmentator, pinned, open tasks only, usage statistics off. MOOSE 4.x as the independent comparison for CT, CADS `open` for extra structures, MRSegmentator and spine-specific tools for MRI. nnInteractive for correction, optional and off by default. No weights bundled; a manifest records each model's licence.

**Why.** Broadest open coverage, actively maintained. "Open" often covers only the code: several attractive models have non-commercial or key-gated weights.

**Open.** Whether the current release fits the 8 GiB card in split or streaming mode, and how good the second-opinion models are. Phase 1 measures both.

**Rejected.** VISTA3D automatic mode, SAT and VoxTell with many prompts (too much memory); SuPreM, SegVol and MedSAM2 (unclear licences or unmaintained); training our own large models.

## 8. A plain pipeline of file-in, file-out stages on PostgreSQL and a hashed store

**Decision.** Python stages that read and write content-addressed files. FastAPI, PostgreSQL, and a PostgreSQL-backed job queue with one GPU lane. Native services in the lab container; Docker Compose for other users.

**Why.** Fewest services on one small server; one database to back up; any stage can run elsewhere; resumability without a workflow engine. Uploads do not need a PACS.

**Rejected for now.** Orthanc as a required component (useful later for DICOM networking, as a separate service); Temporal and Prefect (more than one server needs); Docker with NVIDIA inside the unprivileged LXC (a history of breaking).

## 9. NiiVue for slices, three.js for the 3D model

**Decision.** NiiVue 1.x, pinned to an exact version, for slices and label outlines. three.js on WebGL2 for the model. A small bridge of our own. OHIF later, as an optional expert viewer.

**Why.** NiiVue already links a point on the 3D render to the slices and reports label names. three.js gives control over the patient experience. Both work in patient millimetres.

**To verify.** NiiVue 1.0 was a release candidate on the research date. Performance on a mid-range phone with 100 labels is unmeasured. The slice engine sits behind an interface so Cornerstone3D can replace it.

**Rejected.** Building on OHIF for the patient view (too complex for patients; picking a mesh is undocumented); pixel streaming (each viewer would hold the only GPU).

## 10. A dedicated lab container on Uranio; CT 611 is a sandbox only

**Decision.** A new unprivileged LXC container with the shared GPU holds the pipeline and its own copy of Blender. The existing Blender container is used only for early experiments with public data. No real patient study on the lab host until its memory is validated and de-identification is tested.

**Why.** The existing container lets agent-written code reach the Internet, which is wrong for patient studies. The host's memory configuration produced one bit error in about 50 minutes of stress and is recorded as unvalidated; a flipped bit can corrupt a mask without crashing anything.

**Rejected.** A VM with the GPU passed through (the other guests would lose the card); reusing CT 611 for production.

## 11. Not a medical device: a fixed list of excluded features

**Decision.** The tool is for education, discussion and research. Excluded: disease detection, normal/abnormal flags, surgical planning, implant sizing, cutting guides, treatment suggestions, urgency triage, and any claim of clinical accuracy. Measurements are properties of the model, approximate, and hidden by default in the patient view. A notice stays on screen.

**Why.** Regulation follows intended purpose, not price or licence. US policy treats general patient education, and display for patient consultation with a persistent notice, as non-device functions, and treats building 3D models to plan surgery as a device function. Education alongside planning did not spare comparable products from clearance.

**Needs review.** Colombia's decree includes software for investigating anatomical structure. A local opinion is required before a public release that invites patients.

## 12. X-ray input gives a 2D overlay, not a 3D model

**Decision.** A single radiograph is shown with a 2D anatomy overlay. A generic illustration may be offered in a separate, clearly marked layer. Two-view reconstruction of one bone is a late research item.

**Why.** A radiograph records total attenuation along each ray; infinitely many shapes cast the same image. Learned methods predict average anatomy and are weakest on the fracture or deformity the patient cares about. No validated open weights were found.

**Rejected.** General image-to-3D generators, which scored below 0.26 Dice on medical slices.

## 13. Build on 3DScan, or stay independent

**Status: open.** 3DScan is an Apache-2.0, self-hosted project with DICOM upload, TotalSegmentator, nnInteractive correction, volume rendering and an MCP server. It shares much of this project's back-end plan and is moving fast. It presents itself as a radiology research workbench and documents no patient view, no fidelity report and no Blender.

**Recommendation.** Install it in Phase 1 and run one study through it before writing a back end. Then choose: build on it, contribute the verification layer to it, or only borrow ideas. Its youth (no adoption yet, one author) argues against depending on it; its licence makes borrowing easy.

## 14. Project licence

**Status: proposed.** Apache-2.0 for the core. The Blender templates as a separate component under GPL-3.0-or-later, invoked as a subprocess.

**Why.** Apache-2.0 matches the main dependencies and keeps options open. Scripts that import Blender's Python interface should be assumed to need a GPL-compatible licence.

**Consequences.** No code may be copied from MedVault (AGPL), Bioxel Nodes or MedBlend (GPL) into the core. Optional non-commercial models stay downloads, never bundled.

**Owner's question.** Will commercial use ever be wanted? If so, nnInteractive and several TotalSegmentator tasks need replacing or licensing, and the share-alike terms of CADS `open` weights matter.

## 15. Project name

**Status: proposed.** Reconsider "open3DviewDoctor" before any public release.

**Why.** "Doctor" in the name pulls towards a medical purpose, while the positioning in decision 11 depends on the opposite. Regulators weigh names, screenshots and marketing together with disclaimers. A name about seeing or understanding one's own scan fits the purpose better.

This is the owner's choice. Nothing in the architecture depends on it.

## 16. No third-party LLM gateway in the first version

**Decision.** A thin adapter of our own for the Anthropic format and the OpenAI-compatible format.

**Why.** The most widely used self-hosted gateway shipped two compromised releases in March 2026 and had serious vulnerabilities afterwards. Two formats cover every provider in scope. If a gateway is adopted later, it is pinned by hash, bound to localhost and has payload logging disabled.

## 17. The host's memory does not gate the work; the owner's studies may be used in the lab

**Decided by the owner on 2026-12-26.** Supersedes the memory gate in decision 10 and in [infrastructure.md](infrastructure.md).

**Decision.** Work on Uranio proceeds without waiting for the memory configuration to be validated. The owner's own imaging studies may be copied to the lab container and used for experiments.

**Why.** The node and the data are the owner's, and so is the risk.

**What stays.** The cheap protections cost nothing and remain: a content hash on every artefact, checked on read; measurements that matter are repeated; the lab user cannot reach the private network. The owner's studies stay inside the lab container and this Mac, and are not sent to any external service.

**What this does not cover.** Other people's studies. Those still need de-identification and the deny-by-default egress policy first.

## 18. Apache-2.0 core, GPL studio; every default must be usable commercially

**Decided on 2026-12-26**, delegated by the owner. Closes decision 14.

**Decision.** The core is Apache-2.0; the [LICENSE](../LICENSE) file is in place. The Blender templates will be a separate component under GPL-3.0-or-later, run as a subprocess. Commercial use is kept possible: every model and library in the default installation must allow it. Models with non-commercial weights are optional downloads, off by default, and never bundled.

**Why.** Deciding against commercial use now would be cheap today and expensive to undo. Keeping it open costs only discipline about defaults, which the licence manifest already enforces.

**Consequences.** nnInteractive stays optional. TotalSegmentator's key-gated tasks are not used by default. CADS is used with its `open` weights only.

## 19. The project will be renamed

**Decided by the owner on 2026-12-26.** Closes decision 15 in principle.

**Decision.** "open3DviewDoctor" is a working name. A replacement is being chosen from a researched shortlist; the criteria are no "doctor", "med" or "diagnos", easy in Spanish and English, and free on GitHub, PyPI and npm.

**Until then.** Documents and the lab container keep the working name. Renaming the repository, the container's hostname and the text is one mechanical pass.

## 20. Code starts now; phases 1 and 2 run together

**Decided by the owner on 2026-12-26.** Supersedes the "no code yet" condition of the initial brief and the order in [roadmap.md](roadmap.md) that put all of Phase 1 before Phase 2.

**Decision.** The command-line pipeline of Phase 2 is written now, alongside the Phase 1 measurements. The owner's own studies and public datasets are the test material. Sub-agents write and test separate stages against shared contracts in `src/trasluz/core/`.

**The package is called `trasluz` for now.** That is the recommended name from [research/06-naming.md](research/06-naming.md), used so that the code does not carry "doctor" in its imports. The owner has not confirmed it. The repository, the lab container and the documents keep the working name until the owner chooses; changing the package name is one mechanical pass.

**Testing the language-model layer without a provider key.** For now a sub-agent of the development session plays the provider: the pipeline writes the request to a file and reads the answer from a file. It receives level L1 content only (structured facts from the fidelity report). The checker and the template fallback are the same ones a real provider will meet.

**What does not change.** The seven rules in [CLAUDE.md](../CLAUDE.md). In particular, no expected value in a test is invented: it is computed from a phantom's definition or measured and labelled as measured.

## 21. A structure cut off by the scan is shown as partial, not hidden

**Decided on 2026-12-26**, after the first complete run on a real study. Changes one rule in [accuracy-and-verification.md](accuracy-and-verification.md): "a structure cut off by the scan is not reliable and not shown".

**What happened.** A routine regional MRI went through the pipeline. The rule hid more than half of the structures found, among them the ones the scan was centred on. Every regional scan ends somewhere, and long structures such as the spine, the aorta and the long muscles always continue past the end. The rule hid exactly what such a study is about.

*Note of 2026-12-26: this paragraph first described the study in detail. The detail was removed, because facts about a private study do not belong in this repository ([CLAUDE.md](../CLAUDE.md), rule 1). The decision is unchanged.*

**Decision.** A structure that touches the scan's edge is shown, ends in a flat cut where the images end, and has the state "check with care" with the reason "continues beyond the scan". Its volume is reported as "volume within the scan", never as the volume of the organ. It is hidden only when a hard gate fails.

**Why this is still honest.** The danger the old rule guarded against was truncated anatomy shown as whole. A flat cut, a state and a sentence say plainly that it is not whole. Hiding it said nothing, and removed real measured surface from the model.

**Consequences.** The report keeps `touches_scan_edge` per structure. Exports mark such a structure as partial. Measurements that need the whole structure (total volume, length) are not offered for it.

## 22. The first viewer has no build step

**Decided on 2026-12-26.** Narrows the "TypeScript, React" row of [architecture.md](architecture.md) for the prototype only.

**Decision.** The first viewer is plain ES modules served as static files by the pipeline's own command, with three.js and NiiVue copied into the repository at pinned versions. No bundler, no Node.js, no content delivery network.

**Why.** Neither the development machine nor the lab has Node.js, and the product must open with no network. A viewer that is a folder of files is also the easiest thing to self-host and to audit. The linked-view idea, the two modes and the design tokens can all be tested this way.

**When it is revisited.** When the viewer needs a component framework to stay maintainable, or when the bundle size on phones requires tree-shaking. The bridge between the 3D scene and the slices stays behind a small interface, so the move does not touch the pipeline.

## 23. Voxels of an excluded class stay part of the organ they lie in

**Decided on 2026-12-26.** Refines how rule 4 of [CLAUDE.md](../CLAUDE.md) is applied in the segmentation stage.

**What happened.** Some segmentation models have classes that name a disease or an abnormality inside an organ. The first implementation deleted those classes from the label map. Deleting the voxels left a hole in the organ's surface, and a hole of that shape hints at exactly what the product must not show.

**Decision.** A class on the excluded list that lies inside a named organ is folded into that organ before anything else reads the label map. The mapping is a fixed table in `src/trasluz/segment/resources/structure_names.json` (`merge_into`). The class never appears in the structure table, the report, the model or any text. An excluded class with no parent organ in the table is removed, as before.

**Why this is still honest.** The model draws the organ's outline as the images show it. It makes no statement about what the tissue inside is, which is the position the product takes everywhere else.

**Consequences.** The segmentation record lists which classes were folded, by the model's class name, in `classes_merged_into_their_organ`. That record is technical provenance and is not shown to a user. An organ's reported volume includes the folded voxels; volumes are not compared with reference ranges in anything a user sees.

## 24. For scanner DICOM, left and right rest on the scanner's record

**Decided on 2026-12-27**, after the mirror measurement recorded in [accuracy-and-verification.md](accuracy-and-verification.md) ("Gate 2 as built") and finding 2 of the [code audit](audits/2026-12-26-code-and-security.md).

**What was found.** On a mirrored scan the segmentation model exchanges its left and right labels, so the checks that compare labels with positions pass. The shape of a whole heart is the only measured check that exposes a mirrored source. Most regional scans contain no whole heart.

**Decision.**

- For DICOM images that come straight from a scanner (image type `ORIGINAL`), left and right are taken from the scanner's own orientation record. Structure states are not lowered for this reason. The report carries the limit `sides_from_scanner_record`, and the limit travels with every export.
- For anything else — a series marked `DERIVED`, a secondary capture, NIfTI and other formats without a scanner record — the sides are unconfirmed: the limit is `sides_unconfirmed` and every sided structure asks for care, unless a whole heart was present and its check passed.
- Nothing is ever flipped automatically. People whose organs are mirrored exist.

**Why.** Lowering every sided structure of every DICOM study would make the state useless: it would say "check with care" always, and so say nothing. The scanner's record is the same evidence a radiology viewer relies on.

*Note of 2026-12-27, as built:* the limit `sides_from_scanner_record` is left out when a whole heart passed its check, because its wording says that nothing in the images can confirm the sides. Images typed `ORIGINAL\\SECONDARY`, and images that state no type, count as not straight from a scanner.

**Known residual risk.** A DICOM file whose orientation was changed before it arrived, by a faulty converter or anonymiser that left the image type untouched, cannot be told from scanner output. The product says where its left and right come from; it does not claim to have verified them.

## 25. No Blender MCP server in the product; the studio is driven by typed tools

**Decided on 2026-12-27**, from [research/08-blender-studio.md](research/08-blender-studio.md). Applies rule 5 of [CLAUDE.md](../CLAUDE.md) to the servers that let a language model drive Blender.

**Decision.**

- No MCP server that executes free-form Python in Blender runs in the product, or on any machine that holds a private study.
- A language model reaches the studio only through typed tools in `src/trasluz/tools/` that fill in a job description. `studio/validate_job.py` checks the job before it is queued, and the template checks it again.
- A developer may use the official Blender server as an aid when writing a template: in a sandbox without network, with phantoms or public data only. What comes out is an idea; the template is then written, reviewed and tested as ordinary code.
- Every template proves after its last render that no vertex moved, and a job without that proof has no usable pictures.
- Pictures use the "Standard" view transform, so that a colour in the picture is the colour in the design tokens.
- GLB and print files are written by the pipeline, never re-exported from Blender.

**Why.** `bpy` can move any vertex and write any file, so with free-form code no statement about a picture would hold; the same request would not give the same picture twice; and a reviewer can approve a template once, but nobody can approve code that is new each time. The measurements behind the last two points are in the report: Blender's GLB re-export changed the vertex count, its STL export merged structures, and the other view transforms shifted palette colours by up to 43 of 255.

**Rejected.** A community server that runs any Python, downloads assets and reports usage by default.

## 26. Which study-level warnings lower a structure's state

**Decided on 2026-12-27**, after finding 1 of the [code audit](audits/2026-12-26-code-and-security.md): a warning about the whole study lowered nothing, so a check could suspect a left/right error while every structure still read "consistent".

**Decision.**

- A study-level warning of gate 2 (orientation) lowers every structure that has a side, and the structures the check compares.
- A study-level warning of gate 1 (geometry and source) lowers every structure. This covers images that are not the scanner's originals, lossy compression, a stack chosen by hand against the rules, an unconfirmed scale and a second reader that disagrees.
- One exception: gaps between slices (`slices_contiguous`). They are a property of the scan, and tier B, "measured, with gaps filled in", already states them.
- A hard gate that fails still stops the study.

**Why the exception.** Routine 2D MRI always has slices further apart than they are thick. If that alone lowered the state, every such study would read "check with care" on every structure, and the state would no longer separate the structures that passed their checks from those that did not. The tier says how much was measured; the state says whether the checks agreed.

**Rejected.** Lowering nothing (the state before the audit). Lowering everything for any warning (tried on 2026-12-27: a routine thick-slice study came out with all structures in the same state).

## 27. One self-hosted service: web page, automatic pipeline and Blender in the same environment

**Decided by the owner on 2026-12-27.**

**Decision.** The product is one service that runs inside a single container or virtual machine, with the segmentation environment and Blender installed beside it. A person opens the web page, uploads a study, optionally enters a provider and an API key, and the service does the rest: reading, checking, segmentation, surfaces, pictures, report, and a chat about the result. Nothing has to be run by hand and nothing runs on the person's own computer except the browser.

**What does not change.** The pipeline completes with no language model configured. A development machine is used for editing and quick tests only.

**Consequences.** A job queue with one worker, an upload path with limits, a login, and a settings page for the key (`src/trasluz/app/`, see [app.md](app.md) when written). The command line stays as the way to run single stages.

## 28. The AI agent may model in Blender; scripts decide what counts as measured

**Decided by the owner on 2026-12-27.** Supersedes the sentence "language models never produce geometry" in decision 1, the limit of decision 5 to fixed templates, and the first two points of decision 25, for the modelling workspace described here. Rule 4 (nothing names or hints at disease) is untouched.

**The owner's direction.** The agent inside the service is given tools, scripts, skills and prompts so that it can do 3D modelling in Blender with its own capabilities. Its work is audited: by itself, by a second independent agent, and by scripts that compare the model with the images.

**Decision.**

- The agent works on a copy of the model in a sandboxed Blender workspace inside the service. It may run the project's modelling scripts and write its own.
- What it produces is a **candidate**. A candidate is never shown as it comes.
- **Scripts, not a language model, decide what a candidate is.** Deterministic checks compare every structure of the candidate with the label map and the images. A structure that stays within the measured tolerance keeps its tier. A structure, or a part of one, that the scan does not confirm is either rejected or shown as **modelled by the AI**, with its own tier (C "estimated" or D "illustration"), its own visible mark and its own sentence. It is never presented as measured.
- **A language model can lower trust and never raise it.** The agent's own audit and the independent auditor may reject a candidate, ask for a correction or lower a state. Only the scripts can accept.
- **Measurements never come from a candidate.** Volumes, sides and every number in the report come from the label map on the scan's grid, as before. The candidate changes what is drawn, not what is stated.
- The measured model is always kept, and a person can switch between it and the agent's version.
- The sandbox has no network and no access to the original study files. The provider receives what the tools return; pictures of a person's study go to a provider only if the person switches that on.

**Why this shape.** A language model that models freely will produce anatomy that looks right and is not the person's. A model that looks more detailed than the scan is the main way this product could mislead. The owner's direction is met by letting the agent model, and the product's claim is kept by never letting the agent be the judge of its own work.

**What is to be measured before it is switched on by default.** On public scans with a thin-slice reference: whether the agent's version is closer to the truth than the pipeline's, structure by structure, and how often the checks catch a candidate that is worse.

## 29. The fixed wording is reviewed once, not per study; a text written by a language model still needs a person

**Decided on 2026-12-27**, after a trial chat in which the main use of the product, "explain what I am seeing", could not be answered: the fixed text for a patient waited for an approval, while the agent could put nearly the same content together from the report without one. Supersedes the rule, stated in `src/trasluz/tools/README.md` and `docs/architecture.md`, that a person approves every text shown to a patient.

**Decision.**

- **Text built only from the fixed phrase set needs no approval per study**, for a patient or a clinician. The same report always gives the same text, so what needs review is the phrase set, once, and again when it changes.
- **Until that review has happened, every such text carries one fixed line** saying that its wording is a draft that awaits clinical review. The line is switched off by one entry in the phrase file (`_reviewed` in `src/trasluz/tools/resources/phrases.json`), which names the date and the record of the review. It is not a setting of the application.
- **Text written by a language model for the explanation still needs a person's approval**, for one report, one audience and one language. Until then it is not shown to a reader, quoted or summed up.
- **In an installation with one user, the person who is logged in is the person in charge.** They approve in the page, beside the text. A message in the chat approves nothing, because the language model reads the chat and could be led to report an approval that nobody gave.

**Why.** An approval that is asked for on every study, of a text whose wording never changes, is clicked without reading. It protects nobody and hides the approval that matters. The draft line is honest about what is missing and does not depend on somebody remembering.

**What this does not settle.** The review of the phrase set by a clinician, a lawyer and a native medical translator is still to be done, in both languages. The chat itself is a language model's writing too: it is limited by the comparison with the tool results described in [agent.md](agent.md#the-check-on-the-models-words), not by an approval.

**Rejected.** Keeping the approval per study (the state before). Dropping the notice as well: then nothing would tell a reader that no clinician has read the wording.

## 30. The agent as modeller is an option a person switches on, not a way to a more accurate model

**Decided on 2026-12-27**, after the measurement that [decision 28](#28-the-ai-agent-may-model-in-blender-scripts-decide-what-counts-as-measured) asked for. The figures are in [research/10-agent-as-modeller.md](research/10-agent-as-modeller.md): public data, simulated thick slices with perfect outlines, ten held-out patients, in the lab container.

**What was measured.**

- The agent's version is practically as close to the truth as the pipeline's: mean surface error 0.341 mm for the agent's version against 0.352 mm for the pipeline's, and 0.349 mm when only the agent's parts that pass as measured are used.
- The gain there is comes from one choice, how far to fill between slices, made by hiding every second slice and predicting it. A fixed program makes that choice as well as a language model does.
- The checks hold the line they were built for: no lump or dent of 1.5 pixels or more passed as measured in 720 tries. One of 1 pixel can pass. The checks measure what the slices support, not what is closer to the truth.

**Decision.**

- **The modeller is off unless a person switches it on for a study.** It is not presented as a way to a more accurate model, because it was not measured to be one.
- **What it is offered for:** joining pieces of one structure, a tube or a continuation drawn on request, and cleaner surfaces. Each such part is marked as modelled by the AI, with tier C or D, as decision 28 says. The measured model stays the one that is shown first.
- **The hold-out choice of the fill between slices goes into the pipeline** (`prepare`), where it needs no agent, no provider and no Blender. It is adopted only if it repeats on the public sets when run there.
- **Parts of 1 pixel or less that differ from the pipeline's surface count as measured, as the rules stand.** That is within what an outline on a slice is known to. It is stated in [modeller.md](modeller.md) and not hidden.

**What this does not settle.** Real thick slices with a real segmentation, where the outlines themselves are wrong, were not part of the measurement. Whether the independent auditor adds anything has not been shown. System calls inside the sandbox are not filtered.

**Rejected.** Switching the modeller on by default: it would add a provider, a cost and a way to be wrong for no measured gain. Removing it: the owner asked for it, it is contained, and joining pieces and marked estimates are things the pipeline does not do.

**As built, 2026-12-27.** The hold-out choice is the default in `prepare` (figures and method in [accuracy-and-verification.md](accuracy-and-verification.md), "Thick slices as built"). On three public sets with simulated thick slices and perfect outlines the mean surface error fell (0.334 to 0.324 mm, 0.405 to 0.383 mm, 0.291 to 0.287 mm) and fell in 26 of 28 patients. It was adopted knowing what got worse: the worst point rose by about 0.1 mm in each set, and the 95th percentile of ribs rose from 0.88 to 0.94 mm. Narrow structures still lose volume as before. `choose_reach=False` restores the old behaviour. Report 10 compared the agent with the pipeline as it was before this change, so the agent now faces a slightly stronger pipeline than the one it was measured against.

**Corrected the same day.** A full run showed what the comparison with the thin scans could not: a small structure that was given a longer fill failed gate 5, which compares the surface with the measured outlines, and would no longer have been shown. The longer fill is therefore kept only for a structure whose surface passes gate 5; otherwise the run repeats the fill for it with the usual reach and records `other_reach_not_accepted`. Gate 5 has the last word, not the hold-out test.

**Measured again, 2026-12-27**, against the pipeline with the hold-out choice (same ten held-out patients, 121 structures, the fixed program playing the agent; dated note in [research/10-agent-as-modeller.md](research/10-agent-as-modeller.md)): pipeline 0.342 mm mean surface error, agent's version 0.338 mm, and 0.342 mm when only the agent's parts that pass as measured are used. The agent now adds about 1 % in the mean and nothing where only measured parts count. The decision stands.


## 31. An experimental phase: the tool first, the lab as proving ground, every run kept

**Decided 2026-12-27 by the owner.**

- **The phase.** The tool is private and experimental. Work goes into the tool itself: the code, the AI agents and what they can do, the accuracy of the reconstructions. Basic security and the privacy of patient data stay as they are. The larger security reviews, licence questions and long documents wait until a public release is considered. The rules at the top of [CLAUDE.md](../CLAUDE.md) are the basic safeguards and are unchanged.
- **Where work is proven.** The lab container is the laboratory: the self-hosted workflow runs there, AI agents are tried there, and results must be visible in the application instance there. Any developer machine may be used for writing code, local tests and experiments when that is faster.
- **Two kinds of user.** The application asks whether a person looks at their own exams or is a medical professional, and adapts: a professional manages several patients. It is a way of working, not an access level.
- **Every processing run is kept.** A study can be processed many times, by different builds of the tool and with different AI agents and combinations of them. Earlier runs stay available. Each run says how it was made, and two runs can be compared. Comparing agents on the same study is a goal in itself. The comparison is made by scripts (rule 3): no model judges another model's result.
- **Names.** Studies carry a description made by code from their headers and a name a person can give them.

**What this changes.** In [roadmap.md](roadmap.md), "What happens next" of the same day listed the audit items, de-identification and the wording review as items 3 to 5; they now wait for the release decision, except that de-identification is still required before any study that is not the owner's enters the lab (decision 17). The order of work is in [status.md](status.md). In [app.md](app.md), running a study again deleted the earlier run; that is replaced.

**Rejected.** Dropping the safeguards for the phase: a private tool still holds health data, and habits formed now are the ones a release would inherit.

## 32. The fidelity state is not drawn over the model by default

**Decided 2026-12-27, after the owner saw real studies in the viewer.**

Until now every structure that was "check with care" or partial carried a dashed outline and stripes on the model itself, on the principle that a state must be impossible to overlook. On real thick-slice studies most structures are in that state, so the whole model was covered in marks and looked broken; the owner called it ugly and took the dashes for a fault.

- The state of each structure stays in the list, in the detail panel, in a count over the model and beside the pointer. A switch, off at opening and not remembered, brings the explicit marks back on the model.
- A part modelled by an AI and an illustration are the exception: they look different on the model at all times, whatever the switch says (decision 28, rule 3).
- The light is computed from surface directions averaged over a few millimetres, so the shading is smoother than the mesh. The geometry, the silhouettes and the lines on the slices are not changed, and the marks switch turns the averaging off. A model must not look more finely measured than it is by geometry; shading alone was judged acceptable because the slices beside it show the real outline. This is to be looked at again when the surfaces themselves are smooth.

Details in [design.md](design.md).

## 33. Skills come in layers, and the agent first identifies the study

2026-12-27. The owner asked for skills that are "very segmented and specialized": one for radiographs and one for arms, one for the spine, one for modelling, some that always apply and others that belong to one part of the body; and for an agent whose first step is to find out what kind of image it has.

Until now there was one skill for each pair of scan and region (`mr-spine`, `ct-chest`), chosen by rules alone. Now:

- **Layers.** Always (`core-rules`, `identify-study`), kind of image (`kind-ct`, `kind-mr`, `kind-xray`), part of the body (`part-spine`, `part-upper-limb` and one for each other part), the pair of kind and part, the reader, the work, and the work on one part (`model-spine`, `model-brain`, `model-limb`). A radiograph of an arm gets the skill for radiographs and the skill for arms. Where two layers disagree, the later and more particular one holds, under the core rules and under every "Never say".
- **Identification first.** `get_skills` answers with what the study is: the kinds of image, the parts of the body, and the source of each part (labelled structures, the scanner's code, a person, or the agent).
- **The agent may say what it sees, where nothing else does.** `part_seen` counts only while no other source names a part, and it chooses instructions only. This relaxes the earlier rule that no language model takes part in choosing skills. It does not touch rule 3: a part named by the agent is never shown as a fact, and no side, level, measurement or finding follows from it. The product stays safe with an agent that ignores every skill ([skills.md](skills.md)).

The texts of the first new skills were written with this change; the pair skills were then split into kind, part and pair, and every part got its skill. [skills.md](skills.md) lists what exists.


## 34. Anatomy the images do not show may be added, as inferred

**Decided 2026-12-27**, on the owner's wish that the agents make biologically, anatomically and physically informed assumptions about what the scans do not fully capture, as long as they stay clearly distinguishable.

Until now everything inside the scan that lay further than 1.5 pixels from the outlines was rejected. A process that thick slices and the segmentation miss could therefore not be shown at all, not even as an estimate.

**Decision.** There is a further kind of part, `inferred`: anatomy inside the scanned volume that the images do not show well enough to confirm, added from a stated basis.

- **It is never measured.** Tier D, state `check_with_care`, marked as made by the AI, an object of its own that is never merged into a measured or modelled surface. It lies in the file of the illustrations and not in the model. Sizes, counts and sides in the report never come from it. Nothing raises it to another kind, neither a second series nor an auditor. Rule 3 of [CLAUDE.md](../CLAUDE.md) stands unchanged.
- **What it rests on is always recorded** and is part of its sentence: a fitted reference shape, the mirror image of the same structure, the next vertebra, or nothing (`drawn`). Whatever a script of the agent made counts as drawn.
- **Scripts decide whether it is shown.** It must be attached to its own structure, keep out of every other one, stay within a size that depends on its basis, not look like its surroundings on the slices that cut it nor in another registered series, and agree with the other bases that can be asked. A part that fails is rejected with the reasons and the numbers.
- **Only on request.** It is kept only with `keep_modelled`, like every estimate.
- **The auditor** sees basis, residual, agreement and the comparison with the images, and can only take away.

**Why the bases have to agree.** Where a whole process is missing, the images and the other bases tell right from wrong parts equally well. At the small pieces that a real segmentation misses, the images are close to chance and only the other bases help. Agreement between shapes of vertebrae is plausibility and not evidence from the scan, which is one more reason for tier D.

**What was measured** on five public scans that had no part in setting the limits ([figures](modeller.md#inferred-parts)): where one process had been taken away, 105 parts shown were mostly right and 8 mostly wrong, and none of 2,133 deliberately wrong parts was shown. With the outlines of the real segmentation the limits let very little through, 5 mostly right parts and 4 mostly wrong ones of 403 offered. Whether they should be looser is open: the [table](../experiments/agent-modeller/README.md#other-rules-for-inferred-parts) shows the price of each choice.

**What this does not settle.** A part can be plausible and still not be this person's: an unusual vertebra is exactly what every basis would get wrong. The checks cannot see that. Whether people read "inferred" as intended has not been tested. There is a reference shape for the lower back only.

**Rejected.** Widening the limit for `modelled`: such a part would no longer mean "no slice contradicts it". Adding the missing piece to the surface of the vertebra: nobody could tell afterwards which half was seen. Letting a drawn part in on the images' word alone wherever another basis can be asked.

## 35. A surface filled from a reference shape may be judged by hidden slices

**Decided 2026-12-27** by the lead, on measurements.

`fit_reference` fills the gaps between thick slices with what a fitted reference shape says about them. It leaves the slices alone, and yet the table of limits refused most of its results with well-drawn outlines: the limits between slices ask whether a surface lies outside both neighbouring outlines, and a true bulge does.

**What changes** (rules version 4). Such a surface, if the table rejects it, is judged again. If only library operations made it and its way of filling comes at least as close to hidden slices as the pipeline's, the limits between the slices give way to one: nowhere further from the measured surface than half an interval or 2 pixels, the larger. It is then shown as `modelled`, tier C, with the reason `filled_from_reference`.

| Held-out runs, default settings | Vertebrae | Closer to the truth than the pipeline's | Shown by the table alone (of these, worse) | Shown by version 4 (of these, worse) | Worse by more than 0.05 mm | Median error of those shown, pipeline's → theirs |
| --- | --- | --- | --- | --- | --- | --- |
| Perfect outlines, slices 4.5 and 5.5 mm apart | 100 | 97 | 16 (0) | 99 (3) | 0 | 0.41 → 0.34 mm |
| Segmentation's outlines, simulated 4.5 mm stack | 25 | 23 | 4 (1) | 23 (2) | 0 | 0.72 → 0.69 mm |
| Segmentation's outlines, real T2 series | 25 | 23 | 18 (2) | 21 (2) | 0 | 0.79 → 0.76 mm |
| Segmentation's outlines, real T1 series | 25 | 21 | 22 (4) | 22 (4) | 0 | 0.78 → 0.78 mm |

Five public scans (SPIDER) that had no part in the choice, on an AMD Ryzen 5 5500, table of limits version 4. The condition set beforehand was, with real outlines, at most one in ten worse by more than 0.05 mm and a median error not above the pipeline's. It is met.

**The gain is small.** With real outlines it is a median of 0.02 mm, and on the T1 series nothing extra is shown with the default settings. The error there comes mostly from the outlines, which this operation leaves alone.

**The risk.** The test at hidden slices is weak: it judges gaps twice as wide as the real ones and so favours a reference shape. With the full correction it preferred the reference in 60 of 60 fits on the development scans, and 27 were better. The ceiling does most of the work. An unusual vertebra is filled like a usual one between its slices, by up to that ceiling, and no check sees it.

**What stays refused.** Anything that departs on the slices or past the last ones, touches another structure, or loses or adds a piece; every surface in whose making a script had a part; every surface for which no slices were hidden. Nothing becomes easier to call measured. The limits for inferred parts are those of decision 34.

**Rejected.** Wider limits for every surface: a lump drawn by a script between two slices would come in with them. Hidden slices alone, without a ceiling. Details in [modeller.md](modeller.md#a-surface-filled-from-a-reference-shape).

## 36. Free cuts and colour edits belong to the display

**2026-12-28.** Keep system colours as the application default. Allow explicit, labelled palettes for inspecting levels and reversible overrides for measured structures. Preserve the independent marks of modelling, illustration and fidelity. In GOLD 02, preserve the colours of the paired outlines and suspend material overrides while the change map is visible.

A freely rotated mesh cut cannot justify displaying a nearby acquired image on it. Show the opening alone until a separately verified sampling path exists. Keep the image pane available for comparison. Desktop review of a sealed GOLD edition uses a fresh companion built from its verified display payload. Rebuilding the sealed page in place would invalidate the release. See the [viewer guide](guide/viewer.md).

## 37. Give the model the initial workspace in simple view

**2026-12-28.** In a completed exam on desktop, start simple view with the model and open the source images alongside it in full view. Keep review status and a direct way to open the source images visible. Selection opens details. Reuse the same scene when panels move so that a cut or camera change survives. The [synthetic comparison](research/18-visor-escritorio.md) records the space recovered and the cost of opening all panels.

## 38. Separate a public GOLD display from patient studies

**2026-12-28.** Offer the latest approved display in both home views. The installation stores only a verified release asset, its descriptor and, after deletion, an opt-out marker. Opening the demo can check the project's release descriptor. It never scans local study folders for candidates. This keeps private exams, local edits and experimental work outside the publication path.

Release selection follows explicit review, publication permission and the checks in the [demo procedure](../experiments/spine-lab/demo/README.md). A newer experimental reconstruction can score worse in individual views. Date alone cannot establish greater accuracy.

## 39. Select saved 3D representations within an exam

**2026-12-28.** Show completed runs and checked AI versions in the workspace. Offer private Blender pairs only through an exam-bound catalog with a verified source volume. A browser preview uses the corresponding surfaces. Downloading a saved scene returns the checked original, which can include private images. Changing a recipe in the Blender export dialog still styles measured surfaces. A different reconstruction requires its own run. Keep experimental variants and illustrative guides distinct from the measured run and the public demo.

## 40. Version modelling recipes and the GOLD Standard separately

**2026-12-28.** A [model](guide/model.md#models-and-gold-editions) is a reusable recipe. A run produces a reconstruction for one exam. The [GOLD Standard](../experiments/spine-lab/gold/README.md#continue-the-reference) is the best reference we can build for that exam through manual Blender work, AI assistance and repeated review. Each numbered edition continues the last accepted one and preserves its parent.

Keep the reference edition fixed while comparing recipe outputs with it and the source images. If the comparison reveals a possible error in GOLD, review the correction separately. This preserves the meaning of earlier comparisons while allowing the reference to improve.
