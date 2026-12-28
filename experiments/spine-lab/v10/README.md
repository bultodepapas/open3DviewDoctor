# V10 · Per-part MRI surface selection

V10 is a separate local Blender experiment. It stages a pool of earlier indexed motions, selects a proposal per vertebra and disc, freezes the assembly and opens a second set of slices for comparison. Earlier runs and the application remain unchanged. All meshes are estimates for visualization.

## Run from the repository root

Use the repository Python environment, previous private spine-lab runs V1 through V9, their verified base and axial-fit derivatives, vendored Three.js and the local macOS Blender runtime. Choose a new tag. The script creates an isolated directory under the ignored data tree. It never needs API credentials. The two Blender stages run offline with restricted access to derived inputs.

```bash
bash experiments/spine-lab/v10/run.sh fresh-ten
.venv/bin/python -m pytest -q -o addopts='' experiments/spine-lab
.venv/bin/ruff check experiments/spine-lab/v10
node --test experiments/spine-lab/v9/test_slab9.cjs
```

Open the resulting `report.html` in a local browser. The report links to the Cycles renders, Blender project, GLB, MRI guide and methods. Each table value opens one slice from its matched set. Use **V10 sources** for per-part attribution, then switch endpoints and compare the same marked vertex. V5 is an optional contour overlay. Signal and evidence labels retain the V8 reference. A nominal slab band is a geometric intersection of the two views. It cannot localize a signal within that thickness.

In Blender, select `mr_review10.py` in the Text Editor and press Alt-P. Open **N → MR Review** in Layout. Switch between **Show V8** and **Show V10**. The largest-motion command is available for changed targets. The influence group describes the already applied motion and must stay separate from shape-key weighting. Work on a copy when editing. The GLB contains the final surfaces only.

## Selection contract

- Read [the version history](lineage.md) and [the selection skill](skills/mr-surface-selection/SKILL.md). V8 supplies the unchanged Basis, identical to the V7 final coordinates. The V6 paired and V7 consensus trials supply extra alternatives. Every candidate requires compatible point counts, ordered triangles, finite indexed offsets and the archived input chain.
- Project historical displacements on V8 normals. Reapply the V9 support and clearance guards, including the 0.60 mm pin distance, gradual release to 1.85 mm and the 0.16 mm displacement cap. Retain at least 35% of each oriented projected triangle area and limit absolute volume change per part to 0.8%. Replay already bounded V9 endpoints without tapering twice.
- Collapse duplicate histories. Smooth a pointwise median with two tangent-aware diffusion steps. The second new proposal mixes this trend with V9 using median absolute deviation and local evidence. An opposing image direction vetoes historical pull at a supported vertex before diffusion. Reject any movement at a pinned vertex after all operations.
- Use odd one-based T1, STIR and axial T2 slices for selection. Match common slice indices over every candidate and center or quarter-thickness offset. Compare physical contour support near a strong gradient with displaced controls. Retain at least 10 mm of profile per comparison. Each axial stack contributes to one shared axial vote. Two sagittal contrasts remain correlated.
- Weight the center 60% and each offset 20%. The score in percentage points is 75% of the family mean plus 25% of the weakest family, minus 0.20 times mean motion in mm. Require T1 and STIR coverage, two positive votes, positive central and overall means, a score above 0.025 pp and at most 4% roughness increase. Keep V8 when these criteria fail.
- Recheck the frozen assembly on even slices against V5, V8 and V9. This check is retrospective. Earlier revisions have used the same acquisitions. Missing coverage or a nonpositive change against V8 in any group or depth triggers a hold. An alternative selected after reading the audit would require a fresh evaluation.
- Cross-check native contours with two engines, inspect the grid, replay the chosen coordinates and check triangle intersections after reopening Blender at both endpoints and the midpoint. The midpoint is a sampled state. Other intermediate positions remain unchecked. The GLB exporter separately checks units, indices and coordinates.

## Files and interpretation

`pool.json`, `selection.json`, `validation.json`, `audit.json`, `sections.json`, `reopened.json` and `inspection_all.json` document distinct steps. `manifest.json` binds the private outputs and prior archive by SHA-256. `v10-source.zip` contains only the V10 additions and requires the rest of this repository. `v10-agent-kit.zip` combines the reusable English review skills and methods.

Keep the scene, web viewer, GLB, MRI derivatives, run records, renders and screenshots private. Motion measures the difference between revisions. It does not measure anatomical error. A change in gradient agreement cannot determine tissue density or pathology. Protected soft-tissue fragments retain limited coverage. Do not infer individual nerve roots or tissue contact from the contextual surfaces.
