# Research report 09: more public test data, and what ingest did with it

Checked on 2026-12-27. Continues [report 07](07-public-data.md), which covered body CT with organ labels, lumbar MRI and CT phantoms. This report fills the gaps it left and runs the project's own ingest on what was fetched.

Conventions:

- "Measured" means read from the files on the day. Ingest results come from `trasluz ingest` at commit `e363826`, on an Apple silicon Mac with Python 3.12. The ingest and core packages had not changed at commit `97366d3`, the head when this was written.
- "IDC" is the NCI Imaging Data Commons, data release v26 [1]. It labels the licence per series.
- **Class A:** the licence allows commercial use. **Class B:** research or non-commercial only. Class B data is never redistributed, never the basis of a shipped default, and any result on it is quoted with its licence. Its folders end in `-nc`.
- Reading a licence label is not legal advice, and a licence is not a privacy waiver.
- "Found" means that the record page or its metadata was read and nothing was downloaded.

## Key findings

- **33 folders were fetched, 11.0 GB, 31 of them class A.** They cover MRI of brain, spine, joints and trunk, CT of head, limbs, spine, children, implants and contrast phases, radiographs, unsupported kinds, and most of the awkward DICOM that ingest has to survive.
- **Ingest refused both Hitachi MR studies tested, and it should not.** The files are ordinary single images that also carry a one-item multi-frame sequence. This is the most important fault found.
- **A volume of 1.24 billion voxels is inside the size limit and needs more memory than a laptop has.** Ingest had reached 26 GB when it was stopped.
- **Wrong slices were not let through as geometry.** Every tilted, sheared or incomplete stack among the test cases was stopped. What did get through is the wrong *kind* of series: maximum-intensity slabs, CT fluoroscopy and planning views.
- **Clinical CT with a finer scan of the same bone exists under CC BY 4.0:** dry lumbar vertebrae [2], inner ears [3] and cadaver knees [4]. They allow the error of a model to be measured on real bone.
- **Public does not mean free of identifiers.** One cadaver knee record and five converter test repositories carry a full birth date or a named person in the headers. Those files were deleted and are listed below.
- **The Cancer Imaging Archive forbids reconstructions that let a person be recognised** [5]. For this product that means no skin surface of a head from those collections, in any demo or picture.

## 1. What was looked for

1. MRI beyond the lumbar spine, as DICOM with several series.
2. Radiographs as DICOM.
3. CT of regions and situations not yet covered: head and neck, limbs, labelled spine, contrast phases, low dose, metal, children.
4. DICOM that should make a gate warn or fail.
5. Two scans of the same object, to measure error.
6. Kinds the product does not support, to test the refusal.

Sources searched: the IDC index, Zenodo, university repositories, SourceForge, GitHub converter test sets, and the pages of the usual gated sets.

## 2. What was fetched

Everything is on the lab server under `/srv/viewdoctor/data/public/`. Folders marked "lab" are only there; the rest are also under `data/public/` on the development machine. Every folder has a `SOURCE.md` (origin, licence, series identifiers, citation) and a `SHA256SUMS`, and the checksums were verified on the lab copy.

### Class A

