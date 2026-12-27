# Research report 07: public imaging data for experiments

Checked on 2026-12-26. Extends the dataset table in [report 05](05-llm-roles-verification-compliance.md) (Part C) and feeds the golden sets G1–G3 in [accuracy-and-verification.md](../accuracy-and-verification.md).

Conventions:

- "Measured" means read from the files on the day, on an Apple silicon Mac with pydicom 3.0.2 and SimpleITK 2.6.0. Everything else is quoted from the source named.
- "IDC" is the NCI Imaging Data Commons, data release v26. Case counts, slice thickness and sizes marked (IDC) come from its index (`idc-index` 0.14.0).
- "Commercial use" is read from the licence label. It is not legal advice, and a licence is not a privacy waiver: no heads or faces in public demos.
- "Independent" means the labels do not come from TotalSegmentator (TS) or from the models that seeded it.

## Key findings

- **Four well-known sets are not fully independent of TotalSegmentator.** Its paper (Supplement S2) lists the pretrained models used to draft its training labels: BTCV, RibFrac, VerSe and SegTHOR models, plus the `lungmask` lobes model [1]. A person corrected the drafts, but the labelling habits of those sets are part of TS. A score against them is weaker evidence than a score against Pancreas-CT, C4KC-KiTS or CT-ORG.
- **The best small independent organ set found is Pancreas-CT with the DenseVNet labels.** 43 real DICOM CTs at 1.0 mm spacing, eight organs outlined by hand, CC BY [2][3]. Three cases are in the lab.
- **A physical phantom with weighed objects exists in public DICOM.** Phantom FDA holds ten spheres per scan (layout 3) from 5 to 40 mm, with true volumes from weight and density [4]. It gives a physical truth for scale and volume that generated phantoms cannot.
- **SPIDER contains 41 patients with a thick and a near-isotropic scan of the same spine.** In those cases the thick-slice masks were transferred from the thin-slice mask [5]. That is a direct test of what happens between 3.3 mm slices, which is the situation of a routine lumbar MRI.
- **TotalSegmentator published version 3 of its CT data on 2026-09-10:** 1,939 cases, 37.4 GB [6]. The project documents still cite version 2 (1,228 cases). The small subset of 102 cases is still version 2.0.1.
- **IDC v26 carries MOOSE and TotalSegmentator output side by side** for 3,035 CT series of the CPTAC and CMB collections [7]. Useful for studying where two models disagree without using our GPU. It is machine output, not truth.

## 1. Body CT with organ or bone labels

