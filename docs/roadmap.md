# Roadmap

The order of work, what each phase must prove before the next begins, and what happens first.

No dates are given. Each phase ends when its exit criteria are met, and the first phase exists to replace the estimates in this repository with measurements.

## Overview

| Phase | Goal | Proves |
| --- | --- | --- |
| 0 | Research and direction | The concept is sound and the choices have reasons. **Done** |
| 1 | Lab and feasibility | The chosen tools run on the lab hardware, and the open decisions can be closed |
| 2 | CT core | A thin-slice CT becomes a verified model with a fidelity report, from the command line |
| 3 | Linked viewer | The model and the source slices are explored together in a browser, in two modes |
| 4 | Studio and language | Blender produces the images and video; a language model explains, within its limits |
| 5 | MRI, starting with the lumbar spine | Thick-slice, multi-series MRI is handled honestly as Tier B |
| 6 | Correction and second opinions | A person can fix a segmentation; independent models flag disagreements |
| 7 | Other inputs | X-ray, image stacks and degraded inputs, each in its proper tier |
| 8 | Packaging and first users | Someone else can install it; real users test the patient view |

CT comes first because it is the best-documented route to an accurate model and the simplest to verify. The lumbar spine comes first among MRI targets because it is one of the most common MRI exams and a public dataset with ground truth (SPIDER) exists for it.

## Phase 0 — Research and direction (done)

Delivered in this repository: the [concept](concept.md), the [architecture](architecture.md), the [accuracy and verification](accuracy-and-verification.md) method, the [infrastructure plan](infrastructure.md), the [risks](risks-and-compliance.md), the [decision log](decisions.md) and five [research reports](research/).

## Phase 1 — Lab and feasibility

Measurements quoted from this phase use public data. Private studies may be run in the lab ([decision 17](decisions.md)); nothing about them is written into this repository.

| # | Work | Answers |
| --- | --- | --- |
| 1.1 | Create the lab container on Uranio, following the Homelab procedure | — |
| 1.2 | Fetch the golden set (G1, G2) and write the phantom generators (G0) | — |
| 1.3 | Run TotalSegmentator on small, medium and large CTs in default, split and streaming modes, and on CPU. Record peak VRAM, peak RAM and time | Does the primary model fit in 8 GiB next to the neighbours? |
| 1.4 | Run MOOSE 4.x and CADS `open` on the same cases | Are they good enough to be second opinions, and do they fit? |
| 1.5 | Label map → surface nets → GLB, by hand, for one torso. Open it in NiiVue and in three.js on a mid-range phone | Do the size budgets hold? Does the built-in 3D-to-slice link work with 100 labels? |
| 1.6 | The five threshold experiments in [accuracy-and-verification.md](accuracy-and-verification.md) | Where is the A/B boundary? What smoothing limit is safe? |
| 1.7 | Blender: import the reference mesh, render a still and a 10-second turntable, export GLB and USDZ, compare vertices with the input. Render one raw CT volume | Render times and VRAM. Does the geometry lock hold through export? |
| 1.8 | Install 3DScan and run one study through it | Build on it, contribute to it, or only borrow from it? |
| 1.9 | Ask a small local model and one cloud model to explain the same structured facts in Spanish and English | Is a local model good enough for the offline default? |

**Exit criteria**

- A table of measured VRAM, RAM and time for every model in the shortlist, replacing the published figures in the documents.
- The tier thresholds and smoothing limits set from data.
- The decisions marked "open" in [decisions.md](decisions.md) closed, or explicitly deferred with a reason.
- Every quoted measurement run twice, because the host's memory is an accepted risk ([decision 17](decisions.md)). See [infrastructure.md](infrastructure.md).

## Phase 2 — CT core

A command-line pipeline for thin-slice CT, with no viewer, no Blender and no language model.

