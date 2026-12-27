# LLM roles, verification methodology, datasets and compliance

Scope: what cloud and local LLM/VLM models may do in open3DviewDoctor, how a reconstruction is checked against its source images, which datasets to test on, and the privacy and regulatory limits.
Research date: 2026-12-26.

This is engineering research, not legal advice. "(unverified)" marks anything not confirmed from a primary source. "Project choice" marks our own proposals. Several papers were read as abstracts only.

## Key findings

- **DeepSeek's API now accepts images.** `deepseek-flash` (V4.1-Flash) takes JPEG, PNG, GIF and WebP; `deepseek-v4-pro` does not [11][12]. Native image input arrived in the main Flash model in September 2026 [13].
- **DeepSeek's hosted API is unsuitable for patient data.** Its privacy policy says data is processed and stored in China, that the services are "not designed or intended to process sensitive Personal Data", and that users should not provide it [14]. China is not on Colombia's 2017 adequacy list; the United States is [103].
- **The vendors themselves exclude diagnostic scans.** Anthropic says Claude is "not designed to interpret complex diagnostic scans such as CTs or MRIs" [2]. OpenAI says its vision is unsuitable for specialised images such as CT [5]. Google's Gemini API terms prohibit use "in clinical practice" or "to provide medical advice" [9].
- **No VLM can produce the geometry.** On a medical grounding benchmark, every off-the-shelf system tested scored a mean IoU of 0.05–0.24, against 0.10 for a box placed at the image centre [29].
- **Left/right is a specific weakness.** Four VLMs answered relative-position questions on rotated or flipped CT slices at about 50%, which is chance [28].
- **LLMs are good at driving tools.** In the ABRA benchmark, agents given a simulated detector's findings scored 0.69–1.00. The same tasks requiring them to read pixels scored 0.00–0.25 [33]. This supports "specialist model perceives, LLM orchestrates".
- **A VLM is a weak sole reviewer.** With one general VLM, choosing the better of two overlays worked 93.6–97.5% of the time. Judging a single overlay reached at most 71.8% [36].
- **Plain-language rewriting is the best-supported LLM use.** A 2026 meta-analysis found a large gain in perceived understanding, with errors in 7.2% of outputs and clinically significant errors in 0.9% [47].
- **Overlaying the final mesh contour on the source images is published practice.** The RSNA 3D Printing SIG says STL contours "should be routinely checked against the source medical imaging data", and that sidedness should be labelled [51].
- **Cheap rules catch real failures.** Four rules (completeness, connected components, laterality, minimum volume) flagged problem segmentations across a national CT trial [53].
- **Clean demo data exists.** TotalSegmentator CT, TotalSegmentator MRI v3 and SPIDER are CC BY 4.0 [67][69][80]. MRI v2 was non-commercial, so pin the version [70].
- **Free, open and self-hosted does not mean unregulated.** Under the EU MDR, supply counts "whether in return for payment or free of charge" when in the course of a commercial activity [127]. FDA lists software that builds 3D models from CT to plan surgery as a device function [123].
- **There is a usable non-device lane in the US.** FDA policy treats general patient education, and image display for patient consultation with a persistent "not intended for diagnostic use" notice, as non-device functions [124].
- **Colombia's household exemption ends when data goes to a third party.** Before supplying it, the holder must inform the data subject and obtain authorisation, and the law then applies in full [101]. A cloud LLM call is plausibly such a supply.
- **EU high-risk AI dates moved.** They are now 2 December 2027 (Annex III) and 2 August 2028 (Annex I products) [130].

## Part A. Role of LLM and VLM APIs

### A1. Providers, late 2026

| Provider | Current models (vision) | Relevant API facts | Data handling |
|---|---|---|---|
| Anthropic | Fable 5.2, Opus 5.6, Sonnet 5.6, Haiku 5.5. All accept images. Input/output per MTok: $8/$40, $4/$20, $2/$10, from $0.10/$0.50 [1] | Up to 600 images per request; images processed as 28×28 px patches, 2,576 px maximum long edge [2] | No training without permission. Opus 5.6 and Fable require 30-day retention unless the organisation qualifies for an exemption. A standard BAA is self-serve for eligible organisations. Batch, Files API and MCP connector are outside both ZDR and HIPAA cover; caching, structured outputs and computer use are inside [3] |
| OpenAI | GPT-6.3 Astra $8/$40, GPT-6.2 Sol $2/$10, GPT-6.1 Terra $1/$5, GPT-6 Luna $0.10/$0.50. All accept images [4] | Up to 1,500 images per request [5]; Responses API and tool calling | No training by default. Abuse logs up to 30 days. ZDR needs approval; `/v1/files` and `/v1/batches` are not ZDR-eligible [6]. BAA available, plus modified retention [7] |
| Google | Gemini 4 Carbon and Neon, Gemini Helium, Gemini 3.8 Flash and others [8] | Image, audio, video and document input [8]. No native DICOM volume input found (unverified) | Unpaid tier is used for product improvement with human review; paid tier is not. EEA apps must use the paid tier. Clinical practice is prohibited [9]. Google Cloud's agent platform is on the HIPAA covered list; AI Studio was not found on it [10] |
| DeepSeek | `deepseek-flash` (images), `deepseek-v4-pro` (text only) [11] | Images resized to about 1300×1300 px of content, capped at 1,024 tokens each [12] | Stored in China; sensitive data not to be provided [14]. The policy excludes end-user data from apps built on the platform, for which the developer is responsible [14][15]. No API retention period or BAA found (unverified) |
| xAI | Grok 4.7 and 4.6 are named in the security docs [18]. Image support not checked (unverified) | US-only endpoint at a 10% premium [18] | No training without permission; 30-day retention; ZDR is self-serve; BAA by questionnaire [18] |
| Mistral | Current vision line-up not confirmed (unverified) | EU regional endpoint exists (search-level evidence) | ZDR on request and subject to approval; excludes Files, batch and agents [19]. No BAA found (unverified) |
| Alibaba (Qwen) | Hosted line-up not confirmed; small Qwen3.5 vision models are open weights under Apache 2.0 [42] | Singapore, US and China regions (search-level evidence) | States that data is not used for training; ZDR for enterprise customers. Exact retention unverified [20] |

Consequences:

- **"Best model" and "least retention" conflict at Anthropic.** With ordinary ZDR, use Sonnet 5.6 or Haiku 5.5, or apply for the Opus exemption [3].
- **Avoid server-side convenience features for patient-derived content.** File stores, batch queues and hosted MCP connectors retain data [3][6].
- **DeepSeek remains usable** for public demo data, development and content with no patient origin. Its weights are MIT-licensed [16], so other hosts can serve it. The model is far too large for this server.

**Gateways.**

- *OpenRouter* can restrict routing with `zdr: true` and `data_collection: "deny"`; the latter defaults to "allow" [21]. We found no BAA (unverified).
- *LiteLLM* is self-hosted, but two PyPI releases (1.82.7 and 1.82.8) were compromised on 24 March 2026 [22]. Serious gateway vulnerabilities followed that year [23].
- *Recommendation:* write a thin internal adapter over the OpenAI-compatible and Anthropic formats. If LiteLLM is used later, pin it by hash, bind it to localhost and disable payload logging.

### A2. Evidence on general VLMs reading medical images

| Study | Result |
|---|---|
| GPT-4V, 515 images [26] | Modality correct in 100% and region in 99.2%. Specificity for abnormalities 8–52%, against 97.2% for human readers |
| RadLE, 50 hard cases [24] | Radiologists 83%, trainees 45%, GPT-5 30% |
| RadAIBench, 70 CTs, December 2026 [25] | Major errors in 81–93% of reports from frontier models. With native 3D input, still 71–89%. Not peer reviewed; the judge was itself an LLM |
| Relative position, CT slices [28] | About 50% unaided. With visual markers and no anatomical names, GPT-4o rose to 87% |
| Grounding, SLAKE [29] | Mean IoU 0.05–0.24; accuracy at IoU 0.5 below 20% |
| Rare anatomy [30] | Mean accuracy fell from 71% on typical to 28% on atypical anatomy; reasoning and prompting did not fix it |
| 3D medical VLMs, spatial questions [31] | Average 34% |
| Claude Opus 5.5 on the same benchmark [32] | 60.9% without seeing the CT, 68.4% with a CT viewer. Correct side for 62% of left-sided findings |
| Brain MRI sequence recognition [27] | GPT-4o 97.7%, Gemini 2.5 Pro 93.1%, Claude 4 Opus 73.1% |

Two lessons follow. First, a plausible answer may come from prior knowledge and not the image [28][32]. That is dangerous for patients with unusual anatomy, who most need the model to be faithful. Second, most published numbers cover models that have since been replaced, so the project needs its own small evaluation.

**Why these models cannot make voxel-accurate geometry** (our reasoning from the documented input pipeline):

1. They receive 8-bit pictures, not calibrated Hounsfield volumes.
2. They see patches. Without upscaling, one 28 px patch on a CT slice with 0.7 mm pixels covers about 20 mm.
3. They return text. Anthropic describes its own coordinate outputs as approximate [2].
4. They have no built-in constraint tying an answer to a voxel boundary.

**Reasonable uses:** suggesting which series to reconstruct, explaining structured results, drafting text, calling tools and commenting on montages. DICOM headers should come first for modality and body part, with a VLM only as a fallback.

### A3. Open-weights medical models on 8 GB VRAM

| Model | Size | 8 GB? | Notes |
|---|---|---|---|
| MedGemma 1.5 4B | 4.3B params; Q4 file about 2.4 GB [40] | Yes, quantised | Accepts CT/MRI as slice series; +3% CT and +11% MRI classification over v1 [39] |
| MedGemma 2 E4B (Dec 2026) | about 8B params; Q4 about 5.1 GB [41] | Tight | Card gives no CT/MRI performance results and says quantised builds need separate validation [38] |
| MedGemma 2 26B MoE | 25.2B params [38] | No, except with heavy CPU offload | |
| Qwen3.5 4B / 9B | Q4 about 2.7 / 5.7 GB [42] | Yes / tight | General VLM, Apache 2.0 |
| M3D-LaMed (Phi-3) | 4.0B params [44] | Quantised only (unverified) | 3D input, 2024 model |
| Med3DVLM, LLaVA-Med | about 7.6B params each [45] | Quantised only (unverified) | |
| RAD-DINO | 87M params [46] | Yes | X-ray encoder, not a chat model |
| CT-CHAT | Authors specify A100-class GPUs [43] | No | CC BY-NC-SA |
| RadFM | about 50 GB checkpoint (Hugging Face listing) | No | |

Merlin was not checked. File sizes exclude the vision projector and context memory, so measure real use. The local VLM and segmentation model must take turns on the GPU. MedGemma's terms are Google's own, not an open-source licence, and its outputs are not intended to directly inform diagnosis [38].

### A4. Agent architecture

Published agents show a consistent pattern:

- **MedRAX** (chest X-ray) runs a reason-act loop over specialist tools. It scored 63.1% on its benchmark against 56.4% for GPT-4o alone, but struggles when tools contradict each other and lacks robust uncertainty estimates [35].
- **MedOpenClaw** wraps 3D Slicer in a fixed set of logged actions and blocks arbitrary code. Requiring evidence, not just an answer, lowered scores sharply. The authors conclude that tools help when they make a procedure "simple and reliable" [34].
- **ABRA** found models "tool-competent but perception-limited" [33].

Recommended design: a **deterministic pipeline with an optional LLM planner**, not a free agent.

- The pipeline must finish with no LLM configured.
- Expose a few coarse tools, such as `list_series`, `segment`, `run_qa` and `render_view`. These can be served through a local MCP server.
- Validate all LLM output against a schema. Never execute LLM-written Blender Python.
- Give the LLM opaque IDs, never file paths or patient names. Treat DICOM text as untrusted input that may contain prompt injection.
- Require human approval before any cloud call, before a QC warning is overridden, and before patient text is shown.
- Log provider, exact model ID, prompt, tool calls, outputs and hashes. Do not rely on temperature for reproducibility; store the output and replay it.
- Set per-study token and cost caps. A full-resolution montage costs up to 4,784 tokens on Claude [2], about $0.01 on Sonnet 5.6 at list price.

**Which data may the LLM see?**

| Level | Content | Default |
|---|---|---|
| L0 | Nothing leaves the server | **Default** |
| L1 | Structured facts only: structure names, volumes, QC flags. No identifiers, dates or free text | Opt-in |
| L2 | De-identified 2D renders or overlays, never head or face | Opt-in per study, with preview |
| L3 | Original slices or DICOM | Not supported for cloud |

