# Segmentation models and achievable accuracy

Scope: open models and frameworks that turn CT, MRI and X-ray images into labelled anatomy, what accuracy they reach, and which of them fit one RTX 3060 Ti (8 GB VRAM), a 6-core CPU and ~47 GB RAM.

Research date: 2026-12-26

Conventions used here:

- **Dice** is volume overlap (0–1). **NSD** is the share of the surface that lies within a stated tolerance. **HD95** is the 95th-percentile surface distance in mm.
- "TS" is TotalSegmentator.
- "(unverified)" means not confirmed from a primary source.
- "(inference)" means our own conclusion from cited facts.
- **No figure below was measured on our hardware.** Every runtime and memory number comes from another GPU or CPU, named where it matters.

## Key findings

- **TotalSegmentator is the right primary model for CT, but its current release does not reliably fit 8 GB.** Version 2.18.0 (2026-08-12) is the latest on PyPI [2]. Its default mode needs 6.1 GB VRAM on a small scan, 8.5 GB on a medium one and 11.4 GB on a large one [1].
- **This problem has a fix that is not released yet.** The v3 development branch replaces five networks with one and reports 6.2 GB VRAM and 14 s on a 512×512×807 CT (RTX 3090) [4]. Several 2026 papers already benchmark "v3.1", but it is not on PyPI.
- **CPU-only operation is realistic for CT.** TS v3.1 reports 280 s at full resolution and 108 s in `--fast` mode for the same large CT on a 10-core CPU [4].
- **`--fast` is a preview mode.** Mean Dice falls from 0.924 to 0.846 at 3 mm and to 0.667 at 6 mm [3].
- **Published scores do not support a sub-voxel claim.** TS reports NSD at a 3 mm tolerance, which is two voxels at its 1.5 mm working resolution [3][6]. A defensible statement is "about ±1 model voxel (1–1.5 mm) on average for large bones and organs in thin-slice CT, with larger local errors" (inference; section 8).
- **MRI is clearly weaker than CT and depends on the sequence.** Small organs and veins in `total_mr` score about 0.6–0.8 Dice, while large bones, liver and spleen score above 0.9 [3].
- **Agreement between models is not proof of correctness.** Four models trained on the TS dataset share the same rib and vertebra errors [73]. TS and CADS also fail on the same scans when a volume is mirrored [72].
- **A wrong left/right orientation is a silent failure.** On mirrored CTs, both models assign left and right by image side and lose the spleen entirely (Dice 0.00) [72]. Orientation needs its own check before segmentation.
- **LLM-driven prompting works, but not for thin structures.** An MCP agent that drives nnInteractive reached mean Dice 0.81–0.84 without guidance, at about 4 minutes per image (API cost $1.29–1.46 with Claude Code). Vessels and nerves often stayed below 0.55 [46].
- **The best interactive model has non-commercial weights.** nnInteractive code is Apache-2.0 and its weights are CC BY-NC-SA 4.0 [44]. It must be an optional download, not a bundled dependency.
- **"Open" often applies only to the code.** Several TS sub-tasks need a licence key (heart chambers, limb bones, body composition) [1]. CADS uses a custom licence unless `-license open` is passed [14].
- **Lesions are far less reliable than anatomy.** Tumour and bone-lesion Dice in one broad benchmark was roughly 0.3–0.7 for automatic models [27]. The product should not present automatic lesion masks as findings.

## 1. Whole-body CT models

### 1.1 Comparison

