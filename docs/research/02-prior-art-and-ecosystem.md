# Prior art and ecosystem

Scope: existing open-source and commercial tools that cover any part of "medical scan → AI segmentation → 3D model → viewer and explanation", and what open3DviewDoctor should reuse, wrap or build.

Research date: 2026-12-26.

How to read this document:

- GitHub stars, licences and last-push dates come from the GitHub API and release feeds, read on the research date.
- "Not documented" means the project's README or product page does not mention the feature. It does not prove the feature is absent.
- "(unverified)" marks anything not confirmed from a primary source.
- No tool listed here was installed or run.

## Key findings

- **The basic pipeline already exists as open source, more than once.** 3DScan, MedVault and mri-to-3d each do local import, TotalSegmentator and a browser view [1][2][3]. All are new and barely adopted (0, 38 and 0 stars), but they are real and documented.
- **3DScan is the closest analogue.** It is Apache-2.0 and self-hosted, with DICOM upload, Orthanc/DICOMweb, TotalSegmentator, nnInteractive correction, volume rendering, revision history and an MCP server [1][4]. It presents itself as a radiology research workbench, not a patient tool.
- **MedVault is the closest patient-facing analogue.** It is AGPL-3.0 and gives owners of imaging CDs organ maps, volumes, plain-language summaries and a tool-calling assistant, all with local models [2].
- **None of the projects reviewed combines automatic segmentation, Blender rendering and a patient-facing web view.** Blender add-ons exist, but they are desktop tools [5][6][7][8].
- **LLM control of segmentation is no longer new.** TotalSegmentator ships an MCP server and an agent skill [9]. nnInteractive Agent reports mean Dice of 0.81–0.85 with Claude Code and Codex on its own 51-target benchmark [10]. We should use these, not write our own.
- **Commercial products keep people in the loop.** Axial3D's 2025 FDA summary says its models produce only an initial segmentation, and trained staff complete every case [11].
- **Published commercial accuracy is moderate.** Ceevra's 2026 summary reports Dice from 0.82 (airways, pulmonary artery, abdominal veins on MR) to 0.93 (bladder, pelvic bone) [12]. TotalSegmentator v3 self-reports 0.924 mean Dice [13]. The two are not comparable, because the structures and test sets differ.
- **Licences are the main trap.** nnInteractive and VoxTell weights are CC BY-NC-SA [14][15]. Several TotalSegmentator tasks need a licence key [16]. SKEL is non-commercial and cannot be redistributed [17]. Z-Anatomy is CC BY-SA with some NC parts [18].
- **8 GB of VRAM is tight.** TotalSegmentator v3.0.1 peaked at 7.1 GB on a large CT in its default mode, and `total_highres` at 23.4 GB [19]. GPU jobs must run one at a time.
- **The honest gap is glue, presentation, verification and explanation.** The most defensible parts are a per-structure accuracy report and a patient view whose every statement traces to a measurement or a source slice.

## 1. Open-source desktop platforms

| Name | Type | Licence | Last release | Headless / API | Relevance to us |
|---|---|---|---|---|---|
| 3D Slicer | Desktop platform, Python scripting | BSD-style, own text [20] | 5.12.4, 2026-09-09 [21] | Yes, with caveats (below) | Reference tool; optional engine for repair and QA |
| trame-slicer | Python library: Slicer components in a web app | Apache-2.0 | 2.1.2, 2026-12-21 [22] | Yes, server-side | Best route to Slicer functions in a browser |
| InVesalius 3 | Desktop reconstruction from CT/MRI | GPL-2.0 | Nightly builds; last numbered release March 2023 [23] | Not checked | Low |
| ITK-SNAP | Desktop segmentation | GPL-3.0 | 4.6.0, 2026-11-30 [24] | Not checked | Manual correction outside our tool |
| MITK | Toolkit and workbench | BSD-3-Clause | v2026.12, 2026-12-11 [25] | Not checked | Has nnInteractive built in [26]; desktop alternative to Slicer |
| Weasis | Desktop DICOM viewer | EPL-2.0 / Apache-2.0 | 4.8.2, 2026-12-23 [27] | Viewer, not an engine | Optional PACS client |
| ParaView | Scientific visualisation | BSD-3 (unverified) | 6.2.1, 2026-11-09 [28] | Has batch tools (unverified) | VTK alone is enough |
| MeVisLab | Prototyping environment | Proprietary (secondary source) [29] | 5.0, 2026-10, adds licence keys [30] | Not checked | Avoid |
| medInria | Desktop viewer | (unverified) | 6.0 builds in development, December 2026 [31] | Not checked | Low |
| Horos | macOS viewer | LGPL-3.0 (unverified) | April 2024 build [32] | No (unverified) | Not useful on a Linux server |
| OsiriX MD, Seg3D | macOS viewer; segmentation tool | (unverified) | (unverified) | Not checked | Not useful here |