| Folder | Content | Files, MB | Labels |
| --- | --- | --- | --- |
| `idc-mr-spine` | Six studies: cervical (Toshiba, GE, Siemens), thoracic (Philips, Siemens), lumbar (Hitachi) | 1281, 488 | None |
| `idc-mr-joint` | Seven studies: shoulder, two hips, hand, forearm, femur, humerus | 1733, 696 | None |
| `idc-mr-body` | Pelvis (Siemens; WDM at 0.36 T), whole body (GE), neck (Philips) | 1360, 389 | None |
| `idc-mr-brain` | Two studies: GE, Hitachi | 438, 164 | None |
| `liverhccseg` [6] | Abdominal MRI: 12 series of one person, plus NIfTI phases | 497, 236 | Liver, by two radiologists |
| `kneebones3dify` [7] | Knee MRI, 0.35 mm isotropic | 574, 304 | Bones, by a specialist |
| `pediatric-thoracic-dmri` [8] | Chest MRI of one child at two breathing positions | 880, 55 | Ten structures, model draft corrected by a radiologist |
| `sunnybrook-cardiac` [9] | Cine MRI of the heart, two people | 564, 67 | Contours by an expert |
| `idc-ct-head-neck` | Three heads and one neck, gantry tilt −24, −21.5, 22 and 8 degrees | 546, 313 | None |
| `idc-ct-extremity` (lab) | Foot, shoulder, lower limb | 1057, 661 | Model output only |
| `idc-ct-spine` (lab) | Two spines and a lumbar case | 939, 535 | Vertebrae by level in the two spines; model output in the third |
| `idc-ct-pediatric` | Ages 0, 3 and 10 | 230, 136 | Organs, expert contours |
| `idc-ct-multiphase` | One kidney study before, after and late after contrast | 384, 201 | Kidneys, manual or semi-automatic |
| `idc-ct-metal` (lab) | Two people with hip implants, with artefact reduction | 702, 419 | None |
| `idc-ct-vendors` (lab) | Canon, Fujifilm, Hitachi, United Imaging, Imatron, Neusoft | 545, 271 | None |
| `idc-ct-dose-pair` | The same slices at full and simulated low dose | 182, 96 | None |
| `idc-ct-test-retest` | One person scanned twice on one day | 422, 222 | None |
| `idc-ct-mr-phantom` | Porcine phantom by CT and MR | 720, 294 | None |
| `abdomen-phantom-ct` [10] | One phantom, six series, 1 to 5 mm | 412, 217 | None |
| `lumbarsr` (lab) [2] | Dry vertebra: clinical CT in three settings and micro-CT at 0.105 mm | 1114, 1541 | Bone masks, method not stated |
| `leeds-knee-ct` (lab) [4] | Cadaver femur at 0.082 mm | 1013, 2492 | None |
| `leeds-knee` [4] | Surface model of the same knee | 2, 5 | STL |
| `bony-labyrinth` [3] | Inner ear: clinical CT and micro-CT at 0.061 mm, aligned | 7, 52 | Labels and surfaces for both |
| `gnbp1-phantoms` [11] | Generated CT, MR, PET, NM, XA, DX, CR and US with exact truth | 316, 110 | Truth from formulas |
| `idc-radiographs-2` | Cervical, lumbar, sacrum, shoulder, skull, thoracic | 11, 60 | None |
| `lidc-realpairs` [12] | Chest films in two directions for two people who also have a CT | 20, 38 | Lung meshes and organ labels from TotalSegmentator |
| `idc-awkward` | 28 series, one ingest problem each | 829, 189 | — |
| `dcm-qa-more` [13] | Converter test files: tilt, compression, colour, enhanced MR, SEG | 2080, 446 | — |
| `idc-not-images` | 12 DICOM objects without a scanner image | 12, 9 | — |
| `idc-unsupported` | Ultrasound, mammography, PET, nuclear medicine, XA, RF | 287, 48 | — |
| `idc-synthetic-identifiers` | Real images with invented identities | 148, 29 | — |

### Class B

| Folder | Content | Files, MB | Licence |
| --- | --- | --- | --- |
| `chaos-nc` [14] | One abdominal MRI (T1 in and out of phase, T2) with four organs; one CT with liver | 359, 62 | CC BY-NC-SA 4.0 |
| `han-seg-nc` [15] | Head and neck CT and T1 MRI of one person, 30 organs, NRRD | 36, 142 | CC BY-NC-ND 4.0 |

The IDC folders draw on 38 collections. The licence label of each series was checked in the index. For 36 of them the page at The Cancer Imaging Archive was opened and shows CC BY 3.0 or 4.0; the other two supply one non-image object each, published on Zenodo. Several pages carry both versions for different parts; the label of the series is the one recorded.

## 3. Found, not fetched

### Class A

