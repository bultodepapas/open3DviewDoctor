# Research report 11: single vertebrae and discs from spine MRI

Checked and measured on 2026-12-27. Continues the spine rows of [report 01](01-segmentation-models.md). The question: which released model separates the parts of the spine on MRI, may be used commercially (decision 18), and works on ordinary scans with thick slices?

Conventions:

- "Published" means stated by the authors. "Measured" means run by this project in its lab container on public data: RTX 3060 Ti (8 GB), 10 threads of a Ryzen 5 5500, with other jobs running at the same time. Times are therefore upper values.
- Reading a licence is not legal advice.

## Key findings

- **TotalSpineSeg is the new default for the spine on MRI.** It had the best outlines and every level name right in all 16 images measured: 42 of 42 vertebral bodies on a set that its authors do not name as training data, and 34 of 34 vertebrae on both the T1 and the T2 images of the other set.
- **The old result was worse than it looked.** The general model `total_mr` outlines the vertebral bodies and leaves out most of the arches and processes. Mean distance to the hand-drawn vertebrae: 7.1 mm. With the spine model: 0.4 mm.
- **SPINEPS** outlines well and splits a vertebra into body, arch and processes, but on 3 of 5 patients it counted the levels differently, and it takes sagittal T1 and T2 only.
- **`vertebrae_mr` of TotalSegmentator** is the second choice. It names vertebrae on images that TotalSpineSeg cannot read, gives no discs, and mixed up neighbours in some scans.
- **Level names stay estimates.** All three models count from what they see.
- **No usable model was found** for the nerve roots of the lower back on MRI, or for the bones of the limbs on MRI. On CT, MOOSE has the bones below knee and elbow.

## 1. The models

| Model | What it gives on spine MRI | Input | Code, weights | Training data | Commercial use |
| --- | --- | --- | --- | --- | --- |
| **TotalSpineSeg** 20261119, weights r20260730 [1, 2] | Each vertebra C1 to L5 with its arch, each disc from C2-C3 to L5-S1, sacrum, cord, canal | Any contrast and orientation, 1 mm grid | LGPL-3.0, both | Whole-spine set of OpenNeuro (CC0) [3], SPIDER (CC BY 4.0) [4], Spine Generic. Sacrum labels partly from sets with restricted or non-commercial terms (GoldAtlas, SynthRAD2023) | Yes by its licence, as a separate program. The sacrum's sources need the same legal look as those of MOOSE |
| **SPINEPS** 2.1.3 [5, 6] | Vertebrae split into body, arch and processes; discs, end plates, sacrum, cord, canal | Sagittal T2w and T1w only | Apache-2.0 | SPIDER, and the German National Cohort (data on application) | Yes |
| **TotalSegmentator** 2.18.0, `total_mr` [7] | All vertebrae as one label, all discs as one, sacrum, cord | Any, 1.5 mm | Apache-2.0 | Own set | Yes |
| **TotalSegmentator** 2.18.0, `vertebrae_mr` [7] | Each vertebra C1 to L5 and the sacrum. No discs, no canal | Any, 1.5 mm | Apache-2.0, an open task | 1076 subjects | Yes |
| VIBESegmentator [8] | Vertebrae of the trunk | Made for VIBE sequences | Apache-2.0 | Population studies | Yes, but not made for spine protocols |
| SPIDER baseline [4] | Lumbar vertebrae, discs, canal, without level names | Sagittal T1w, T2w | Apache-2.0 | SPIDER | Yes; the newer models include its data |
| Spinal Cord Toolbox [9] | Cord, canal, rootlets C2 to C8 | Mostly cervical | LGPL-3.0 | Several | Yes, for the neck only |

Published accuracy: TotalSpineSeg identifies 96.2 % of vertebrae on MRI [2]; SPINEPS reaches a vertebra Dice of 0.93 on SPIDER [6].

**Not found:** a released model for the nerve roots of the lower back, or for ligaments and facet joints as parts of their own, with usable terms.

## 2. Test data

| Set | Content | Independence |
| --- | --- | --- |
| `lower-spine-t2-bodies` [10], CC0 | T2 of the lower spine, 2 × 1.25 × 1.25 mm, vertebral bodies drawn by hand | Not named among the training data of any model above |
| `spider-validation` [4], CC BY 4.0 | Sagittal T1 and T2 of the lower back, 3.3 to 4.8 mm slices, vertebrae, discs and canal | **Not independent.** TotalSpineSeg and SPINEPS were trained with SPIDER |
| `idc-mr-spine` ([report 09](09-more-public-data.md)) | Cervical, thoracic and lumbar studies from hospitals | No truth. Looked at only |