### 3D Slicer in detail

Slicer is the benchmark this project will be measured against.

- **Current version.** The 5.12 series was announced on 2026-07-15. DICOM SEG, structured reports and M3D objects moved into core, and Qt 6 build support was added [33].
- **AI segmentation.** Extensions exist for TotalSegmentator (300 stars) [34], MONAI Auto3DSeg (133) [35] and nnInteractive (172) [36].
- **Domain extensions.** SlicerMorph (BSD-2-Clause) is active [37]. SlicerHeart's last numbered release is v1.0.0 from 2022, though its resource files were updated in September 2026 [38].
- **Export.** The OpenAnatomy extension writes a segmentation to one glTF or OBJ file with names, colours and hierarchy [39]. This already covers part of our mesh export.
- **REST API.** The WebServer module offers DICOMweb, scene access, screenshots and Python execution. Its documentation calls it "somewhat experimental and a likely security risk" and equates enabling `exec` with giving users the account's own permissions [40].
- **Headless use.** `Slicer --no-splash --no-main-window --python-script` is documented [41]. Users still report needing a virtual X display in containers, and the TotalSegmentator extension failed without a main window. Forum developers advised calling the standalone tool instead [42].
- **Agents.** `mcp-slicer` (53 stars, v0.3.1, 2026-08-05) exposes node listing, Python execution and screenshots [43]. `slicer-skill` (56 stars) gives coding agents searchable Slicer documentation [44].

**Verdict:** do not run full Slicer as the main engine. Call TotalSegmentator, SimpleITK and VTK directly. Keep Slicer compatibility through NRRD and DICOM SEG files so experts can open and fix our results.

## 2. Web viewers, servers and AI platforms

| Name | Type | Licence | Last release | Relevance to us |
|---|---|---|---|---|
| OHIF Viewer | DICOM web viewer | MIT | 3.14.0, 2026-12-18 [45] | Best clinician view |
| Cornerstone3D | Web imaging libraries | MIT | 6.0 beta, December 2026 [46] | Comes with OHIF |
| VolView | Browser viewer with cinematic volume rendering | Apache-2.0 | 4.6.0, 2026-12-11 [47] | Strong zero-install volume view |
| NiiVue | WebGL viewer for volumes and meshes | BSD-2-Clause | 0.69.0, 2026-05-20; old repo now "legacy", work moved to a monorepo [48] | Best small embeddable slice viewer |
| vtk.js | Web visualisation toolkit | BSD-3-Clause | 38.3.7, 2026-12-26 [49] | Used if we need custom volume rendering |
| trame | Python web app framework | Apache-2.0 (unverified) | 4.0.0, 2026-09-09 [50] | Useful for internal QA tools |
| Papaya | JavaScript viewer | (unverified) | 2023 build [51] | Superseded; skip |
| BlueLight | Browser DICOM viewer | MIT | 1.1.0, 2026-01-30 [52] | OHIF is the safer choice |
| Kheops | Sharing platform on dcm4chee | (unverified) | UI repo last commit 2021 [53] | Looks dormant; skip |
| Orthanc | Lightweight DICOM server | GPL-3.0 [54] | 1.13.1, 2026-11-17 (secondary source) [54] | Recommended archive |
| dcm4chee-arc-light | Enterprise archive | MPL-1.1 [55] | 5.35.2, 2026-10-15 [55] | Too heavy for one home server |
| XNAT | Research imaging platform | (unverified) | 1.10.3 (date unverified) [56] | Too heavy |
| MONAI Label | Labelling server | Apache-2.0 | 0.8.10, 2026-12-18 [57] | Only if we do active learning |
| MONAI Deploy App SDK | Packaging AI apps | Apache-2.0 | 4.0.0, 2026-06-13 [58] | Not needed now |
| Kaapana | Multi-site platform | AGPL-3.0 | 0.7.1, 2026-11-04 [59] | Too heavy |
| Holoscan SDK | Real-time sensor and AI pipelines | Apache-2.0 | 5.1.0, December 2026 [60] | Wrong problem |

**Orthanc plugins.** The project publishes DICOMweb, OHIF, Stone and VolView plugins [61], and the DICOMweb plugin is GPL-3.0-or-later. Licences for the other plugins and the status of the Python plugin were not checked.

**OHIF.** The documentation lists volume rendering with an MPR + 3D layout, and labelmap segmentation [62]. Version 3.13 (July 2026) added volume cropping and a revised one-click segmentation tool [63]. Showing our Blender meshes inside OHIF is not documented, so assume it needs custom work.

