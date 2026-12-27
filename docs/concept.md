# Concept

What open3DviewDoctor is, who it is for, and how the original idea changed after the research.

## In one paragraph

open3DviewDoctor is a self-hosted tool that turns a medical imaging study into a 3D model of that patient's own anatomy, shows it in a browser next to the original images, and says for every structure how far it can be trusted. Specialised models running on the owner's server do the measuring. Language models plan, explain and translate. Blender produces the pictures and videos. It is for understanding and discussion. It is not a diagnostic tool or a medical device.

## How the brief changed

The original brief was sound in its goal and optimistic about two means. The research settled both.

| The brief said | What the research found | Direction taken |
| --- | --- | --- |
| AI APIs such as DeepSeek, OpenAI and Claude reconstruct the anatomy | No general vision-language model can produce geometry. On a medical grounding benchmark they scored a mean IoU of 0.05–0.24, against 0.10 for a box placed at the image centre. They answer left/right questions on rotated CT slices at chance. Anthropic, OpenAI and Google each state that their models are not meant for reading CT or MRI | Geometry comes from local segmentation models and deterministic code. Language models never produce a surface, a number, a side or a finding |
| Reconstruct in 3D using Blender | Blender adds presentation quality, not accuracy. Anything that edits geometry after it has been verified is a risk | Blender is the studio: stills, video, ray-traced volume images, AR files. The measured model exists before Blender and is checked again after it |
| Accept any commonly used medical image | True for viewing. For 3D, the input decides what is honest: thin-slice CT supports about 1 mm; routine MRI leaves gaps between slices; one X-ray contains no 3D shape at all | Every structure carries a fidelity tier, from "measured from your scan" to "illustration, not your anatomy". The tool may refuse |
| Highest possible accuracy, with verification | Segmentation is the largest error, and models trained on the same data agree with each other while both wrong | Verification is a pipeline stage with hard gates, and its result is shown to the user |
| Useful for professionals and patients | The evidence for patient benefit comes from clinician-led sessions, mostly with printed models. Nothing was found on patients using such a viewer alone | Two views of one verified model. The patient view is designed for use alongside a clinician first |
| Something new | Open projects already do "upload scan, segment, view in browser": 3DScan, MedVault, mri-to-3d. None documents a per-structure accuracy report against the source images | Reuse the solved parts. Build the verification, the two views and the grounded explanation |

## Who it is for

| Person | Situation | What they need |
| --- | --- | --- |
| A patient with a CD or a download of their own study | Has images they cannot read and a report they half understand | To see where things are in their own body, in plain words, without being misled about certainty |
| A clinician explaining a case | Has five minutes and a patient who does not read axial slices | A model that opens fast, shows the relevant structures, and links every surface back to the images |
| A student or teacher | Wants real anatomy, not an atlas | Public cases with named structures and the source slices beside them |
| Someone who runs their own server | Does not want medical images on someone else's cloud | One documented installation that works offline |

## What using it looks like

1. **Upload.** A folder, ZIP or disc image from the hospital, or NIfTI files. The tool finds the DICOM by content, ignores the bundled viewer, and removes identifying tags from its working copy.
2. **Triage.** It lists the series, proposes the one best suited to 3D with the reason, and states the highest tier that input can reach. The user can override the choice.
3. **Reconstruction.** Segmentation, meshing and the verification gates run locally. A lumbar MRI takes one path, a thin-slice chest CT another.
4. **Review.** Outlines of the final model are shown on the source slices. Someone signs it off before it is shared.
5. **Explore.** In the browser, on a phone or a laptop: the 3D model on one side, the slices on the other. Selecting a structure in either highlights it in both.
6. **Understand.** Plain-language text describes where each structure is and what it does, in Spanish or English, generated only from the facts the pipeline measured.
7. **Take away.** A picture, a short video, an AR file for a phone, a printable 3MF, and the fidelity report.

