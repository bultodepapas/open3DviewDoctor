---
name: mr-neurovascular
description: Review lumbar MRI before drawing or auditing Blender geometry for the thecal sac, conus, cauda equina, foraminal roots, abdominal vessels and partially visible organs. Use when a dark focus, tubular structure or tissue boundary has competing explanations.
---

# Lumbar neurovascular review

Use [the illustrated field guide](references/field.md) for the candidate structure. Read N01–N03 for the canal, N04–N06 for nerve routes, and N07–N10 for vascular mimics and nearby organs.

1. Establish sequence, fat suppression, patient orientation, level confidence, spacing and coverage. Match planes in physical coordinates. Leave side and level unnamed when their anchors are missing.
2. Identify the containing space first. Track the candidate on neighboring slices and check a second plane where coverage overlaps. Record the strongest competing explanation and what would distinguish it.
3. Separate visible contours from inferred connections. Keep inferred geometry in a separate, switchable Blender collection. Leave unresolved structures unmodeled. Never use an atlas contour as an observed boundary.
4. Intersect the proposed mesh with the acquired slice planes. Check for false bridges, crossings and extensions beyond the field of view. Trim unsupported segments and preserve gaps.

For each candidate, return a generic structure label, sequence and slice indices, landmarks, evidence status, alternative explanation and modeling decision. Report uncertain spatial relationships descriptively. Avoid clinical conclusions from mesh proximity or signal intensity.
