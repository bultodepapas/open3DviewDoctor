# V9 · Reversible surface experiment

V9 changes vertebral and disc surfaces in a separate Blender file. V8 is its unchanged Basis. The original V7 candidate supplied those V8 positions. The earlier studies, main application and inference service are read-only inputs or remain separate. The geometry is experimental.

## Run

The full workflow uses the repository virtual environment, private staged base and axial fit inputs, verified V7 and V8 runs, vendored Three.js and the offline macOS Blender runtime. Start from the repository root. Choose a new directory name. Keep all generated study derivatives private. The isolated Blender jobs use derived data only.

```bash
bash experiments/spine-lab/v9/run.sh fresh-nine
.venv/bin/python -m pytest -q -o addopts='' experiments/spine-lab
node --test experiments/spine-lab/v9/test_slab9.cjs
.venv/bin/ruff check experiments/spine-lab/v9
```

Open the generated `report.html` locally. In the browser switch **V8** and **V9** or select **Other version** to overlay contours. The band is the intersection with the other nominal slice slab clipped to both fields of view. Nearly parallel planes have no band. The motion colors describe indexed displacement. Signal ranks and evidence classes stay bound to V8.

In Blender, select `mr_review9.py` in the Text Editor and run it manually with Alt-P. Open **N → MR Review** in Layout. Switch endpoints with **Show V8** or **Show V9**. Use **Largest V9 vs V8 move** to inspect a selected piece. The influence group is for inspection only. The experimental coordinates already incorporate the mask. The Cycles portrait uses an isolated subset and temporary lighting.

## Methods and evidence

Read [the English review skill](skills/mr-surface-review/SKILL.md) and [operator prompts](skills/mr-surface-review/prompts.txt). Its four reference chapters link to Blender manuals, computational geometry methods, medical imaging work and model quality studies. The agent kit contains those instructions and the four V8 tissue and signal skills. It is built only from repository sources.

- The native Blender trials evaluate Smooth, opposing Smooth passes and volume-preserving Laplacian Smooth. They store absolute positions in millimetres on a disposable mesh. HC correction, bilateral filtering, a screened image field and a hybrid provide four additional trials. The image field samples original sagittal and coronal T2 plus accepted axial T1 data. The solver damps single-plane evidence and vetoes contradictory shifts. It propagates modeled movement into a two-edge neighborhood using a tangent-aware graph. The hybrid combines 0.82 times the fitted normal offset with 0.45 times the paired Blender proposal and 0.28 times the bilateral proposal. These are fixed experimental gains.
- All methods project onto reference normals. A smooth distance ramp pins points within 0.60 mm of another surface and reaches full influence at 1.85 mm. Each displacement is limited to 0.16 mm before tapering. Reject excessive projected area loss or volume change and retry with a halved step. Pieces with no proposed support remain fixed. Other tissues are retained as context.
- Nomination uses only the sagittal T1 development comparison. A roughness increase above 4% on any part excludes the method. The registered score compares contour length within 0.5 mm of an edge with controls shifted by ±1.5 mm. Compare all alternatives on common planes across the nominal pose and six translations of 0.5 mm. Within each family weight parts equally. Average the nominal and minimum changes across the two families. Store the selected digest before reserved scoring.
- Reserve axial T2 and STIR for a paired comparison against V8. Each summary uses matching planes across both endpoints and all poses. A missing family, a nonpositive change or a nonpositive margin over displaced controls at any pose keeps the reference. This is a repeated-measures experiment on already studied acquisitions. Its score cannot establish anatomical accuracy. The separate slab probe repeats the test at the center and ± one third of nominal thickness, with new matched support across depths.
- Audit surface closure, grid overlap, corresponding vertex motion, both directions of sampled area-weighted surface distance and mesh intersections. A separate VTK cut uses the same vertex tie convention as the native section code. Reopen Blender and check the original, midpoint and candidate in patient coordinates. Only the endpoints have corresponding image outlines. The intermediate check cannot validate arbitrary interpolation.

The GLB contains fixed candidate geometry. The Blender scene keeps the original cards and the browser adds the V8 T1 views. Outputs are local research tools. Do not distribute the scene, screenshots, GLB, viewer, report, signals or meshes.