| Set | Content | Size | Why it matters, why it waits |
| --- | --- | --- | --- |
| Rest of LumbarSR [2] | 30 vertebrae, eight clinical settings each | about 26 GB | Error of a bone model against micro-CT with a real sample size. One specimen first |
| Rest of the Leeds knees [4] | 17 knees; most have MRI and CT | 1–5 GB per CT | CT as a reference for MRI bone. The MRI headers need cleaning first, see section 6 |
| spine-generic multi-subject [16] | Cervical cord MRI, 43 sites, NIfTI | about 10 GB | Same protocol on many scanners. Not DICOM |
| MRI-DIR phantom, other positions [17] | Porcine tissue with ten 0.35 mm gold markers | 1.2 GB in all | CT to MR error, once the matching positions are known |
| Pediatric-CT-SEG, the rest (07) | 359 children | 65.7 GB | Three are enough for now |
| MIDI-B [18] | Invented identifiers in many kinds of file | 18.7 GB | The proper test for a de-identification step. Waits until that step exists |
| Knee CT, Almaty (07) | Limb CT with bone masks | 125 GB | The only class A limb CT with corrected bone masks found |
| OpenEar [19] | Temporal bones, cone-beam CT and sections | 59 GB | Small structures. Too large for its use |
| IXI [20] | Brain MRI, NIfTI | not checked | CC BY-SA 3.0. The page does not say that faces were removed |

### Class B

| Set | Content | Licence |
| --- | --- | --- |
| SynthRAD2023 [21] | Paired MR and CT of brain and pelvis; 25.4 GB for training | CC BY-NC 4.0 |
| Low-field knee and heart MRI at 0.55 T [22] | Unusual field strength | CC BY-NC-SA 4.0 |
| WAW-TACE [23] | Four-phase liver CT, 48.2 GB | The record says CC BY 4.0 **and** "scientific research purposes" only. Treated as B until the authors clarify |

### Gaps that remain

- **No class A head or neck CT with organ masks was found.** HaN-Seg is class B.
- **No class A paired CT and MR of a person was found** outside gated sets.
- No class A joint MRI other than the knee was found with bone masks.
- Limb CT with trustworthy bone masks: only the very large Almaty set.

## 4. What ingest did

206 runs, 189 with a study record, 796 stacks, 430 of them marked usable (measured; planning views are counted). Runs took 0 to 15 seconds, except the micro-CT vertebra (58 seconds) and one that was stopped. Some runs used files that were deleted later for privacy (section 6); they are marked †.

### Faults, most important first

| # | What happened | Smallest trigger | Cause, as far as it was checked |
| --- | --- | --- | --- |
| 1 | **Good studies refused.** Both Hitachi MR studies, all 16 series, fail `image_position_present` and `scale_present` | any one file of `idc-mr-brain/brain-hitachi/02-mr-cor-t2-fse` | The images are plain MR Image Storage with one frame and position, orientation and spacing at the top level. They also carry `PerFrameFunctionalGroupsSequence` with one item that holds only coil and diffusion data. `ingest/frames.py` takes its presence as proof of a multi-frame file and looks for geometry only inside it |
| 2 | **Memory.** 1013 slices of 1111 × 1106 reached 26 GB of memory before the run was stopped. No result and no message | `leeds-knee-ct/femur` | 1.24 × 10⁹ voxels is under `max_voxels` (1.5 × 10⁹), so no gate speaks. The limit does not protect a normal machine |
| 3 | **Traceback instead of a refusal.** `trasluz ingest` ends with an uncaught `IngestError` and exit code 1 | any folder of `idc-not-images`, `dcm-qa-more/seg`, `han-seg-nc` | Last line: `trasluz.ingest.errors.IngestError: no readable medical image was found in the input` (`ingest/pipeline.py`, line 61). The refusal is right; `_ingest` in `cli.py` does not catch it. Still so at `97366d3` |
| 4 | **Maximum-intensity slabs accepted as the primary volume**, tier B | `idc-awkward/jpeg-lossless-ct-mip`: 32 slabs, 20 mm thick, 10 mm apart | `ImageType` holds the single value `CT_SOM5 MIP`, which is not recognised as `MIP`. Only `original_images` warns |
| 5 | **CT fluoroscopy accepted as the primary volume**, three slices | `idc-awkward/ct-fluoroscopy` | `ImageType` says `CTINTERVENTION`, `FLUORO`. Neither is a reason to refuse. The second reader could not read it, and that is only a warning |
| 6 | **A good series refused by the second reader** | `idc-awkward/inverted-grey-mr` | Stored as MONOCHROME1. SimpleITK inverts the grey values and our reader does not, so the two disagree (means of 9.27 and 65,525.73) and `second_reader_pixels` fails |
| 7 | **12-bit lossy JPEG cannot be decoded.** Clean refusal by `pixels_decoded` | `idc-awkward/jpeg-lossy-ct`; `dcm-qa-more/jpg/In/dcmtk_extended_fmap` | None of the decoders installed for pydicom reads JPEG Extended at 12 bits. SimpleITK reads the same file. NLST uses this format |
| 8 | **A full study refused by `one_frame_of_reference`** | `idc-ct-dose-pair` | The provider gave each of the 91 images its own frame-of-reference UID. The gate is right by the standard; the collection becomes unusable |
| 9 | **One person taken for two** | Leeds knee MRI † | The knee was registered twice at the scanner, so the headers hold two patient numbers and two birth dates. The gate is right to stop. The message should help the person who knows better |