| Model | Structures | Licence: code / weights | VRAM (test GPU) | Runtime | Reported accuracy | Maintained? |
|---|---|---|---|---|---|---|
| TS 2.18.0 `total`, 1.5 mm | 117 | Apache-2.0 / open for this task | 6.1–11.4 GB (RTX 3090) [1] | 1m17s–3m32s [1] | v1 paper: Dice 0.943, NSD@3mm 0.966 [6] | Yes, Aug 2026 release |
| TS 2.18.0 `--fast`, 3 mm | 117 | same | 5.2–7.5 GB (RTX 3090) [1] | 34 s–1m23s [1] | v1 paper: Dice 0.840 [6] | Yes |
| TS v3.1 (branch, unreleased) | 119 | Apache-2.0 / CC BY 4.0 [3] | 5.6–6.2 GB; fast 1.7 GB (RTX 3090) [4] | 10–14 s; CPU 109–280 s [4] | v3: Dice 0.924, NSD@3mm 0.96 [3] | Yes, commit 2026-12-22 |
| CADS | 167 | Apache-2.0 / custom, CC BY-NC-SA or CC BY-SA [14][16] | Not published | Not published | 117 shared targets: 90.5% vs 88.1% for TS; all 167: 85.9% [15] | Yes, Nov 2026 |
| MOOSE 4.0.1 | 21 CT models; `clin_ct_anatomy` has 127 labels | Apache-2.0 / CC BY 4.0 [17][18] | v3.2.2: 4.5–8.5 GB (RTX 4090) [10] | v3.2.2: 67–115 s [10] | Not captured | Yes, Dec 2026 |
| FennecSeg | 14-, 26- or 7-label models and others | Apache-2.0 / Apache-2.0 [21] | 3.2–6.2 GB (RTX 4070) [20] | ~1.1–1.2 s per model [20] | Abdomen 0.884, spine 0.894, thorax 0.917 [20] | Yes, Dec 2026 |
| SegLite-CT | 117 | Repo not reachable / Apache-2.0 tag, but "research use only" text [23] | 1.0–1.9 GB (TITAN V) [22] | 0.55–0.67 s; CPU 7.8–29 s [22] | 0.812 (3 mm), 0.842 (1.5 mm) vs TS 0.930 [22] | New, Dec 2026 |
| Skellytour | 60 bones, cortical and trabecular | Apache-2.0 [25] | ≥8 GB recommended | Not captured | Dice 0.94–0.96, NSD ≥0.99 on three datasets [25] | Unclear |
| NV-Segment-CT (VISTA3D) | 132 (117 automatic) + clicks | NVIDIA Open Model License [28][30] | 12.6–21.1 GB for 10–50 classes [10] | 1–9 min (V100) [27] | Similar to nnU-Net on average [27] | Yes, 2026 |
| NV-Segment-CTMR | 345+ CT and MR | NVIDIA non-commercial [29] | Not published | Not published | See model card [29] | Yes |
| SAT | 497, text prompts | No weight licence found (unverified) | ~24 GB (Nano), ~34 GB (Pro) [31] | – | See paper [31] | Unclear |
| VoxTell v1.1 | Free text | Apache-2.0 / CC BY-NC-SA 4.0 [34] | 12 GB at 10 prompts, 22 GB at 40 [10] | – | 70.9 mean Dice on unseen datasets [33] | Yes, 2026 |
| BiomedParse v2 | 200+ tasks, text | Apache-2.0 / CC BY-NC-SA 4.0, gated [32] | Not published | – | See paper [32] | Yes, Sept 2026 |
| SuPreM / AbdomenAtlas | 25 organs | CC BY-NC-ND 4.0 in repo; model card says Apache-2.0 [35] | – | – | – | Licence conflict unresolved |

FennecSeg and SegLite-CT were trained on the TS dataset, so they are speed alternatives and not independent second opinions [20][22].

### 1.2 TotalSegmentator in detail

**Released version (2.18.0).** `total` covers 117 CT classes and `total_mr` covers 50 MR classes. It writes DICOM SEG and RTSTRUCT, produces a JSON run report, and includes an MCP server since 2.18.0 [1].

*Open sub-tasks useful to us* [1]:

- Lung vessels and airways (`lung_vessels`).
- Liver segments and liver vessels.
- Teeth, with FDI numbering, pulps and canals.
- Craniofacial structures, head-and-neck bones, vessels and muscles.
- Ventricle parts, abdominal muscles, trunk cavities.
- `vertebrae_pp_refined`, which reduces mix-ups between neighbouring vertebrae.
- `hip_implant`, lung nodules, kidney cysts.

The documentation warns that tasks trained on small separate datasets, including `liver_segments`, `liver_vessels` and `hip_implant`, should be expected to be less robust [1].

*Sub-tasks that need a licence key* [1] (free for academic and non-commercial use, paid for commercial use):

- High-resolution heart chambers, coronary arteries, aortic sinuses.
- `appendicular_bones`: forearm, hand, lower leg and foot bones.
- Tissue types (fat and muscle), CT brain structures, face, thigh and shoulder muscles.

`brain_aneurysm` is CC BY-NC 4.0 with no commercial option [1].

*Privacy.* TS sends anonymous usage statistics unless `send_usage_stats` is set to false in its config file [1]. A self-hosted medical tool should disable this by default.

*Known defects documented by the authors* [8]: rib starts near the spine are always slightly truncated, the rib end at the costal cartilage is ill-defined, and colon and small bowel are confused.

**Version 3 (development branch)** [3][4]:

- One network for 119 classes. It adds a 13th rib pair, and `vertebrae_L6` replaces `vertebrae_S1`. **Label IDs shift, so we must store structures by name or SNOMED code, never by integer ID.**
- `total_mr` grows to 73 classes with individually labelled vertebrae.
- Training adds 291 paediatric CTs, 249 paediatric MRs and 246 whole-body MRs. The dataset is public: 1,939 CTs, CC BY 4.0 [9].
- `total_highres` (0.75×0.75×1.0 mm) needs a licence and used 23.4 GB VRAM, so it is out of reach.

**Streaming fix for v2.** nnU-Net 2.9 added streaming inference [11]. A merged pull request on the v3 branch reports that the same five v2 networks then need 2.9–4.5 GB VRAM and 4.2–9.2 GB RAM [5]. This makes 8 GB workable even if v3 slips.

### 1.3 CADS

CADS uses nine nnU-Nets at 1.5 mm for 167 structures from head to knee, developed on 22,022 CTs [14][15]. Across 18 datasets it averaged 2.4 Dice points higher and 3.96 mm lower HD95 than its TS baseline [15]. It covers heart chambers, myocardium, pulmonary artery and brain tissue, some of which TS puts behind a licence key.

