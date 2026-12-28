---
name: mr-two-pass
description: Conduct offline, two-pass MRI surface modelling with a mandatory image review between passes. Use when a registered study, indexed prior meshes and an independent visual reviewer are available. Covers Blender, explicit vetoes, post-freeze comparisons and local coverage.
---

# Two-pass MRI surface review

## Start with one examination

Work inside the local lab. Treat pixel data, image derivatives, coordinates, scene files and review records as private. Keep the reference, other examinations, and earlier runs unchanged. Never borrow shape or camera parameters from a different study to fill a gap. Read the accompanying signal, bone and disc, muscle, neurovascular, surface-review and selection instructions where relevant.

Check the part inventory, ordered triangles, common patient frame, voxel-centre mapping, sequence and registration status. Split tilted stacks before assessing support. Preserve each stack's physical slice interval and nominal thickness separately. Identify clipped boundaries, neighbouring surfaces, uncertain segment ends and unsupported context. Keep rejected registrations available as images only.

## Pass 1 builds a comparison surface

Reconstruct the indexed surfaces with the fixed hybrid and per-part prior weights. Keep the input hashes. Use the V9 volume, oriented area and clearance protections and V10 correspondence checks. Retain separate geometry for each component. Smooth shading may help inspection, but it cannot supply missing shape. A cap at the scan limit is artificial.

Declare development groups, additional reserve groups and the primary image before requesting review. Render native pixel grids and cut the first-pass triangles through their actual acquisition planes. Bind the request to the mesh and image sheets. Freeze and stop. A second invocation must present an independent response to this request.

## The reviewer can narrow the next step

Give a fresh local reviewer the pending request, its checksum and only the named development sheets. Use the included review prompt. The reviewer must inspect the unmarked images, compare the contours, cross-check a different contrast or angle and record a competing explanation. Require a decision for every target and a check that could contradict each proposed class of edits. Reviewers provide short observations and decisions. They never output coordinate changes, measurements, diagnoses or code.

| Decision | Allowed follow-up |
| --- | --- |
| keep | Leave all vertices of this part fixed. |
| cross | Test only local residuals that agree across sufficiently separate orientations. |
| repeat | Also test weaker support where distinct contrasts agree along the same orientation. |

One stack split into several acquisitions still carries the evidence of one family. A repeated contrast does not resolve through-plane uncertainty. When two views compete, check registration, partial volume, competing rims and truncation first. Keep invisible boundaries, individual roots, vessels and contact relationships unresolved.

## Pass 2 changes only supported positions

Authorize the response against the exact pending request. Refuse incomplete decisions, unknown fields, duplicate JSON keys, unsupported actions and stale responses. Fit signed normal residuals from native odd slices at two smoothing scales. Require compatible peak positions, gradients and signs. Exclude ambiguous profiles, opposing directions, weak projections, clipped ends and close neighbours. Avoid spreading displacement through a vetoed vertex.

Compare candidate steps on the same physically weighted contour lengths at three depths. Freeze the winning assembly before opening any audit results. A trial may legitimately leave all parts unchanged. Keep the first pass available in every case.

## Audit without another fitting loop

Evaluate alternate slices against the frozen first and second passes and the archived comparator. Report common coverage and negative evidence. At the actual moved vertices, require the same original normal and the same eligible plane for both measurements. If there are no matched profiles, report missing local coverage. Unchanged global support is compatible with an edit falling between slices. Check additional accepted views separately, and disclose any use of those acquisitions in earlier work.

Check the Blender scene after reopening at both endpoints and halfway. Confirm pixel centres, evaluated coordinates, part IDs, indexed faces, displacement attributes and triangle contacts. Verify both GLBs by converting their coordinates back to the native frame. Distinguish numerical preservation, image agreement and anatomical validity. Never promote a correction solely because Blender loads, a render is smooth or the fit score improved.

Use uncalibrated radiographs only for separate projection sensitivity checks. Freeze the camera across endpoints and perturb it to detect unstable score rankings. Omit laterality and patient-scale claims. Do not feed those rankings back into geometry.
