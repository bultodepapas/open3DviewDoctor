---
name: mr-surface-selection
description: Choose and review parts from several registered spine MRI mesh experiments. Use for per-structure Blender comparisons, matched slice scoring, conflicting acquisitions, provenance and decisions to keep a reference.
---

# Select an assembly and audit it separately

Preserve the original reference. Keep native pixels, geometry, registration, derivatives and case results in the private workspace. Read the relevant compartment and MR signal instructions before assigning a tissue identity.

1. **Qualify each proposal.** Check source digests, coordinate frame, units, handedness and slice orientation. For indexed comparison, require equal point counts, vertex correspondence and ordered triangles including winding. Treat a change in labeling or shading as the same geometry. Do not infer correspondence solely from equal counts.
2. **Test the actual constrained shape.** Annotate whether an endpoint is a replay, a projected historical displacement or a new blend. Reject unsupported motion across protected gaps, caps or conflicts. Check volume, normal orientation, area, curvature and motion per structure. Keep the unchanged reference eligible.
3. **Separate development from later inspection.** Declare image groups, slice split, metric and stopping rule before scoring. Compare each alternative against exactly the same visible slices with profiles weighted by physical contour length. Group overlapping axial stacks for voting. Keep missing evidence separate from a zero difference. T1 and STIR of the same orientation cannot establish orthogonal confirmation.
4. **Freeze the winning parts together.** Save per-part scores, source tags, masks or their digests, eligible alternatives and the selected coordinates. Reread that snapshot for all comparisons. A new choice after opening the audit data needs a new experiment and a new evidence plan.
5. **Review the exception first.** Inspect the largest loss and largest gain in their native acquisitions. Check slice identity and extent, slab offset, adjacent tissues and registration uncertainty. Review unmarked images before adding the two endpoints. Explain any sign reversals between planes or depths. Do not translate an edge statistic into accuracy, density or pathology.
6. **Verify the delivery.** Reopen Blender, inspect evaluated coordinates and sections against the snapshot and check self-intersections and pairwise crossings across the full assembly. List exactly which interpolated states were tested. Confirm the exchange file round trip separately.

Use [role prompts](prompts.txt) for independent reviews. Return evidence used, unknown coverage, strongest counterexample, geometric checks, decision and the next test that could change it. Disclose reuse of acquisitions from earlier experiments.
