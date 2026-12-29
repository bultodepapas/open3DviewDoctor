# GOLD 08 · Comparing editions in a common frame

Follow the [cumulative workflow](../gold/README.md#continue-the-reference) and preserve every parent. The checks here take validated lab objects as inputs. They do not connect to a service, change a mesh or approve an edition.

## Historical comparison

Verify the original volume, registered frames, card order, release chain, scene and per-edition geometry before matching pieces by key. Keep the reference study separate from complementary assemblies. Distinguish mesh changes from new materials, guides and annotations. Equal vertex counts alone cannot establish correspondence.

1. With each version active after reopening in Blender, check the scene inventory for duplicates. Use `inspect08.check_visibility`, `check_drivers` and `readback` on the static surfaces. Pass the evaluated dependency graph and the original arrays in physical coordinates. This contract requires identity transforms, triangular faces, exact float32 metre positions, matching winding and no modifiers. Check images, camera framing, masks, edited vertex groups and cut curves independently.
2. For the full contour use `trasluz.bench.judge.read_slices` in the registered frame. Intersect eligible slice numbers across all editions for each piece and series before computing means. Report excluded planes. Keep a different comparison set when testing offsets within the acquired slab.
3. Use `compare08.review_planes(before, after, volume, thickness=...)` to compare local transitions on changed crossings between closed surfaces, including different triangulations. The acquisition index must be axis 2. The returned rows count unmatched, rejected and scored crossings. A series can abstain. Report displaced controls and losses as well as gains. The lower and upper bounds assign extreme values to unobserved changes. They are sensitivity checks, not confidence intervals.
4. A contour can follow an unrelated edge. The edited crossings and the entire contour can disagree. Neither score establishes anatomy or completeness. Check gaps against the source and competing masks, keep unresolved regions visible and verify contacts in every assembly. For fixed-index edits also run the [bounded edit checks](../gold07/README.md).

Run the synthetic checks from the repository root.

```sh
.venv/bin/python -m pytest -q -W error experiments/spine-lab/gold08
```