Weights come in three variants: `reference` (custom licence, **the default**), `research` (CC BY-NC-SA 4.0) and `open` (CC BY-SA 4.0). The authors say `open` may be weaker for some head-and-neck structures [14]. The headline accuracy describes the reference model, not `open`.

CADS was partly trained on TS data and pseudo-labels, so it is only partly independent of TS [15].

### 1.4 MOOSE and Skellytour

- **MOOSE `clin_ct_anatomy`** (127 labels) was trained on the separate ENHANCE.PET cohort, which makes it the most independent open full-body comparison to TS that we found. Its documentation still describes it as being tested [18][19].
- **MOOSE `clin_ct_peripheral_bones`** (31 labels, including tibia, fibula, carpals and tarsals) is an open alternative to the licensed TS limb task [18].
- **Use MOOSE 4.x only.** Four CT models in versions up to 3.2.2 could swap left and right [17].
- Part of the ENHANCE.PET source data is CC BY-NC although the weights are CC BY 4.0. A commercial user would need legal advice on this.
- **Skellytour** separates cortical from trabecular bone, which is useful for rendering. It was trained on 90 multiple-myeloma patients [25], so generalisation should be tested.

### 1.5 Frameworks and backbones

- **nnU-Net v2** is the base of nearly every tool listed here. Current version: 2.9.2 (2026-12-23). It excludes PyTorch 2.9.x [13], which has a 3D-convolution memory regression [34].
- **ResEnc presets** give small gains for much more training memory. The standard configuration trains in 7.7 GB, ResEnc M needs 9.1 GB, L 22.7 GB and XL 36.6 GB. On KiTS, ResEnc L reached 88.17 Dice versus 86.04 [12]. Only the standard configuration can be trained locally.
- **MedNeXt** [37] and **STU-Net** [36] are Apache-2.0 but had no repository activity since late 2024.
- **Merlin** (MIT) is mainly a vision-language model [38]. **CT-FM** (MIT) is a pretraining backbone with a segmentation checkpoint [39]. Neither replaces TS.

### 1.6 What is new in 2026

- Resampling and post-processing, not the networks, were the bottleneck. Networks account for 13% of TS 2.18 runtime [20]. Streaming cut end-to-end time from 69–162 s to 5.8–11 s when combined with a single network [10].
- FlashSegmentator reports the same Dice as TS on all 117 structures at 6.4× the throughput on a T4 [24].
- SegLite-CT has 4.2 million parameters and runs in a browser, including on a phone in 8.2 s [22].
- Nearest-neighbour upsampling of label maps costs about 0.5–0.9 Dice points and creates staircase boundaries [10]. **This matters directly for our meshes:** surfaces are better built from upsampled probabilities than from upsampled labels (inference).

## 2. MRI models

| Model | Coverage | Licence | Hardware | Reported accuracy |
|---|---|---|---|---|
| TS `total_mr` | 50 (v3: 73) | Apache-2.0 code; open task [1] | As TS | Paper: 0.839 mean Dice [7] |
| MRSegmentator 2.0 | 40 organs, MR and CT; 10 body-composition classes | Apache-2.0 [49] | Memory-saving flags, CPU option [49] | Liver 0.82–0.96, adrenals 0.56–0.69, portal/splenic vein 0.64–0.78 [50] |
| VIBESegmentator | 71 MR / 72 CT incl. body composition | Apache-2.0 [51] | ≥8 GB GPU [51] | 0.90 internal, 0.81 on AMOS [51] |
| MRAnnotator | 44 | Repository not located (unverified) | – | 0.878 internal, 0.875 external [52] |
| TotalSpineSeg | Vertebrae, discs, cord, canal | LGPL-3.0 [53] | README asks for PyTorch <2.6 [53] | Vertebra identification 96.2% MRI, 92.9% CT [54] |
| SPINEPS | Vertebra instances and substructures, sagittal T2w | Apache-2.0 [55] | – | Vertebra Dice 0.933 [55] |
| SynthSeg | Brain, any contrast | Apache-2.0 [56] | ~15 s GPU, ~1 min CPU [56] | See paper [57] |
| FastSurfer | 95 brain classes, T1w 0.7–1 mm | Apache-2.0 [58] | 1 mm: 2 GB (partial GPU) or 6 GB VRAM; 12 GB recommended [58] | See repository |
| OpenMSK | Knee bones, cartilage, menisci | Not confirmed (unverified) | – | 0.84–0.98 on 20 knees [59] |

**Sequence dependence.** MRSegmentator scores 0.85 on T2-HASTE and 0.91 on in-phase images from the same cohort [50]. TS on knee MRI reached a mean Dice of 0.829 in an independent study [86].

**Structure dependence.** Results file on the TS v3 branch (it does not state which model version it describes) [3]:

- Good: liver 0.96, femur 0.94–0.96, aorta 0.93, spleen 0.93, vertebrae 0.92.
- Moderate: discs 0.87, tibia 0.83, scapula 0.73–0.76.
- Poor: pancreas 0.70, adrenals 0.72, iliac veins 0.60–0.69, serratus 0.23, foot phalanges 0.09.

**Practical limits**