**OHIF-AI** (CCI Bonn, Apache-2.0, 93 stars) matters more to us than MONAI Label. It adds nnInteractive, SAM-family models and VoxTell to OHIF. It also drafts reports with local MedGemma or with Gemini, GPT and Claude APIs [64]. It is made for radiologists.

**Open medical vision-language models:**

- MedGemma 2 is the current version. The Google overview page describes 2D image, text and audio input, and names version 1.5 as the one with CT and MRI volumes [65]. Google lists a 24 GB GPU for the E4B build at 16-bit, and a 4-bit on-device build for 12 GB+ devices [65]. Use follows Google's Health AI Developer Foundations terms, not a standard open licence.
- NVIDIA's NV-Reason-CT (September 2026) is a 3D CT model labelled "research and development use only" [66].
- NV-Segment-CT is on Hugging Face under an NVIDIA open model licence [67]. An older NVIDIA page describes VISTA-3D under evaluation terms, so check the exact model card before use.

## 3. Commercial products

FDA numbers and dates below come from the openFDA 510(k) database, searched by applicant name [68]. A missing record may only mean the company files under another name.

| Product | What it does | Clearance found | Accuracy or validation published | Price |
|---|---|---|---|---|
| Materialise Mimics family | Segmentation, planning, 3D printing | Mimics Thoracic Planner K251964, 2026-03-12; others exist | Not extracted | Not public |
| Synopsys/Ansys Simpleware Medical | Segmentation and model export | K203195, 2021-04-01; CE marked [69] | AI modules "not part of the regulatory clearance" [69] | Not public |
| Axial3D Insight | Cloud service returning 3D models | K250369, 2025-09-18 | 3 radiologists on 12 cases; all rated 1 or 2a on RADPEER [11] | Not public |
| Ricoh 3D for Healthcare | Printed anatomical models | K220205 (2022), K230119 (2023) | Not extracted | Not public |
| Ceevra Reveal 4 | 3D surgical planning models | K261595, 2026-08-25 | 201 studies; Dice 0.82–0.93 [12] | Not public |
| Visible Patient Suite | 3D models for surgery | K212896, 2021-11-05 | Not extracted | Not public |
| Elucis (Realize Medical) | VR modelling | K220649, 2023-01-17 | Not extracted | Not public |
| Surgical Theater SRP | VR planning | K201465, 2020-07-17 | Not extracted | Not public |
| EchoPixel True 3D | Holographic viewer | K201365, 2020-07-17 | Not extracted | Not public |
| Medivis SurgicalAR | AR viewer | K190764, 2019-05-13; NeuroAlign K261997, 2026-10-26 | Not extracted | Not public |
| Brainlab Elements Viewer | Viewer incl. mixed reality | K252476, 2025-10-16 | Not extracted | Not public |
| 3Dicom MD / MD Cloud | 2D and 3D DICOM viewer | K222470 (2022), K253784 (2026-01-08) | Does not generate diagnoses [70] | Patient edition USD 29.95/year at a reseller (unverified) [71] |

Notes:

- **Enhatch** holds K230850 for knee instrumentation, not for a general modelling tool [68]. Its link to Stryker was not verified.
- **ImFusion** returned no record under that name.
- **Mimics Viewer and Mimics inPrint** were not researched separately.
- **Reimbursement gives a rough value signal.** In April 2025 the US Medicare hospital rate for code C8001 (3D anatomical segmentation for planning) was USD 156.46 [72]. The 2026 rate was not checked.

**Vendor photorealistic rendering:**

- Siemens Cinematic Rendering set the visual standard.
- The Siemens Cinematic Reality app for Apple Vision Pro is free on the App Store [73] and was reported as a prototype, not for clinical use (secondary sources).
- Siemens' own article on Cinematic Anatomy says future availability "cannot be guaranteed" [74]. A search result said the product has been withdrawn (unverified).
- Philips sells Photo Realistic Volume Rendering and states it is not intended for diagnostic image review [75].
- No GE HealthCare equivalent was confirmed.
- Vision Pro DICOM viewers exist, such as Falcon Vue, whose listing says it is not FDA-cleared or CE-marked [76]. No cleared visionOS imaging app was found in one search.

**Patient-facing products:**

- **PocketHealth** sells access, report explanations and highlighted organs on some scans. Plans run from free to CAD 89/year, and its pricing page does not mention 3D [77].
- **3Dicom** sells 3D viewing to patients. No organ-by-organ AI model was found in its cleared products.
- **Complete Anatomy** costs USD 74.99/year (student) or 99.99/year (professional) and shows generic anatomy, not the user's own scan [78].
- **BioDigital** retired its paid individual plans on 2026-05-01 [79].

**What "good" looks like, taken from these products:**

