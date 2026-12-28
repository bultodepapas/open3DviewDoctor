---
name: mr-field-review
description: Review the entire field of view of a privately staged MRI study for a layered Blender reconstruction, audit missing context and distinguish inferred junctions from image evidence.
---

# Whole-field reconstruction review

Use this as an extension of the [two-pass workflow](../../../v11/skills/mr-two-pass/SKILL.md). Keep the clinical target in focus and inventory the remainder of each acquisition. Work locally on the supplied study only. Do not send pixels, paths, identifiers or derived anatomy to a remote service. Use the software in [V12](../../README.md) for registered MRI derivatives.

## First pass — inventory before modelling

1. Read the acquisition descriptions, frame of reference, field of view, in-plane spacing, slice centres, thickness, orientation and motion checks. A stack may contain multiple separately angled slabs. Keep an image-only record of every stack that fails registration. Never place it at the origin as a substitute.
2. Inspect the raw view and compare the application defaults, export list and render filters. Identify hidden meshes before creating new ones. Account for every acquired image exactly once.
3. For each series, inventory spine, disc junctions, canal, cord and roots, vessels, muscle groups, osseous neighbours, external contour, subcutaneous layer, solid organs, bowel and any other visible structures. Include partially imaged structures and unclassified signal. Record one row per candidate with supporting slice numbers, competing labels, rejected evidence and a reason for each decision.
4. Use one of these dispositions for each row. **Surface** needs a traceable footprint, a plausible identity and repeatable contours. **Fragment** is a bounded local estimate with explicit cut margins. **Illustration** is an inferred relationship that can be hidden. **Image only** preserves ambiguous or moving signal. **Outside field** means no coverage. A missing label cannot establish anatomical absence.
5. Use a modality-appropriate model locally. Preserve all transforms in patient millimetres. Cross-check native predictions with other acquired contrasts on their true shared support. A crop or reflection of the same scan is a stability test only. Never compare left and right without resolving coordinate and label conventions.
6. Trace the visible body–air boundary separately from any bright superficial band. Use fat suppression only after checking sequence and correspondence. Leave surfaces open where coverage ends. Do not estimate skin thickness, fat fraction or tissue density from a display image.
7. Check the coronal field for paired organs, broad muscle envelopes and pelvic context. Use local axial images for muscle subdivisions. Avoid displaying two estimates of the same tissue simultaneously. Retain the more detailed alternative for comparison. Never connect muscle fragments across blank slices just to improve a silhouette.
8. Pool ambiguous bowel classes as local regions only when repeatable. Do not connect separate loops, invent a lumen or extrapolate an organ beyond the field. Keep unstable assignments on the image plane. A neural canal estimate cannot establish individual nerve trajectories or contact.
9. Freeze the indexed baseline, candidates and the native images with hashes. Produce full-frame and magnified comparisons from the actual triangles. Stop modelling for an independent review.

## Second pass — challenge every addition

Before revising a dark disc margin, follow the [low-signal boundary review](disc-boundaries.md). Apply it to the whole circumference, even when the apparent gap is confined to the endplates.

* Look at source images with contours off first. Then toggle the proposed outlines. For each part, record one supporting observation and the strongest competing explanation. Inspect adjacent slices, an independently acquired angle where present and the ends of the field. Mark uncertain borders provisional even when the model is stable.
* For a floating disc, audit the source label grid, opposing mesh faces, transforms and the reloaded Blender scene separately. Verify both ends of each disc. Report area sampling, eligibility, coverage, the effect of interpolation and remaining gaps. Do not turn a segmentation gap into a medical finding.
* If the source cannot separate the cartilage and bone, retain the bone and disc surfaces. A reversible junction illustration can occupy conservative opposing patches with positive clearance. Keep the peripheral rim, canal and posterior contour intact. Record residual clearances including eligible but uncovered samples. Do not assign cartilage thickness or infer contact from these values.
* Prefer the smallest justified edit. Preserve an unchanged alternative. If a proposal only improves appearance, either identify it as an illustration or keep it out. Recompute native intersections, inspect changes in orthogonal planes and reopen the saved scene without scripts. Validate triangle counts, correspondence, orientation, degeneracies, overlaps, full containment and intended open edges separately. Flag any check that was unavailable.
* Reconcile visible collections, preview render, web toggles and GLB inventory. Explain clipped faces, open boundaries, inferred layers and unmodelled structures. Supply a route back to the original slice for every displayed estimate. For a single projection or an unregistered series, keep the view image-only until a supported geometric method is available.

## Output for the next reviewer

Return a private evidence table, per-layer decisions, a before/after image plate, an unchanged fallback, a local scene with source planes, an offline viewer and a short list of unresolved questions. Distinguish file conversion tolerances from image resolution and anatomical uncertainty. Do not diagnose or infer symptoms.