- Routine clinical MRI often has 3–6 mm slices. Surfaces between slices are then interpolated, not observed. No model restores that information.
- SynthSeg depends on an old TensorFlow stack and has had no updates since July 2024. It needs its own container.
- FastSurfer's surface pipeline needs a free FreeSurfer licence. The volumetric segmentation does not [58].
- **Gap:** we did not find a maintained, open, general cardiac MRI model with confirmed weights. Shoulder and hip rely on `total_mr` bones; no dedicated cartilage or labrum model was confirmed.

## 3. Specialised structures

| Area | Open options | Evidence and caution |
|---|---|---|
| Vertebrae | TS `vertebrae_pp_refined`; SPINEPS; TotalSpineSeg; VerSe dataset | C4–C6 are the weakest vertebrae for several models [20]. Off-by-one labelling is the main risk |
| Ribs | TS, CADS, FennecSeg `ribs26` | Dice between models ranged from 65% to 95% [73] |
| Teeth and jaws | TS `teeth` and `craniofacial_structures`; DentalSegmentator | DentalSegmentator weights are CC BY 4.0 [60]; external Dice 94.2%, NSD 98.4%, but only 5 classes [61]. ToothFairy: 443 CBCTs [62] |
| Coronary arteries | TS `coronary_arteries` (licensed); ImageCAS dataset [65] | Needs contrast and preferably ECG gating |
| Aorta | TS; AortaSeg24 (100 CTAs, 23 zones, public implementations) [64] | – |
| Circle of Willis | TopCoW data and top algorithms [63] | >90% Dice on CTA/MRA |
| Airways, lung vessels | TS `lung_vessels` | ATM'22 is the reference benchmark (500 CTs) [67] |
| Lung lobes, nodules | TS `total`, `lung_nodules` | Lobes robust; nodules are findings, not anatomy |
| Liver segments, vessels | TS `liver_segments`, `liver_vessels` | Flagged as less robust by the authors [1] |
| Kidney tumours | KiTS23 dataset and nnU-Net baselines [87] | ~0.88 mean Dice in-distribution with ResEnc L [12] |
| Brain tumours | BraTS orchestrator (Apache-2.0) [66] | Containers of winning algorithms; needs the four standard MRI sequences; mostly GPU |
| Fetal brain | SynthSeg-derived research model [68] | Out of scope for a first version |

**Lesions.** In the VISTA3D benchmark, automatic models scored 0.59–0.68 on hepatic tumours, 0.44–0.48 on colon tumours and 0.34–0.49 on bone lesions [27]. Lesion display should be opt-in, clinician-confirmed and visually distinct from anatomy.

## 4. Interactive and promptable models

| Model | Prompts | Weights licence | 8 GB fit | Notes |
|---|---|---|---|---|
| nnInteractive v2.0 (2026-12-16) | ± points, boxes, scribbles, lasso, initial mask | CC BY-NC-SA 4.0 [44] | Yes: 4.9–7.2 GB in typical tests; worst case 14.1 GB, or 6.7 GB with the cache in host memory [45] | Best evidence; HTTP server and OHIF/Slicer clients |
| MedSAM2 | Box, 2D propagation | Conflict: CC BY-SA tag, but text restricts to research and education [42] | Likely (small SAM2.1-tiny base; unverified) | No pushes since July 2025 |
| SAM-Med3D-turbo | Points | Apache-2.0 [41] | Likely (unverified) | 57.8% after ten points [45] |
| SegVol | Text, points, boxes | None stated for weights [40] | Unverified | Stale since 2024 |
| NV-Segment-CT | Points | NVIDIA Open Model License [28] | Single-class use unverified | Commercial use allowed |
| SAM 3 | Text, points | Custom SAM License, gated [43] | Unverified | 2D/video; needs far more prompts [45] |

**nnInteractive accuracy.** On 31 held-out datasets, one point gave 64.6% Dice, two corrections raised this to 80.3% and ten to 89.6%. Scribbles reached 92.5%. MedSAM2 reached 58.5% after ten points [45].

**LLM-driven prompting.** The DKFZ `nninteractive-agent` exposes nnInteractive through an MCP server with 19 tools (Apache-2.0 code) [47]. Results on 14 images and 51 targets [46]:

- Mean Dice 0.814 (Claude Code with Opus 5.5) and 0.842 (Codex) without guidance; 0.847 and 0.855 with guidance. A single click gave 0.709.
- Portal and hepatic veins scored 0.27–0.53, the optic nerve 0.02–0.34 and the spinal cord 0.46–0.55.
- When the agent's own notes expressed uncertainty, Dice was about 0.7, versus above 0.9 otherwise. This is a usable signal for human review.
- Rendered views of the patient image go to the LLM provider. This needs explicit consent and de-identification.

The sample is small and the study used nnInteractive v1.0.

**A useful pattern.** MedSAM2-Anatomy derives prompts from a TS mask and fuses both results. On hip MRI, median Dice rose from 0.71 to 0.92 and HD95 fell from 22.0 to 5.0 mm [48].

## 5. 2D X-ray

- **CXAS** (MIT for code and weights) segments 187 frontal and 177 lateral chest structures, detects 132 landmarks, writes DICOM SEG and can run on CPU [69].
- **TorchXRayVision** (Apache-2.0) includes a chest anatomy segmentation network [70].