### Weak spots that are not faults of safety

- **Diffusion is split only sometimes.** `whole-body-ge` and the enhanced files split by b-value. `brain-ge`, `liverhccseg` (72 images, four b-values) and `diffusion-mr` do not and fail `slice_positions_unique`. In `brain-ge` the b-value is only in a private GE field.
- **Heart cine is handled in two ways.** One study splits into 20 phases of 14 slices, all "usable"; the other stays one stack of 200 and fails. Neither says "moving series".
- **Siemens mosaic images give one stack per volume** (31 in `jpeg2000-lossless-mr-dti`), each refused for having one slice. The reason given is true and does not help.
- **Planning views count as usable** when `ImageType` does not say LOCALIZER. They get warnings and mostly a cap at tier B. Many MR studies list two or three such stacks.
- **Sequence labels.** STIR is called PD in five studies (`pelvis-siemens`, `hip-siemens`, `hip-ge`, `hand-ge`, `thoracic-siemens`). In the four headers read (all but `hip-ge`), the inversion time is 150 to 170 ms and `ScanningSequence` does not list IR. Diffusion maps are called T2. A sagittal T1 with an echo time of 27 ms is called PD.
- **The second reader does not run on multi-frame files** (19 runs), and nothing in the tier shows it.
- **PET.** A 275-slice PET series passes every gate as a stack. The study is still refused, because triage takes CT and MR only.
- **A coronal reformat from United Imaging** is marked `ORIGINAL` by the scanner. The code sees that it is a reformat and does not cap its tier.

### What held

- **Gantry tilt:** the four tilted CT studies, two tilted scans from `dcm-qa-more/ct` and 14 synthetic series with a tilt of 20 or 25 degrees all failed `slice_step_along_normal`. The untilted reformats in the same studies passed.
- **Missing slices:** caught in 20 runs. The EAY131 collection often lacks slices: all ten image series of `humerus-siemens`, four of six in `femur-toshiba`.
- **Repeated positions, mixed matrix, mixed spacing, oblique shear:** all refused.
- **Uneven steps:** 6.65 to 6.70 mm is accepted with a warning; synthetic steps of 1 to 6 mm are refused.
- **Compression:** big endian, JPEG Lossless, JPEG 2000, JPEG-LS and RLE were read, also with frames split into fragments. The same enhanced file in five syntaxes gave the same stacks.
- **Two people in one folder:** refused, tested with invented identities.
- **Screen saves, dose reports, colour images, radiographs and every unsupported kind:** refused without a crash.
- **Vendors:** CT from Canon, Fujifilm, GE, Imatron, Neusoft, Philips, Siemens, Toshiba and United Imaging opened, and MR from GE, Philips, Siemens, Toshiba, Canon and WDM. The Hitachi CT failed only for missing slices.

## 5. Proposed test matrix

One dataset per skill, then one per gate. "G" means that a generated file is still needed.

| Skill | First dataset | Also |
| --- | --- | --- |
| `ct-abdomen-pelvis` | `idc-ct-multiphase` | `idc-ct-metal`, `abdomen-phantom-ct`; organs in 07 |
| `ct-bone-extremity` | `idc-ct-extremity` | `leeds-knee-ct`, only after fault 2 |
| `ct-chest` | `idc-ct-test-retest` | Phantom FDA (07) |
| `ct-head-neck` | `idc-ct-head-neck` | `bony-labyrinth`; `han-seg-nc` for masks |
| `ct-spine` | `idc-ct-spine` | `lumbarsr` for measured error |
| `ct-trunk-whole-body` | CMB-LCA case (07) | `idc-ct-pediatric` |
| `mr-abdomen-pelvis` | `liverhccseg` | `idc-mr-body`; `chaos-nc` for masks |
| `mr-brain` | `idc-mr-brain/brain-ge` | `brain-hitachi`, after fault 1 |
| `mr-joint` | `kneebones3dify` | `idc-mr-joint` |
| `mr-spine` | `idc-mr-spine` | SPIDER (07) for masks |
| `xray-2d` | `idc-radiographs-2` | `lidc-realpairs` |
| `unsupported-modalities` | `idc-unsupported` | `idc-not-images`, `gnbp1-phantoms` |
| `read-series` | `idc-awkward` | whole studies in `idc-mr-spine` |

