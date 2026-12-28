# V10 · Lessons from the earlier experiments

These notes explain what each version contributes to a combined review. The selection record for a run identifies which proposals entered its final assembly.

| Version | Lesson for combining surfaces | Source |
| --- | --- | --- |
| V1 | Keep the original label grid available. Compare the surface extracted from it with the result of fusing another orientation. A second mask can reinforce a misplaced boundary. | [Occupancy fields and surface trials](../surface.py) |
| V2 | An axial correction can affect adjacent pieces through a shared field. Check both sides of every interface when choosing pieces independently. | [Axial deformation](../axial.py) and [promotion checks](../promote.py) |
| V3 | Intersect triangles with acquired planes and weight the sampled edge by physical length. Dense triangulation alone should never earn extra votes. | [Section fitting](../round3_fit.py) and [length-weighted profiles](../round3_linecheck.py) |
| V4 | A thin center contour and the footprint of a finite slice can disagree. Check the assumed slice thickness and preserve the distinction between a display cap and a visible tissue boundary. | [Forward projection](../v4/forward.md) and [muscle coverage](../v4/soft.md) |
| V5 | Compare locally aligned profiles from different orientations within the same disc. Count overlapping axial stacks as a single orientation and record contradictory votes. | [Disc reconciliation](../v5/fit.py) |
| V6 | A vertex can slide along a surface. Report the motion of the indexed vertex separately from the closest point on the opposite mesh. | [Surface distances](../v6/distances.md) and [edge support](../v6/support_map.md) |
| V7 | Inspect the weakest registration perturbation alongside the nominal comparison. A family average can conceal a loss at one vertebral margin. | [Regional review and pose tests](../v7/trial.py) |
| V8 | Check sequence, display window and tissue context before naming an edge. An unchanged surface with a different reading guide counts as a single geometry candidate. | [Signal guide](../v8/skills/mr-signal/SKILL.md) and [viewer sampling](../v8/native8.py) |
| V9 | Taper movement near protected neighbors. Reopen the evaluated Blender shapes and test the assembled endpoints and midpoint. Unsampled intermediate poses remain unchecked. | [Bounded deformation](../v9/fit9.py) and [Blender verification](../v9/studio9.py) |

## Review a mixed assembly

1. Verify the source frame, registration and digests. Match the part key, vertex count and ordered triangle indices including winding. Compare incompatible surfaces visually or by independent sections. Exclude them from indexed blending.
2. Collapse duplicate coordinates within each part. Keep the unchanged reference eligible. Record the source and any attenuation of each proposal, then score the actual resulting coordinates.
3. Compare on the same covered slices and poses. A missing acquisition supplies no evidence. Separate data used for selection from later checks, and disclose reuse of earlier evaluation data.
4. Test the complete assembly against fixed neighbors. Recheck the exact saved geometry after any fallback. Distinguish numerical consistency, image agreement and independent anatomical validation.
