# Audit: privacy, compliance, wording and licences

Date: 2026-12-26. Scope: the repository at commit `2886712` plus the uncommitted working tree of that evening (`web/`, `serve/`, `tools/`, `design/`, `experiments/` were still being written), and the installed environments on the development Mac and in the lab container. Other work continued during the audit, so line numbers and quoted wording may have moved since.

This is an engineering audit, not legal advice. Points marked **[reviewer]** need a qualified lawyer, regulatory specialist or clinician. No value from a real study is repeated here; places are given by file and line only.

> **Do not commit this file before finding 1 is fixed.** The repository is public and finding 1 says where the exposed value is.

## Findings, by severity

| # | Severity | Area | Finding | Fix |
| --- | --- | --- | --- | --- |
| 1 | **Blocker – already public, act now** | Privacy | The folder name of the owner's own study (imaging provider, study date, exam type) is hard-coded in `tests/segment/test_lab_segment.py:35`. It is in commit `2886712`, which is on `origin/main` of a **public** GitHub repository | Owner decides: make the repository private at once; find the folder by pattern as `tests/ingest/test_ingest_lab.py:42` does; remove the value from history; see [4.1](#41-the-owners-study-identified-in-a-public-commit) |
| 2 | **Blocker** | Privacy | `.gitignore` protects image and mesh formats, but not what the pipeline writes next to them. Reports, study records, `.vtp` meshes, audit logs, exchange requests, screenshots, `.IMA` and extensionless DICOM can all be committed from any folder outside `data/` | Add the patterns in [4.3](#43-files-git-would-accept) |
| 3 | **Blocker** | Regulatory | The Colombian opinion and the clinical, legal and translation review that the project itself requires are outstanding, while the code is already public | Get them before promoting or offering the tool; [section 5](#5-regulatory-positioning) **[reviewer]** |
| 4 | **High** | Names | The left subclavian artery is exported with SNOMED CT code `29700009`, "Structure of **right** subclavian artery" | Override the code; export laterality; [3.1](#31-snomed-ct-codes) |
| 5 | **High** | Wording | Check messages read as findings about the person (mirrored heart, organs on the opposite side, small structure, unexpected CT values, missing vertebra, "broken" bone). They go word for word, in English only, into the report and on to the viewer | Replace as in [2.2](#22-check-messages-that-read-as-findings) |
| 6 | **High** | Wording | The report, the GLB and the viewer carry a short notice. The full notice that `docs/risks-and-compliance.md:29` requires in "every export" is used nowhere in the code. Rendered pictures carry none | One constant, the full text, everywhere; [2.1](#21-the-notice) |
| 7 | **High** | Regulatory | The report stores volume and CT values beside reference ranges with a pass/warn result. That is a comparison of a person with a population, whatever its purpose | Keep the numbers in a debug log, not in the report; [section 5](#5-regulatory-positioning) |
| 8 | **High** | Wording | Vertebra levels are shown as fact ("Lumbar vertebra L1"). The risk register requires "Levels labelled 'estimated' unless the scan supports a count". Not implemented | Add the label in names, report and GLB |
| 9 | Medium | Licences | No `NOTICE` and no third-party list exist. Needed as soon as an image, wheel bundle or viewer is distributed | Appendices A and B |
| 10 | Medium | Licences | SNOMED CT: 20 of the 85 codes used were not found in the DICOM free subset, and Colombia is not on the SNOMED member list. No SNOMED notice exists | Drop those codes by default or obtain a licence; [1.5](#15-snomed-ct) **[reviewer]** |
| 11 | Medium | Licences | A published container image with PyTorch CUDA wheels would fall under the NVIDIA EULA, and `connected-components-3d` is LGPL-3.0-or-later | Do not ship the segmentation environment; let the user's build download it; [1.2](#12-the-segmentation-environment) |
| 12 | Medium | Licences | The MRI training data was published as CC BY-NC-SA 2.0 in versions 1 and 2, CC BY 4.0 only from version 3. The MR weights are offered for any use, but the risk is not recorded | Record it beside the similar MOOSE note; correct the licence string; [1.3](#13-model-weights) **[reviewer]** |
| 13 | Medium | Names | The hip bone carries `29836001`, "Hip region structure": a region, not the bone | Use `28254004`; [3.1](#31-snomed-ct-codes) |
| 14 | Medium | Names | There is no Spanish clinical name, so the clinician view shows everyday Spanish. Several names are imprecise | [3.2](#32-names) |
| 15 | Medium | Privacy | The code sets file permissions only on the explanation audit log. Reports, meshes and explanations take the default mode (0644 on the Mac). Some derived files of the owner in the lab are 0775/0664 | `umask 077` at the start of a run; tighten what exists; [4.4](#44-permissions) |
| 16 | Medium | Privacy | Two pictures whose names suggest renders of the owner's study lie in a shared scratch folder on the Mac, outside `data/`, mode 0644 | Owner checks and deletes them |
| 17 | Medium | Privacy | Technical header values of the owner's exam are in public documents and tests. `CLAUDE.md` rule 1 forbids "header values"; the working brief allows "technical values" | Replace with rounded or public-data figures; settle the rule; [4.2](#42-technical-values-of-the-owners-exam) |
| 18 | Medium | Privacy | TotalSegmentator's statistics are off and checked, but nothing blocks the network for the child process | Run it without network after the weights are present; [4.5](#45-network-use) |
| 19 | Medium | Wording | `approval_required` is set on patient text but nothing enforces it; `run.py:273` writes `explanation-patient.json` on every run and the viewer shows it | Mark it "draft" until approved, or do not write it |
| 20 | Medium | Wording | "Verified 3D models" (`cli.py:99`) claims a check that no person has made | "3D models with a fidelity report for every structure" |
| 21 | Medium | Consistency | Documents describe controls that do not exist: licence manifest, licence shown at download, de-identified working copy | [Section 6](#6-documents-against-the-code) |
| 22 | Low | Licences | `studio/` is declared GPL-3.0-or-later but has no licence text | Add `studio/LICENSE` |
| 23 | Low | Privacy | Series and file SHA-256 values in reports let someone who holds the originals link them | Document it; offer to omit them in shared exports |
| 24 | Low | Privacy | `docs/infrastructure.md` publishes container numbers, a hostname, and hypervisor, kernel and driver versions | Move to the private repository |
| 25 | Low | Consistency | Stale statements, a decision table without rows 20–22, `mcp` not declared as an optional extra | [Section 6](#6-documents-against-the-code) |

## 1. Licences

### 1.1 Core and viewer

Method: the dependency closure of `trasluz` was computed from installed metadata in `.venv` (25 packages), and each package's licence files were listed. **No GPL, AGPL or LGPL package is in the core.** All licences allow commercial use. Table in Appendix B.

- SimpleITK ships its own `NOTICE` file, which must travel with any redistribution.
- The VTK wheel carries only VTK's licence although it bundles many third-party libraries. A distributor should add their notices from the VTK source tree.
- `matplotlib` and its dependencies arrive only through VTK. The core does not name them.
- `mcp` (MIT) is needed by `src/trasluz/tools/mcp.py` and is documented, but `pyproject.toml:26` has only a `dev` extra. Add `mcp = ["mcp>=2.4,<3"]`.
- `web/vendor/`: three.js 0.187.0 (MIT) and NiiVue 0.69.0 (BSD-2-Clause), with licence texts for the libraries inside the NiiVue bundle. `VERSIONS.md` is careful and honest that the bundle does not record exact versions.
- `src/trasluz/verify/resources/reference_ranges.json` is computed from a CC BY 4.0 dataset. Its `source` field names the dataset, DOI and licence. The authors and a licence link are missing; Appendix A adds them.
- `LICENSE:190` keeps the template line "Copyright [yyyy] [name of copyright owner]". That is the Apache text itself and may stay, but no file states who holds the copyright. `NOTICE` should.

### 1.2 The segmentation environment

This runs as a separate process and is not part of the core.

| Component | Licence | Consequence |
| --- | --- | --- |
| `connected-components-3d` 4.1.1 (through `nnunetv2` and `acvl_utils`) | LGPL-3.0-or-later | Use is free. Redistribution in an image needs the licence texts and a replaceable library |
| `certifi`, `tqdm` | MPL-2.0 (tqdm also MIT) | Keep the notices |
| CUDA 13.2 wheels, cuDNN | NVIDIA proprietary | Below |
| `cuda-toolkit` 13.2.2, `nvidia-cusparselt-cu13` | No licence file in the wheel; the first has no licence metadata at all | Do not redistribute until clarified |
| `dcm2niix` (lab system package) | BSD-3-Clause | Optional, run as a program |

The NVIDIA EULA lists the main runtime libraries as distributable, on conditions: the application must add material functionality, the libraries may be accessed only by that application, the terms passed on must be consistent with NVIDIA's, and the SDK must not become subject to an open-source licence that demands source. Driver libraries may be distributed only in containers built from an NVIDIA CUDA container. **Recommendation: publish a recipe, not an image.** The user's build then downloads PyTorch, CUDA and weights from their publishers.

### 1.3 Model weights

- Installed: the weight sets of `total` and `total_mr` only. No licence file accompanies them. The TotalSegmentator README lists both under "Openly available for any usage (Apache-2.0 license)".
- `totalseg.py:39` says `"Apache-2.0 (code); weights of the open tasks need no licence key"`. "Needs no key" is not a licence. Use: `"Apache-2.0 (code, and weights of tasks total and total_mr, according to the TotalSegmentator README)"`.
- The project's own list `OPEN_TASKS = ("total", "total_mr")` (`totalseg.py:38`) is essential. TotalSegmentator's registry treats `brain_aneurysm` as open although its README says CC BY-NC 4.0. **Never replace the project's list with the registry.**
- Zenodo lists the MRI dataset v1.0.0 and v2.0.0 as CC BY-NC-SA 2.0 and v3.0.0 (2026-09-10) as CC BY 4.0. The MR weights may have been trained on data then published as non-commercial. The licensor is the same group, so the risk is probably small, but `docs/risks-and-compliance.md` does not mention it. **[reviewer]**

### 1.4 Blender

`bpy` is imported only in `studio/templates/still.py`, which carries `SPDX-License-Identifier: GPL-3.0-or-later`. Nothing in `src/` imports `studio/` or `bpy`; the link is a job file and a separate process. The boundary holds. Missing: the licence text in `studio/`. `studio/README.md` calls the template "Not reviewed yet", which conflicts with `CLAUDE.md` rule 5.

### 1.5 SNOMED CT

Codes come at run time from TotalSegmentator's own table and are written into reports and GLB files. The list on snomed.org (55 members) does not include Colombia. Use in a non-member country needs an affiliate licence; the codes used in DICOM are free to DICOM implementers. These 20 were **not** found in DICOM PS3.16:

`68786006`, `244849004`, `181674001`, `78333006`, `75297007`, `68455001`, `110765007`, `65985001`, and ribs 1–12 (`48535007`, `78247007`, `25888004`, `25523003`, `15339008`, `59558009`, `24915002`, `5953002`, `22565002`, `77644006`, `58830002`, `43993008`).

Options: omit codes from exports by default, or use FMA/UBERON identifiers. Whether a GLB counts as DICOM use is also a question. **[reviewer]**

### 1.6 Datasets in the lab

From each `SOURCE.md`, against the demo rule in `docs/risks-and-compliance.md:134` ("CC BY 4.0 only … no heads").

| Dataset | Licence | Tests | Public demo |
| --- | --- | --- | --- |
| TotalSegmentator small v2.0.1 | CC BY 4.0 | Yes | Yes, after excluding heads |
| SPIDER | CC BY 4.0 | Yes | Yes |
| FDA phantom, VAREPOP-APOLLO, IDC radiographs | CC BY 4.0 | Yes | Allowed by licence; not on the project's list |
| CMB-LCA | CC BY 4.0, with a required NCI Cancer Moonshot Biobank acknowledgement | Yes | Avoid: these are people with cancer, and a demo must never suggest a healthy person |
| Pancreas-CT, C4KC-KiTS, MRI distortion phantom | Images CC BY **3.0** | Yes | No, under the project's own rule |
| dcm-qa-enh | BSD-2-Clause | Yes | No (heads) |

`docs/infrastructure.md:113` cites a CMB-LCA measurement without its DOI and acknowledgement.

## 2. Wording and claims

Collected from `report.py`, `phrases.json`, `verify/*.py`, `triage/rules.py`, `ingest/*`, `render.py`, `cli.py`, `still.py`, `tools/reasons.py` and `web/js/strings.js`. The resource files honestly say "needs clinical and legal review".

### 2.1 The notice

Three versions exist: the full one (`docs/risks-and-compliance.md:31` and `:33`), one in `README.md`, and the one that is really exported (`core/report.py:20-27`):

> "Research and educational use. This is not a medical device and it does not diagnose. It shows shapes found in the images; it says nothing about what was not assessed."

It omits: no authority has cleared it, do not use it for diagnosis, treatment or planning, it may be wrong, and the original images and report take priority. "It does not diagnose" describes the software; "Do not use it for diagnosis" instructs the reader. The viewer shows the report's notice (`web/js/wording.js:33`), so it inherits the short one. `studio/templates/still.py` puts no notice on pictures, which travel furthest without their context.

**Fix.** Put the full EN and ES text in `NOTICE_EN` and `NOTICE_ES`. For pictures, a burnt-in line:

- EN: "Computer-made model, may be wrong. Not a medical device. Not for diagnosis or treatment."
- ES: "Modelo hecho por computador; puede contener errores. No es un dispositivo médico. No usar para diagnóstico ni tratamiento."

### 2.2 Check messages that read as findings

`run.py:199-201` copies these into `reasons`; `serve/study.py` passes failed checks to the viewer as `stop_reasons`; `strings.js` shows them under "Reasons, as recorded in the report" and "Reason recorded:". The viewer admits in Spanish that the record is only in English. The rule to apply: **the subject of every sentence is the computer's outline or the file, never the body.**

| Where | Now | Why it fails | Proposed EN | Proposed ES |
| --- | --- | --- | --- | --- |
| `verify/orientation.py:128` | "The tip of the heart points to the patient's right. A person must check whether this scan is mirrored." | Describes dextrocardia | "The computer could not confirm which side of the images is left. No model is made until a person checks the orientation." | "El sistema no pudo confirmar qué lado de las imágenes es el izquierdo. No se crea ningún modelo hasta que una persona revise la orientación." |
| `verify/orientation.py:193` | "Organs lie on the side opposite to the expected one…" | Describes situs inversus | Same | Same |
| `verify/orientation.py:163` | "The liver label is not clearly larger than the spleen label. The model may have exchanged them…" | Hints at organ size | "The outlines of two organs may have been exchanged." | "Es posible que los contornos de dos órganos estén intercambiados." |
| `verify/orientation.py:285` | "The aorta is not clearly on the patient's left of the inferior vena cava." | Hints at a vessel variant | Same as the first row | Same |
| `verify/anatomy.py:139` | "The label is broken into separate pieces." | "Broken" about a bone | "The computer's outline is in several separate parts." | "El contorno hecho por el sistema está en varias partes separadas." |
| `verify/anatomy.py:174` | "The label is small for this structure and may be incomplete." | A size judgement | "The computer's outline may be incomplete." | "El contorno hecho por el sistema puede estar incompleto." |
| `verify/anatomy.py:172` | "The label is large enough to be the whole structure." | Reassures about size | "The automatic check of completeness gave no warning." | "La comprobación automática de que esté completo no dio avisos." |
| `verify/anatomy.py:197` | "The CT values under this label differ from those expected, so the label may cover other tissue." | Reads as abnormal tissue | "The computer's outline may include neighbouring parts." | "El contorno hecho por el sistema puede incluir partes vecinas." |
| `verify/anatomy.py:195` | "The CT values under this label fit the kind of tissue it stands for." | Reads as normal tissue | "The automatic check of image values gave no warning." | "La comprobación automática de los valores de la imagen no dio avisos." |
| `verify/anatomy.py:222` | "Part of this label lies on the other side of the body." | About the body | "Part of the computer's outline may be on the wrong side." | "Parte del contorno hecho por el sistema puede estar en el lado equivocado." |
| `verify/anatomy.py:302`, `:340` | "This level lies further from the level above it than its neighbours do, so one may be missing. Its name may be wrong." | Hints at a missing vertebra or a widened space | "The computer may have skipped a level when naming the vertebrae. This name may be wrong." | "Es posible que el sistema haya omitido un nivel al nombrar las vértebras. Este nombre puede ser incorrecto." |
| `verify/anatomy.py:316` | "The … labels are not a complete, ordered row. The level names may be wrong." | Same, milder | "The computer could not name every level in order. The names may be wrong." | "El sistema no pudo nombrar todos los niveles en orden. Los nombres pueden ser incorrectos." |

> Note, 2026-12-27: the messages of `verify/orientation.py` and `verify/anatomy.py` are reworded along these lines (English, as the report stores them), and `tests/verify/test_messages_wording.py` keeps organ names and judgements of the body out of them. Still open: Spanish for the report's own record, and the same review of the messages of the other gates.

`src/trasluz/tools/reasons.py` already does this well for language-model agents: approved sentences chosen by code ("Left and right could not be trusted. A person must check the orientation of the scan."). **Use the same approach for the report and the viewer**, with Spanish added.

### 2.3 Patient sentences built from `phrases.json`

| Now (EN / ES) | Problem | Proposed for the patient view |
| --- | --- | --- |
| "the check of count and order gave a warning" / "la comprobación del número y el orden dio un aviso" | Suggests an extra or missing bone | "an automatic check of the computer's outline gave a warning; this is about the model, not about your body" / "una comprobación automática del contorno hecho por el sistema dio un aviso; se refiere al modelo, no a su cuerpo" |
| "the check of image brightness inside its outline…" / "la comprobación del brillo…" | Suggests abnormal tissue | Same |
| "the check for separate pieces…" / "la comprobación de partes separadas…" | Suggests a fracture | Same |
| "Check with care" / "Revisar con cuidado" | Can be read as "get this checked" | "Use with caution: the outline may be wrong" / "Interpretar con cautela: el contorno puede tener errores" |
| "Consistent with the images" / "Concuerda con las imágenes" | Stronger than what is known. The patient text did not say that some checks had not run | "No warning from the checks that were run" / "Sin avisos en las comprobaciones realizadas" |
| "Measured from your scan" / "Medición a partir de su estudio" | "Measured" suggests confirmed accuracy; the tier is about voxel size | "Built directly from your scan" / "Creado directamente a partir de su estudio" |

The last two change wording fixed in `docs/accuracy-and-verification.md`, so they need a decision entry.

### 2.4 Spanish and EN/ES divergence

The Spanish is correct and neutral overall, with consistent *usted*. To correct:

- Outcome "passed" is "sin avisos" (no warnings), a weaker statement than the English. Use one meaning: "no warning" / "sin avisos".
- "scan" becomes "estudio" throughout. In "llega al borde del estudio", prefer "llega al borde de la zona explorada".
- "lesiones" (`phrases.json`, `not_assessed`) covers injuries and lesions. Acceptable; the reviewer should confirm.
- `strings.js`: "Intro selecciona" is the usage of Spain → "Enter selecciona". "Delante" / "Atrás" do not pair → "Frente" / "Atrás".
- "se comprobó de forma automática" for "checked automatically": fine.

### 2.5 Checked for overclaiming

No single accuracy percentage and no "normal" or "healthy" wording was found. "Not assessed" is explicit. `README.md:3` "says for every structure how far it can be trusted" is stronger than the checks support → "shows for every structure which checks were run and what they found".

## 3. Structure names

All 119 names in `structure_names.json` were read, and all 85 SNOMED CT codes used for the two tasks were looked up on tx.fhir.org (International edition 20260701). All codes are active; 82 match their structure well enough. The file is marked as written by a language model and not reviewed.

### 3.1 SNOMED CT codes

| Structure | Exported | Official meaning | Should be |
| --- | --- | --- | --- |
| Left subclavian artery | `29700009` | Structure of **right** subclavian artery | `85235006` (left), or `36765005` without side |
| Left and right hip bone | `29836001` | Hip region structure | `28254004` (left `1287954006`, right `1287955007`) |
| Gluteus maximus | `181674001` | Entire gluteus maximus muscle | Low: a "Structure of…" code, as its neighbours use |

The error is in TotalSegmentator's table and should be reported there. The project makes it worse: `segment/_introspect.py:24-32` keeps `property_type` and **drops the laterality modifier**, so every left/right pair shares one code. Decision 2 identifies structures "by name and SNOMED CT code", which is therefore not unique. Fix: an override table with a test, and export the modifiers `7771000` (left) and `24028007` (right).

> Note, 2026-12-27: the first two rows are corrected in `src/trasluz/segment/table.py` (`CODE_CORRECTIONS`, with a test). The four codes were looked up again on tx.fhir.org (International Edition 20260701): `85235006` is "Structure of left subclavian artery" and `28254004` is "Innominate bone structure". Both hip bones carry `28254004`; the sided codes and the laterality modifiers are still not exported, and the upstream table has not been reported.

No code exists for the whole lungs, "vertebrae" or "intervertebral discs". They are left empty, which is right.

### 3.2 Names

| Key | Now | Proposed |
| --- | --- | --- |
| `vertebrae_T1`–`T12` | "vértebra dorsal T4" | "vértebra torácica T4": matches the letter T |
| `brain` | "cerebro" | Clinical "encéfalo": the class is the whole brain. Everyday "cerebro" is fine |
| `hip_*` | "left half of the pelvis" / "hueso de la cadera izquierdo" | "left hip bone"; clinical Spanish "hueso coxal izquierdo" |
| `scapula_*` | "omóplato" | Clinical "escápula" |
| `lung_*_lobe_*` | "parte superior del pulmón izquierdo" | Clinical "lóbulo superior del pulmón izquierdo" |
| `brachiocephalic_vein_*` | "large vein at the base of the neck" | "large vein in the upper chest" |
| `brachiocephalic_trunk` | "…to the arm and head" | "…to the right arm and the right side of the head" |
| `iliac_artery_*`, `iliac_vena_*` | "left pelvic artery" | "left common iliac artery (to the pelvis and leg)" |
| `colon` | "large intestine" / "intestino grueso" | "colon (most of the large intestine)" / "colon (la mayor parte del intestino grueso)" |
| `iliopsoas_*` | "hip flexor muscle" | "main hip flexor muscle (iliopsoas)" |
| `spinal_cord` | "spinal cord" / "médula espinal" | In a lumbar scan the cord normally ends near L1–L2, and the label may go on below it. "spinal cord and nerve roots" / "médula espinal y raíces nerviosas" **[reviewer]** |
| `rib_left_1` | "First left rib" | "Left first rib" |

Add a field `clinical_name_es`: without it `render.py` uses the everyday Spanish name in the clinician view.

## 4. Privacy

### 4.1 The owner's study identified in a public commit

Evidence: `git branch -avv` and `git ls-remote origin` show `2886712` on `origin/main`. The GitHub API, asked without credentials, returns `"visibility": "public"`, `"private": false`, `"forks_count": 0`, last push 2026-12-27T04:34Z. `git grep` finds the folder name in one file of that commit and in no file of the first commit.

The folder name gives the provider, the date and the kind of exam. The surrounding text says that the study is the owner's, and the account identifies the owner. Together that is health data about an identifiable person, which Ley 1581 treats as sensitive. It also breaks `CLAUDE.md` rule 1.

Nothing was changed by this audit. Steps, for the owner to approve:

1. Make the repository private now. This is quick and reversible.
2. Replace the constant with a pattern search, as in `tests/ingest/test_ingest_lab.py:42`.
3. Rewrite the history and force-push. A new commit alone leaves the value readable in the old one.
4. Ask GitHub support to purge cached views; an old commit can stay reachable by its hash.
5. Assume that copies may exist: public pushes are collected by third parties within minutes.
6. Add a test that fails when a tracked file contains the name of any folder under `data/`. It must print only the file, never the value.

### 4.2 Technical values of the owner's exam

Matrix, spacing, slice and series counts and similar are in `docs/infrastructure.md:114-115`, `docs/decisions.md:209` and `tests/ingest/test_ingest_lab.py:3-7,34-37,75-91`. They do not identify anyone alone, but they are real header values, now public, and describe a known person's exam. Clean them in the same rewrite. Then state in `CLAUDE.md` whether technical values are allowed.

### 4.3 Files Git would accept

`git check-ignore` on sample paths outside `data/`. **Not ignored:** `fidelity-report.json`, `ingest/study.json`, `explain-audit.jsonl`, `request.json`, `*.vtp`, `*.png`, `*.npz`, `*.IMA`, extensionless DICOM, `*.blend`, `*.pdf`, `*.log`; an earlier run found the same for `triage.json`, `structures.json`, `provenance.json`, `explanation-*.json`, `.npy`, `.zip`, `.iso`, `.vti`, `.img/.hdr`, `.exr`, `.obj`, `.usd` and `.mp4`. **Ignored:** `*.glb`, `*.nii.gz`, `*.dcm`, and all of `data/` and `renders/`.

```gitignore
/out/
/work/
/runs/
fidelity-report.json
explanation-*.json
explanation-error.txt
*audit.jsonl
**/ingest/study.json
**/segment/provenance.json
**/segment/structures.json
triage.json
meshes.json
*.sha256
*.vtp
*.vti
*.vtk
*.npy
*.npz
*.IMA
*.ima
*.img
*.hdr
*.nii.zst
*.obj
*.usd
*.usda
*.usdc
*.blend
*.exr
*.zip
*.iso
*.pdf
*.log
*.mp4
*.png
*.jpg
*.jpeg
!docs/assets/**
```

Extensionless DICOM cannot be matched by name. Add a pre-commit check that refuses any file with `DICM` at byte 128.

### 4.4 Permissions

- Lab: originals 0700/0600 and the main run folder 0700/0600, which is right. Four folders `out/segment/own-*` are 0775 with files 0664, and `out/ingest/own-mr-measurements.json` is 0664. The parent `/srv/viewdoctor` is 0750, which limits the exposure.
- Mac: `data/` and `data/own-exams/` are 0755, with 17 files at 0644 inside. Other accounts on the Mac can read those 17.
- Code: only `explain-audit.jsonl` is set to 0600. Set `os.umask(0o077)` in the command-line entry points, and create run and exchange folders 0700.
- `own-ant.png` and `own-left.png` in the session scratch folder were not opened. If they show the owner's anatomy, they are derived health data outside the permitted place.

### 4.5 Network use

- `src/` imports no network client. The only network code is the viewer's server (`serve/server.py`), standard library, on 127.0.0.1 by default. It checks the host name, sends a strict Content-Security-Policy, uses `no-store` for study data and writes no access log. It has no login and says so when bound elsewhere.
- `web/js` contains no external address except the SVG namespace. The addresses in the NiiVue bundle point to demos and documentation, and the policy (`connect-src 'self'`) blocks outside requests.
- TotalSegmentator posts usage statistics unless its configuration says no, and recreates a missing configuration with statistics **on**. `require_usage_stats_off` refuses to run in either case and is called before and after each attempt. The lab configuration is off. The remaining gap is that a check is not a block: run the child in a network namespace without access once the weights are present.

### 4.6 Identifiers in the owner's outputs

All 90 files of the owner's run were compared, inside the lab, with the identifying header values of the source; only field names were printed. **No name, number, birth date, accession number, institution, physician, study date or UID was found** in the reports, explanations, mesh files, GLB metadata, NIfTI headers or file names. Present: the processing date (`created_at`), one tool path in `provenance.json`, and SHA-256 values of the source series. `SignOff.reviewer` would hold a reviewer's name in the report, but is left out of the text sent to a language model. A structure list can reveal sex (prostate).

### 4.7 What a language model receives

- The explanation payload holds structure names, side, tier, state, reason codes and counts; volumes only for the clinician audience. No dates, hashes, paths or reviewer. The audit log stores every payload.
- `tools/policy.py`: the default level `L0` releases nothing about a study, and personal studies are not even listed. Good defaults. The word `personal` shown to an agent does reveal that the study belongs to a real person; acceptable because the operator adds it by hand.
- Missing: `explain-prepare` has no preview or consent step before a request leaves the machine.

### 4.8 Process disclosures

- During this audit, two directory listings printed the owner's study folder name and some series UIDs into the auditor's own tool output. They went nowhere else and are not repeated here, but the brief forbids printing them.
- To end a stuck command in the lab, the auditor ran `pkill -u o3d -x cat`. That would have ended any `cat` of that user, not only its own. No effect on others is known.
- The working brief for agents contains the path of the owner's study, including provider and date. That puts an identifier in a prompt, against rule 1. Use a neutral folder name.

## 5. Regulatory positioning

Not legal advice. All of this section is for a qualified reviewer. The EU and FDA points rest on `docs/research/05-llm-roles-verification-compliance.md`; they were not verified again.

| Jurisdiction | Point | State |
| --- | --- | --- |
| Colombia, Decreto 4725/2005 | Covers software for diagnosis, supervision or treatment, and "investigación… de la estructura anatómica". A 3D model of a person's anatomy is close to those words. A web search found no sign that the replacement decree has been issued | Open. Also ask whether public source code counts as supply |
| Colombia, Ley 1581/2012 | Health data is sensitive. The household exemption ends once data reaches third parties | Finding 1 is a disclosure to third parties, of the owner's own data. Others' studies stay excluded by decision 17 |
| EU, MDR Rule 11, MDCG 2019-11 | Information used for diagnostic or therapeutic decisions is class IIa or higher. A patient-specific model is not an atlas | Intended purpose is read from all wording, not only the notice |
| US, FDA | General wellness does not clearly fit a model of a person's own scan. Software that processes a medical image does not meet the criteria for non-device decision support | The position rests on research and education, not on those exemptions |

**Outputs closest to a medical purpose, in order:**

1. CT values and volumes compared with reference ranges (`median_hu`, `low_hu`, `high_hu`, `limit_mm3`). `reference_ranges.json` itself warns that they must never be shown as such, yet the report carries them.
2. Orientation messages that describe situs variants.
3. Volumes per organ in a view called "clinician".
4. Named and counted vertebra levels: a wrong level is a known cause of harm in surgery.
5. "Check with care" on a named organ, in patient text.

**What keeps them on the safe side:** sentences about the outline and not the body; no reference values in the report; levels marked "estimated"; volumes hidden unless asked for, always with their method and "not for clinical use"; the full notice on everything; approval before patient text is shown. The viewer already calls the views "Simple" and "Full"; do the same in the report and file names (`explanation-clinician.json`).

## 6. Documents against the code

A link and anchor check over the root files, `docs/` and `studio/` found no broken link.

| Where | Says | Now |
| --- | --- | --- |
| `CLAUDE.md` | "Planning phase… no code exists" | 126 tracked files, most of them code and tests |
| `README.md` status | "No viewer yet" | Being built in `web/` and `serve/` |
| `docs/architecture.md:95`, `:97` | A model manifest with licences "is copied into every fidelity report" | No manifest exists |
| `docs/architecture.md:94` | Weights are downloaded "with the licence shown" | `download_weights` shows nothing |
| `docs/risks-and-compliance.md:115`, `docs/decisions.md:181` | "Licence manifest" as an existing control | Not built |
| `docs/concept.md:33`, `docs/architecture.md:38` | Identifying tags are removed from the working copy | No such step. Outputs are clean because ingest writes only chosen fields |
| `docs/architecture.md:82` | GPU memory still "must be measured" | Measured, in `docs/infrastructure.md` |
| `docs/architecture.md:256-258` | `studio/` and `web/` "(planned)" | Exist; `tools/`, `serve/`, `design/`, `experiments/` are missing from the list |
| `docs/roadmap.md:29` | "Everything here uses public data only" | The owner's study is used (decision 17) |
| `docs/decisions.md` | Table ends at 19 | Decisions 20–22 exist. Decision 14 is "Accepted" in the table and "proposed" in the text |
| `core/structures.py:41` | A cut-off structure is "not shown" | Shown as partial since decision 21 |

`CLAUDE.md` rules not followed: rule 1 (findings 1 and 17), rule 5 (unreviewed template), and the notice rule in `docs/risks-and-compliance.md` (finding 6).

## Checked and found sound

- No copyleft package in the core; Blender is behind a process boundary.
- Only open TotalSegmentator tasks can run, by the project's own list.
- No identifying header value in any of the 90 files of the owner's run.
- No network client in `src/`; the viewer's server is local by default and has a strict policy.
- Usage statistics are refused, not just switched off.
- No private IP address, MAC address or local hostname pattern in tracked files.
- No image, mesh, weight or DICOM file is tracked.
- An AI label, a "Not assessed" list and a "nobody has reviewed" sentence exist in both languages.
- The agent tools release nothing by default and do not repeat text from a study.
- Vendored web libraries have hashes and licence texts.
- Kidney cyst classes are excluded.

## Could not verify

- Whether anyone copied the repository while it was public.
- The licence of `cuda-toolkit` 13.2.2 and of the `cusparselt` wheel, and all codecs inside `imagecodecs`.
- What data the MR weights were trained on.
- Whether a GLB file counts as DICOM use for SNOMED CT; the fee for Colombia.
- The present wording of EU and FDA guidance, and the status of the Colombian draft beyond a web search.
- The finished viewer: `web/index.html` did not exist yet, so placement and persistence of the notice could not be tested.
- The content of the two pictures in the scratch folder; not opened on purpose.
- The Spanish by a native medical translator, and anatomy by a clinician.
- Reports of the owner's exams were not opened, as instructed.

## Appendix A. Draft `NOTICE`

Fill in the holder and the final name. Check it again whenever a dependency changes.

```text
open3DviewDoctor
Copyright 2026 [copyright holder]

Licensed under the Apache License, Version 2.0, except the directory studio/,
which is licensed under the GNU General Public License, version 3 or later.

This is research and educational software. It is not a medical device.

----------------------------------------------------------------------
Data derived from third parties

src/trasluz/verify/resources/reference_ranges.json contains statistics computed
from the "TotalSegmentator" CT dataset, small version 2.0.1, by J. Wasserthal
and co-authors, University Hospital Basel.
https://doi.org/10.5281/zenodo.10047263
Licensed under CC BY 4.0, https://creativecommons.org/licenses/by/4.0/
Changes: only summary statistics are included; no image or mask.
The authors do not endorse this software.

----------------------------------------------------------------------
Software included in web/vendor/

three.js 0.187.0, MIT License. See web/vendor/three/LICENSE.
NiiVue 0.69.0, Copyright (c) 2021, Niivue, BSD 2-Clause License.
See web/vendor/niivue/LICENSE. Its bundle contains further libraries and the
Roboto font (Apache License 2.0); see web/vendor/niivue/licences/.

----------------------------------------------------------------------
Software used, not included

SimpleITK: Copyright 2010-2019 Insight Software Consortium,
Copyright 2020 NumFOCUS. Apache License 2.0. A distribution that contains
SimpleITK must include its complete NOTICE file.

Segmentation: TotalSegmentator, Apache License 2.0. Please cite
Wasserthal et al., Radiology: Artificial Intelligence, 2023,
https://doi.org/10.1148/ryai.230024

NVIDIA CUDA libraries, if installed, are subject to the NVIDIA EULA and are not
distributed with this software.

----------------------------------------------------------------------
[Only if SNOMED CT codes are exported; confirm the wording and the licence]

This material includes SNOMED Clinical Terms(R) (SNOMED CT(R)), used by
permission of SNOMED International. All rights reserved. SNOMED CT was
originally created by the College of American Pathologists.
```

## Appendix B. Third-party licences

Core, as installed on 2026-12-26. "Direct" means named in `pyproject.toml`.

| Package | Version | Licence | Direct |
| --- | --- | --- | --- |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Yes |
| scipy | 1.18.1 | BSD-3-Clause | Yes |
| nibabel | 5.5.0 | MIT | Yes |
| pydicom | 3.0.2 | MIT | Yes |
| python-gdcm | 3.2.6 | Apache-2.0; bundles openjp2, jpeg, charls, expat, uuid | Yes |
| pylibjpeg | 2.1.0 | MIT | Yes |
| pylibjpeg-openjpeg | 2.6.0 | MIT | Yes |
| SimpleITK | 2.6.0 | Apache-2.0, with NOTICE | Yes |
| vtk | 9.7.3 | BSD-3-Clause; bundles many libraries | Yes |
| pydantic | 2.14.4 | MIT | Yes |
| pydantic-core | 2.50.5 | MIT | No |
| annotated-types | 0.8.0 | MIT | No |
| typing-inspection | 0.4.5 | MIT | No |
| typing-extensions | 4.16.0 | PSF-2.0 | No |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | No |
| matplotlib | 3.11.2 | PSF-style | No |
| contourpy | 1.4.0 | BSD-3-Clause | No |
| cycler | 0.12.1 | BSD-3-Clause | No |
| fonttools | 4.69.1 | MIT | No |
| kiwisolver | 1.5.1 | BSD-3-Clause | No |
| pillow | 13.0.0 | MIT-CMU | No |
| pyparsing | 3.3.4 | MIT | No |
| python-dateutil | 4.0.0 | BSD-3-Clause (and Apache-2.0) | No |
| tzdata | 2026.6 | Apache-2.0 | No |

Viewer: see `web/vendor/VERSIONS.md`.

Separate programs and environments, not distributed:

| Component | Version | Licence |
| --- | --- | --- |
| TotalSegmentator, code and weights of `total` and `total_mr` | 2.18.0 | Apache-2.0, according to its README |
| nnU-Net v2 | 2.9.2 | Apache-2.0 |
| PyTorch | 2.16.0 | BSD-3-Clause |
| connected-components-3d | 4.1.1 | LGPL-3.0-or-later |
| certifi; tqdm | – | MPL-2.0; MPL-2.0 AND MIT |
| CUDA 13.2 libraries, cuDNN | 13.2.x; 9.28.1.4 | NVIDIA proprietary |
| dcm2niix (optional) | 1.0.20241211 | BSD-3-Clause |
| Blender (optional) | 5.2.6 | GPL-3.0-or-later |
| mcp (optional) | 2.4.1 | MIT |