| Gate | Dataset that should trip it |
| --- | --- |
| `one_person` | `idc-synthetic-identifiers`, whole folder |
| `image_position_present`, `scale_present` | `idc-awkward/screen-save-ct`; must **pass** on `brain-hitachi` |
| `not_a_localizer` | `idc-awkward/dose-info-as-ct-image` |
| `localizer_by_description` | `idc-mr-body/pelvis-wdm` |
| `single_channel` | `dcm-qa-more/rgb` |
| `one_frame_of_reference` | `idc-ct-dose-pair` |
| `original_images` | `idc-awkward/jpeg-lossless-ct-mip` |
| `lossless_pixels` | `dcm-qa-more/jpg/In/dcmtk_baseline_fmap` |
| `pixels_decoded` | `idc-awkward/jpeg-lossy-ct` |
| `intensity_direction` | `idc-radiographs-2/thoracic-inverted-grey` |
| `matrix_size_uniform`, `pixel_spacing_uniform` | `idc-awkward/mixed-pixel-spacing-ct-b` |
| `enough_slices` | `idc-awkward/timing-bolus-ct` |
| `slab_depth` | `dcm-qa-more/ct/In/Synthetic/tilt_classic_nospacing_0` |
| `slice_positions_unique` | `idc-awkward/repeated-positions-ct` |
| `no_missing_slices`, `slice_spacing_uniform` | `idc-mr-joint/humerus-siemens` |
| `slice_step_along_normal` | `idc-ct-head-neck/head-tilt-22-ge` |
| `slices_contiguous` | `idc-awkward/uneven-slices-ct-a` |
| `series_is_one_stack` | `chaos-nc/MR/1` or `idc-mr-body/whole-body-ge` |
| `second_reader_pixels` | `idc-awkward/inverted-grey-mr` |
| `second_reader_geometry` | warns on `idc-awkward/ct-fluoroscopy`; a failure needs G |
| `ct_rescale_present` | `dcm-qa-more/ct/In/Synthetic/tilt_enhanced_spacing_0` |
| `scale_unit_stated`, `dicom_facts_available` | `bony-labyrinth/F07/CT` |
| `volume_size_within_limit`, `in_plane_axes_orthonormal`, `orientation_uniform`, `values_finite`, `pixels_not_blank` | Nothing public tripped them. G |

For error on real objects, in order of value: `lumbarsr` (bone against micro-CT), `bony-labyrinth`, `gnbp1-phantoms` (exact truth, also with unequal pixel spacing), `abdomen-phantom-ct` (one object, several slice thicknesses), `idc-ct-test-retest`.

## 6. Do not use

| Set | Reason |
| --- | --- |
| Leeds cadaver knee MRI, record 1604 [4] | Headers carry a birth date that does not look like a placeholder. The 517 files were deleted. The other knees were not opened; check them first. The CT of the same knee has no such field |
| `dcm_qa_agfa`, `dcm_qa_me` [13] | A named person in the headers, and in the first an address field. Deleted |
| `dcm_qa_decubitus`, `dcm_qa_mosaic`, `dcm_qa_ts`, and `philips_fmap.dcm` in `dcm_qa_enh_compressed` [13] | Full birth date and no de-identification mark. Deleted |
| `dcm_qa_idc` [13] | The repository has no licence file |
| CQ500 head CT | The download hosts no longer answer. The licence was non-commercial |
| OsiriX sample sets [24] | Research and teaching only, no redistribution (read in a search result) |
| Aliza sample sets [25] | No licence for the collection as a whole; some items carry their own copyright |
| CTSpinoPelvic1K, OAIZIB-CM, EDEN2020 | Non-commercial, and better sets exist |