**A trap in the first set.** Its files carry no axes: the header is a plain grid, which reads as RAS, while the back of the body lies at the other end. Fed as it is, TotalSpineSeg called the aorta "canal" and found no arches, and `vertebrae_mr` found almost nothing. The axes were corrected (front and back from the anatomy; left and right are assumed) and those runs thrown away. A user's NIfTI file with a wrong header will fail in the same way.

## 3. Measurements

Six cases of the first set (the first six) and five patients of the second (the first five of its folder list, one T1 and one T2 each). Dice; mean surface distance; 95th percentile of the surface distance, in mm; means over all parts. Versions as in section 1, nnU-Net 2.9.2; PyTorch 2.16.0, SPINEPS with 2.8.0.

**Vertebral bodies, T2, not training data (6 cases, 42 vertebrae).** The truth holds bodies only, so each result was cut to the box around the true body plus 5 mm. Part of an arch stays inside that box and counts as error for every model: compare the rows with each other, not with other tables.

| Model | Found | Level right | Dice | Mean | 95th |
| --- | --- | --- | --- | --- | --- |
| TotalSpineSeg | 42 of 42 | 42 | **0.904** | **1.11** | **4.00** |
| `vertebrae_mr` | 42 of 42 | 41 | 0.875 | 1.38 | 4.93 |
| SPINEPS | 42 of 42 | 42 | 0.858 | 1.76 | 6.70 |

**Whole vertebrae, discs and canal, SPIDER (5 patients, 34 vertebrae and 34 discs per sequence).** TotalSpineSeg and SPINEPS were trained with this set, so the figures favour them.

| Structure | Model | Found, T1 / T2 | Level right, T1 / T2 | Dice, T1 / T2 | Mean, T1 / T2 | 95th, T1 / T2 |
| --- | --- | --- | --- | --- | --- | --- |
| Vertebra | TotalSpineSeg | 34 / 34 | 34 / 34 | **0.914 / 0.905** | **0.36 / 0.41** | **1.73 / 2.08** |
| Vertebra | `vertebrae_mr` | 32 / 34 | 28 / 26 | 0.854 / 0.808 | 1.36 / 1.74 | 6.37 / 7.69 |
| Vertebra | SPINEPS | 34 / 34 | 18 / 14 | 0.837 / 0.837 | 1.06 / 1.08 | 3.93 / 3.93 |
| Disc | TotalSpineSeg | 34 / 34 | 34 / 34 | **0.884 / 0.870** | **0.42 / 0.47** | **1.46 / 1.58** |
| Disc | SPINEPS | 34 / 34 | 18 / 14 | 0.786 / 0.810 | 0.90 / 0.81 | 2.78 / 2.70 |
| Canal with cord | TotalSpineSeg | 5 / 5 | – | **0.909 / 0.910** | **0.39 / 0.40** | **2.03 / 2.18** |
| Canal with cord | SPINEPS | 5 / 5 | – | 0.847 / 0.901 | 0.79 / 0.49 | 3.05 / 2.48 |
| All vertebrae as one | TotalSpineSeg | 5 / 5 | – | **0.923 / 0.914** | **0.33 / 0.40** | **1.58 / 2.04** |
| All vertebrae as one | `total_mr`, the old default | 5 / 5 | – | 0.767 / 0.758 | 7.01 / 7.13 | 30.7 / 30.5 |
| All discs as one | `total_mr`, the old default | 5 / 5 | – | 0.702 / 0.702 | 1.51 / 1.54 | 3.73 / 3.75 |

"Found" means an overlap of more than 0.5 Dice with one part of the result. "Level right" counts up from the sacrum and takes the lowest free vertebra as L5; the sets give no names of their own. TotalSpineSeg counts in the same way, so a person with one vertebra more or less than most would not show up here.

**What the pipeline delivers** after merging and bringing the labels to the grid of the images, on the T2 images of the five patients: vertebrae 0.907, 0.41 mm, 2.12 mm; discs 0.878, 0.46 mm, 1.58 mm; canal with cord 0.913, 0.39 mm, 2.10 mm; all 34 levels right. On three cases of the first set: 0.907 against 0.905 for the model alone. The steps after the model cost nothing measurable.

**Time and memory**, other jobs running beside them:

| Model | Time | GPU memory, peak |
| --- | --- | --- |
| TotalSpineSeg | 64 to 67 s for one image, 178 s for ten in one job | 5.0 to 5.1 GB for one image, up to 7.0 GB for ten (whole device) |
| SPINEPS | 31 to 134 s per image | 3.8 to 7.3 GB (its own memory), with single vertebrae one at a time |
| `vertebrae_mr` | 12 to 21 s | 2.9 to 3.3 GB (whole device) |
| `total_mr` | 19 to 42 s | 2.5 to 3.5 GB (whole device) |

**Not measured:** cervical and thoracic scans against a truth, scans after an operation, and any scanner that is in neither set.