L1 covers most of the value. It is still health data if it can be linked to a person.

### A5. Task to executor

| Task | Executor | Why |
|---|---|---|
| DICOM parsing, geometry, orientation | Deterministic code | Exact and testable |
| De-identification | Deterministic code and human preview | Must not depend on a model's judgement |
| Series triage | Rules on headers; LLM suggests on ambiguity | Headers are usually sufficient; region recognition is a VLM strength [26] |
| Segmentation | Local specialist model | Voxel output; TotalSegmentator reported Dice 0.943 on its own test set [133] |
| Meshing, smoothing, Blender scene | Deterministic code | Reproducible and measurable |
| Measurements | Deterministic code | LLMs must never originate a number |
| QC pass/fail | Deterministic rules and metrics | Auditable |
| QC second look | Local VLM, or cloud at L2 | May only add warnings, never clear them |
| Left/right determination | Deterministic code **only** | VLMs perform near chance [28] |
| Plain-language explanation | LLM (L1), template fallback | Best evidence [47] |
| Finding or naming disease | **Nobody** | Out of scope; creates device status and risk |

### A6. Patient-facing explanations

The Lancet Digital Health meta-analysis covered 38 studies and 12,922 simplified reports. Patients rated understandability 4.04 against 2.16 for originals. No included study let patients apply models to their own reports, and 76% of studies used English [47]. For Spanish, a GPT-4o translation study rated readability highly but identified potential harm in about 2% of Spanish outputs (search-level evidence) [48].

These studies simplified a *radiologist's report*. Our pipeline has none, so the text must be narrower:

1. The input is the structured QC and measurement file, nothing else.
2. Numbers are inserted by template. A checker rejects output with any number, side or structure absent from the input.
3. No diagnosis, normal/abnormal verdict, prognosis or advice. "Not assessed" must be said explicitly.
4. Spanish and English are generated from the same facts, not by translating one into the other. Side words are compared automatically.
5. Every page carries the notice, the QC status and a prompt to talk to the treating clinician.
6. Disclose AI-generated text. AI Act Article 50 transparency duties have largely applied since 2 August 2026 [141], and DeepSeek's terms require disclosure to end users [15].

## Part B. Verification and QA

### B1. Metrics when ground truth exists

| Metric | Use for | Caution |
|---|---|---|
| Dice / IoU | Default overlap for larger organs | Unaware of shape; unstable for small structures [49] |
| Normalised surface Dice | Boundary agreement within a tolerance | Tolerance must be stated; suits imprecise annotation [49] |
| HD95 | Local worst-case error | Implementation-sensitive [50] |
| ASSD | Average surface error | Hides local failures |
| clDice | Vessels, airways | Suggested for tubular structures [49] |
| Volume error | Any reported volume | Can be zero with the wrong shape |
| Landmark error, label accuracy | Vertebrae, ribs, joints | Needed because a perfect shape can carry the wrong name |

Metrics Reloaded recommends pairing an overlap metric with a boundary metric and computing per image before aggregating [49]. A study of 11 open-source tools found Hausdorff differences above 100 mm on the same data [50]. **Choose one implementation, pin it and record its version.** MONAI [100] or DeepMind's `surface-distance` (Apache 2.0) [62] are reasonable; MedPy and seg-metrics were not evaluated.

### B2. QA without ground truth: the normal case

| Check | Detects | Ground truth? | Automated? | Cost |
|---|---|---|---|---|
| **Geometry gate**: spacing, slice gaps, tilt, affine sign, units | Distorted or mis-scaled models | No | Yes | Very low |
| **Orientation gate**: patient L/R tracked end to end; liver, spleen and heart sidedness | Flips | No | Yes | Very low |
| **Mesh round trip**: mesh re-voxelised and compared with the mask | Meshing, smoothing, export errors | No | Yes | Low |
| **Contour overlay on source slices** | Segmentation errors | No | Rendering yes; judgement human | Low |
| **Completeness**: structure touches the scan edge | Truncated anatomy shown as whole | No | Yes | Very low |
| **Connected components, minimum volume** | Fragments, noise | No | Yes | Very low |
| **Laterality of paired labels** | Swapped left/right labels | No | Yes | Very low |
| **HU / intensity statistics** | Leakage, wrong tissue | No (reference ranges) | Yes; CT only for absolute values | Low |
| **Count and order rules** | Skipped or duplicated vertebrae and ribs | No | Yes | Very low |
| **Volume and position priors** | Gross failure | Needs reference data | Yes | Low |
| **Test-time augmentation agreement** | Unstable segmentation | No | Yes | Medium (GPU × N) |
| **Agreement between models** | Structure-specific failure | No | Yes | High |
| **Reverse classification accuracy** [56] | Predicts Dice | Small labelled reference set | Yes | High |
| **Learned QC (nnQC, SegAE)** | Predicts Dice/HD95 | For training only | Yes | Medium |
| **DRR against a real X-ray** | Gross shape or pose mismatch | Needs a paired X-ray | Partly | Medium |
| **VLM overlay review** | Obvious errors | No | Yes | Low, but unreliable |
| **Phantoms** | Bugs in the pipeline | Yes, by construction | Yes | Low |

Evidence and limits:

- **Rules.** Across 56 paired structures, 55 had more than 95% correct laterality. Single-component rates were below 50% for C7, L3 and L4 [53]. Rules flag suspicion; passing does not prove accuracy.
- **Vertebra numbering.** TotalSegmentator has no L6 class. In people with an extra lumbar vertebra it shifts labels by one level [58]. Unless the scan supports a reliable count, label levels "estimated".
- **Augmentation agreement** correlates strongly with quality on TotalSegmentator [55]. Consistent errors remain invisible to it.
- **Inter-model agreement** exposed invalid vertebra and rib segmentations in some of six models [54]. Models trained on overlapping data can agree and both be wrong.
- **Learned QC.** nnQC reports a 0.89 correlation with Dice but trains per organ and excludes vessels and tumours [57]. SegAE reports 0.902 across 142 structures and runs in 0.06 s per mask [37]. It is the most attractive candidate to test; its licence was not checked.
- **DRR.** DiffPose reports sub-millimetre 2D/3D registration in its authors' own evaluation [60]. For models derived from CT, a DRR mostly repeats information already in the CT. Where geometry is inferred from X-ray, matching the projection is **necessary but not sufficient**, because many 3D shapes give similar projections.

