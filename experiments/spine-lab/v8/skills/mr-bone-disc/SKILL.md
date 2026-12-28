---
name: mr-bone-disc
description: Use when reviewing lumbar MR slices or Blender sections for vertebral numbering, marrow, cortex, posterior arches, facet joints, endplates, discs or spinal ligaments. Distinguish visible boundaries from signal variation before proposing a mesh edit.
---

# Lumbar bone and disc review

1. Identify the acquisition, weighting, fat suppression, orientation, sampling and coverage from supplied metadata. Flag unknowns. Locate the same anatomy in patient coordinates on neighboring slices and the intersecting plane when available.
2. Consult [the field guide](references/field.md) for the relevant checks. Use B01–B04 for level and body, B05–B06 for posterior elements, B07–B09 for disc interfaces and signal, and B10 for ligaments.
3. Trace the outer contour first. Compare a section of the mesh at the source plane with the visible edge. Record which level, side, slice and feature support each proposed change. Check the change against a separate slice before accepting it.
4. Keep unresolved layers together. Mark interpolated spans as inferred and hold edits when views disagree. Leave unsupported measurements unknown. Never translate routine MR brightness into density, water percentage or material stiffness.

Use the caller's output format. Keep anatomical interpretation within the image evidence and the permitted modeling operations.