## 4. What was built

- The task for MRI stays `total_mr`, for everything around the spine. When it finds vertebrae, a second step runs **TotalSpineSeg** in its own environment, as a separate program.
- If that gives nothing usable, **`vertebrae_mr`** names the vertebrae, and discs and cord stay those of `total_mr`. If that fails too, the run keeps the result of `total_mr`. The spine step can never stop a run.
- A voxel that both models claim goes to the spine model. Its result is used only if it covers at least half of the vertebrae that `total_mr` outlined and names at least two.
- Specks are left out and listed: below 1 mL of a structure of `total_mr`, 5 mL of a large organ, 0.1 mL of the spine model. In one public scan 1.1 mL "of liver" on the wrong side of the spine had stopped the whole run at gate 2.
- The labels are brought from the model's 1 mm grid to the grid of the images with a blur of 0.6 mm, so that its steps do not show. The labels on the 1 mm grid are kept as well (`spine-1mm.nii.gz`).
- `provenance.json` and the `making` record of `run.json` say which model gave each structure.
- **Every level is called an estimate**, on CT too. The model counts; it does not read the report.

Two public studies, run through the whole pipeline before and after. The later run also holds the changes to filling and meshing that others made on the same day.

| Study | Before | After |
| --- | --- | --- |
| `lumbar-hitachi`, sagittal T2 | 18 structures; one "vertebrae", one "discs" | 27: T10 to L5, eight discs, sacrum, canal, cord, and muscles and vessels |
| `cervical-siemens`, the axial T2 that series selection picks | 19 structures; one "vertebrae", one "discs" | 26: C7 to T12 from `vertebrae_mr`; discs still one |
| `cervical-siemens`, its sagittal T2 picked by hand | Stopped at gate 2 by a speck called "liver" | 42: C6 to L1, 15 discs, canal, cord |

## 5. What it cannot do

- **Axial stacks with thick slices.** TotalSpineSeg gave no result on the axial T2 of one cervical study, and `vertebrae_mr` did. Series selection picked that axial stack although a sagittal T2 was there. For the spine the sagittal stack is the better one.
- **Levels.** Nothing in a scan of the lower back alone proves which vertebra is L5. A person with one vertebra more or less than most shifts the whole row.
- **Between slices.** With 4 or 5 mm between sagittal slices, the arches and processes on the sides are mostly the model's idea of a vertebra. Their surfaces are tier B.
- **S1** is part of the sacrum here.

## 6. CT, limbs and joints

- **CT of the spine** needs no second model: `total` already names C1 to S1 one by one, checked on a public chest and abdomen CT where L5 to C6 came out as separate structures. The open task `vertebrae_body` adds the discs, `vertebrae_pp` repairs mix-ups between neighbours [7]; both are next steps, not measured.
- **CT of the limbs.** `total` knows the thigh bone, the upper arm and the hip, and nothing below the knee or the elbow. On a public CT of a lower leg the run ended "complete" with no structure at all. The model with those bones in TotalSegmentator (`appendicular_bones`) needs a paid licence. MOOSE's `clin_ct_peripheral_bones` [11] has them (code Apache-2.0, weights CC BY 4.0, some source data non-commercial). The labels that the archive itself offers for this scan were made with it and hold the shin bone, the calf bone and the foot. Not installed or measured here.
- **MRI of limbs and joints.** No released model with usable terms covers them in general. `total_mr` has the thigh bone, upper arm, hip, shoulder blade and collar bone. CASIMIR [12] (Apache-2.0) has long bones, but from children and one kind of contrast-enhanced sequence. SegmentAnyBone is for non-commercial use.

## Sources

All read on 2026-12-27.

1. https://github.com/neuropoly/totalspineseg – code, licence, classes, training data; release r20260730
2. https://doi.org/10.1007/s00330-026-13008-2 – TotalSpineSeg paper (figure taken from report 01; the publisher's page did not answer on the day)
3. https://openneuro.org/datasets/ds005616
4. https://doi.org/10.5281/zenodo.10159290 – SPIDER, data; baseline: https://github.com/DIAGNijmegen/SPIDER-Baseline-IIS
5. https://github.com/Hendrik-code/spineps
6. https://doi.org/10.1007/s00330-024-11155-y – SPINEPS paper (preprint https://arxiv.org/abs/2402.16368)
7. https://github.com/wasserth/TotalSegmentator – tasks and licences, version 2.18.0
8. https://github.com/robert-graf/VIBESegmentator
9. https://github.com/spinalcordtoolbox/spinalcordtoolbox
10. https://doi.org/10.5281/zenodo.22304
11. https://github.com/ENHANCE-PET/MOOSE
12. https://huggingface.co/fjhorvath/casimir