**VLM reviewer rules** (project choice): show two candidates where possible, since comparison is more reliable than single judgement [36]. Repeat with the order swapped. Draw letter markers. Never ask about left or right. Test on deliberately corrupted masks before enabling.

### B3. Mesh-level checks

Starting limits below are **project choices, not literature values**. Tune them on phantoms.

| Check | Starting limit |
|---|---|
| Watertight, manifold, consistent normals | Required where volume is reported |
| Self-intersections | None, or flagged |
| Volume change, mask to final mesh | ≤2%; ≤5% for thin or small structures |
| Surface deviation, final mesh to unsmoothed mask boundary | 95th percentile ≤1 voxel; maximum ≤2 voxels |
| Smallest feature | Do not claim detail below about 2 voxels |
| Scale | Bounding box in mm matches the mask within 1 voxel |
| Orientation | Asymmetric marker phantom survives the full export path |

Smoothing and decimation are measurable errors, not cosmetics. One study found decimation always harmed topology and measurements [61]. Always compute deviation against the **original mask**, and keep an unsmoothed "faithful" mesh next to any display mesh.

**Left/right deserves its own gate.** DICOM coordinates increase towards the patient's left; NIfTI's increase towards the right. Left-right errors have been found in public MRI repositories, and the authors note they are not immediately obvious [59]. Mirrored transforms, Blender axis conversion and glTF's coordinate system add further chances. Use one internal convention, test the sign of the affine determinant, and burn "R" and "L" into every render from the transform and not by hand.

**Phantom regression set** (generated, no patient data): sphere and cube for volume and scale; thin plate and tubes for minimum feature size; nested shells for cortical bone; an asymmetric "R" block; anisotropic, tilted and missing-slice variants. XCAT is the reference anthropomorphic phantom, but its licence needs checking (unverified).

### B4. Confidence shown to users

Avoid a single percentage; it implies a calibration that does not exist. Use three states per structure, each with its reason:

- **Consistent with the images:** all checks passed.
- **Check with care:** a named check raised a warning.
- **Not reliable / not shown:** a hard gate failed, or the structure is cut off.

Clicking a structure should open the source slices with the contour drawn. In a study of 220 physicians, local explanations increased trust even when the AI was wrong [140], so the interface should send users to the images, not to a score.

### B5. Published guidance

- **RSNA 3D Printing SIG (2018):** check contours against source images, label identity, date and sidedness, distinguish minor from major alterations, and run regular accuracy tests, for which a phantom may be used [51].
- **Error budget:** a review of 139 papers splits error into segmentation, digital editing and printing. Median values per paper were 0.8 mm for segmentation, 0.26 mm for printing and 0.825 mm in total. It recommends reporting each separately [52]. Do not promise sub-millimetre accuracy.
- **FDA:** the 2021 point-of-care 3D printing paper is for discussion only and is not guidance [63]. We found no later guidance (unverified).
- **DICOM WG-17:** STL (Supplement 205) and OBJ (Supplement 208) can be encapsulated in DICOM [64].
- **ISO/ASTM TR 52916:2022** covers optimised medical image data for additive manufacturing. It is a technical report [65].
- **RSNA-ACR 3D Printing Registry** collects anonymised case data [66]. It is not relevant to a home project.

## Part C. Datasets

"Redistribute derivatives?" means publishing a mesh or render derived from the data, read from the licence label. "n/c" means not checked.

| Name | Modality | Structures | Cases | Licence | Redistribute derivatives? |
|---|---|---|---|---|---|
| TotalSegmentator CT v2 [67] | CT | 117 | 1,228 (23.6 GB) | CC BY 4.0 | Yes, with attribution |
| — small subset [68] | CT | as above | 102 (3.2 GB) | CC BY 4.0 | Yes |
| TotalSegmentator MRI **v3** [69] | MRI | 50 | 1,296 (15.2 GB) | CC BY 4.0 | Yes |
| — v2 [70] | MRI | 50 | 616 | CC BY-NC-SA 2.0 | Non-commercial, same licence |
| SPIDER [80] | Lumbar MRI | Vertebrae, discs, canal | 447 series, 218 patients (3.8 GB) | CC BY 4.0 | Yes |
| CT-ORG [72] | CT | Multiple organs | n/c | CC BY 3.0 | Yes |
| LIDC-IDRI [73] | Chest CT (DICOM) | Lung nodules | n/c | CC BY 3.0 | Yes |
| C4KC-KiTS (TCIA) [74] | CT (DICOM) | Kidney, tumour | n/c | CC BY 3.0 | Yes |
| KiTS23 [75] | CT | Kidney, tumour, cyst | n/c | CC BY-NC-SA | Non-commercial, same licence |
| AMOS [71] | CT, MRI | Abdominal organs | n/c (parts of 10–50 GB) | CC BY 4.0 | Yes |
| FLARE22 labelled [84] | CT | Abdominal organs | 50 (1.5 GB) | CC BY 4.0 | Yes; check source cases |
| MSD [76] | CT, MRI | 10 tasks | n/c | CC BY-SA 4.0 | Yes, same licence |
| VerSe [77] | CT | Vertebrae | 374 scans, 355 patients | CC BY-SA 4.0 | Yes, same licence |
| CTSpine1K [78] | CT | Vertebrae | n/c | CC BY-NC-SA | Non-commercial |
| CTPelvic1K [79] | CT | Pelvis | n/c (17 GB) | CC BY 4.0 on Zenodo | Partly; draws on other sources, check |
| Knee CT, Almaty [89] | CT | Manual bone masks and 3D models | 112 series, 57 patients (125 GB) | CC BY 4.0 | Yes; published 2026-12-20, not yet vetted |
| RibFrac / RibSeg [81][82] | CT | Fractures / ribs | n/c | CC BY-NC 4.0 | Non-commercial |
| ATM'22 [85] | CT | Airways | n/c (about 68 GB) | CC BY 4.0 | Yes |
| TopCoW [86] | CTA, MRA | Circle of Willis | n/c | Custom; commercial use needs permission | Read the terms; head data |
| ImageCAS [98] | CTA | Coronaries | n/c | Access by email or Kaggle; licence unverified | No, until confirmed |
| AbdomenAtlas 1.1 [83] | CT | 25 | 9,262 | CC BY-NC-SA 4.0, gated | No; gated terms restrict further |
| ToothFairy [88] | Dental CBCT | Jaw, teeth | n/c | CC BY-NC-SA on the challenge pages; confirm at download | Non-commercial; face region |
| DeepFluoro [87] | CT and real fluoroscopy | Pelvis | 6 CTs, 366 X-rays | CC BY-NC 4.0 | Internal test only |
| VSDFullBody [90] | Post-mortem CT | Whole body | n/c (116 GB) | CC BY-NC-SA | Non-commercial |
| OAI-ZIB-CM [99] | Knee MRI | Bone, cartilage | n/c | CC BY-NC 4.0 (mirror) | Non-commercial |
| IXI [94] | Brain MRI | None (images) | n/c | CC BY-SA 3.0 | Yes legally; faces present |
| fastMRI [95] | MRI | None (raw data) | n/c | Data agreement, internal use | **No** |
| OASIS [96] | Brain MRI | Varies | n/c | Data agreement restricting derivatives | **No** |
| MedSegBench [91] | Mixed 2D | Mixed | n/c | CC BY-NC 4.0 | Non-commercial |
| Visible Human [92][93] | CT, MRI, photos | None supplied | 2 bodies | NLM terms, no registration | Yes, with NLM credit and no implied endorsement |

