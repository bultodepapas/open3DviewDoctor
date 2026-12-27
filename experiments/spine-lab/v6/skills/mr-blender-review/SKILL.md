---
name: mr-blender-review
description: Inspect an experimental MR review scene in Blender, jump from a surface vertex to a native image plane, and distinguish coordinate, distance and coverage problems.
---

# Review native planes in Blender

Use this skill for a V6 review scene or to check its preparation. Work on a copy. In the lab run the offline `validate_scene` step in `experiments/spine-lab/v6/run.sh` before inspecting coordinates. Blender uses metres here. Multiply evaluated world coordinates by 1000 exactly once. Apply the object transform even if the stored local vertices appear plausible. The first pixel centre is half a pitch inside the card outline.

In the MR Review panel, select a spine mesh. Use its largest recorded change to inspect a hot spot, or place the 3D cursor and inspect the nearest vertex. Check the distance from the cursor to the selected vertex. Compare the nearest sagittal and transverse planes. A bounding plane outside the field or slice thickness cannot establish a local correspondence. Inspect the original image with the outline hidden as well.

Read the support class and the unsigned surface gap separately. Gap is the closest distance to the prior triangular surface. It has no anatomical sign. Use the support category at the sampled vertex. Colours between vertices blend. Recompute the attributes if the mesh or pose changes. An image-plane guide traces the frozen surface only. Return to the untouched baseline before reviewing a different candidate.

Report the view, coverage, amount of model change and what remains uncertain. Avoid inferring tissue identity or contact from isolated contrast points.