What was checked for identifiers: the identity fields of all DICOM headers fetched, and up to two rendered images from each folder that holds secondary, reformatted or planning images, radiographs or unsupported kinds. Names burned into screen saves and dose reports were already blacked out by the provider. The RIDER case also has a birth date, but it is marked as de-identified by the archive, so it was kept. This is a sample, not a proof.

**Heads.** `idc-ct-head-neck`, `idc-mr-brain`, `dcm-qa-more` and `han-seg-nc` hold heads, most with the face intact. Use them for tests only.

## 7. Behind a registration, for the owner

Nothing was registered, signed or requested. In order of value to the project:

| Set | What it holds | What it asks |
| --- | --- | --- |
| Gold Atlas pelvis, https://zenodo.org/records/583096 | CT and MRI of 19 men, DICOM, organs by five experts. The best measure found of how much experts differ | A request form on Zenodo. "Academic and educational purposes" only; commercial use needs permission. Class B |
| Duke Liver, https://zenodo.org/records/7774566 | 2,146 MRI series of 105 people, liver masks for 310 series | Affiliation and a description of the use. CC BY-NC-ND 4.0, or a separate licence from Duke that can cover commercial use |
| Osteoarthritis Initiative, https://nda.nih.gov/oai | Knee, hip and hand radiographs and knee MRI over years | An NDA account through a US government login, then the OAI access terms. The text of the terms was not readable without an account |
| fastMRI, https://fastmri.med.nyu.edu/ | 10,000 knee MRI as DICOM; raw brain, prostate, breast | Name, email, institution, proposed use. No sale, no redistribution. Class B |
| SKM-TEA and MRNet, https://aimi.stanford.edu/datasets/skm-tea-knee-mri and https://aimi.stanford.edu/datasets/mrnet-knee-mris | Knee MRI; SKM-TEA has tissue masks and DICOM | Download through Redivis. The terms do not show on the public pages |
| RSNA cervical spine 2022, https://www.rsna.org/rsnai/ai-image-challenge/cervical-spine-fractures-ai-detection-challenge-2022 | Neck CT | A Kaggle account and the competition rules, not read |

## 8. Open questions

1. **Hitachi:** do other vendors also put a one-item `PerFrameFunctionalGroupsSequence` into plain images? Only Hitachi did here.
2. **Memory:** what limit fits the lab server and a laptop? The peak was not measured, because the run was stopped at 26 GB.
3. **MRI-DIR phantom:** which CT matches which MR? The phantom was compressed in four ways, and the headers do not say. Do not measure error on the pair until this is known.
4. **LumbarSR:** how were the bone masks made? The record does not say. The micro-CT can be segmented by a plain threshold instead.
5. **Leeds:** should the university be told about the birth date in its files? That is for the owner to decide; nobody was contacted.
6. **Collection policy:** The Cancer Imaging Archive asks for a notice before large redistribution. Shipping a sample case with the product would call for that and for full citations.
7. **Terms not read:** OAI, SKM-TEA, MRNet and the Kaggle rules.

## Sources

All opened on 2026-12-27. Entries marked (m) were read through the site's metadata interface.

1. https://portal.imaging.datacommons.cancer.gov, index through https://pypi.org/project/idc-index/ version 0.14.0; licences: https://learn.canceridc.dev/data/licensing
2. https://zenodo.org/records/19404387
3. https://zenodo.org/records/3355272 (m)
4. https://archive.researchdata.leeds.ac.uk/1604/; collection https://archive.researchdata.leeds.ac.uk/737/ (DOI 10.5518/826)
5. https://www.cancerimagingarchive.net/data-usage-policies-and-restrictions/
6. https://zenodo.org/records/8179129
7. https://zenodo.org/records/10534328 (m)
8. https://zenodo.org/records/11162697
9. https://sourceforge.net/projects/cardiac-mr/files/ and https://www.cardiacatlas.org/sunnybrook-cardiac-data/ (CC0; the SourceForge project page still shows an LGPL label)
10. https://zenodo.org/records/4461395 (m)
11. https://zenodo.org/records/23223438 (m)
12. https://zenodo.org/records/25388517
13. https://github.com/neurolabusc, repositories `dcm_qa_*`; the LICENSE file of each was read
14. https://zenodo.org/records/3431873
15. https://zenodo.org/records/7442914
16. https://github.com/spine-generic/data-multi-subject (LICENSE: CC BY 4.0)
17. https://www.cancerimagingarchive.net/collection/mri-dir/
18. https://zenodo.org/records/24311281 (m)
19. https://zenodo.org/records/1473724 (m)
20. https://brain-development.org/ixi-dataset/
21. https://zenodo.org/records/7260705 (m) and https://zenodo.org/records/8003760 (m)
22. https://zenodo.org/records/23964089 (m) and https://zenodo.org/records/23089164 (m)
23. https://zenodo.org/records/12741586
24. https://www.osirix-viewer.com/?p=986 (search result only)
25. https://www.aliza-dicom-viewer.com/download/datasets