1. A human checks every model.
2. Accuracy is stated per structure and per modality, on data from institutions not used for training [12].
3. Intended use and exclusions are explicit. Ceevra restricts its machine learning to patients aged 22 and over [12].
4. Individual structures can be shown, hidden and measured.

## 4. Blender in medical imaging

| Name | What it does | Licence | Status | Relevance to us |
|---|---|---|---|---|
| Bioxel Nodes | Volume import (DICOM, NIfTI, NRRD) and rendering with Geometry Nodes and Cycles | GPL-3.0 | 393 stars; 2.0.4, 2026-07-10; Blender 5.0+ only [5] | Best reference for volume shading |
| MedBlend | Imports DICOM images, RT structures, dose and plans; writes OpenVDB | GPL-3.0 | 104 stars; active; tested on Blender 5.2 LTS [6] | Closest maintained medical add-on |
| CT Workstation | DICOM import, vessel segmentation through TotalSegmentator, STL export | MIT | 3 stars; tested on Blender 5.2 [7] | Shows the link works; vessels only |
| Radiological Image Visualizer | Slice planes, threshold surfaces, volume display | GPL-3.0 | 0 stars; 4.2 LTS to 5.3 alpha [8] | UI ideas |
| DICOMator | Makes synthetic CT from meshes | (unverified) | 31 stars; 4.1.1, 2026-09-01 [80] | **Useful for verification:** known geometry in, known CT out |

**MCP servers for Blender:**

- **Official Blender Lab server.** GPL-3.0, version 1.0.3 of 2026-09-11 [81]. Its tools include `execute_blender_code_for_cli`, which runs Python in a background Blender process, plus rendering and documentation search [82]. That suits headless use.
- **Community server** (`ahujasid/mcp-for-blender`, formerly `blender-mcp`). GPL-3.0 and 41,615 stars. Its README warns that it runs arbitrary Python and lists telemetry controls [83].

Both work by executing code. Use the official server while developing. In production, run fixed, reviewed scripts with checked parameters, so that a model never writes the code that shapes a patient's anatomy.

**Published work.** One search found no peer-reviewed comparison of Blender with clinical cinematic rendering. It did find a Blender add-on for personalised surgical guides [84] and a JoVE protocol that uses Blender and exports GLB [85]. MuSkeMo is a Blender tool for musculoskeletal models [86].

**Known limits to plan for:**

- **Units.** DICOM geometry is in millimetres. CT Workstation keeps its scene in metres and converts on export [7]. We need one written rule and a test for it.
- **Axes.** Blender's glTF exporter has a "+Y up" conversion option [87], and medical volumes have their own patient axes. Left–right mirroring is the most dangerous failure, so every build needs an automatic laterality check.
- **Volumes do not export to the web this way.** The glTF exporter's volume support covers a material absorption effect [87], not OpenVDB grids. Volumes must reach the browser as NIfTI or DICOM.
- **Mesh size.** Web delivery needs decimation. A comparable open anatomy model ships about 1 million triangles in 7.6–8.1 MB using meshopt compression [88]. Decimation must be followed by a new accuracy check.
- **Privacy.** MedBlend warns that imported voxels and technical DICOM identifiers can remain in `.blend` and VDB files [6].

## 5. LLM and agent projects

### Research systems and tool servers

| Name | What it does | Licence / status | Use to us |
|---|---|---|---|
| TotalSegmentator MCP | Official server and skill; stdio and HTTP | Apache-2.0; added in 2.18.0, 2026-08-12 [9][89] | Use directly |
| nnInteractive Agent | Agent places prompts, inspects the 3D result and corrects it | Code Apache-2.0, 116 stars [10]; weights NC [14] | Strong pattern for our repair loop |
| MedMCP | On-premise agent workspace with tool stacks, viewer and replayable workflows | Apache-2.0, 52 stars; ≥24 GB VRAM recommended [90] | Closest agent platform; too heavy for 8 GB |
| open-med-mcp | 44 tools with containerised models | Apache-2.0, 2 stars, September 2026 [91] | Good adapter design to study |
| dicom-mcp | Queries PACS and DICOM servers | MIT, 110 stars [92] | Possible Orthanc bridge |
| MedOpenClaw / MedFlowBench | Audits agents on full-study workflows | arXiv 2603.24649 [93] | Evaluation ideas |
| CT-Flow | CT interpretation through MCP servers | arXiv 2603.00123 [94] | Architecture reference |
| MedRAX | Chest X-ray agent on LangGraph | Apache-2.0, 1,262 stars [95] | 2D reasoning, no 3D model |
| VILA-M3 | Vision-language model calling expert models | Repo Apache-2.0, last push September 2025 [96] | Background |
| M3D | 3D medical multimodal model | MIT, last push April 2025 [97] | Background |
| VoxelPrompt | Agent writes code that calls a vision network | Paper; code release unverified [98] | Background |
| ReXplain | Turns reports into patient videos with highlighted images and 3D organ renderings | Paper; tested with radiologists, not patients [99] | **Closest published idea to our patient view** |