Both produce overlapping 2D masks. They give no depth and cannot by themselves yield a patient-specific 3D model. A 2D overlay is the honest output for a single radiograph. We found no comparable general model for limb radiographs in this search.

## 6. Licences

Code, weights and training data must be tracked separately.

| Category | Components |
|---|---|
| Safe defaults (permissive code and weights) | TS open tasks, MOOSE (note NC source data), FennecSeg, MRSegmentator, VIBESegmentator, SPINEPS, SynthSeg, FastSurfer volumetric, DentalSegmentator, CXAS |
| Usable with share-alike or copyleft duties | CADS `open` (CC BY-SA 4.0), TotalSpineSeg (LGPL-3.0) |
| Commercial use allowed under custom terms | NV-Segment-CT |
| Key required; paid for commercial use | TS licensed sub-tasks |
| Non-commercial only | nnInteractive, VoxTell, BiomedParse v2, CADS `research`, NV-Segment-CTMR |
| Unclear; do not ship | SAT, SegVol weights, SuPreM, MedSAM2, SegLite-CT, MRAnnotator |

Recommended handling:

- Do not bundle weights. Download them at install time and show the licence.
- Keep a machine-readable manifest per model: version, checksum, licence, commercial flag.
- Put non-commercial models behind an explicit switch that is off by default.
- Record the model manifest in every exported result.

None of these tools makes our product a medical device. TS states that it is not one, although it is a component of FDA-approved products [1].

## 7. Compute reality on our hardware

**What fits in 8 GB** (from published figures; to be measured)

| Workload | Expected fit |
|---|---|
| TS 2.18 `total` default | Small scans only; larger ones need `--roi_subset`, `--force_split`, `--body_seg` or streaming |
| TS 2.18 `--fast` | Yes, but up to 7.5 GB leaves almost no headroom |
| TS v3.1 | Yes, 5.6–6.2 GB |
| CADS, MOOSE 4.x | Probably with sequential sub-models (unverified) |
| nnInteractive v2 | Yes, if nothing else holds the GPU |
| MRSegmentator, VIBESegmentator | Borderline; VIBESegmentator states 8 GB as its minimum |
| FastSurfer 1 mm | Yes, with view aggregation on CPU |
| FennecSeg, SegLite-CT | Yes |

**What does not fit:** VISTA3D multi-class automatic mode, SAT, VoxTell with 10 or more prompts, TS `total_highres`, training ResEnc M or larger.

**Operating rules** (inference)

- The card is shared between LXC containers, so VRAM use by other services is subtracted. A single job queue with a GPU lock is required. Two models must never load together.
- Peak system RAM matters too: TS 2.18 used 13–32 GB on whole-body scans in one benchmark [10]. Limit the pipeline to one heavy job at a time on this 47 GB node.
- On an out-of-memory error, fall back in order: streaming or split mode, region subset, CPU at full resolution. Use `--fast` last, and label the result as a preview.
- Pin PyTorch and avoid 2.9.x. TotalSpineSeg and SynthSeg need separate environments.

**CPU fallback.** Published CPU times for TS v3.1 come from a 10-core i9-9900X [4]. Our 6-core Ryzen 5 5500 will probably be slower. For planning, assume 5–10 minutes for a large CT (inference, to be measured). SegLite-CT is the fastest CPU preview at 7.8 s on 16 cores [22], subject to its unclear licence.

## 8. Achievable accuracy

### 8.1 By structure class, thin-slice CT, in-distribution

| Class | Typical Dice | Comment |
|---|---|---|
| Liver, spleen, lungs, aorta | 0.96–0.98 [8] | Reliable |
| Kidneys | ~0.94 [8] | Reliable |
| Large bones | ~0.94–0.96 [25] | Reliable; joint surfaces need checks |
| Lumbar vertebrae | ~0.96 [8] | Labelling errors matter more than shape |
| Cervical vertebrae (C4–C6) | 0.87–0.89 [8] | Adjacent levels may merge |
| Colon, duodenum | 0.84–0.90 [8] | Bowel confusion is common |
| Pancreas, gallbladder, portal vein, adrenals | 0.88–0.91 [8] | Contrast dependent |
| Thin vessels, nerves | Often <0.6 when prompted interactively [46] | Not dependable |

The values marked [8] are from the TS v1 test set, which resembles its training data. Expect lower values on other scanners and patients.

Dice hides surface error. In thin structures a one-voxel shift causes a large drop, while a large organ can score 0.97 with a local error of several millimetres.

### 8.2 Surface error in millimetres

- A dedicated nnU-Net on elbow CT reached a mean surface distance below 0.2 mm, relative to manual segmentation [76].
- In sheep femora compared with a contact scanner, CT models had a mean error of 0.15 mm and MRI models 0.23 mm [77]. This used threshold segmentation of cadaver bones, which is close to ideal.
- TS v2 shows focal errors at the acetabulum that need post-processing [78].

So sub-millimetre *average* error is possible for bone with a dedicated high-resolution model and thin slices. General models working at 1.5 mm have not shown this. We found no study that reports TS surface error in mm across the skeleton.