The collections behind the IDC folders are cited one by one, with DOI and licence, in each folder's `SOURCE.md`.

## Note of 2026-12-27: what was fixed afterwards

The report above is left as it was written. The faults of section 4 were then worked on in `src/trasluz/ingest/` and `src/trasluz/triage/`. The conditions are rebuilt with generated files in `tests/ingest/test_ingest_kinds.py`; the smallest public triggers are in `tests/ingest/test_lab_public_triggers.py`, which runs where the data is present.

| # | State | What ingest does now |
| --- | --- | --- |
| 1 | Fixed | A file is multi-frame by its number of frames or its class, not by the presence of functional groups. If a file states its geometry in two places and they differ, `header_agrees_with_itself` stops the stack |
| 2 | Fixed | The memory needed is estimated from the headers and compared with what the machine or container has left. Frames are decoded one at a time and kept in 16 bits where the values allow it |
| 3 | Fixed | `trasluz ingest` prints the reason, writes it to `triage.json` and ends with exit code 3 |
| 4 | Fixed | `not_computed_images` reads `ImageType` word by word, and the coded derivation |
| 5 | Fixed | `not_fluoroscopy`. The primary stack needs 10 slices and 10 mm of depth. A second reader that cannot read stops the stack |
| 6 | Fixed | Stored values are kept; the comparison undoes SimpleITK's inversion |
| 7 | Reason only | The message names the compression and the bit depth. GDCM, already installed, reads the three files tried with the same values as SimpleITK, but pydicom does not pass 12-bit files to it, and both readers would then rest on the same decoder |
| 8 | Reason only | The gate stays; its message says how many coordinate systems the slices name |
| 9 | Open | Not worked on |

Weak spots: a series is split by b-value (also from the private fields of Siemens, GE and Philips), echo time, time point and phase of the heartbeat; a mosaic is refused once and by name; planning views known only by their description are refused below 10 slices and never chosen; STIR is recognised by its inversion time; multi-frame files without a second reader are capped at tier B.

**The same runs again.** 173 of the runs could be repeated on the development machine; the rest needs files that are only in the lab, were deleted, or could not be matched to a folder.

| Measured, 173 runs | Before | After |
| --- | --- | --- |
| Ended with a primary stack | 61 | 58 |
| Ended without one, with a reason | 96 | 115 |
| Ended with a traceback | 16 | 0 |

Four studies gained a primary stack: `brain-hitachi`, `lumbar-hitachi`, `inverted-grey-mr` and `sunnybrook-cardiac/dicom/SC-N-09`. Seven lost theirs: `ct-fluoroscopy`; `jpeg-lossless-ct-mip`; `big-endian-mr`, a planning view; `cervical-spine-tilt-8-siemens`, where only a coronal reformat had passed and the original slices are tilted; and three synthetic CT series of three slices each.

**Memory, measured.** A CT of 409 × 512 × 512 voxels (`idc-ct-mr-phantom`) on an Apple M1 with 8 GB: peak footprint 4.53 GB before, 1.13 GB after. `leeds-knee-ct/femur` in the lab container (Ryzen 5 5500, process limited to 12 GiB): refused after 4 seconds with a peak of 0.21 GiB, because about 11.6 GiB were needed and 9.0 GiB could be used. Its first 500 slices were read in 47 seconds with a peak of 5.94 GiB; the estimate was 5.72 GiB.

**Still open.** Phase images can be chosen as the primary stack. Gradient directions are not split. A T1 with a long repetition time can still be called PD. SimpleITK and our reader may both be wrong in the same way; agreement is not proof.
