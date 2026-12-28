# Forward projection from a mesh to a stack of slices

`forward.project` predicts the weighted fraction of each acquired pixel occupied by one closed surface. It reads the target grid geometry and never samples its intensities. Use one channel per part. Keep the original mesh in patient LPS millimetres and apply the saved registration from that frame to the target stack. The stack's final index axis must follow its slice normal.

```python
from forward import project

fractions = project(
    mesh, stack, mesh_to_stack_lps, thickness_mm, profile="box", sigma_mm=0.35, oversample=2
)
```

The result is a float32 array in the stack's original index order. Use `fractions[:, :, k].T` for a conventional display with the first index to the right and the second down. Preserve the two physical pixel pitches in the display. For Blender vertices stored in metres, first apply the object transform and then convert world positions to the source LPS frame in millimetres. A camera render can occlude surfaces behind the first visible face. Projection here integrates every interval inside a closed object, including multiple disjoint intervals on one ray.

## Sampling model

The [DICOM image plane module](https://dicom.nema.org/medical/dicom/2026c/output/chtml/part03/sect_C.7.6.2.html) distinguishes nominal thickness (0018,0050) from centre spacing (0018,0088). Use thickness for each slice's sensitivity profile. Place centres from the affine, checked against the recorded positions. A gap contributes no signal to a rectangular profile. If geometry or thickness varies between frames, call the routine on separate one-plane grids with their own transforms. Record unknown thickness as a modelling assumption if exploring possible values.

1. Transform each triangle to continuous image coordinates. Cast rays along the slice axis through an equally spaced subpixel grid. `oversample=1` uses one pixel centre. `oversample=2` averages four subpixel midpoints. A tiny deterministic shift breaks shared-edge ties.
2. Use signed barycentric intersections to recover continuous entry and exit depths in slice-index units. For a ray segment between depths a and b, its contribution to plane k is `F(k−a) − F(k−b)`. Here F is the cumulative integral of the chosen unit-mass slice profile. This integrates depth analytically, even if a thin feature misses the central plane. In-plane quadrature remains approximate.
3. For `box`, the profile width in index units is nominal thickness divided by centre spacing. For `gaussian`, the same value is the full width at half maximum. The Gaussian standard deviation is that width divided by √(8 ln 2). A zero-width box is an explicit ideal-plane control. The Gaussian profile extends beyond the nominal thickness. Neighbouring images are never interpolated together.
4. Apply optional isotropic, physical in-plane Gaussian blur independently on each plane. `sigma_mm` specifies this extra standard deviation. The default is an experimental parameter. An extended crop lets geometry just outside the image contribute to edge pixels. Keep this blur separate from the pixel footprint already averaged by subpixel quadrature.

The implementation checks edge closure, orientation consistency and rigid registration. Check self-intersections, enclosed volume and contacts separately before trusting a proposed surface. Evaluate nested structures with an explicit tissue hierarchy if combining channels. Blindly summing masks can count the same region twice. Treat unmodelled tissue as unknown.

## Interpretation

[Analytical polyhedral MRI phantoms](https://pmc.ncbi.nlm.nih.gov/articles/PMC4837112/) demonstrate how finite slice selection changes partial volumes and how polyhedra can also be used in Fourier space. This implementation stays in image space. A grayscale combination with assumed tissue coefficients resembles a slice under a chosen contrast model. It has no measured relaxation maps and cannot recover missing anatomy. A scanner simulation such as [JEMRIS](https://helmholtz.software/software/jemris) needs a spin sample, radiofrequency and gradient waveforms, a coil model and reconstruction. A synthetic slice must remain labelled as a model prediction.

## Six experiments for later passes

1. **Ablate the slice profile.** Keep the same mesh and registration, then compare a centre plane, a rectangular slab and a Gaussian with the same nominal thickness. Flag a direction of correction that reverses between profiles. A Gaussian is a useful approximation in some settings, as described in [Kuklisova-Murgasova et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC4067058/).
2. **Estimate blur separately.** Fit the in-plane blur on a calibration phantom or designated training slices and freeze it across models. Check the effect of moving from one to four subpixel rays. The [ESPRESO slice profile study](https://www.sciencedirect.com/science/article/pii/S0730725X23000127) discusses variability in slice profiles.
3. **Compare edge orientation.** Measure squared gradient-direction agreement with a noise floor on a fixed boundary band. This tolerates contrast inversion between sequences. Compare against displaced controls and report how much of the band has detectable edges. [Haber and Modersitzki](https://pubmed.ncbi.nlm.nih.gov/17354837/) describe normalized gradient fields.
4. **Separate pose and brightness.** First test whether one small rigid correction or a slowly varying intensity field explains the mismatch across several structures. Flag such slices for registration review. Fit local surface changes only after grouping residuals by plane and recording robust weights. [Intensity matching and outlier handling](https://pmc.ncbi.nlm.nih.gov/articles/PMC4067058/) motivate this separation.
5. **Withhold an orientation.** Fit using two orientations, freeze the mesh and predict slices in a third. Rotate the held-out view in development. Stop updates when independent residuals deteriorate. Reserve an additional untouched evaluation set. [Gholipour et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC3694441/) describe an iterative acquisition model with robust residuals. Its original application was fetal imaging.
6. **Benchmark the image-space approximation.** For a public synthetic object with known material values and pulse sequence, compare predicted edges against a [Fourier-domain polyhedral phantom](https://pmc.ncbi.nlm.nih.gov/articles/PMC4837112/) or [Bloch simulation](https://www.jemris.org/ug_JEMRIS_sim.html). Measure bias at curved, grazing and thin boundaries before trusting corrections there.

Run `.venv/bin/python -m pytest -o addopts='' -q experiments/spine-lab/v4/test_forward.py` from the repository root. The tests use constructed geometry with analytic overlap, including oblique and reversed stacks, cavities, acquisition gaps and partially occupied pixels.