| Dataset | Region, format | Slices | Cases, size | Labels, and how they were made | Licence, commercial use | Set |
| --- | --- | --- | --- | --- | --- | --- |
| **Pancreas-CT** [2] + **DenseVNet labels** [3] | Abdomen, DICOM; labels NIfTI | 1.0 mm spacing (IDC); 1.5–2.5 mm thickness per the page | 80 cases, 10 GB, about 115 MB each; labels for 43 cases, 8.5 MB | Spleen, left kidney, gallbladder, oesophagus, liver, stomach, pancreas, duodenum. By hand, supervised by a radiologist. **Independent** | Images CC BY 3.0, labels CC BY 4.0. Yes | G2 |
| **C4KC-KiTS** [8] | Abdomen, DICOM with DICOM SEG | 1–7 mm, median 3; 42 series ≤ 1.25 mm (IDC) | 210 cases, 40.7 GB | Kidney and tumour, by students supervised by a urologic surgeon. **Independent** | CC BY 3.0. Yes | G2 |
| **CT-ORG** [9][10] | Mostly abdomen, some whole body, NIfTI | In-plane 0.56–1.0 mm; slice range not confirmed | 140 cases, 16.9 GB | Liver, kidneys, bladder by hand. Lungs and bones: automatic (morphology) in the 119 training cases, corrected by hand in the 21 test cases. **Independent**; use the 21 test cases for bone | CC BY 3.0. Yes | G2, orientation tests |
| **Spine-Mets-CT-SEG** [11] | Spine and trunk, DICOM with DICOM SEG | 0.5–3 mm, median 1.25; 40 of 55 ≤ 1.25 mm (IDC) | 55 cases, 20.4 GB | Vertebrae by level. The page says manual and also describes an nnU-Net model; the split is unclear. Not made with TS as far as stated | CC BY 4.0. Yes | G2 for vertebrae |
| **Pediatric-CT-SEG** [12] | Chest to pelvis, DICOM with RTSTRUCT | 62 cases at 0.6–0.625 mm, the rest resampled to 2 mm | 359 cases, 65.7 GB | Up to 29 organs, expert contours. **Independent** | CC BY 4.0. Yes | G2, children only |
| **LCTSC** [13] | Chest, DICOM with RTSTRUCT | 1.25–3 mm (IDC) | 60 cases, 5.2 GB | Organs at risk for radiotherapy | CC BY 3.0. Yes | G2, thick slices |
| **AMOS** [14][15] | Abdomen CT and MRI, NIfTI | Not confirmed | 500 CT + 100 MRI, one 24.2 GB zip | 15 organs. Drafted by the authors' own models, then corrected by five junior and three senior radiologists. Not listed as a TS seed | CC BY 4.0. Yes | G2, large download |
| **BTCV** [16] | Abdomen, NIfTI | 2.5–5 mm | 50 scans, 30 with public labels; raw data 1.6 GB | 13 organs by hand. **A model trained on it seeded TS** | Reported as CC BY 4.0; needs a Synapse account | Secondary |
| **VerSe** [17][18] | Spine, NIfTI | ≤ 1.5 mm head to foot, ≤ 3 mm left to right | 374 scans, 355 patients; six zips of 2.2–14.0 GB | Vertebrae, model draft refined by people. **A model trained on it seeded TS** | CC BY-SA 4.0. Yes, share-alike | Secondary |
| **TotalSegmentator CT v3** [6] / small v2.0.1 [19] | Whole body, NIfTI | 1.5 mm resampled | 1,939 cases, 37.4 GB / 102 cases, 3.24 GB | 117 structures. **Not independent: this is the training data** | CC BY 4.0. Yes | G1 only |
| **CTPelvic1K** [20] | Pelvis, NIfTI | Not checked | 17 GB across parts | Pelvic bones; several parts reuse other datasets | CC BY 4.0 on Zenodo; check the source of each part | G2 with care |
| **CSI 2014 spine** [21] | Thoracic and lumbar spine, MHA | Not checked | 20 cases, 3.4 GB; files download one by one | Vertebrae with anatomical names; masks smoothed, origin reset to zero | ODC-BY. Yes | G2 for vertebrae |
| **Knee CT, Almaty** [22] | Knee, DICOM + NRRD + STL in LPS | Not checked | 112 series, 57 patients; 1.8–2.8 GB per patient | Femur, tibia, fibula, patella: threshold, then manual refinement | CC BY 4.0. Yes; six days old, not vetted | G2 for limbs |

Not usable commercially, so kept out of the plan: KiTS23 (CC BY-NC-SA) [23], AbdomenAtlas 1.0 Mini (CC BY-NC-SA; the 1.1 page refused anonymous access) [24], RibFrac and RibSeg (CC BY-NC) [25][26], CTSpine1K (CC BY-NC-SA per its paper) [27], CTSpinoPelvic1K (CC BY-NC-SA; 802 records, its ribs are model output) [28], VSDFullBody (CC BY-NC-SA) [29].

**CT-ORG warning.** Its own page says several volumes appear left-right flipped relative to others [9]. That makes it unsafe as a blind accuracy set and valuable for testing the orientation gate.

## 2. Body CT without labels, for demos and ingestion

The CMB, CPTAC and VAREPOP-APOLLO collections in IDC hold complete hospital studies, CC BY 4.0. The case chosen for the lab is **CMB-LCA MSB-02936** [30]: chest, abdomen and pelvis; 624 slices at 1.0 mm; 0.818 mm pixels; Siemens; no head (measured). Its study has seven series: a localizer, thin and thick axial, coronal and sagittal reformats, a lung series and a maximum-intensity series. It fits G3 and the resampling experiment. The people in these collections are cancer patients, so a demo must not present a case as healthy anatomy.

## 3. Lumbar spine MRI

