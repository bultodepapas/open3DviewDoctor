# Risks and compliance

What can go wrong, what limits the project accepts to stay on the right side of privacy law and medical-device regulation, and the wording it uses.

This page is engineering guidance, not legal advice. The sources are in [research/05-llm-roles-verification-compliance.md](research/05-llm-roles-verification-compliance.md). Items marked "needs review" require a qualified person before a public release.

## Positioning

open3DviewDoctor is research and educational software for visualising and discussing imaging studies. It is not a medical device.

Regulators decide by intended purpose, and they read it from features, screenshots and marketing as well as from disclaimers. Being free, open source or self-hosted does not change that. So the positioning is held by what the tool does, with the wording as a second line.

### Features that stay out

| Feature | Why it is excluded |
| --- | --- |
| Detecting, naming or hinting at disease | Device function everywhere; automatic lesion masks are unreliable |
| Marking anything normal or abnormal, including by colour or by a volume threshold | The same |
| Surgical planning, implant sizing, cutting guides | FDA lists building 3D models from CT to plan surgery as a device function |
| Treatment or urgency suggestions | Recommendations to patients meet the device definition |
| Claims of clinical, diagnostic or sub-millimetre accuracy | Unsupported by the evidence, and a statement of medical purpose |

### The grey area

Volumes and distances. FDA names measurement as an example of image analysis. They are shown as approximate properties of the model, with their method and uncertainty, and are hidden by default in the patient view.

### Wording

Full notice, for the first screen, the documentation and every export:

> **open3DviewDoctor is research and educational software. It is not a medical device and has not been cleared, approved or certified by the FDA, INVIMA or any other authority, and it is not CE marked. Do not use it for diagnosis, treatment, surgical planning or any clinical decision. The 3D model is an approximate, computer-generated reconstruction. It may be incomplete or wrong, it does not look for disease, and the absence of a visible problem does not mean there is none. The original images and your clinician's report always take priority.**

> **open3DviewDoctor es un software educativo y de investigación. No es un dispositivo médico, no ha sido autorizado, aprobado ni certificado por el INVIMA, la FDA ni ninguna otra autoridad, y no cuenta con marcado CE. No lo use para diagnóstico, tratamiento, planeación quirúrgica ni decisiones clínicas. El modelo 3D es una reconstrucción aproximada generada por computador. Puede estar incompleto o ser incorrecto, no busca enfermedades, y que no se vea un problema no significa que no exista. Las imágenes originales y el informe de su médico siempre tienen prioridad.**

Persistent on-screen notice: "For information only. Not for diagnostic use." / "Solo informativo. No apto para uso diagnóstico."

The clinician view is described as "for discussion, teaching and research".

### By jurisdiction

| Where | What makes software a device | Where this project stands | Status |
| --- | --- | --- | --- |
| United States | Processing or analysing a medical image for a medical purpose. Measurement and identifying normal or abnormal structures are examples | General patient education, and display for patient consultation with a persistent "not for diagnostic use" notice, are listed as non-device functions | Reasonably clear |
| European Union | Software providing information used for diagnostic or therapeutic decisions is class IIa or higher. Free supply counts when in the course of a commercial activity | A patient-specific model is closer to the line than an atlas | Needs review before any EU-facing release |
| Colombia | Decreto 4725 de 2005 includes software intended for diagnosis, supervision or treatment, and for "investigación… de la estructura anatómica". A replacement decree was in draft | The anatomy wording is broad | **Needs a local opinion** |

If clinical use were ever intended, the path is a legal manufacturer, a quality system (ISO 13485), a software lifecycle (IEC 62304), risk management (ISO 14971), clinical evaluation and registration. Keeping requirements, a risk log and test evidence from the start costs little and avoids rework; the decision log and the fidelity reports already do part of that.

## Privacy

### Posture

| Rule | Reason |
| --- | --- |
| Nothing leaves the server by default | Health data is a sensitive category; the simplest compliant design sends nothing |
| Cloud use is opt-in, per provider and per study, with the exact payload shown first | Colombian law requires explicit, informed authorisation for sensitive data, with no pre-ticked box |
| Cloud calls start with structured facts only | They carry most of the value and the least risk. They are still health data if linkable to a person |
| Original images are never sent to a provider | No use in the design needs them |
| Head and face content never leaves the server | Face recognition matched CT-derived faces at 78 % and MRI at 97–98 % in one study |
| Patient data goes only to providers on the allow-list | Each entry records contract, retention, region and review date |
| No hosted demo that accepts uploads | It would make the operator a data controller under EU law |
| Minors' studies: guardian consent, no cloud, no public sharing | Stricter rules apply in every jurisdiction reviewed |

### By jurisdiction

| Where | Key rule | Consequence |
| --- | --- | --- |
| Colombia | Ley 1581 de 2012: health data is sensitive; processing needs explicit authorisation. The household exemption ends when data is supplied to a third party. Transfers to countries without adequate protection are prohibited without express authorisation; the 2017 list includes the EU and the US and not China | Separate consent for cloud use. China-hosted endpoints blocked for patient data. A short impact study before enabling cloud use, as the regulator's 2024 AI circular expects |
| European Union | Health data is a special category. Whoever provides the means of processing is outside the household exemption | A self-hosted tool run by its user is that user's responsibility; a hosted service would be ours |
| United States | HIPAA binds covered entities and their business associates | A private person is probably outside it; a clinic using the tool is not, and would need agreements with any provider |

