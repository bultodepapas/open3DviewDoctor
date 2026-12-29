# GOLD 09 · Review one surface at a time

Follow the [cumulative workflow](../gold/README.md#continue-the-reference). Verify the parent release, volume and coordinate frames. Use a private copy. Choose an order before testing alternatives and record the target key at each step.

1. Limit the editable area to supported regions. Protect contacts, acquisition boundaries, previous proposals and ambiguous seams. Preserve the triangle indices. Check the original and Blender precision geometry with [GOLD 07](../gold07/README.md).
2. Compare actual plane intersections locally and across the complete contour with [GOLD 08](../gold08/README.md). Keep the same eligible planes in each comparison. Report abstentions, displaced controls, sensitivity to slice position and individual regressions. Selection and scoring on the same images can overstate improvements.
3. Check contacts in the full scene. Compare the visible openings and occupied samples as described below. Preserve unresolved areas and rejected candidates in the private review record.
4. Reopen the saved Blender file with scripts disabled. Verify the active and previous surfaces, edit masks, image planes and isolation controls. Require an unchanged inventory and exact equality of every other surface. Record the file digest and the vertex and triangle digest of the edited part before advancing.
5. Start the next edit from the verified geometry. Repeat the checks, including a comparison against every frozen part. Keep intermediate scenes and label the scope of independent review.

## Complementary checks

- `silhouette09.compare(before, after, directions, size=512)` uses the same orthographic grid for both closed meshes in each view. Background connected diagonally to the frame is exterior. Each projected opening of at least 16 pixels at 512² must overlap at least half of each member of a unique pair. A pass applies only to those projections and that sampling scale. Distant components can reduce resolution. Inspect the isolated part as well as the assembly.
- `consensus09.compare(before, after, a, b, visible)` expects five aligned boolean grids. Rasterize both solids on the same grid and restrict visibility to the intersection of supported acquisition slabs. Preserve the crop origin separately. Report newly omitted and newly added samples even when the net disagreement falls. The predictions can share errors, especially when used to create the parent.

Neither test establishes anatomical fidelity. Use synthetic fixtures for public tests.

```sh
.venv/bin/python -m pytest -q -W error experiments/spine-lab/gold09
```