| Dataset | Content | Size | Labels | Licence, commercial use | Set |
| --- | --- | --- | --- | --- | --- |
| **SPIDER** [5][31] | 447 sagittal T1/T2 series, 218 patients, four hospitals, MHA. Routine series about 3.15–9.6 mm slices; 41 T2 SPACE series at 0.9 mm | images 3.70 GB, masks 58 MB; one patient 5–60 MB | Vertebrae, discs, canal. 20 series by hand, the rest model-drafted and corrected by hand. No TS involved | CC BY 4.0. Yes | G2, G3 |
| **Lumbar Spine MRI Dataset** (Sudirman) [32] | 515 patients, sagittal and axial, 4 mm slices | 6.3 GB zip | None in this record; separate stenosis labels name disease, so we do not use them | CC BY 4.0. Yes | Ingestion |
| **HCFMRP fractures** [33] | 91 patients, sagittal T1, DICOM | 1.3 GB | Fractured vertebrae only, semi-automatic | CC BY 4.0. Yes | Low priority |
| **VAREPOP-APOLLO AP-R45K** [34] | One full lumbar study, DICOM, seven series | 52 MB | None | CC BY 4.0. Yes | Ingestion |
| **RSNA LumbarDISC** [35] | Sagittal T1 and T2, axial T2, DICOM | Not checked | Gradings, no segmentation | Research use agreement, described as non-commercial. No | — |

Measured on the SPIDER cases fetched (142, 162, 209):

- **Case 162: the T1 and T2 masks equal the T2 SPACE mask resampled to their grid** (Dice 1.000 for all eight vertebrae). Cases 142 and 209 are close to it (0.97 and 0.88–0.92). The two masks of a patient are therefore not two opinions.
- **The metadata table and the image header can disagree.** For 162 T1 and T2, `overview.csv` says 4.8 mm between slices and the MHA header says 3.3 mm. Resampling the SPACE image onto the T2 grid correlates best at 3.3 mm (0.69, against 0.54 at 4.8 mm), so the header is right. Trust the header.
- **Vertebrae are numbered from the bottom up**, not named. SPIDER cannot test level naming.
- MHA has no DICOM header, so SPIDER does not test ingestion. The AP-R45K study does: one axial series holds 22 slices in five orientations and is not a single volume.

## 4. Other MRI with labels

| Dataset | Content | Licence and access | Verdict |
| --- | --- | --- | --- |
| **TotalSegmentator MRI v3** [36] | 1,296 images, 50 structures, NIfTI, 15.2 GB. Not independent | CC BY 4.0 | G1. Version 2 was non-commercial, so pin v3 |
| **AMOS MRI** [14] | 100 abdominal scans inside the 24.2 GB zip | CC BY 4.0 | G2 for abdominal MRI, later |
| **OAIZIB-CM** [37] | Knee, 3D DESS, femur, tibia, cartilage; 12.7 GB | CC BY-NC 4.0. No commercial use | Avoid |
| **SKM-TEA** [38] | 155 knee scans; cartilage and meniscus; about 900 GB compressed, no partial download | Stanford account; data terms not confirmed | Avoid |
| **Leeds cadaver knees** [39] | CT and MRI of the same knees, DICOM, no masks listed. Specimen RTKN9332: three MR zips of 20–28 MB, one CT of 6 GB | CC BY 4.0. Yes | Good later test: CT as reference for MRI bone |

Brain sets were not pursued: faces are hard to exclude and the product has no head use case yet.

## 5. Physical phantoms with known geometry