Needs review: whether a cloud call is a *transferencia* or a *transmisión* under Colombian law, and whether standard vendor terms satisfy the processor-contract rule.

### De-identification

Tags are cleaned following the DICOM standard's confidentiality profile. Burned-in text is masked by text recognition and previewed by a person: good tools are close to complete and not complete. The standard itself says its profile does not guarantee removal of all identifying information.

Segmentation runs on the original data locally, because removing the face first would damage facial bone and sinuses. The face is removed from what is displayed and shared, not from what is measured.

## Risk register

Likelihood and impact are judgements, to be revised as evidence arrives.

### Patient safety

| Risk | Likelihood | Impact | Control |
| --- | --- | --- | --- |
| A mirrored model (left and right swapped) | Medium | Severe | Orientation gate; one coordinate convention; determinant test; asymmetric phantom on every commit; markers generated from the transform |
| False reassurance: a clean model looks healthy | High | High | "This model does not look for disease" stated in the view; a list of what was not assessed |
| Alarm: a rough or missing part looks like disease | Medium | Medium | Truncated and low-confidence structures marked; neutral colours; no red for "problem" |
| A generic illustration mistaken for the patient's anatomy | Medium | High | Separate layer, distinct flat style, a pattern on the part and a counted line in the legend |
| Over-trust in a realistic render | High | Medium | Plain default look; realism opt-in; source slices one click away |
| Wrong vertebral level | Medium | Medium | Levels labelled "estimated" unless the scan supports a count; no planning use |
| Explanation text adds a finding or a wrong side | Medium | High | Text generated from structured facts only; automatic checker; human approval; template fallback |
| Incidental findings visible in the model | High | Medium | Never detected or hinted at; the user is referred to the official report |
| A patient delays care because the model "looks fine" | Low | Severe | No urgency language; every page directs questions to the clinician |

### Technical

| Risk | Likelihood | Impact | Control |
| --- | --- | --- | --- |
| The primary model does not fit in 8 GiB next to the neighbours | Medium | High | Measured first in Phase 1; split and streaming modes; CPU fallback; the pipeline can run on another machine |
| Silent corruption from unvalidated host memory | Medium | High | Accepted by the owner (decision 17). Content hashes checked on read; quoted measurements run twice |
| A second-opinion model shares the primary's errors | High | Medium | Only independently trained models count; agreement between related models is ignored |
| Dependence on a pre-release viewer library | Medium | Medium | Exact version pinned; slice engine behind an interface; a named fallback |
| A dependency renumbers or renames structures | High | Medium | Structures stored by name and code; versions pinned |
| Smoothing or decimation changes the anatomy | Medium | Medium | Bounded smoothing; deviation measured against the reference mesh; measurements only on the reference mesh |
| No backups on the lab node | High | Medium | Code in git; everything else reproducible from public sources; originals of real studies kept elsewhere by their owner |

### Project

| Risk | Likelihood | Impact | Control |
| --- | --- | --- | --- |
| An existing project already covers most of the plan | High | Medium | Evaluate 3DScan before building a back end; build only the parts that are missing |
| A model's licence blocks later use | Medium | Medium | Licence manifest; non-commercial models optional and off by default; decide early on commercial intent |
| Scope grows towards a radiology workstation | Medium | Medium | The exclusion list above; experts keep their own tools, and results are exported in formats those tools open |
| The patient view does not help patients on their own | Medium | High | Designed for use with a clinician first; a small usability study before wider use. No evidence was found for unsupervised use |
| A regulator reads the tool as a device | Low | High | The exclusion list; consistent wording; a local opinion before public release; reconsider the name |

## Licences to track

| Component | Licence | Handling |
| --- | --- | --- |
| TotalSegmentator, open tasks | Apache-2.0 code, open weights | Default |
| TotalSegmentator: limb bones, heart chambers, face, tissue types | Licence key; free for non-commercial use only | Not used by default. MOOSE covers limb bones |
| MOOSE 4.x | Apache-2.0 code, CC BY 4.0 weights; part of the source data is non-commercial | Default for second opinions; flag for legal review if commercial |
| CADS | Custom by default; `open` weights CC BY-SA 4.0 | Use `open` only; share-alike applies to derivatives of the weights |
| nnInteractive | Apache-2.0 code, CC BY-NC-SA weights | Optional, off by default |
| Blender and anything importing its Python interface | GPL | Separate component, run as a subprocess |
| Orthanc | GPL / AGPL | Separate optional service |
| MedGemma | Google's own terms | Optional local model; terms shown at download |
| BodyParts3D (generic anatomy) | CC BY 4.0 | Default for illustrations |
| SKEL and similar body models | Non-commercial, no redistribution | Not used |
| Public datasets for demos | CC BY 4.0 only (TotalSegmentator CT, TotalSegmentator MRI v3, SPIDER) | Attribution in the demo; no heads |

## Reviews needed before a public release

1. Colombian counsel: the device question under Decreto 4725 and its replacement; cloud calls under Ley 1581.
2. A radiologist: acceptable tolerance per structure for education; the template descriptions; whether volumes belong in the patient view.
3. Patients and a clinician: whether the texts are understandable and safe in Colombian Spanish.
4. The regulator's current list of countries with adequate data protection.