RadViLLA, and any project actually named "SlicerGPT" or "RadAgent", were not confirmed in this search.

### End-to-end "upload scan → AI → 3D in the browser" projects

| Project | Stars / last push | Licence | What it does | Weaknesses for our purpose |
|---|---|---|---|---|
| **3DScan** [1] | 0 / 2026-12-26 (0.5.0, 2026-12-08) | Apache-2.0 | Import, many segmentation models, correction with undo, volume rendering, measurements, DICOM SEG, offline HTML, MCP | MRI experimental; Linux only; several NC models; no patient mode or Blender documented |
| **MedVault** [2] | 38 / 2026-12-09 | AGPL-3.0 | Imports CDs; organ map, volumes, MedGemma notes, assistant, comparison over time, PDF | Recommended models are 27B and 35B; no login; AGPL limits code reuse |
| **mri-to-3d** [3] | 0 / 2026-10-29 | MIT | Fuses several thick MRI stacks, aligns studies, writes STL and a phone-friendly viewer | Command line only; no LLM or measured accuracy documented |
| Konsil [100] | 20 / 2026-11-03 | MIT | Claude Code plugin: multi-agent case review plus DICOM → TotalSegmentator → NiiVue | Text case review is the focus; local plugin, not a server |
| bitvision [101] | 0 / 2026 | AGPL-3.0 | Self-hosted DICOM record with MPR, volume rendering, LLM annotation and MCP | No segmentation model named |
| Heart CT Explorer [102] | 0 / 2026-11-07 | (unverified) | One person's cardiac CT as a polished web experience with 61 structures | A showcase of one scan, not a tool |
| OpenRadView [103] | 28 / 2026-11-09 | GPL-3.0 | Desktop viewer for one's own scans, optional MCP | Viewing only |
| DicomToMesh [104] | 537 / 2026-03-28 | MIT | Command-line DICOM to STL/OBJ/PLY | No AI |

Many other small repositories appeared in search with few or no stars. GitHub's rate limits cut some queries short, so this list is not exhaustive.

Three ideas worth borrowing:

- **mri-to-3d's multi-plane fusion.** Routine MRI is usually several stacks of 3–7 mm slices, and single-series meshes look stair-stepped [3].
- **MedVault's rule** that every number comes from a measuring tool, never from the model's memory [2].
- **Konsil's rule** that no language model interprets pixels in its case reasoning [100].

mri-to-3d also states plainly that X-rays are 2D projections with "nothing to reconstruct in 3D" [3]. We should be equally direct.

## 6. Atlases and reference models

| Name | Content | Licence | Use |
|---|---|---|---|
| BodyParts3D | Segmented body part meshes | CC BY 4.0 since 2025-02-27 [105] | **Default choice** for generic context |
| Z-Anatomy | Full Blender atlas derived from BodyParts3D | CC BY-SA 4.0; inner ear and kidney parts are NC [18] | Keep separate from our assets; share-alike applies |
| Open Anatomy Project | Brain, liver, knee, abdomen, inner ear, thorax atlases | No licence stated on the home page [106] | Check each atlas first |
| Visible Human | Full-body CT, MRI and colour cryosections | No licence needed since 2019 [107] | Test data and teaching |
| open-anatomy-3d | Male and female glTF bodies, 147 named structures, React viewer | Mixed or custom; read the licence file (unverified) [88] | Fast "where is this in my body" view |
| SKEL (and related body models) | Parametric skin and skeleton | Non-commercial, no redistribution [17] | Do not ship. SMPL and BSM terms not checked |
| TotalSegmentator datasets | 1,939 CT and 1,296 MR subjects with labels, per the v3 README [108] | Data licence not checked | Test cases; source for a derived atlas |

Generic anatomy must look visibly different from the patient's own anatomy. Mixing the two without a label would be the most misleading thing this tool could do.

## 7. Gap analysis

Key: ● documented, ◐ partial or through an extension, ○ not documented.