## Principles

1. **Measured, not imagined.** Every surface traces to voxels of the source, or is visibly labelled as not doing so.
2. **Verification is part of the product.** A model without its fidelity report is not finished.
3. **Local first.** By default nothing leaves the server. Cloud use is opt-in, shows exactly what will be sent, and never includes original images or a face.
4. **Language models explain; they do not perceive.** They work from structured facts produced by the pipeline.
5. **The tool may say no.** Refusing to build a model the input cannot support is a correct result.
6. **Reuse what is solved.** Segmentation, DICOM parsing, meshing and viewing exist. The project's own work is what joins and checks them.
7. **Works without the optional parts.** With no language model, no Blender and no network, the core still produces a verified model and a linked view.
8. **Reproducible.** Every artefact records what produced it, from which input, with which versions.

## What makes it worth building

An expert with 3D Slicer, TotalSegmentator and OHIF can already do almost everything technical here. What that combination does not give is a result that a non-expert can open, understand and appropriately doubt. Most of this project is therefore joining, checking and presenting. Four things justify it, strongest first:

1. **A per-structure fidelity report.** No open project reviewed documents one. It shows that the model matches the segmentation and the image edges, and it says plainly that this is not proof the segmentation is anatomically right.
2. **Two views from one source of truth.** A clinician view and a patient view built from the same meshes, numbers and checks.
3. **Explanation tied to measurements.** A meta-analysis of 38 studies found that simplified radiology text greatly improves understanding and contains errors in 7.2 % of outputs. Text whose every number and side is checked against the pipeline's own facts is a direct answer to that.
4. **Publication-quality images and video from a headless server.** Distinctive, and the weakest of the four: browser viewers now offer cinematic rendering, and realism can make an uncertain model look certain.

## What it will not do

| Excluded | Why |
| --- | --- |
| Detect, name or hint at disease; flag anything as normal or abnormal | It is the line that makes software a medical device, and automatic lesion masks are unreliable (roughly 0.3–0.7 Dice in one broad benchmark) |
| Surgical planning, implant sizing, cutting guides, treatment suggestions | Regulated device functions in the US, EU and Colombia |
| A patient-specific 3D model from one X-ray | The image does not contain it |
| Use general image-to-3D generators for anatomy | They produce plausible shapes that are not the patient's |
| Send original images, or any head or face content, to a cloud provider | Health data, and a rendered head identifies its owner |
| Train large models | Not possible on the available hardware, and not needed |
| Replace 3D Slicer or a radiology viewer | Experts keep their tools. Results are exported in formats those tools open |

## How we will know it works

| Measure | Target for the first usable version |
| --- | --- |
| A thin-slice CT from the golden set goes from upload to a verified, linked 3D view with no manual step | Yes, on the lab hardware |
| Every deliberately broken input (mirrored, tilted, missing slices, truncated organ) is stopped or flagged by a gate | All of them |
| Mesh-to-mask deviation, per structure | Within the limits in [accuracy-and-verification.md](accuracy-and-verification.md), measured and shown |
| The pipeline runs with no language model, no Blender and no network | Yes |
| A person with no medical training can tell a Tier A structure from a Tier D one without reading the label | To be tested with real users |
| No text shown to a patient contains a number, side or structure that the pipeline did not produce | Enforced by an automatic checker |

## Decisions the owner has taken, and the one still open

Recorded in full in [decisions.md](decisions.md).

1. **The name: open.** "Doctor" suggests a medical purpose, which is the opposite of the positioning the regulation research recommends. The project will be renamed (decision 19); the shortlist is in [research/06-naming.md](research/06-naming.md).
2. **The licence: decided.** Apache-2.0 core, with commercial use kept possible (decision 18).
3. **Build on 3DScan or stay independent: open**, and technical. It needs the hands-on trial in Phase 1.
4. **The memory setting on the lab server: decided.** It does not gate the work (decision 17).
