# V7 · Cross-reference review

An experimental branch of the [spine lab](../README.md) that reuses the application’s label transfer, outline refinement, surface sections and glTF exporter. The reference is V5 geometry in a verified [V6 workspace](../v6/README.md). The application and all earlier runs remain separate. Generated files contain private medical data, including the offline web page. Keep them under the ignored lab directory. The source archive depends on this repository, the original staged outputs and its offline runtimes.

## Reproduce

On the original Apple Silicon lab setup, from the repository root, use an unused output tag. The archived V6 manifest, original registered volumes, earlier application display meshes and uniquely matched local coarse run are required. Matching verifies every source volume and its digest. The history page is a snapshot of reachable local references, including remote-tracking references, and current worktrees. It does not query remote services. A missing, ambiguous or changed input stops the build.

```bash
bash experiments/spine-lab/v7/run.sh fresh-seven
.venv/bin/python -m pytest -q -o addopts='' experiments/spine-lab
.venv/bin/python -m pytest -q -o addopts='' tests/simulate tests/prepare/test_refine.py tests/segment/test_handover.py tests/fuse/test_own.py tests/segment/test_spine.py
.venv/bin/ruff check experiments/spine-lab/v7
```

Use separate test invocations because the lab and application include modules with the same name. This is a local reconstruction experiment. No change to the live registry, inference provider or app service is required. The preparation scripts run locally. Blender uses the project's offline macOS sandbox with access to staged derivatives only.

## Evidence and decision

- `legacy.py` matches a pooled application result against the same input series. It pools named surfaces for comparison without closing gaps or clipping coverage. Different extents and labels prevent treating a surface gap as anatomical error. The level-specific application meshes in `display.npz` come from the previously staged display output. Neither is a fresh run of the working tree.
- `bone_fit.py` uses the application's `segment.spine.to_grid` and `prepare.refine.outline_field` to sample the sagittal and registered coronal outlines. Three local alternatives follow the complete contour, require a second agreeing direction, or use only the change from refinement. Every moved point has to improve its available fixed tangent profiles. Vertices unsupported by these profiles stay fixed. The local fit score is circular by design. Only vertebral meshes may move.
- `trial.py` compares connectivity, signed volume, face orientations, shared voxels and mask consistency. The V6 Blender preflight verifies the coordinate frame and nonadjacent triangle contacts across the full assembly. The comparison uses the T1 score to nominate a single geometrically valid candidate. Rank by the average of the nominal and lowest changes from V5 over the original registration and six translations. A nomination is required for a comparison scene even if the best option loses. The decision about promotion remains separate.
- The endpoint is the contour length fraction within 0.5 mm of an image edge minus the mean of the two controls offset by 1.5 mm. Planes are matched across all alternatives and poses for each vertebra. Average parts equally. The primary reserve comparison uses V5 and V7 alone. A separate three-way comparison includes the archived application surface and can use a different intersection of planes. For the latter, subtract per-pose contrasts before taking extrema. A positive change must persist across all poses and beat the offset control on every reserved series before a proposal merits further review. All checks reuse the same exam. Changes to registration are sensitivity probes.
- The local partition adapts the active modeler's canal-frame rule to a source label prediction in patient coordinates. Use the anterior fifth percentile of the segmented canal after estimating its local axis. Decline if there is no reliable canal, the axis is ambiguous, the vertebra turns over 25 degrees, or the sample is strongly one-sided. The front and posterior groups aid inspection. They are not anatomical segmentations.
- `planes7.py` compares the application section engine with the V6 VTK cutter at the same exact plane centres. This is a numerical reproducibility check. During review the marker is projected onto a plane if the point lies within the acquired slab. The marker can sit away from the centre contour. No presentation-only inward shift is applied.
- `studio7.py` derives a manual panel from V6, reopens the resulting scene, checks vertices and tests regional jumps and visibility drivers. The source script is local. No user-supplied code is executed. The V4 exporter verifies the round trip to LPS coordinates. `link.py` combines the layers, reference outlines and private pixels in a standalone WebGL page. Screenshots and test logs are optional run-specific evidence.

## Use in Blender

Open the new `anatomia.blend` file. Select `mr_review7.py` in the Scripting workspace, review it and run with Alt-P in the Text Editor. In Layout use N → MR Review. Select a vertebra in Object Mode and use the regional peak buttons or enter an ID from the viewer. Toggle **V7 outlines** and **V5 reference outlines** separately. Keep an untouched reference. An indexed motion follows the same vertex. A surface gap reaches the closest triangle, which may be a different point. Both maps remain fixed during edits.

## Agent handoff

Use the [V6 audit skill](../v6/skills/mr-candidate-audit/SKILL.md) for its review logic. Read the V7 files listed here instead of passing the new schema into the V6 triage command.

> Compare the archived application surfaces, V5 and the frozen V7 candidate on matched vertebral planes. Check selection.json and preflight.json before reading validation.json. Explain the weakest series and the least stable registration. In regions.json choose a front and a posterior peak. Inspect both views with the overlay hidden and then with each contour separately. Treat a missing plane or partial field as missing evidence. Report which changes are fit scores, geometric checks and reserved comparisons. Preserve the earlier baseline whenever evidence is mixed.