| Dataset | What is known | Format, size | Licence | Use |
| --- | --- | --- | --- | --- |
| **Phantom FDA** [4] | Chest phantom with synthetic nodules. Volumes from weight (0.1 mg balance) and density. Layout 3: ten spheres of 5, 8, 10, 20 and 40 mm at two densities. Layout 4: ellipsoid, lobulated and spiculated shapes | CT DICOM, 0.75–5 mm; 4,433 series, 782 GB; one series 100–400 MB | CC BY 4.0 | Scale, volume, minimum feature size, effect of slice thickness |
| **QIBA liver phantom** [40] | Lesions 6–40 mm with known volumes; one phantom with ten spheres of 5–20 mm. No truth file found on the page | CT DICOM, 0.6–5 mm, 53.9 GB; median 51 MB per series | CC BY 4.0 | Low contrast (10–65 HU) |
| **MRI distortion phantoms** [41] | Two marker phantoms, each scanned by CT and MRI. The CT is the reference | DICOM, 206 MB zip | CC BY 3.0 | Size of MRI distortion away from the centre |
| **RIDER Phantom MRI** [42] | Eighteen 25 mm tubes and one 20 mm tube | MR DICOM, 3.6 GB | CC BY 3.0 | Simple MRI diameter check |
| **CT-Phantom4Radiomics** [43] | Paper-printed copy of a patient's liver. No independent geometry | CT DICOM, 41 GB | CC BY 4.0 | Repeatability only |
| **Visible Human volumes** [44] | CT and 1 mm colour cryosections of the same two bodies | DICOM, 0.9–3.4 GB per volume | Derived volumes CC BY 4.0 in IDC | Later: anatomy checked against real sections. Includes the head |

No public set was found with a clinical CT of real bones plus an optical or laser scan of the same bones under a commercial licence. The search was short, so this is "not found", not "does not exist".

True volumes for Phantom FDA layout 3, from Table 3 of its page [4]:

| Nominal diameter | Right lung, −630 HU | Left lung, +100 HU |
| --- | --- | --- |
| 5 mm | 71 µl | 64 µl |
| 8 mm | 282 µl | 255 µl |
| 10 mm | 522 µl | 506 µl |
| 20 mm | 4,193 µl | 4,215 µl |
| 40 mm | 34,524 µl | 33,781 µl |

Quick check that the table fits the files fetched (measured, half-height threshold at −430 HU, voxels within 21.5 mm of the centre): the 40 mm, +100 HU sphere gives 33,921 µl at 0.75 mm slices and 34,032 µl at 1.5 mm, against 33,781 µl true, so +0.4 % and +0.7 %. Vessel stubs inside that radius are counted. The other nodules were not measured cleanly.

The +100 HU spheres in air are the clean case for surface extraction. The nodules touch model vessels, so each must be separated before its volume is compared.

## 6. DICOM samples for ingestion

| Source | Covers | Size | Licence |
| --- | --- | --- | --- |
| **pydicom test files** [45] | 157 files found by pydicom 3.0.2, many fetched on first use. Big endian, deflated, RLE, JPEG, JPEG Lossless, JPEG-LS, JPEG 2000, HTJ2K, small enhanced CT and MR, damaged files (measured) | about 35 MB | MIT for `pydicom-data` |
| **dcm_qa_enh** [46] | Enhanced multi-frame MR from Canon, Philips and Siemens XA10, with reference NIfTI | 24 MB download | BSD-2-Clause |
| **dcm_qa_ct, dcm_qa_uih, dcm_qa_nih** [46] | CT, United Imaging and other converter cases. Contents not inspected | 348, 272 and 10 MB | BSD-2-Clause |
| **NEMA WG04 compressed samples** [47] | The same images in six compression schemes | 30–54 MB per archive | No licence stated. Internal use only |
| **NEMA enhanced CT and MR** [47] | Multi-frame samples | CT 572 MB, MR five archives of 24–74 MB | No licence stated. Internal use only |

Awkward cases found in data already fetched (measured), worth keeping as ingestion tests:

- **Pancreas-CT:** rows stored back to front (orientation 1,0,0 / 0,−1,0), origin at zero, empty SliceThickness. Right-handed and correct. dcm2niix v1.0.20241211 splits each series into dozens of fragments; SimpleITK reads it whole.
- **MRI distortion phantoms:** the CT scans are stored as MR images with modality MR.
- **Phantom FDA:** a series described as "SliceInc-0.75" has slices 0.70 mm apart. Descriptions are not geometry.
- **Lumbar AP-R45K:** localizers with several orientations and a multi-block axial series.

## 7. Radiographs

| Source (IDC) | Content | Licence |
| --- | --- | --- |
| CMB-MML [48] | 131 CR and DX series: pelvis, spine, extremities, chest | CC BY 4.0 |
| VAREPOP-APOLLO [34] | 64 series: chest, hip, pelvis, knee, elbow, shoulder | CC BY 4.0 |
| COVID-19-AR [49] | 262 series, mostly chest | CC BY 4.0 |
| LIDC-IDRI [50] | 290 chest films that belong to CT patients, so one person has both | CC BY 3.0 |