| Solution | Formats | Auto-segmentation breadth | Quantitative check vs source | Photoreal render | Patient explanation | Self-hosted | LLM-driven | Licence | Cost |
|---|---|---|---|---|---|---|---|---|---|
| 3D Slicer + extensions | ● | ● | ◐ manual | ◐ | ○ | ● desktop | ◐ third-party MCP | BSD-style | Free |
| OHIF + OHIF-AI | ◐ DICOM | ◐ prompted | ○ | ◐ | ○ clinician reports | ● | ◐ | MIT / Apache | Free |
| VolView | ◐ | ○ | ○ | ● | ○ | ● | ○ | Apache-2.0 | Free |
| 3DScan | ● | ● | ◐ agreement between models | ◐ | ○ | ● | ● MCP | Apache-2.0 | Free |
| MedVault | ◐ DICOM | ● CT, brain MRI | ○ | ○ | ● | ● | ● local | AGPL-3.0 | Free |
| mri-to-3d | ◐ DICOM | ● | ○ | ○ | ◐ | ● | ○ | MIT | Free |
| MedMCP | ◐ | ◐ tool stacks | ○ | ○ | ○ | ● | ● | Apache-2.0 | Free |
| MedBlend / Bioxel Nodes | ● | ○ | ○ | ● | ○ | ● desktop | ○ | GPL-3.0 | Free |
| Axial3D / Ceevra | ◐ CT, MR | ◐ by specialty | ● human review | ◐ | ○ | ○ | ○ | Closed | Not public |
| PocketHealth | ◐ | ◐ highlights | ○ | ○ | ● | ○ | (unverified) | Closed | CAD 0–89/year |
| **open3DviewDoctor (goal)** | ● | ● reused models | ● | ● | ● | ● | ● | To decide | Free, plus API use |

### Where the project is redundant

- Viewing DICOM, MPR and volume rendering: OHIF, VolView and NiiVue already do this.
- Automatic segmentation: TotalSegmentator, with nnInteractive for corrections.
- Turning masks into STL or glTF: Slicer, DicomToMesh and mri-to-3d.
- Letting an LLM call segmentation tools: the official TotalSegmentator MCP server and nnInteractive Agent.
- Expert segmentation editing: Slicer, ITK-SNAP and MITK.

### What a new project can credibly offer

Slicer + TotalSegmentator + OHIF already gives an expert almost everything on the technical side. What that stack does not give is a result a non-expert can open, understand and appropriately doubt. So the honest answer is mostly glue, presentation, verification and explanation. That is still worth building, for four reasons:

1. **Verification as a visible feature.** No open project reviewed documents a per-structure report of mesh-to-mask distance, contour overlay on source slices, slice-thickness limits and confidence. This is our clearest gap. Without expert reference masks, such a report proves that the mesh matches the segmentation and the image edges. It does not prove that the segmentation is anatomically right.
2. **Two views from one source of truth.** One clinician view and one patient view, built from the same meshes and measurements.
3. **Grounded explanation.** A meta-analysis of 38 studies found lay readers rated LLM-simplified reports 4.04 against 2.16 for originals, but 7.2% contained errors and 0.9% clinically significant ones [109]. Tying each sentence to a structure, number or report line is a concrete answer to that risk.
4. **High-quality headless Blender scenes.** This looks distinctive, but it is the weakest reason. VolView already offers cinematic rendering in the browser, and photorealism can make an uncertain model look certain.

There is some evidence that patients benefit. In a 200-patient study, all types of patient-specific 3D model were reported as valuable for education. Printed models gave the best understanding, ahead of AR and on-screen 3D [110]. A web viewer should not claim the results of printed models.

**Main strategic risk:** 3DScan is moving quickly (three releases between 2026-11-12 and 2026-12-08) and shares much of our back-end plan under a permissive licence. Before building a back end, install it and decide whether to build on it, contribute to it or only borrow from it.

## Build vs reuse recommendation

| Layer | Decision | Detail |
|---|---|---|
| Ingest / PACS | **Reuse** Orthanc; **build** a thin upload step | Orthanc stores DICOM. Our code handles ZIP and NIfTI upload, de-identification and series selection. Keep Orthanc a separate service because of its GPL licence. |
| Segmentation runtime | **Reuse** TotalSegmentator; **wrap** in a one-job GPU queue | Pin the version: PyPI still has 2.18.0, v3.0.x is only on GitHub, and the next version renumbers classes and removes options [89][111]. Store label names, never bare IDs. |
| Correction | **Wrap** nnInteractive as an optional add-on | 10 GB VRAM recommended, although small objects work under 6 GB [112]. Weights are NC, so it must be optional. |
| Mesh processing | **Reuse** VTK / SimpleITK-class libraries; **build** the recipe and checks | Surface extraction, smoothing and decimation are solved. Tolerances per structure are ours. |
| Verification | **Build** | The main original work. Test against synthetic CT from known meshes (DICOMator) and public labelled cases. |
| Rendering | **Build** fixed Blender scripts; learn from Bioxel Nodes and MedBlend | Copying their GPL code would bring GPL terms with it. Use the official Blender MCP server for development only. |
| Web viewer, clinician | **Reuse** OHIF through Orthanc | Do not build a DICOM viewer. |
| Web viewer, patient | **Build** on three.js with NiiVue for linked slices | MedVault uses the same pair [113], which suggests it is workable. |
| Agent tooling | **Reuse** existing MCP servers; **build** a small typed tool layer | Provider-neutral. Send structured measurements and text to cloud models by default, not pixels or identifiers. 3DScan warns that whatever its MCP tools return goes to the client's model provider [4]. |
| Generic anatomy | **Reuse** BodyParts3D | Clearly labelled as generic. |