### 8.3 What degrades accuracy

| Factor | Evidence |
|---|---|
| Paediatric patients | TS v1/v2 abdominal Dice 0.73 in children vs 0.81 in adults [71]. v3 adds paediatric data |
| Pathology | On 30 pathological chest CTs: TotalChest 0.898, CADS 0.845, TS 0.828. On public data TS scored 0.939 [26] |
| Contrast phase | Kidney models trained on one phase degrade markedly on others [74] |
| Slice thickness | Orbital segmentation was more repeatable at ≤1 mm than at ≥2 mm [75]. No direct TS study found |
| Radiation dose | Kidney Dice 0.948 at full dose, 0.921 at a simulated 10% [85] |
| Orientation | Mirrored CT: both kidneys swapped in every case, liver 0.33–0.40, spleen 0.00 [72] |
| Metal | No quantitative study found. Expect local failure near implants (inference) |
| Partial field of view | Truncated organs and miscounted vertebrae are expected (inference). No number found |

### 8.4 What we can honestly claim

1. "Labels are produced by research models and have not been validated for this patient."
2. For CT with slices ≤1.5 mm: large bones and solid organs are "approximately within 1–1.5 mm on average, with possible larger local errors" (inference).
3. For thicker slices, state the slice thickness as the lower limit of detail in that direction.
4. Never claim sub-voxel accuracy, surgical-planning accuracy or lesion detection.
5. Mesh smoothing must not hide this. Report the deviation between the smoothed mesh and the original mask.

## 9. Consensus, uncertainty and quality control without ground truth

**What works**

- **Pairwise Dice between model predictions** is a simple and robust failure detector in a multi-dataset benchmark [79].
- **Reverse classification accuracy (RCA)** predicts Dice without ground truth [80]. A 2026 version adds conformal guarantees [81]. It needs a small reference database.
- **Consistency under augmentation** correlates with segmentation quality for TS [82].
- **Feature-distance methods** flag out-of-distribution scans [83].
- **VLM mask comparison.** Label Critic chose the better of two masks in 96.5% of cases [84]. This suits an LLM as a second reader that ranks candidates, not as a measuring tool.
- SynthSeg provides its own QC scores [56].

**What does not work**

- **Consensus among related models.** In a six-model study on chest CT, four models trained on TS data shared rib and vertebra errors. Agreement for vertebrae T6–T9 ranged from 0% to 95% [73].
- **Treating every disagreement as an error.** Heart Dice between models was 75–90%, partly because the definitions differ [73].
- **Mirroring as test-time augmentation** for left/right classes. Models like TS are usually trained without mirroring because it makes left/right labels ambiguous [72].

**Proposed QC sequence** (inference)

1. Before segmentation: check geometry, slice spacing, missing slices and orientation headers.
2. Orientation sanity check: liver on the right, spleen and cardiac apex on the left. On conflict, stop and ask. True situs inversus exists, so do not auto-correct.
3. Anatomical rules: vertebra order and count, rib pairing, one connected component where expected, volumes within plausible ranges, contact with the scan border.
4. Second model for selected structures: compute Dice and surface distance, and map differences onto the mesh.
5. Image agreement: overlay mask contours on the source slices and check the intensity gradient at bone surfaces.
6. Report a per-structure status (green, amber or red) with the reason. Do not show one global accuracy number.

## Recommendation for this project

### Shortlist

| Role | Choice | Reason |
|---|---|---|
| **Primary CT** | TS 2.18.0 now, moving to v3.1 when it is on PyPI | Broadest open coverage, active, DICOM SEG output, will fit 8 GB |
| **CT add-ons** | TS `vertebrae_pp_refined`, `lung_vessels`, `liver_segments`, craniofacial and teeth tasks | Open licence, same tool |
| **CT consensus, first** | MOOSE 4.x `clin_ct_anatomy` | Most independent training data. Needs a hands-on quality check |
| **CT consensus and gap filler** | CADS with `-license open` | Extra structures, including heart chambers |
| **Limb bones** | MOOSE `clin_ct_peripheral_bones`; Skellytour as comparison | Avoids the licensed TS task |
| **Primary MRI** | TS `total_mr` | One toolchain with CT |
| **MRI consensus** | MRSegmentator; VIBESegmentator for VIBE/Dixon | Apache-2.0, separate training |
| **Spine MRI** | TotalSpineSeg, SPINEPS | Better level labelling |
| **Brain MRI** | FastSurfer for good T1w; SynthSeg for other contrasts | Fits 8 GB, or CPU for SynthSeg |
| **Knee MRI** | OpenMSK, after licence check | Cartilage and menisci |
| **Dental CBCT** | DentalSegmentator, plus TS `teeth` | CC BY 4.0 weights |
| **Interactive correction** | nnInteractive v2.0 server, optional and off by default | Best accuracy per prompt; non-commercial weights |
| **LLM control** | Follow the `nninteractive-agent` MCP design, with human confirmation | Demonstrated, but weak on thin structures |
| **X-ray** | CXAS, 2D overlay only | MIT, runs on CPU |
| **Fast preview / no GPU** | TS `--fast`; evaluate FennecSeg | Clearly marked as preview |