Avoid MIDRC-RICORD-1c: CC BY-NC (IDC). The LIDC-IDRI pairs are the only ones here that allow a 2D overlay to be compared with a CT of the same person.

## 8. Download plan

Budget 20 GB. Steps 1 to 6 are in place.

| Step | What | Size on disk | Purpose |
| --- | --- | --- | --- |
| 1 | CMB-LCA MSB-02936, all seven series | 0.98 GB | First CT, G3, ingestion |
| 2 | SPIDER 142, 162, 209 with masks | 0.15 GB | Lumbar MRI, thick against thin |
| 3 | Phantom FDA layout 3, 0.75 and 1.5 mm | 0.32 GB | Physical truth |
| 4 | Pancreas-CT 0002–0004 with labels; C4KC-KiTS 00066 | 0.53 + 0.26 GB | G2, independent organs |
| 5 | Lumbar DICOM study, five radiographs, enhanced MR samples | 0.15 GB | Ingestion, 2D path |
| 6 | MRI distortion phantoms | 0.68 GB | MRI geometry |
| 7 | TotalSegmentator small v2.0.1 | 3.24 GB | G1 |
| 8 | Two more Pancreas-CT cases, to reach five | 0.25 GB | G2 at the planned count |
| 9 | Two more SPIDER patients | 0.1 GB | G2 at the planned count |
| 10 | Three Spine-Mets-CT-SEG cases ≤ 1.25 mm | about 0.7 GB | Vertebra labels on real DICOM |
| 11 | CT-ORG, the 21 test cases only if the host allows it | up to 16.9 GB for all | Would exceed the budget if taken whole |

Commands:

```bash
# One IDC series, no account needed. The uuid is `crdc_series_uuid` in the idc-index table.
s5cmd --no-sign-request cp 's3://idc-open-data/<series uuid>/*' <folder>/

# Selected members of a large Zenodo zip, without fetching the rest (Python, package remotezip)
python -c "from remotezip import RemoteZip as Z; z=Z('https://zenodo.org/records/10159290/files/images.zip?download=1'); z.extract('images/162_t2.mha')"

# DenseVNet labels for Pancreas-CT
curl -L -O 'https://zenodo.org/records/1169361/files/label_tciapancreasct_multiorgan.tar.gz?download=1'
```

Two practical notes. The IDC downloader stalled on the last two files of the first series, so compare every file with the bucket's MD5 before use. Each dataset folder carries a `SOURCE.md` and a `SHA256SUMS`.

## Suggested changes to the golden sets

For the owner to decide; nothing was changed.

1. **G2:** use Pancreas-CT with the DenseVNet labels, C4KC-KiTS and SPIDER first. Move CT-ORG to its 21 hand-corrected cases, plus the flipped volumes for gate 2. LIDC-IDRI has nodule marks only, so it tests ingestion, not organ accuracy.
2. **A physical set between G0 and G2:** Phantom FDA layout 3. G0 tests our code; this also tests the scanner's blur.
3. **Report the seed sets:** a score on BTCV, VerSe or RibFrac should say that a model trained on that set helped to label TS.

## Not verified

- Slice thickness of AMOS, CT-ORG, CTPelvic1K, CSI 2014 and the Almaty knees.
- The BTCV licence on Synapse itself: CC BY 4.0 comes from secondary sources, and the download needs an account.
- The SKM-TEA data terms and the text of the RSNA agreement.
- Whether SPIDER, AMOS or any IDC case is in the training data of the TS MRI model. Its dataset page says it includes some IDC images [36].
- Overlap between Pancreas-CT or C4KC-KiTS and the training data of MOOSE or other second models. Check before calling a model comparison independent.
- Why dcm2niix splits Pancreas-CT.

## Sources

All opened on 2026-12-26 unless marked (s), which means read in a search result only.