BTCV, LiTS, BraTS, ACDC, M&Ms, SKM-TEA data and OpenNeuro licences were **not confirmed**. Do not redistribute derivatives until checked. NCI Imaging Data Commons is the best source of real DICOM: over 95% of its data is CC BY, and each series records its own licence [97].

**Three cautions**

1. *Contaminated tests.* TotalSegmentator was trained on its own dataset. Scoring it there measures regression, not accuracy. Use independent sets such as CT-ORG and SPIDER for accuracy claims, and check for overlap.
2. *A licence is not a privacy waiver.* CC BY covers copyright. Exclude heads and faces from public demos.
3. *Model licences differ from data licences.* TotalSegmentator's main tasks are Apache 2.0, but several others, including `appendicular_bones` (forearm, hand, lower leg, foot), need a separate licence that is free only for non-commercial use [133].

## Part D. Privacy, regulation and safety

### D1. Privacy

| Jurisdiction | Key rule | Consequence |
|---|---|---|
| **Colombia: data** | Health and biometric data are sensitive; processing is prohibited without an exception such as explicit authorisation (Ley 1581, arts. 5–6) [101]. The person must be told they need not authorise it (Decreto 1377, art. 6) [102]. Minors' data needs a representative's authorisation and the child's best interests (art. 12) [102] | Explicit, separate consent for cloud use; no pre-ticked box |
| **Colombia: transfers** | Transfers to countries without adequate protection are prohibited, except with express and unequivocal authorisation, among others (art. 26) [101]. SIC's 2017 list includes the EU and US, not China [103]. A processor contract changes the notice and consent rules for *transmisión* (Decreto 1377, arts. 24–25) [102]. SIC endorsed model clauses in December 2025 [104] | Confirm the current consolidated list. Block China-hosted endpoints for patient data |
| **Colombia: AI** | SIC Circular 002 of 2024 requires necessity and proportionality, a prior impact study where high risk is likely, and privacy by design. In doubt about serious harm, abstain [105] | Write a short impact study before enabling cloud use |
| **Colombia: clinical records** | Records are private and reserved; third parties need patient authorisation (Resolución 1995 de 1999 [107]; Ley 1751, art. 10 [106]; Ley 2015 de 2020, arts. 6–7 [109]). Resolución 1888 de 2025 sets the interoperable summary [110]. A 2026 draft would replace Resolución 1995 [108] | Do not act as a clinical record; keep patient-controlled copies |
| **EU** | Health data is a special category (GDPR art. 9). The household exemption does not cover those who *provide the means* of processing (recital 18). Processors need a contract (art. 28); transfers need adequacy, safeguards or explicit informed consent (arts. 44–49) [120]. Berlin's authority called DeepSeek's app transfers to China unlawful in 2025 [17]. The EU-US framework stood at last check, with an appeal pending [121] | A hosted demo accepting uploads would make the operator a controller. Do not offer one |
| **US** | HIPAA binds covered entities and their business associates. Safe Harbor lists full-face photographs "and any comparable images", device serials and unique identifiers [122] | A private operator is probably outside HIPAA (needs review); a clinic using the tool is not |

**Bills to watch.** We found no enacted Colombian AI law. Bill 043 of 2025 reportedly lapsed in June 2026 [112]. Senate bill 216 of 2026, on AI in health, had a hearing on 19 October 2026 and awaited first debate [111]. A reform of Ley 1581 (bill 282 of 2026) is pending [113]. CONPES 4144 is policy, not law [114].

**De-identification.** Follow DICOM PS3.15 Annex E: clean headers, private tags and burned-in text. The "Clean Recognizable Visual Features" option may need human approval [134]. Tag removal is not enough for heads: face recognition matched CT-derived faces at 78% and MRI at 97–98% in one study, and at 5% and 8% after defacing [135]. Another matched 97% of head-and-neck CTs before defacing and 4% after [136]. Defaced MRI may still be partly recoverable with diffusion models [137]. **Head and face content must never go to a cloud provider.**

### D2. Medical-device regulation

**The test is intended purpose, not technology or price.** A disclaimer helps only if features, screenshots and marketing agree with it.

| | What makes it a device | Useful boundary |
|---|---|---|
| **US** | Software that processes or analyses a medical image for a medical purpose stays a device; "making measurements" and "identifying normal/abnormal structures" are examples. Creating 3D models from CT to plan orthopaedic or dental surgery is a listed device function. Recommendations to patients also meet the definition [123] | FDA's 2022 policy lists as non-device general patient education, and display "not intended for diagnostic image review", such as patient consultation with a persistent on-screen notice [124] |
| **EU** | Rule 11: information used for diagnostic or therapeutic decisions is class IIa or higher [127]. Guidance asks whether software goes beyond storage and display and acts for the benefit of individual patients [128] | Cosmetic alteration of data does not readily qualify, and atlases are not for individual patients [128]. **A patient-specific model is closer to the line than an atlas** |
| **Colombia** | Decreto 4725 de 2005 includes software proposed by the manufacturer for diagnosis, supervision or treatment, and also "investigación… de la estructura anatómica" [116]. INVIMA confirms intended use decides [115] | The anatomy wording is broad; get a local opinion |