| Deliverable | Detail |
| --- | --- |
| Ingest | Folder, ZIP and ISO; DICOM found by content; classic and enhanced multi-frame; the common compressed formats; NIfTI |
| De-identification | Tag cleaning by the standard's profile; burned-in text masked; a preview before anything is kept |
| Triage | Series grouping and scoring; the choice and its reason; the best possible tier |
| Segmentation runner | One GPU queue, each job in its own process, with the fallback order for out-of-memory |
| Canonical store | Label map, structure table, provenance record, content hashes |
| Meshing | Reference mesh and display meshes, with bounded smoothing and error-driven decimation |
| Gates 1, 2, 3 and 5 | Geometry, orientation, anatomical rules, mesh round trip |
| Fidelity report | Machine-readable and rendered |
| Exports | GLB with named structures, 3MF, DICOM-SEG |
| Tests | G0 on every commit; G1 on every pipeline change |

**Exit criteria**

- A golden-set CT goes from upload to verified exports with no manual step.
- Every deliberately broken input (mirrored, tilted, missing slices, truncated organ, fake DICOM) is stopped or flagged.
- The asymmetric phantom keeps its handedness through every export.
- Independent accuracy on G2 measured and published in the repository, per structure.

## Phase 3 — Linked viewer

| Deliverable | Detail |
| --- | --- |
| API and job queue | Upload, progress, results; the audit log |
| Slice view and 3D view with the bridge | Select in either, highlighted in both |
| Gate 7 | The contour-overlay montage and the sign-off step |
| Clinician view | Structure tree, three planes, status per structure, measurements with method and uncertainty |
| Patient view | Guided tour, everyday names, tier styling, "where this came from" |
| Template text | Reviewed descriptions per structure in Spanish and English, with no language model |
| Persistent notice | "For information only. Not for diagnostic use." in both languages |

**Exit criteria**

- The whole journey works offline on a laptop and a mid-range phone.
- Tier A, B and D structures are visibly different without reading a label, checked informally with people who have no medical training.
- Accessibility checks pass: keyboard, screen reader, colour not the only signal.

## Phase 4 — Studio and language

| Deliverable | Detail |
| --- | --- |
| Studio templates | Still, turntable, cut-away, guided-tour clip, raw-volume image; each driven by a validated job description |
| Gate 6 | The geometry lock on everything Blender writes |
| AR export | USDZ and the share page |
| Provider adapter and allow-list | Anthropic format and OpenAI-compatible format; a local model for the offline default |
| Tools for the planner | A small typed set, reusing the existing TotalSegmentator server where it fits |
| Explanation | Generated from structured facts at level L1, with the output checker; templates as fallback |
| Consent and preview | The exact payload shown before any cloud call |

**Exit criteria**

- The product still passes Phase 3's criteria with Blender and every language model switched off.
- On a test set of structured facts with known traps, no generated text contains a number, side or structure absent from its input.
- Every cloud call appears in the log with its payload.

## Phase 5 — MRI, starting with the lumbar spine

| Deliverable | Detail |
| --- | --- |
| Multi-series handling | Per-frame geometry for enhanced MR, including axial groups angled to each disc; series registered to each other |
| Segmentation | TotalSegmentator MR, plus TotalSpineSeg or SPINEPS for vertebra levels |
| Fusion | Surfaces combined across sagittal, coronal and axial series, weighted by in-plane resolution |
| Tier B presentation | Solid at the slices, lighter between them; slice planes can be shown; measurements carry the slice interval |
| Vertebra numbering | Marked "estimated" unless the scan supports a reliable count |
| Evaluation | SPIDER for accuracy; a leave-one-slice-out test for the interpolation |

**Exit criteria**

- Accuracy on SPIDER measured per structure, and the gap to thin-slice CT stated in the documentation.
- The fused model is measurably closer to ground truth than any single series, or fusion is dropped.
- A complete routine study from a public dataset runs end to end on the lab host.

Later MRI targets, in the order the evidence supports: brain (FastSurfer, SynthSeg), knee, abdomen.

## Phase 6 — Correction and second opinions