## Open questions

1. Build on 3DScan, or stay independent? This needs a hands-on trial on Uranio.
2. Which licence do we choose? Apache-2.0 or MIT keeps options open, but rules out copying from MedVault, Bioxel Nodes or MedBlend.
3. Will the project ever be used commercially? If so, nnInteractive, VoxTell, SKEL and several TotalSegmentator tasks need replacing or licensing.
4. Does TotalSegmentator's default mode run reliably on the RTX 3060 Ti? The 7.1 GB figure was measured on a 24 GB card [19].
5. Do we need Blender in the live path, or only for still images and videos, with the web viewer reading GLB files made directly from VTK?
6. How do we test the patient view with real patients? ReXplain and most report-simplification work relied on experts or lay raters, not on patients' care outcomes.
7. Which regulatory boundary applies where the tool is used? This was outside the scope here.

## Sources

1. https://github.com/Truth129/3DScan
2. https://github.com/cwdaniel/medvault
3. https://github.com/sam-david/mri-to-3d
4. https://github.com/Truth129/3DScan/blob/main/docs/MCP.md
5. https://github.com/OmooLab/BioxelNodes
6. https://github.com/drmichaeldouglass/MedBlend
7. https://github.com/Alekskonnn/ct-workstation
8. https://github.com/smice-art/Radiological-Image-Visualizer
9. https://github.com/wasserth/TotalSegmentator/blob/master/totalsegmentator_mcp/README.md
10. https://github.com/MIC-DKFZ/nninteractive-agent (report: https://arxiv.org/abs/2610.31080)
11. https://www.accessdata.fda.gov/cdrh_docs/pdf25/K250369.pdf
12. https://www.accessdata.fda.gov/cdrh_docs/pdf26/K261595.pdf
13. https://github.com/wasserth/TotalSegmentator/blob/v3.0.1/resources/improvements_in_v3.md
14. https://huggingface.co/MIC-DKFZ/nnInteractive
15. https://huggingface.co/mrokuss/VoxTell
16. https://github.com/wasserth/TotalSegmentator
17. https://skel.is.tue.mpg.de/license.html
18. https://github.com/Z-Anatomy/Models-of-human-anatomy
19. https://github.com/wasserth/TotalSegmentator/blob/v3.0.1/resources/runtime.md
20. https://github.com/Slicer/Slicer/blob/main/License.txt
21. https://github.com/Slicer/Slicer/releases
22. https://pypi.org/project/trame-slicer/
23. https://github.com/invesalius/invesalius3/releases
24. https://github.com/pyushkevich/itksnap/releases
25. https://github.com/MITK/MITK/releases
26. https://www.mitk.org/ (nnInteractive integration also listed at https://github.com/MIC-DKFZ/nnInteractive)
27. https://github.com/nroduit/Weasis
28. https://github.com/Kitware/ParaView/releases
29. https://en.wikipedia.org/wiki/MeVisLab (secondary; read through search results)
30. https://mevislabdownloads.mevis.de/docs/current/MeVisLab/Resources/Documentation/Publish/SDK/ReleaseNotes/index.html (read through search results)
31. https://github.com/medInria/medInria-public/releases
32. https://github.com/horosproject/horos/releases
33. https://www.kitware.com/announcing-3d-slicer-5-12/
34. https://github.com/lassoan/SlicerTotalSegmentator
35. https://github.com/lassoan/SlicerMONAIAuto3DSeg
36. https://github.com/coendevente/SlicerNNInteractive
37. https://github.com/SlicerMorph/SlicerMorph
38. https://github.com/SlicerHeart/SlicerHeart/releases
39. https://github.com/PerkLab/SlicerOpenAnatomy
40. https://slicer.readthedocs.io/en/latest/user_guide/modules/webserver.html
41. https://slicer.readthedocs.io/en/latest/developer_guide/script_repository/gui.html (read through search results)
42. https://discourse.slicer.org/t/how-to-use-totalsegmentator-from-script-with-no-main-window-option/28144 (container display reports: https://discourse.slicer.org/t/installing-extension-inside-a-dockerfile/13925)
43. https://github.com/zhaoyouj/mcp-slicer and https://pypi.org/project/mcp-slicer/
44. https://github.com/pieper/slicer-skill
45. https://github.com/OHIF/Viewers/releases
46. https://github.com/cornerstonejs/cornerstone3D/releases
47. https://github.com/Kitware/VolView
48. https://github.com/niivue/niivue
49. https://github.com/Kitware/vtk-js/releases
50. https://github.com/Kitware/trame/releases
51. https://github.com/rii-mango/Papaya/releases
52. https://github.com/cylab-tw/bluelight/releases
53. https://github.com/OsiriX-Foundation/KheopsUI
54. https://en.wikipedia.org/wiki/Orthanc_(server)
55. https://github.com/dcm4che/dcm4chee-arc-light
56. https://newreleases.io/project/github/NrgXnat/xnat/release/1.10.3 (read through search results)
57. https://github.com/Project-MONAI/MONAILabel/releases
58. https://github.com/Project-MONAI/monai-deploy-app-sdk/releases
59. https://github.com/kaapana/kaapana/releases
60. https://github.com/nvidia-holoscan/holoscan-sdk
61. https://orthanc.uclouvain.be/hg (read through search results)
62. https://docs.ohif.org/
63. https://ohif.org/release-notes/3p13
64. https://github.com/CCI-Bonn/OHIF-AI
65. https://developers.google.com/health-ai-developer-foundations/medgemma
66. https://nvidia-medtech.github.io/news
67. https://huggingface.co/nvidia/NV-Segment-CT
68. https://api.fda.gov/device/510k.json (searched by applicant name)
69. https://ansys.synopsys.com/products/structures/ansys-simpleware-medical (510(k) record from [68])
70. https://www.accessdata.fda.gov/cdrh_docs/pdf25/K253784.pdf
71. https://knoxlabs.com/products/3dicom-viewer-software-patient (page blocked; price seen in search results only)
72. https://www.acr.org/Clinical-Resources/Publications-and-Research/ACR-Bulletin/new-billing-code-for-3d-anatomical-segmentation-imaging
73. https://apps.apple.com/us/app/cinematic-reality/id6474022077 (read through search results)
74. https://www.siemens-healthineers.com/perspectives/cinematic-anatomy
75. https://www.usa.philips.com/healthcare/product/NICA495/photo-realistic-volume-rendering-prvr-nica495 (read through search results)
76. https://apps.apple.com/us/app/falcon-vue/id6474512422 (read through search results)
77. https://www.pockethealth.com/patients/pricing
78. https://store.3d4medical.com/
79. https://support.biodigital.com/hc/en-us/articles/39657133675927 (read through search results)
80. https://github.com/drmichaeldouglass/DICOMator
81. https://projects.blender.org/lab/blender_mcp
82. https://projects.blender.org/lab/blender_mcp/src/branch/main/readme_tools.rst
83. https://github.com/ahujasid/mcp-for-blender
84. https://pmc.ncbi.nlm.nih.gov/articles/PMC8316532 (read through search results)
85. https://app.jove.com/v/201364/vr-modeling-using-patient-specific-segment-anatomy-for-precision (read through search results)
86. https://doi.org/10.1101/2024.12.10.627828 (title only)
87. https://github.com/KhronosGroup/glTF-Blender-IO/blob/main/docs/blender_docs/scene_gltf2.rst
88. https://github.com/MervinR07/open-anatomy-3d
89. https://github.com/wasserth/TotalSegmentator/blob/master/CHANGELOG.md and https://pypi.org/project/TotalSegmentator/
90. https://github.com/medmcp/medmcp
91. https://github.com/d0ng231/open-med-mcp
92. https://github.com/ChristianHinge/dicom-mcp
93. https://arxiv.org/abs/2603.24649
94. https://arxiv.org/abs/2603.00123
95. https://github.com/bowang-lab/MedRAX
96. https://github.com/Project-MONAI/VLM-Radiology-Agent-Framework
97. https://github.com/BAAI-DCAI/M3D
98. https://arxiv.org/abs/2410.08397 (read through search results)
99. https://arxiv.org/abs/2410.00441
100. https://github.com/arbade/konsil
101. https://github.com/angleto/bitvision
102. https://github.com/cbroker1/heart-ct-explorer
103. https://github.com/gyorgysh/openradview
104. https://github.com/eidelen/DicomToMesh
105. https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html
106. https://www.openanatomy.org/
107. https://www.nlm.nih.gov/research/visible/visible_human.html
108. https://github.com/wasserth/TotalSegmentator/blob/v3.0.1/README.md
109. https://eprints.whiterose.ac.uk/id/eprint/238195
110. https://doi.org/10.1186/s41205-019-0041-3 (abstract)
111. https://github.com/wasserth/TotalSegmentator/blob/totalseg_v3/CHANGELOG.md
112. https://github.com/MIC-DKFZ/nnInteractive
113. https://github.com/cwdaniel/medvault/blob/main/web/package.json