Precedents: Axial3D's segmentation service was cleared for treatment planning, with physical replicas usable for diagnostic purposes (K221511) [125]. MySegmenter was cleared for pre-operative planning and education (K242647) [126]. **Education alongside planning did not avoid clearance.** Mimics clearances were not reviewed.

Changes in progress:

- **EU:** the Commission proposed in December 2025 to make software class I by default. It was still a proposal at last check [129]. Regulation 2026/1744 set the new AI Act dates [130], and medical devices reportedly remain under the full high-risk regime [129].
- **Colombia:** a draft decree would replace Decreto 4725 and define software as a medical device [117]. It was reportedly notified to the WTO in May 2026 [118]. INVIMA's July 2026 AI circular covers its own staff and contractors, not products [119].

**How comparable projects word it**

- 3D Slicer: "NOT approved for clinical use"; compliance is the user's responsibility [131].
- OHIF: "NOT F.D.A. cleared or CE Marked" [132].
- TotalSegmentator: "not a medical device and is not intended for clinical usage" [133].

**Features to keep out:** disease detection, normal/abnormal flags, surgical planning tools, implant sizing, cutting guides, treatment suggestions, urgency triage, and "clinically accurate" claims. **Volumes and distances are a grey area**, because FDA names measurement as image analysis [123]. Show them as approximate properties of the *model*, off by default in patient view.

**If clinical use were ever intended:** a legal manufacturer, a quality system (ISO 13485), software lifecycle (IEC 62304), risk management (ISO 14971), clinical evaluation, post-market surveillance and cybersecurity, then 510(k), CE marking or INVIMA registration. This list is general knowledge, not checked against current editions. Keeping requirements, a risk log and test evidence from the start is cheap and avoids rework.

### D3. Safety and ethics risks

| Risk | Mitigation |
|---|---|
| **False reassurance**: a clean model looks healthy | State "this model does not look for disease". Say what is not shown |
| **Alarm**: a rough or missing part looks like disease | Mark artefacts and cut-off anatomy; use neutral colours |
| **Over-trust in realism** | Default to a plain "model" look, with QC colours and source slices one click away. Photorealism is opt-in and watermarked. We found no direct evidence on photorealistic renders and patients |
| **Incidental findings**: common, over a third of chest CTs in one review [138] | Never detect or hint at them; refer to the official report |
| **Left/right error** | Hard gate, burned-in labels, both clinician and patient view conventions stated |
| **Wrong vertebral level** | "Estimated" label; no planning use |
| **Face re-identification** | Remove facial skin by default; never export or upload it |
| **Minors** | Guardian consent, no cloud, no public sharing |
| **Missed care** | No urgency language; direct questions to the clinician |

There is a real benefit to protect. In a 51-patient randomised trial, counselling with a 3D-printed model improved shared decision-making and lowered anxiety [139]. That was **surgeon-led**, with a modular model, so it supports a clinician-present mode more than unsupervised patient use.

## Recommendations for this project

**1. LLM boundaries.** The LLM may explain, suggest, plan within fixed tools and raise warnings. It may not segment, measure, decide side, clear a QC failure or name disease. The full pipeline works with no LLM.

**2. Privacy posture.** Default is L0, fully offline, with templates or a local 4B model for text. Cloud is opt-in per provider and per study, starts at L1, and shows the exact payload before sending. Patient data goes only to endpoints on an allow-list recording contract, retention, region and review date. DeepSeek's hosted API is limited to demo and synthetic data. Free API tiers are blocked.

**3. Verification stack, in order**

1. Phantom regression suite in CI.
2. Geometry and orientation gates that stop the pipeline.
3. Mesh-to-mask round trip: volume, 95th percentile and maximum deviation.
4. Rule checks: completeness, components, laterality, minimum volume, counts, HU range.
5. Contour overlay montage from the *final* mesh, with human sign-off.
6. Three-state status per structure, saved in a machine-readable QA report.
7. *Later:* augmentation agreement, SegAE, a second model, then VLM review if it proves itself on corrupted masks.

Items 1–6 are the minimum before showing a model to anyone.

**4. Golden dataset**

| Tier | Content | Use |
|---|---|---|
| G0 | Generated phantoms | Every commit; exact truth |
| G1 | About 10 cases from the TotalSegmentator small subset and 5 from MRI v3, no heads | Regression |
| G2 | About 5 each from CT-ORG, SPIDER and LIDC-IDRI | Independent accuracy; real DICOM ingestion |
| G3 | 2–3 torso, spine or pelvis cases from G1/G2 | Public demos, with attribution |
| Internal only | DeepFluoro; VerSe transitional-vertebra cases if identifiable | X-ray projection and numbering tests |

Record DOI, version, licence and checksum per case.

**5. Positioning text (draft, for review)**

> **open3DviewDoctor is research and educational software. It is not a medical device and has not been cleared, approved or certified by the FDA, INVIMA or any other authority, and it is not CE marked. Do not use it for diagnosis, treatment, surgical planning or any clinical decision. The 3D model is an approximate, computer-generated reconstruction. It may be incomplete or wrong, it does not look for disease, and the absence of a visible problem does not mean there is none. The original images and your clinician's report always take priority.**

> **open3DviewDoctor es un software educativo y de investigación. No es un dispositivo médico, no ha sido autorizado, aprobado ni certificado por el INVIMA, la FDA ni ninguna otra autoridad, y no cuenta con marcado CE. No lo use para diagnóstico, tratamiento, planeación quirúrgica ni decisiones clínicas. El modelo 3D es una reconstrucción aproximada generada por computador. Puede estar incompleto o ser incorrecto, no busca enfermedades, y que no se vea un problema no significa que no exista. Las imágenes originales y el informe de su médico siempre tienen prioridad.**

Persistent on-screen notice: "For information only. Not for diagnostic use." / "Solo informativo. No apto para uso diagnóstico."

The product name contains "Doctor", and the brief targets "medical professionals". Both pull towards a medical purpose. Describe the clinician view as "for discussion, teaching and research", and consider renaming before any public release.

## Open questions / needs legal or clinical review