1. https://arxiv.org/pdf/2208.05868 (Supplement S2)
2. https://www.cancerimagingarchive.net/collection/pancreas-ct/
3. https://zenodo.org/records/1169361
4. https://www.cancerimagingarchive.net/collection/phantom-fda/
5. https://pmc.ncbi.nlm.nih.gov/articles/PMC10908819/
6. https://zenodo.org/records/22688904
7. https://zenodo.org/records/24763259
8. https://www.cancerimagingarchive.net/collection/c4kc-kits/
9. https://www.cancerimagingarchive.net/collection/ct-org/
10. https://doi.org/10.1038/s41597-020-00715-8 (read through Europe PMC, PMC7658204)
11. https://www.cancerimagingarchive.net/collection/spine-mets-ct-seg/
12. https://www.cancerimagingarchive.net/collection/pediatric-ct-seg/
13. https://www.cancerimagingarchive.net/collection/lctsc/
14. https://zenodo.org/records/7262581
15. https://arxiv.org/pdf/2206.08023
16. https://www.synapse.org/Synapse:syn3193805/wiki/217789 (read through the Synapse API); licence (s): https://kaiko-ai.github.io/eva/main/datasets/btcv
17. https://github.com/anjany/verse
18. https://doi.org/10.1038/s41597-021-01060-0 (read through Europe PMC, PMC8553749)
19. https://zenodo.org/records/10047263
20. https://zenodo.org/records/4588403
21. https://zenodo.org/records/7049844
22. https://zenodo.org/records/25245227
23. https://kits-challenge.org/kits23/
24. https://huggingface.co/datasets/BodyMaps/AbdomenAtlas1.0Mini
25. https://zenodo.org/records/3893508
26. https://zenodo.org/records/5336592
27. https://arxiv.org/pdf/2105.14711 (s)
28. https://zenodo.org/records/22797014
29. https://zenodo.org/records/8270365
30. https://www.cancerimagingarchive.net/collection/cmb-lca/
31. https://zenodo.org/records/10159290
32. https://data.mendeley.com/datasets/k57fr854j2
33. https://zenodo.org/records/13274445
34. https://www.cancerimagingarchive.net/collection/varepop-apollo/
35. https://atlas.rsna.org/cards/b9ab56b8-10c1-4104-bca1-a57802f1ba08 (s); https://arxiv.org/abs/2506.09162v1 (s)
36. https://zenodo.org/records/22688334
37. https://zenodo.org/records/14934086
38. https://github.com/StanfordMIMI/skm-tea (`DATASET.md`); https://aimi.stanford.edu/datasets/skm-tea-knee-mri (s)
39. https://archive.researchdata.leeds.ac.uk/1596/ and https://archive.researchdata.leeds.ac.uk/737/
40. https://www.cancerimagingarchive.net/collection/qiba-ct-liver-phantom/
41. https://zenodo.org/records/7545767
42. https://www.cancerimagingarchive.net/collection/rider-phantom-mri/
43. https://www.cancerimagingarchive.net/collection/ct-phantom4radiomics/
44. https://zenodo.org/records/24544426
45. https://github.com/pydicom/pydicom-data
46. https://github.com/neurolabusc/dcm_qa_enh, and `dcm_qa_ct`, `dcm_qa_uih`, `dcm_qa_nih` under the same account
47. ftp://medical.nema.org/medical/dicom/DataSets/WG04/ and ftp://medical.nema.org/medical/Dicom/Multiframe/
48. https://doi.org/10.7937/szkb-sw39 (IDC index only)
49. https://doi.org/10.7937/tcia.2020.py71-5978 (IDC index only)
50. https://www.cancerimagingarchive.net/collection/lidc-idri/

IDC index: https://pypi.org/project/idc-index/, version 0.14.0, data release v26.

## Notes added later

**2026-12-27** (from [report 09](09-more-public-data.md)):

- Section 4, Leeds cadaver knees: "no masks listed" is incomplete. Most knees come with a surface model (STL). In the one record opened (1604), the MRI headers also carry a birth date that does not look like a placeholder. Do not fetch the MRI files without removing it on the way in.
- Section 5, "no public set was found with a clinical CT of real bones plus an optical or laser scan": still true for optical and laser scans. Sets with micro-CT of the same bones do exist under CC BY 4.0, for lumbar vertebrae and inner ears. Report 09 lists them.
