# V5 · Disc surfaces across MR orientations

This is a separate lab branch of the [V4 experiment](../v4/README.md). It reads an existing staged study and writes new files under a fresh private run name. No production integration, patient data or model weights are bundled. It requires the same local Mac setup, sandboxed Blender, offline Three.js assets and signed-off V4 geometry and image cards from the same study. Never publish the outputs. The HTML files embed images, geometry or both.

## Reproduce

From the repository root choose an unused run name and a private stand-in directory. The scripts expect the staged base, axial fit, round4 and public SPIDER lab directories. Keep source images and derivatives inside the lab.

```bash
umask 077
V=experiments/spine-lab/v5
bash "$V/run.sh" stage fresh-v5
exchange=$(mktemp -d /private/tmp/spine-choice-XXXXXXXX)
bash "$V/run.sh" select fresh-v5 "$exchange"
bash "$V/run.sh" build fresh-v5
.venv/bin/python -m pytest -q -o addopts='' experiments/spine-lab
.venv/bin/ruff check "$V"
```

The select command waits for a model following the [application stand-in protocol](../../../src/trasluz/agent/STANDIN.md). Give the stand-in access only to that protocol and the exchange directory. It sees development summaries and aggregate phantom results. A recorded provider name alone is insufficient to attest to which model ran. Preserve the exchange privately alongside the decision. An exact repeat may reuse the matching selection and its sidecar. Freeze rechecks eligibility and the evaluated mesh digest. Reject a mismatched reference or any stale output.

The optional command `bash "$V/run.sh" camera fresh-v5` makes one external DeepSeek request for a second camera. It uses a fixed generic instruction and three allowed camera names. The caller supplies DEEPSEEK_API_KEY through the environment or the local key file. The process does not read experiment content. The ordinary build works offline and inherits the primary camera.

## Geometry and decision

1. [Pose audit](pose.md) tests translations from intersecting acquisition planes. The learned correction never changes the source registration. Each corroborated translation can only generate its own development candidate.
2. [fit.py](fit.py) reuses the [finite slice integrator](../v4/forward.md). Only disc contours generate gradients. Each profile votes on a normal shift. Neighbours must belong to the same disc and a different orientation, lie within 2.65 mm and have a normal dot product above 0.75. Multiple axial stacks count as one orientation. Scores depend on contour length and contrast. They are correlated observations.
3. A weighted average of the other orientations predicts the shift. Substantial opposite shifts or differences above 0.48 mm veto a profile. Strict uses only nearby agreeing shifts. Consensus attenuates the uncorroborated profiles. Retreat also pulls back 60% of the local prior normal motion on vetoed segments, using corresponding nearest vertices. These are input targets for the solver. The shared, volume-constrained lattice can move neighbouring bone and canal vertices. No nerve or muscle deformation is driven by the new observations.
4. The candidate must pass mesh and overlap tests, the 0.22 mm displacement cap, mean disc Dice loss at most 0.009, roughness growth at most 4% and both T1 agreement safeguards. These are engineering constraints. The score averages two contrasts above displaced controls, one using area-stratified samples and one using exact section lengths on matched planes. [select_v5.py](select_v5.py) restricts the choice to a 0.0025 plateau. T1 participates in development and registration. Axial T2 and STIR are read for evaluation after freezing. Previous rounds may have inspected the same series.
5. [simulate.py](simulate.py) uses derived masks from [SPIDER, van der Graaf et al.](https://doi.org/10.1038/s41597-024-03090-w), [dataset](https://zenodo.org/records/10159290), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It crops complete discs, offsets a smoothed mesh and generates thick noisy images directly from the masks. The development stressor corrupts the third synthetic stack, a sagittal orientation after axis permutation. It uses the solver's third-stack weighting. The separate `--axes` audit first permutes the dominant anatomical axes to LPS order and perturbs each in turn. It reuses shapes, so it is a sensitivity check. Vertex error is projected onto the known reference normals. Neither this synthetic error nor agreement with contrast bounds patient-specific anatomical error.

## Inspection

- `anatomia.blend` retains the private registered cards. The scene starts at V5. Volver a V4 is a reversible shape key control. The builder checks both endpoints and the midpoint, including hidden collections, vertex correspondence and nonadjacent triangle intersections. Use Corte RM for the packed planes and Marcas de señal for the optional fixed-size rings. Only the matching plane can show a ring. The [signal review](roots.md) describes their limitations.
- `columna.blend` is the fixed core without image cards. Its points are read back for the forward projection. `anatomia.glb` and `columna.glb` contain fixed meshes. Exported geometry is private even without image pixels.
- `anatomia.html` compares complete assemblies and displays movement in mm. `discos.html` compares registered contours on original slices. Use the optional query `?nivel=L2-L3` to open a named level if present. The shaded footprint integrates a rectangular slab. For axial planes without a centre intersection it requires at least 1 mm² of integrated area. In both-version overlay mode the shadow follows V5. The thick arc marks the closest fifth by length to a canal section in that plane. It cannot establish contact.
- `proyeccion.html` compares predicted appearance using class intensities calibrated from other planes of the same stack. This is not a physics-based MR simulator or an independent evaluation. The inherited axial muscle comparison remains labelled by its original segmentation method. `localizador.html` links native T2 planes. `raices.html` shows unlabelled repeatable image contrast on adjacent planes.
- `audit.json` records disc-specific comparisons, actual displacements and slab coverage outside the centre mask. The fraction is the integrated occupancy at pixels with centre coverage below 0.5 divided by total integrated occupancy. It measures representation sensitivity. The lab run may also contain a hand-written private interpretation and screenshots. These are separate from the automated build.