### Architecture consequences

- Wrap each model as a separate container job with one common output: a label map, a name/SNOMED mapping and a manifest.
- Run one GPU job at a time.
- Keep the soft probabilities where possible, for smoother and more accurate meshes.
- Use LLMs to choose tasks, read metadata, rank candidate masks and explain results. They must not generate geometry.

### Excluded, with reasons

- **SAT, VISTA3D automatic mode, NV-Segment-CTMR:** too much VRAM or unpublished VRAM; the last is also non-commercial.
- **VoxTell:** 12 GB at 10 prompts, non-commercial. Revisit for single prompts on rare structures.
- **BiomedParse v2:** gated, non-commercial weights.
- **SuPreM, SegVol, MedSAM2:** unclear licences or stale.
- **TS `total_highres`:** 23.4 GB VRAM.
- **Training our own large models:** not possible on 8 GB. Small nnU-Net fine-tunes are.

## Open questions / things to verify hands-on

1. Real VRAM, RAM and runtime on the RTX 3060 Ti for TS 2.18 (default, split, streaming), CADS and MOOSE 4.x.
2. TS v3 release date, and whether its final labels match the current branch.
3. Quality of MOOSE `clin_ct_anatomy` and CADS `open` compared with TS on a public test set.
4. Surface error in mm for bones on thin-slice CT with reference masks, before and after mesh smoothing.
5. Effect of slice thickness: resample one thin CT to 1, 3 and 5 mm and compare the surfaces.
6. Behaviour with metal implants, partial field of view and wrong orientation headers.
7. nnInteractive v2 latency and memory while other containers use the GPU.
8. Whether VoxTell with one prompt fits 8 GB.
9. Licences still open: OpenMSK, SegLite-CT, MedSAM2, SuPreM, MRAnnotator.
10. Whether an optional CC BY-NC-SA component affects how we license and distribute the project (legal question).
11. A maintained, open cardiac MRI model.

## Sources

