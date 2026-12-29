# Architecture and technical direction

[Task index](guide/index.md) · [Implemented components](guide/code.md) · [Current capabilities](status.md)

This design includes proposed services, storage and exports. For a working installation use the [app setup](app.md#start-it).

How a study travels from an uploaded file to a verified model in a browser, which component owns each step, and what was chosen for each layer.

Every choice here comes from the research in [research/](research/) and is recorded with its reasons in [decisions.md](decisions.md). Code started on 2026-12-26 ([decision 20](decisions.md)); figures are published ones unless a page says they were measured. Phase 1 of the [roadmap](roadmap.md) tests the choices marked "to verify".

## The pipeline

```mermaid
flowchart TD
    U[Upload: folder, ZIP, ISO, NIfTI] --> I[1 Ingest and de-identify]
    I --> T[2 Triage: pick series, set best tier]
    T --> G1{Gate 1: geometry}
    G1 -->|fail| R[Refuse: show 2D images and the reason]
    G1 --> P[3 Prepare: convert, resample, register series]
    P --> S[4 Segment: local models, one GPU job at a time]
    S --> G2{Gates 2-4: orientation, anatomical rules, second model}
    G2 -->|orientation conflict| H[Stop and ask a human]
    G2 --> L[(Canonical result: label map + structure table)]
    L --> M[5 Mesh: reference mesh, then display meshes]
    M --> G5{Gate 5: mesh round trip}
    G5 --> X[6 Export: GLB, USDZ, 3MF, DICOM-SEG]
    X --> B[7 Blender studio: stills, video, volume images]
    B --> G6{Gate 6: geometry lock}
    X --> G7[Gate 7: contour overlay and human sign-off]
    G6 --> G7
    G7 --> V[8 Viewer: linked 3D and slices, two modes]
    L --> F[Fidelity report]
    G5 --> F
    G7 --> F
    F --> V
    F --> E[9 Explain: text from structured facts only]
    E --> V
```

| # | Stage | In → out | Done by | Notes |
| --- | --- | --- | --- | --- |
| 1 | Ingest and de-identify | Upload → hashed originals, cleaned working copy | Deterministic code | DICOM found by content, not by extension. Nothing from a disc is executed. Burned-in text is masked and previewed by a person |
| 2 | Triage | Series list → chosen series, best possible tier | Rules on DICOM headers. A language model may suggest when descriptions are ambiguous; the user confirms | Localizers, screenshots, dose reports and reformats are rejected. The choice and its reason are shown |
| 3 | Prepare | Chosen series → volume on a known grid | Deterministic code | Two independent readers convert the series; if their geometry disagrees, the job stops. Several MRI series are registered to each other, rigidly for bone |
| 4 | Segment | Volume → label map | Local specialist models | One GPU job at a time, each in its own process. On out-of-memory: split or streaming mode, then a region subset, then CPU. The fast low-resolution mode is last and its result is labelled a preview |
| 5 | Mesh | Label map → reference mesh → display meshes | Deterministic code | The unsmoothed reference mesh is kept. Smoothing is bounded in millimetres; decimation is driven by an error limit, not a triangle count |
| 6 | Export | Meshes → delivery formats | Deterministic code | Each structure stays a separate named object carrying its code, tier and status |
| 7 | Blender studio | Approved meshes + a validated job description → images, video, AR files | Blender as a subprocess, fixed templates | Optional. See [Blender's role](#blenders-role) |
| 8 | Viewer | Exports + fidelity report → linked views | Browser | See [The viewer](#the-viewer) |
| 9 | Explain | Fidelity report and measurements → plain-language text | Language model, or templates when none is configured | See [The language-model layer](#the-language-model-layer) |

The gates are specified in [accuracy-and-verification.md](accuracy-and-verification.md).

Every stage is an ordinary process that reads files and writes files, named by content hash. If the output for the same input, tool version and parameters already exists, the stage is skipped. That gives resumability without a workflow engine, and lets any stage run on another machine.

## What is stored

The voxel label map is the canonical result. Meshes, scenes and exports are derived from it and can always be rebuilt.

| Artefact | Format | Role |
| --- | --- | --- |
| Original files | As received, addressed by hash, in an encrypted area apart from derived files | Never modified |
| Volume | NIfTI plus a JSON record of the DICOM geometry and frame of reference | Working image |
| Label map | Integer NIfTI on the same grid | **Canonical.** All volumes and measurements are computed from it |
| Structure table | JSON: label → SNOMED CT code, clinical name, patient-friendly name, colour, model, tier, status | Structures are identified by name and code, never by integer. TotalSegmentator renumbers its classes between versions |
| Reference mesh | VTP, in DICOM patient coordinates and millimetres | The surface every other mesh is compared with |
| Fidelity report | JSON, also rendered for people | Tier, status and gate results per structure |
| Provenance record | JSON per artefact | Input hashes, tool and version, model weight hash, parameters, environment lock hash, GPU and driver, times, output hash |
| Exports | GLB, USDZ, 3MF, DICOM-SEG, renders | Rebuildable |

### One rule for coordinates and units

Mirroring the patient is the most dangerous silent failure in this pipeline, so the rule is fixed once:

- Internally, everything is in DICOM patient coordinates (x towards the patient's left, y towards the back, z towards the head), in millimetres.
- glTF is right-handed, in metres, with +Y up. The conversion is a rotation and a scale: (x, y, z) → (x, z, −y) / 1000. No mirror is involved, so a negative determinant anywhere in the chain is a bug and fails a test.
- "R" and "L" markers in every render are generated from the transform, never placed by hand.
- An asymmetric phantom goes through the whole export path on every commit.

## Segmentation models

Choices are made against one 8 GiB card. Details and sources: [research/01-segmentation-models.md](research/01-segmentation-models.md).

| Role | Choice | Why | To verify |
| --- | --- | --- | --- |
| Primary, CT and MRI | TotalSegmentator, version pinned, open tasks only, usage statistics switched off | Broadest open coverage (117 CT and 50 MR classes), maintained, writes DICOM-SEG | The current PyPI release needs 6–11 GB by default. Split or streaming mode must be measured on the lab card |
| Independent second opinion, CT | MOOSE 4.x | Trained on a separate cohort. Models trained on TotalSegmentator's data share its errors, so they do not count as a second opinion | Quality of its anatomy model |
| Extra structures, CT | CADS with its `open` weights | Heart chambers and others that TotalSegmentator puts behind a licence key | Accuracy of the open weights |
| Bone surfaces, CT | Refinement on the native grid, inside the mask | General models work at 1.5 mm. Published sub-millimetre bone accuracy comes from the native resolution | How much error it removes |
| Second opinion, MRI | MRSegmentator | Apache-2.0, separate training | Fit in 8 GiB |
| Spine MRI | TotalSpineSeg, SPINEPS | Vertebra level labelling is the main risk in spine | — |
| Brain MRI | FastSurfer; SynthSeg for other contrasts | Fits the card; SynthSeg runs on CPU | Separate environments |
| Chest X-ray | CXAS, as a 2D overlay | The honest output for a radiograph | — |
| Interactive correction | nnInteractive, optional, off by default | Best accuracy per click. Its weights are non-commercial | Memory while neighbours use the GPU |

Rules that follow from the licence findings:

- No weights are bundled. They are downloaded at installation, with the licence shown.
- A manifest records, per model: version, checksum, licence, and whether commercial use is allowed.
- Non-commercial models sit behind a switch that is off by default.
- The manifest is copied into every fidelity report.

Thick-slice MRI gets its own path: register the sagittal, coronal and axial series, segment each, and fuse the surfaces, giving each series more weight where its in-plane resolution is good. This uses more measurements instead of more prior. Population-trained super-resolution is excluded for anything showing pathology, because it replaces abnormal tissue with normal-looking tissue.

## Blender's role

Blender is the studio, not the reconstruction engine.

| Blender does | Blender does not |
| --- | --- |
| Stills and turntable video with good lighting, translucency and labels | Produce or alter the measured geometry |
| Ray-traced images of the raw CT volume through OpenVDB | Produce the default interactive model for the browser |
| Guided-tour animation for the patient view | Run code written by a language model in production |
| USDZ for AR on Apple devices | Hold the only copy of anything |

How it runs:

- **Version.** Blender 5.2 LTS, supported until July 2028. The Python interface changes between releases, so templates pin the exact version.
- **As a subprocess**, not as a Python module: failures are visible through the exit code, GPU memory is released when it ends, and the GPL-licensed code stays in its own process and its own component.
- **Fixed templates.** Each template is a reviewed script that reads a job description: which structures, colours, camera, cut plane, frame count. The description is validated against a schema. A language model may fill in the description. It never writes the script.
- **The Blender MCP server** is used by developers to design templates on public data. Blender's own page warns that it runs generated code without guards, so it is not part of production.
- **Isolation.** An unprivileged user, no network, read-only input, one writable output folder, time and memory limits.
- **Geometry lock.** If Blender writes a mesh, its vertices are compared with the approved mesh. Any movement rejects the output.

Subsurface scattering and other organ shading do not survive export to glTF, so the browser model uses simpler materials. The rich look belongs to rendered images and video.

Realism is opt-in. The default presentation is a plain "model" look with tier styling, because a photorealistic render raises perceived certainty without raising accuracy.

## The viewer

The central feature is linked views: select a structure in 3D and see it outlined on the source slices, and the reverse.

| Part | Choice | Why | Fallback |
| --- | --- | --- | --- |
| Slices and label outlines | NiiVue 1.x, exact version pinned | Slices, label names and a 3D-to-slice crosshair link come built in. Runs on phones | Cornerstone3D 5.x |
| 3D model | three.js on WebGL2 | Full control of picking, materials and the guided tour. WebGPU is not yet uniform across browsers | Babylon.js |
| Bridge between them | A small module of our own | Both sides work in patient millimetres, so the bridge is a coordinate conversion and two event handlers | — |
| Sharing and AR | `<model-viewer>` with GLB and USDZ | One element covers Android and Apple | Apple's `<model>` element |
| Full radiology viewer | OHIF, later and optional | Experts expect it. Not built by us | VolView |

All views share one point in patient millimetres. A click in 3D or on any slice sets it, and every series that has the coordinates of the model's series goes to its own nearest slice, or says that it does not cover the point. Where the slice of one view crosses another, it is drawn as a band as wide as the slice is thick, not as far as the slices lie apart (`web/js/slab.js`). When there are two versions of a model, both outlines can be drawn, and the server measures where the two surfaces are farthest apart (`trasluz.compare.places`): a distance between two versions, never an error against the body.

NiiVue 1.0 was still a release candidate on the research date, and its old repository is being archived in January 2027. The first prototype uses NiiVue alone to test accuracy; the bridge sits behind a small interface so the slice engine can be replaced.

### Two modes, one model

| | Clinician view | Patient view |
| --- | --- | --- |
| Opens with | Slices and 3D side by side | One body region, few structures |
| Navigation | Structure tree, three planes, window and level | A guided tour of four to six steps; search by everyday name |
| Numbers | Volumes, intensity statistics, distances, each with its method and uncertainty | Hidden by default |
| Source images | Outlines, opacity, any slice | "Where this came from": one outlined slice |
| Trust | Status and gate results per structure | One plain sentence per structure |
| Comparison | A previous study | A generic example, labelled as generic and never as "normal" |
| Takes away | DICOM-SEG, 3MF, measurements, provenance | A picture, a short video, a printable summary |

A mode is a way of presenting, not a permission. A patient can open the clinician view of their own study.

Delivery targets, to be tested on real devices: at most 400,000 visible triangles and 8 MB for the first download on a mid-range phone; a coarse whole-body model first, finer models per body system on demand; a preview volume of at most 256³ voxels.

Accessibility: colour is never the only signal; every drag has a button alternative; the structure list works with a keyboard and a screen reader.

## The language-model layer

A deterministic pipeline with an optional planner, not a free agent. The pipeline finishes with no language model configured.

### Who does what

| Task | Done by | Why |
| --- | --- | --- |
| DICOM parsing, geometry, orientation | Code | Exact and testable |
| De-identification | Code, with human preview | Must not depend on a model's judgement |
| Choosing the series | Rules; a model suggests on ambiguity | Headers usually suffice |
| Segmentation | Local specialist models | Voxel output |
| Meshing, measurements, scene building | Code | Reproducible. A language model never originates a number |
| Left and right | Code only | Language models perform at chance |
| Pass or fail of a check | Rules and metrics | Auditable |
| A second look at overlays | Optional vision model | May add a warning, never clear one |
| Plain-language explanation, translation | Language model, with template fallback | The best-supported use in the literature |
| Finding or naming disease | Nobody | Out of scope |

### What a provider may see

| Level | Content | Default |
| --- | --- | --- |
| L0 | Nothing leaves the server. Text comes from templates or a small local model | **Default** |
| L1 | Structured facts only: structure names, volumes, check results. No identifiers, dates or free text | Opt-in per provider |
| L2 | De-identified 2D renders or overlays, never of a head or face | Opt-in per study, with a preview of exactly what will be sent |
| L3 | Original slices or DICOM | Not supported |

L1 covers most of the value. It is still health data if it can be linked to a person, so consent applies.

### Providers

A thin adapter of our own covers the Anthropic format and the OpenAI-compatible format, which reaches OpenAI, DeepSeek, Mistral, xAI and local servers. No third-party gateway in the first version: the most popular one shipped compromised releases in March 2026.

Each provider has an entry in an allow-list recording its contract, retention, region and review date. Findings that shape the list:

- **DeepSeek's hosted API** stores data in China and its policy tells users not to send sensitive data. It is limited to public and synthetic data. Its open weights can be served elsewhere.
- **Anthropic and OpenAI** do not train on API data by default and offer zero-retention arrangements, with conditions. File stores, batch queues and hosted connectors are outside those arrangements and are not used for patient-derived content.
- **Google's Gemini API terms** prohibit use in clinical practice.
- **Free tiers** are blocked, because several use submitted data to improve the product.

### Guardrails

- A few coarse tools with typed inputs: list series, segment, run checks, render a view, describe a structure. Existing servers are reused where they fit: TotalSegmentator ships an MCP server, and the nnInteractive agent shows a working correction loop.
- Every model output is validated against a schema. Nothing a model writes is executed.
- The model receives opaque identifiers, never file paths or names. Text inside DICOM files is treated as untrusted input that may contain instructions.
- A person approves: any cloud call, any override of a warning, and any text a language model wrote for a patient. Text built only from the fixed phrase set is reviewed once as a set, not per study ([decision 29](decisions.md)).
- Every call is logged with provider, exact model, prompt version, the payload sent, and the response. That log is the record of what left the server.
- Cost caps per study.

### Explanation text

The input is the fidelity report and the measurements, nothing else. Numbers are inserted by template. A checker rejects any output containing a number, side or structure that is absent from the input. Spanish and English are each generated from the same facts, not translated from one another, and their side words are compared automatically. No diagnosis, no "normal" or "abnormal", no advice. "Not assessed" is said explicitly. Text is marked as AI-generated.

## Services and deployment

| Layer | Choice | Why | Fallback |
| --- | --- | --- | --- |
| DICOM parsing | pydicom ≥ 3.0.2 with the OpenJPEG and GDCM plugins | 3.0.2 fixes a path-traversal flaw in DICOMDIR handling. Covers the common compressed formats without a GPL plugin | DCMTK |
| Conversion | dcm2niix, cross-checked against SimpleITK | Handles tilt and uneven spacing; the second reader catches geometry errors | highdicom |
| De-identification | dicom-anonymizer for tags, Presidio for burned-in text, human review | Standard tag tables plus text recognition | deid recipes |
| Study store | Hashed files on disk, PostgreSQL for metadata | Fewest moving parts. Uploads do not need a PACS | Orthanc, as a separate optional service for DICOM networking |
| Meshing | VTK `vtkSurfaceNets3D` | All labels in one pass; neighbouring organs share boundary points; smoothing is bounded | Flying edges with windowed-sinc smoothing |
| Decimation and GLB | meshoptimizer and gltfpack, names and metadata kept | Reports the error it introduced | glTF Transform |
| Printing | manifold3d, then 3MF | 3MF carries units and requires a closed solid | STL |
| Metrics | One pinned implementation (MONAI or DeepMind's surface-distance) | Tools disagree with each other on the same data | — |
| API | FastAPI, progress over server-sent events | — | — |
| Jobs | Procrastinate on the same PostgreSQL; one GPU queue with concurrency 1 | One database for studies, jobs and the audit log | PgQueuer, then Celery |
| Web client | TypeScript, React | — | — |
| Deployment in the lab | Native services in one LXC container | Docker with NVIDIA inside an unprivileged LXC has a history of breaking | — |
| Deployment for others | [Docker Compose](guide/self-hosting.md) on Linux or in a Proxmox VM | Viewer by default, full CPU and NVIDIA options | — |

The pipeline language is Python, because every imaging library and model above is Python.

## Security and privacy by construction

| Risk | Control |
| --- | --- |
| Patient data leaves the server | Egress denied by default at the container firewall; an allow-list of provider endpoints. Enforced by the network, not by the application |
| A rendered head identifies the patient | Any scene containing facial skin is treated as identifiable. Skin is hidden by default for head studies and blocked from share links and cloud calls |
| Malicious upload | Size, file-count and compression-ratio limits; nothing executed; parsing in an unprivileged process |
| Instructions hidden in DICOM text | Treated as data; never concatenated into a prompt as instructions |
| Silent corruption on the lab host | Content hashes written and checked on every read. See host memory in [infrastructure.md](infrastructure.md) |
| Loss of the audit trail | Append-only table of views, exports, shares and deletions |
| Third-party telemetry | TotalSegmentator's usage statistics switched off in the shipped configuration |

## Repository layout

```
docs/               concept, architecture, roadmap, decisions, research
src/trasluz/        the pipeline (provisional package name, decision 20)
  core/             shared contracts: coordinates, volume, structure table, gate results, fidelity report, reading a finished run folder
  phantoms/         generators for the G0 test set
  ingest/ triage/   find and read DICOM and NIfTI, gate 1, choose the series
  segment/          runs the segmentation models as subprocesses
  mesh/ export/     reference mesh, display meshes, GLB
  verify/           gates 2, 3 and 5
  explain/          text from the fidelity report: templates, provider interface, output checker
tests/              one folder per stage; G0 phantoms on every run, `lab` tests in the lab container
studio/             Blender templates, job validator and shared kit, GPL-3.0-or-later
server/             (planned) API, job queue, storage, audit log
web/                viewer: plain ES modules, vendored three.js and NiiVue (decision 22)
models/             (planned) manifest of models: version, checksum, licence (no weights)
deploy/             Docker Compose overrides, dependencies and installation checks
data/               ignored by git: public datasets and local studies
```

## Skills for the agents that build this

The project is developed with coding agents, so recurring procedures become skills as they stabilise, each with its own checks:

| Skill | Purpose | When |
| --- | --- | --- |
| Study triage | Read a DICOM study, list series, explain the choice and the best tier | Phase 2 |
| Segmentation QA | Run the gates on a result and write the fidelity report | Phase 2 |
| Blender anatomy scene | Author and test a studio template against the geometry lock | Phase 4 |
| Golden-set benchmark | Run a pipeline version on G0–G2 and compare with the previous one | Phase 2 |
| Lab operations | Start, stop and check the lab container following the Homelab rules | Phase 1 |