| Deliverable | Detail |
| --- | --- |
| Gate 4 | An independent second model for selected structures, with disagreement drawn on the surface |
| Interactive correction | nnInteractive as an optional component, off by default, with its licence shown |
| Revision history | Who changed which structure and when; tiers raised only by a named reviewer |
| Round trip with expert tools | Results open in 3D Slicer; corrections made there can be imported |
| Assisted correction | An agent proposes prompts and a person confirms. Only with opt-in, because rendered views go to the provider |

## Phase 7 — Other inputs

| Input | What is offered | Tier |
| --- | --- | --- |
| Chest X-ray | A 2D anatomy overlay on the image | None; 2D only |
| Any study with too little data for 3D | A generic illustration in a separate layer | D |
| Image stacks as JPEG or PNG | A model with user-confirmed scale, or "not to scale" with measuring disabled | B at most |
| CBCT, dental | Bone and teeth, without fixed intensity thresholds | A for bone |
| Two X-ray views of one supported bone | A research prototype with an uncertainty map, if it can be trained and tested on real radiographs | C |

The two-view X-ray item is research with an uncertain outcome. No validated open weights exist today, and published results are mostly tested on simulated radiographs.

## Phase 8 — Packaging and first users

- [Docker Compose installation](guide/self-hosting.md) for a Linux host or VM. The viewer was exercised on Debian. End-to-end CPU and GPU segmentation in the packaged images remains to be verified.
- [Installation and operation](instalacion.es.md), [user manual](manual.es.md) and [bundled tools and model tasks](guide/self-hosting.md#components). Review redistribution terms before publishing an image.
- A small usability study of the patient view, with a clinician present.
- A review of the positioning text and the excluded features by someone qualified in Colombian health regulation, before any public release that invites patients.

## What happens next

Written on 2026-12-27. The phases above are the plan as it was drawn; the code has moved across several of them at once, so this section says what exists and what is next.

**What exists.** The pipeline from a study to a checked model with its fidelity report (`trasluz run`), including the fill-in between thick slices ([accuracy-and-verification.md](accuracy-and-verification.md)); mesh levels for the viewer; the viewer; the Blender templates for pictures; the typed tool layer, the skills and the chat loop for an AI agent ([agent.md](agent.md), [skills.md](skills.md)); the web application that runs a study from upload to result ([app.md](app.md)). The lab container exists ([infrastructure.md](infrastructure.md)). No real provider has been called yet: the chat has only been driven by a stand-in.

**Since decision 31 (2026-12-27) the order of work is kept in [status.md](status.md).** The list below is the order as it stood before; its items 3 to 5 now wait until a public release is considered.

**Next, in this order.**

1. Run the application in the lab container on the current code and repeat the automatic job there on a public CT and a public MRI.
2. The agent as modeller is measured ([research/10-agent-as-modeller.md](research/10-agent-as-modeller.md), decision 30): practically as close to the truth as the pipeline, not closer. Next: move the hold-out choice of the fill between slices into `prepare` and measure it there; offer the modeller in the application as an option, with its parts marked.
3. Close the open items of the two audits in [audits/](audits/): gate messages that could read as findings, the full notice on every export, the network block for the segmentation process, laterality in the exported codes.
4. De-identification, tested, before any study that is not the owner's enters the lab (decision 17).
5. Review of the fixed wording in both languages by a clinician, a lawyer and a native medical translator (decision 29), and human review of the two Blender templates.
6. The work items of Phase 1 that are still open: the golden set with recorded figures, the second model of gate 4, the container's restart test.
7. Mesh levels: building them is 3 to 4 times faster since 2026-12-27 (measured on public CTs; see the commit of that day). What is left of the stage is mostly gate 5 on each level, which builds the surface of every mask again; reusing it is the next saving.

**The owner's choices that are open.** The name, from the shortlist in [research/06-naming.md](research/06-naming.md) (the package is `trasluz` until then, decision 20). Whether to register for the datasets that need it ([research/09-more-public-data.md](research/09-more-public-data.md)).