1. https://github.com/wasserth/TotalSegmentator – README, tasks, licences, resource table
2. https://pypi.org/project/TotalSegmentator/ – release 2.18.0
3. https://github.com/wasserth/TotalSegmentator/blob/totalseg_v3/resources/improvements_in_v3.md – v3 changes and accuracy; the MR per-structure results JSON is on the same branch
4. https://github.com/wasserth/TotalSegmentator/blob/totalseg_v3/resources/runtime_v3.1.0.md – v3.1 runtime and memory
5. https://github.com/wasserth/TotalSegmentator/pull/648 – streaming inference for TS
6. https://arxiv.org/abs/2208.05868 – TotalSegmentator CT paper
7. https://arxiv.org/abs/2405.19492 – TotalSegmentator MRI paper
8. https://github.com/wasserth/TotalSegmentator/tree/master/resources – v2 notes, known issues, v1 per-structure results
9. https://zenodo.org/records/22688904 – TS dataset v3.0.0, CC BY 4.0
10. https://arxiv.org/abs/2611.27630 – streaming inference benchmark
11. https://github.com/MIC-DKFZ/nnUNet/blob/master/documentation/how-to/run-inference-streaming.md – nnU-Net streaming guide
12. https://github.com/MIC-DKFZ/nnUNet/blob/master/documentation/resenc_presets.md – ResEnc presets
13. https://github.com/MIC-DKFZ/nnUNet/blob/master/pyproject.toml – version and PyTorch constraint
14. https://github.com/murong-xu/CADS – CADS code and weight variants
15. https://arxiv.org/abs/2507.22953 – CADS paper (journal: https://doi.org/10.1038/s41467-026-78732-1)
16. https://github.com/murong-xu/CADS/blob/main/cads/LICENSE_MODEL – CADS weight licences
17. https://github.com/ENHANCE-PET/MOOSE – MOOSE 4 and left/right warning
18. https://github.com/ENHANCE-PET/MOOSE/blob/main/MODELS.md – MOOSE model list
19. https://huggingface.co/MIC-DKFZ/nnUNet_enhance-pet-1-6k-ct – checkpoint behind `clin_ct_anatomy`
20. https://arxiv.org/abs/2611.38223 – FennecSeg paper
21. https://github.com/pycadd/FennecSeg – FennecSeg code and models
22. https://arxiv.org/abs/2612.32524 – SegLite-CT paper
23. https://huggingface.co/mitrp/seglite-ct – SegLite-CT weights card
24. https://arxiv.org/abs/2611.32208 – FlashSegmentator (abstract only)
25. https://doi.org/10.1148/ryai.240050 – Skellytour paper (code: https://github.com/cpwardell/Skellytour)
26. https://arxiv.org/abs/2612.12612 – TotalChest
27. https://arxiv.org/abs/2406.05285 – VISTA3D paper
28. https://huggingface.co/nvidia/NV-Segment-CT – model card
29. https://huggingface.co/nvidia/NV-Segment-CTMR – model card and licence
30. https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/ – licence text
31. https://github.com/zhaoziheng/SAT – SAT (paper: npj Digital Medicine 2025;8:566)
32. https://github.com/microsoft/BiomedParse – BiomedParse v2
33. https://arxiv.org/abs/2511.11450 – VoxTell paper
34. https://github.com/MIC-DKFZ/VoxTell – code (weights: https://huggingface.co/mrokuss/VoxTell)
35. https://github.com/MrGiovanni/SuPreM – SuPreM and AbdomenAtlas
36. https://github.com/uni-medical/STU-Net – STU-Net
37. https://github.com/MIC-DKFZ/MedNeXt – MedNeXt
38. https://github.com/StanfordMIMI/Merlin – Merlin
39. https://github.com/project-lighter/CT-FM – CT-FM
40. https://github.com/BAAI-DCAI/SegVol – SegVol
41. https://github.com/uni-medical/SAM-Med3D – SAM-Med3D
42. https://huggingface.co/wanglab/MedSAM2 – weights card (code: https://github.com/bowang-lab/MedSAM2)
43. https://github.com/facebookresearch/sam3 – SAM 3 and SAM License
44. https://github.com/MIC-DKFZ/nnInteractive – code (weights: https://huggingface.co/nnInteractive/nnInteractive)
45. https://arxiv.org/abs/2503.08373 – nnInteractive paper, including memory table
46. https://arxiv.org/abs/2610.31080 – nnInteractive agent paper
47. https://github.com/MIC-DKFZ/nninteractive-agent – MCP server and skill
48. https://arxiv.org/abs/2608.00195 – MedSAM2-Anatomy
49. https://github.com/hhaentze/MRSegmentator – code
50. https://doi.org/10.1148/ryai.240777 – MRSegmentator paper
51. https://github.com/robert-graf/VIBESegmentator – code (paper: https://doi.org/10.1007/s00330-025-12035-9)
52. https://arxiv.org/abs/2402.01031 – MRAnnotator
53. https://github.com/neuropoly/totalspineseg – code
54. https://doi.org/10.1007/s00330-026-13008-2 – TotalSpineSeg paper
55. https://github.com/Hendrik-code/spineps – code (paper: https://doi.org/10.1007/s00330-024-11155-y)
56. https://github.com/BBillot/SynthSeg – code
57. https://doi.org/10.1016/j.media.2023.102789 – SynthSeg paper
58. https://github.com/Deep-MI/FastSurfer – requirements and licence
59. https://doi.org/10.1016/j.ocarto.2026.100886 – OpenMSK
60. https://zenodo.org/records/10829675 – DentalSegmentator weights, CC BY 4.0
61. https://doi.org/10.1016/j.jdent.2024.105130 – DentalSegmentator paper (code: https://github.com/gaudot/SlicerDentalSegmentator)
62. https://doi.org/10.1109/tmi.2024.3523096 – ToothFairy challenge
63. https://doi.org/10.1056/aidbp2500994 – TopCoW challenge
64. https://doi.org/10.1016/j.media.2026.104188 – AortaSeg24
65. https://doi.org/10.1016/j.compmedimag.2023.102287 – ImageCAS
66. https://github.com/BrainLesion/BraTS – BraTS orchestrator (paper: https://arxiv.org/abs/2506.13807)
67. https://doi.org/10.1016/j.media.2023.102957 – ATM'22 (abstract only)
68. https://doi.org/10.1016/j.neuroimage.2026.121729 – fetal brain segmentation
69. https://github.com/ConstantinSeibold/ChestXRayAnatomySegmentation – CXAS
70. https://github.com/mlmed/torchxrayvision – TorchXRayVision
71. https://doi.org/10.1007/s10278-024-01273-w – TS in paediatric vs adult CT
72. https://arxiv.org/abs/2611.35838 – mirrored-CT stress test of TS and CADS
73. https://arxiv.org/abs/2512.15921 – six-model comparison on NLST (journal: https://doi.org/10.1117/1.jmi.13.6.062204)
74. https://doi.org/10.1007/s00330-025-11786-9 – kidney segmentation across contrast phases
75. https://doi.org/10.1097/scs.0000000000012681 – orbital segmentation and slice thickness
76. https://doi.org/10.1016/j.jse.2026.02.005 – elbow CT nnU-Net surface error
77. https://doi.org/10.1016/j.medengphy.2011.07.027 – CT and MRI bone models vs contact scanner
78. medRxiv 2026.12.08.26369611 – acetabulum post-processing for TS v2
79. https://arxiv.org/abs/2406.03323 – failure-detection benchmark
80. https://doi.org/10.1109/tmi.2017.2665165 – reverse classification accuracy
81. https://doi.org/10.1109/tmi.2026.3679618 – ConfIC-RCA
82. https://doi.org/10.3390/tomography10120150 – augmentation consistency for TS
83. https://arxiv.org/abs/2611.30582 – feature-distance quality control
84. https://arxiv.org/abs/2411.02753 – Label Critic
85. https://doi.org/10.5213/inj.2651124.062 – simulated dose reduction, KiTS21
86. https://arxiv.org/abs/2508.06076 – TS on knee MRI
87. https://github.com/neheller/kits23 – KiTS23 (VerSe: https://github.com/anjany/verse)