1. Does a patient-specific educational viewer fall within Decreto 4725's anatomy wording, and does publishing source code count as supply? (Colombian counsel)
2. Is a cloud LLM call a *transferencia* or a *transmisión*, and do standard vendor terms satisfy Decreto 1377 art. 25?
3. What is SIC's current consolidated adequacy list?
4. Does an unmonetised GitHub release count as "in the course of a commercial activity" under the MDR?
5. Does Gemini's "clinical practice" prohibition [9] block even L1 explanations in a clinician view?
6. What tolerance per structure is acceptable for education? (radiologist)
7. Are the patient texts understandable and safe in Colombian Spanish? (patients and a clinician)
8. Do volumes belong in the patient view at all?
9. How good is a quantised local model at constrained explanation? No reliable evidence found; test it.

## Sources

Checked 2026-12-26. "(s)" means only a search summary or abstract was read.

1. https://platform.claude.com/docs/en/models/overview
2. https://platform.claude.com/docs/en/build-with-claude/vision
3. https://platform.claude.com/docs/en/manage-claude/api-and-data-retention
4. https://developers.openai.com/api/docs/models
5. https://developers.openai.com/api/docs/guides/images-vision
6. https://developers.openai.com/api/docs/guides/your-data
7. https://help.openai.com/en/articles/8660679 (s)
8. https://aistudio.google.com/docs/models
9. https://aistudio.google.com/docs/terms
10. https://docs.cloud.google.com/docs/security/compliance/hipaa (s)
11. https://api-docs.deepseek.com/quick_start/pricing
12. https://api-docs.deepseek.com/guides/vision
13. https://api-docs.deepseek.com/updates
14. https://cdn.deepseek.com/policies/en-US/deepseek-privacy-policy.html
15. https://cdn.deepseek.com/policies/en-US/deepseek-open-platform-terms-of-service.html
16. https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash
17. https://www.datenschutz-berlin.de/fileadmin/user_upload/pdf/pressemitteilungen/2025/20250627-BlnBDI-Press-Release_DeepSeek.pdf (s)
18. https://docs.grok.com/developers/faq/security
19. https://docs.mistral.ai/admin/monitor-comply/zero-data-retention
20. https://www.alibabacloud.com/help/en/model-studio/data-retention-policy (s)
21. https://openrouter.ai/docs/guides/features/zdr (s)
22. https://docs.litellm.ai/blog/security-update-march-2026
23. https://labs.cloudsecurityalliance.org/research/csa-research-note-litellm-ai-gateway-critical-vuln-chain-202/ (s)
24. https://arxiv.org/abs/2509.25559 (s)
25. https://radaibench.org/articles/why-impressive-radiology-ai-scores-fall-apart-on-real-ct-reports/
26. https://pubs.rsna.org/doi/10.1148/radiol.240955 (abstract)
27. https://doi.org/10.3390/diagnostics15151919 (abstract)
28. https://arxiv.org/abs/2508.00549
29. https://arxiv.org/abs/2604.27720 (abstract)
30. https://arxiv.org/abs/2512.04238 (abstract)
31. https://arxiv.org/abs/2605.08787 (abstract)
32. https://arxiv.org/abs/2612.03972 (abstract)
33. https://arxiv.org/abs/2605.11224
34. https://arxiv.org/abs/2603.24649
35. https://arxiv.org/abs/2502.02673
36. https://arxiv.org/abs/2411.02753
37. https://arxiv.org/abs/2601.14406 (abstract)
38. https://developers.google.com/health-ai-developer-foundations/medgemma/model-card
39. https://arxiv.org/abs/2604.05081 (abstract)
40. https://huggingface.co/unsloth/medgemma-1.5-4b-it-GGUF
41. https://huggingface.co/unsloth/medgemma-2-E4B-it-GGUF
42. https://huggingface.co/Qwen/Qwen3.5-9B ; https://huggingface.co/unsloth/Qwen3.5-9B-GGUF ; https://huggingface.co/unsloth/Qwen3.5-4B-GGUF
43. https://github.com/ibrahimethemhamamci/CT-CHAT
44. https://huggingface.co/GoodBaiBai88/M3D-LaMed-Phi-3-4B
45. https://huggingface.co/MagicXin/Med3DVLM-Qwen-2.5-7B ; https://huggingface.co/microsoft/llava-med-v1.5-mistral-7b
46. https://huggingface.co/microsoft/rad-dino
47. https://doi.org/10.1016/j.landig.2025.100960 (abstract, via https://eprints.whiterose.ac.uk/id/eprint/238195)
48. https://www.auntminnieeurope.com/imaging-informatics/artificial-intelligence/article/15751893/can-aigenerated-translations-be-trusted-for-reports (s)
49. https://pmc.ncbi.nlm.nih.gov/articles/PMC11182665/ (Metrics Reloaded, partly read)
50. https://arxiv.org/abs/2410.02630 (abstract)
51. https://doi.org/10.1186/s41205-018-0030-y
52. https://doi.org/10.1186/s41205-024-00210-5
53. https://arxiv.org/abs/2406.14486
54. https://arxiv.org/abs/2512.15921 (abstract)
55. https://doi.org/10.3390/tomography10120150 (abstract)
56. https://doi.org/10.1109/tmi.2017.2665165 (reverse classification accuracy, abstract)
57. https://arxiv.org/abs/2511.09588
58. https://neurips.cc/virtual/2026/poster/139654 (abstract)
59. https://doi.org/10.3389/fninf.2020.00018 (abstract)
60. https://arxiv.org/abs/2312.06358 (s)
61. https://doi.org/10.1002/ajpa.23431 (abstract)
62. https://github.com/google-deepmind/surface-distance
63. https://www.fda.gov/media/154729/download (s)
64. https://www.dicomstandard.org/activity/wgs/wg-17
65. https://www.iso.org/standard/75143.html (s)
66. https://www.rsna.org/en/practice-tools/RSNA-ACR-3D-printing-registry (s)
67. https://zenodo.org/records/10047292
68. https://zenodo.org/records/10047263
69. https://zenodo.org/records/22688334
70. https://zenodo.org/records/14710732
71. https://zenodo.org/records/7262581
72. https://doi.org/10.7937/tcia.2019.tt7f4v7o
73. https://doi.org/10.7937/K9/TCIA.2015.LO9QL9SX
74. https://doi.org/10.7937/TCIA.2019.IX49E8NX
75. https://github.com/neheller/kits23
76. http://medicaldecathlon.com/
77. https://github.com/anjany/verse
78. https://github.com/MIRACLE-Center/CTSpine1K
79. https://zenodo.org/records/4588403
80. https://zenodo.org/records/10159290
81. https://zenodo.org/records/3893508
82. https://zenodo.org/records/5336592
83. https://huggingface.co/datasets/BodyMaps/AbdomenAtlas1.1Mini (s)
84. https://zenodo.org/records/7860267
85. https://zenodo.org/records/6590774
86. https://zenodo.org/records/15692630
87. https://github.com/rg2/DeepFluoroLabeling-IPCAI2020 (counts: https://pypi.org/project/diffdrrdata/)
88. https://toothfairy3.grand-challenge.org/ ; https://ditto.ing.unimore.it/toothfairy2/
89. https://zenodo.org/records/25245227
90. https://zenodo.org/records/8270365
91. https://zenodo.org/records/13359660
92. https://www.nlm.nih.gov/research/visible/getting_data.html
93. https://www.nlm.nih.gov/databases/download/terms_and_conditions.html
94. https://brain-development.org/ixi-dataset/
95. https://fastmri.med.nyu.edu/
96. https://sites.wustl.edu/oasisbrains/
97. https://learn.canceridc.dev/
98. https://github.com/XiaoweiXu/ImageCAS-A-Large-Scale-Dataset-and-Benchmark-for-Coronary-Artery-Segmentation-based-on-CT
99. https://huggingface.co/datasets/YongchengYAO/OAIZIB-CM
100. https://docs.monai.io/en/stable/metrics.html (s; older versions read)
101. http://www.secretariasenado.gov.co/senado/basedoc/ley_1581_2012.html
102. https://cancilleria.gov.co/normograma/compilacion/docs/decreto_1377_2013.htm
103. https://cancilleria.gov.co/normograma/compilacion/docs/circular_superindustria_0005_2017.htm
104. https://sedeelectronica.sic.gov.co/sites/default/files/normativa/Circular%20Externa%20003%20de%202025.pdf
105. https://cancilleria.gov.co/normograma/compilacion/docs/circular_superindustria_0002_2024.htm
106. http://www.secretariasenado.gov.co/senado/basedoc/ley_1751_2015.html
107. https://normograma.invima.gov.co/normograma/compilacion/docs/resolucion_minsalud_r1995_99.htm
108. https://minsalud.gov.co/Normativa/proyactadm/PR%20HISTORIA%20CLINICAAJUSTADO22072026_20260722151143.pdf (s)
109. http://www.secretariasenado.gov.co/senado/basedoc/ley_2015_2020.html
110. https://www.minsalud.gov.co/sites/rid/Lists/BibliotecaDigital/RIDE/DE/DIJ/resolucion-1888-de-2025.pdf (s)
111. https://www.senado.gov.co/index.php/el-senado/noticias/7657-comision-septima-del-senado-avanza-en-la-regulacion-de-la-inteligencia-artificial-en-salud
112. https://porcontar.com/blog/ley-inteligencia-artificial-colombia/ (s; secondary)
113. https://www.cerlatam.com/wp-content//uploads/2026/09/P.L.E.282-2026SC-PROTECCION-DE-DATOS-PERSONALES-3-1.pdf (s)
114. https://cancilleria.gov.co/normograma/compilacion/docs/conpes_dnp_4144_2025.htm (s)
115. https://www.invima.gov.co/productos-vigilados/dispositivos-medicos/preguntas-frecuentes-dispositivos
116. https://normograma.invima.gov.co/normograma/compilacion/docs/decreto_4725_2005.htm
117. https://consultorsalud.com/wp-content/uploads/2025/12/PD-Regimen-Sanitario-Dispositivos-Medicos.pdf (draft decree, third-party copy)
118. https://obsidianri.com/blog/life-sciences-regulatory-compliance-south-america (s; secondary)
119. https://www.invima.gov.co/biblioteca/download/145291 (copy without a circular number)
120. https://eur-lex.europa.eu/eli/reg/2016/679/oj
121. https://www.wilmerhale.com/en/insights/blogs/wilmerhale-privacy-and-cybersecurity-law/20251201-european-court-of-justice-to-review-challenge-to-eu-us-data-privacy-framework (s)
122. https://www.ecfr.gov/current/title-45/section-164.514
123. https://www.fda.gov/media/109618/download (Clinical Decision Support Software, January 2026)
124. https://www.fda.gov/media/80958/download (Device Software Functions, September 2022)
125. https://www.accessdata.fda.gov/cdrh_docs/pdf22/K221511.pdf
126. https://www.accessdata.fda.gov/cdrh_docs/pdf24/K242647.pdf
127. https://eur-lex.europa.eu/eli/reg/2017/745/oj
128. https://health.ec.europa.eu/latest-updates/update-mdcg-2019-11-rev1-qualification-and-classification-software-regulation-eu-2017745-and-2025-06-17_en (wording read from a May 2025 pre-publication draft at https://www.pharmadeutschland.de/redakteur_filesystem/user_upload/31/2025.05.22_COM_MDCG-2019-11_rev1_v4_TC.doc; check against the final)
129. https://www.gleisslutz.com/en/know-how/radical-simplification-mdr-and-ivdr-and-broad-inapplicability-ai-act-medical-devices-and-ivds
130. https://eur-lex.europa.eu/eli/reg/2026/1744/oj
131. https://slicer.readthedocs.io/en/latest/user_guide/about.html
132. https://docs.ohif.org/faq
133. https://github.com/wasserth/TotalSegmentator (accuracy: https://doi.org/10.1148/ryai.230024, abstract)
134. https://dicom.nema.org/medical/dicom/current/output/chtml/part15/sect_E.3.html (s)
135. https://doi.org/10.1016/j.neuroimage.2022.119357 (abstract)
136. https://arxiv.org/abs/2508.13914 (abstract)
137. https://arxiv.org/abs/2501.18834 (abstract)
138. https://doi.org/10.1136/bmj.k2387 (abstract)
139. https://doi.org/10.1001/jamanetworkopen.2025.13187 (abstract)
140. https://www.rsna.org/news/2024/november/ai-influences-diagnostic-decisions (s)
141. https://www.gibsondunn.com/eu-ai-act-omnibus-agreement-postponed-high-risk-deadlines-and-other-key-changes/
