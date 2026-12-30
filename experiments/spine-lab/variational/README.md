# Variational reconstruction from native MR sections

[Task index](../../../docs/guide/index.md) · [Solver](elastic.py) · [Controlled experiment](synthetic.csv) · [Native-plane audit](assess.py)

[Projection 24](#projection-24) predicts the appearance of an illustrative 3D path in two registered image planes. Compare original pixels with predictions, inspect errors and see the effect of neighboring slices.

Use [Patterns 23](#patterns-23) to review paired image crops and switch between the two checked Blender assemblies. The new soft-tissue replay documents how the solver handles points exactly on a boundary.

For the separate spinal cord illustration in Blender, see [Cord 22](#cord-22) and the [synthetic shape trials](support-results/cord.json).

This separate lab model starts with the staged TotalSpineSeg prediction. It uses the label identities and connectivity as priors. It rebuilds the geometry from that grid without importing a previous Blender surface. It cannot recover a missing label, fix the level scheme or resolve tissue identity. The output is an illustrative Tier D copy. No change is made to the label volume, application presets, source run or GOLD.

For illustrative exit paths, open the [synthetic viewer](support-results/explorer.html) or read [Neural 21](#neural-21). For grayscale reconstruction start with [Synthesis 20](#synthesis-20), its [reusable recipe](synthesis-results/recipe.json) and the [interactive validation](synthesis-results/comparison.html). This run pairs a new grayscale reconstruction with the unchanged [version 18 surface](#combining-evidence-when-the-geometric-proposal-is-absent-17-and-18). For the preceding ten intensity models, [compare errors](ten-results/comparison.html), [inspect synthetic slices](ten-results/explorer.html) or [read the equations](#ten-experimental-intensity-models-19). The [version 16 image solver](fusion_volume.py) supplies their common starting estimate. These numbers identify Variational lab passes, independent of the application’s Spine Lab preset numbering.

## What drives a vertex

1. Rebuild a shared surface net from the 1 mm prediction in physical coordinates. Verify the registered source, the label receipt, the structure inventory, the accepted series and the position of every image card. Lock contacts, boundaries, coincident vertex fans, fine crossing pairs and nearby competing labels. Use the accepted [GOLD split](../gold/reference.py) for reproducible fit and audit groups.
2. Estimate a local tangent plane with an area-weighted normal and its graph neighbours. Intersect that plane with the nearest acquired slice only if the vertex falls inside its physical thickness. Reject grazing angles, gaps and incomplete transects. For image-frame unit normal `n`, through-plane separation `h` and signed normal coordinate `s`, sample along the in-plane normal at distance `(s − h n_z) / ‖n_xy‖`. All distances are in millimetres. Linear interpolation stays in that single plane.
3. Fit a forward model of a blurred interface. At each trial position `d`, solve for local values `a,b` in `I(s) ≈ a + b Φ((s − d)/σ)`, where Φ is the standard normal CDF. Either sign of contrast is valid. The width is the norm of the componentwise product of `n` with `(0.70 pitch_x, 0.70 pitch_y, thickness/2.355)`, floored at 0.32 mm. This Gaussian partial-volume approximation combines an assumed in-plane blur and interpolation with a slice-width approximation. It is an engineering prior, with no fitted scanner PSF or k-space inversion. The lab requires an explicit positive slice thickness. The acquisition model draws on [MRI slice selection and blur](https://pmc.ncbi.nlm.nih.gov/articles/PMC3687083/) and [partial-volume experiments using a phantom](https://pmc.ncbi.nlm.nih.gov/articles/PMC4644155/).
4. Compare against a linear intensity drift. A median over three parallel profiles suppresses isolated fluctuations. Reject poor residuals, edge-of-search minima and weak contrast. A second, wider pass pools nine parallel profiles for low contrast only. Both halves must agree in sign. Large transitions remain ineligible for this fallback. The empirical noise scale comes from the average of two robust second-difference estimates, one along each in-plane axis. Local levels account for slow brightness variation, following the motivation of [region-scalable fitting](https://pmc.ncbi.nlm.nih.gov/articles/PMC2720140/). A good step fit cannot rule out a neighbouring boundary.
5. Require two usable acquisitions and a spread of at most 0.60 mm across all valid votes. The acquisitions can share orientation and correlated errors. With `u` the normal offsets, `W` the diagonal weights, `d` the weighted targets and `L` the inverse-squared-edge-length graph Laplacian, use conjugate gradients to solve the free variables of

   `(W + 0.12 I + 0.17 L + 0.023 LᵀL) u = W d`.

   Unsupported and protected entries are zero, including inside the bending penalty. The penalties discourage stretching and bending of the displacement field, inspired by [active contours](https://doi.org/10.1007/BF00133570). They have no calibrated biomechanical interpretation. Clip the solution to the edit budget, then backtrack locally on faces at risk. The graph weights and thresholds target this prediction grid.

6. An agent can choose a finishing strength from 0, 0.5 or 1. The optional finish attenuates a displacement by at most 0.12 mm when neighbours support less movement. It cannot change a fixed point, reverse a displacement or introduce a new one. The lab stores the evidence, permissions and pre- and post-finish motions in `fields.npz`. No language model receives images or proposes coordinates. No autonomous image review or independent expert reading is implied.

## Known-shape experiment

The [generator](shell_phantom.py) uses a bent rounded box, a smoothly perturbed starting mask, three anisotropic stacks, opposite contrasts, spatial bias and noise. It integrates over each slice using eight samples instead of the solver's Gaussian slice model. Seeds 101–108 were for development. Each of eight further shapes, seeds 301–308, was repeated under five conditions. A decoy adds an opposite, stronger edge 2 mm away. The offset changes only the axial signal. Weak uses a tenth of the contrast. Flat has constant intensity.

An initial implementation estimated noise on one axis. An independent synthetic review found that transposing the same physical image could change a vote. The table reflects the corrected symmetric estimator rerun on the same seeds. The entries average the absolute analytic field at triangle centroids, weighted by the starting face areas and then equally by shape. Lower is better. The field approximates distance in mm after bending. The test is one-directional and describes proposed offsets before the full assembly checks. The [gradient control](../surface.py) uses `anchor` with gain 1, the same initial mesh and the same arrays. Its existing displacement limit is 0.42 mm. The new budget is 0.8 mm. The comparison tests the complete algorithms, including that difference. In an additional sensitivity check, the matched column caps each finished vector at 0.42 mm before face backtracking.

| Condition | Initial | Gradient | Shell | Finish 0.5 | Finish 0.5 matched | Matched wins vs gradient |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Clean | 0.54315 | 0.32427 | 0.25593 | 0.26396 | 0.34104 | 0/8 |
| Weak | 0.54315 | 0.48736 | 0.46555 | 0.47524 | 0.48567 | 5/8 |
| Decoy | 0.54315 | 0.54268 | 0.49981 | 0.50053 | 0.50942 | 8/8 |
| Offset | 0.54315 | 0.36447 | 0.29638 | 0.30543 | 0.36615 | 3/8 |
| Flat | 0.54315 | 0.54315 | 0.54315 | 0.54315 | 0.54315 | 8 ties |

**At the same movement limit**, the finished model reduced the mean residual by 6.13% against the gradient control with a decoy and 0.35% with weak contrast. The residual rose by 5.17% on clean stacks and 0.46% with the offset. The wider motion budget accounts for some of the apparent gains. These percentages use unrounded values.

The shell alone gave the lowest mean in all four non-flat conditions. The finish traded some of the recovered displacement for more restraint. The repeated scenarios are correlated and share a single shape family. No patient accuracy or general superiority follows from these controls.

The benchmark used Apple M1 arm64, Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1 and VTK 9.7.3. Run at the repository root in the lab environment, including the existing Pillow and VTK dependencies. Choose fresh destinations.

```sh
umask 077
P=.venv/bin/python
E=experiments/spine-lab/variational
"$P" -m pytest -q -W error "$E"
TRASLUZ_THREADS=1 VECLIB_MAXIMUM_THREADS=1 "$P" "$E/benchmark_shell.py" out/shell-repeat.csv
diff -u "$E/synthetic.csv" out/shell-repeat.csv
```

## Local illustration and inspection

Set `MANIFEST` to the verified [V14](../v14/README.md) manifest or its identical staged parent file with matching guide, structure table, registration and cards. Set `VOLUMES` to the corresponding registered volume directory, `BASE` to the matching [staged raw prediction](../README.md#runtime-and-inputs) with registration receipt, and `GOLD` to the sealed GOLD 03 directory. That fixed edition has a verified project GLB for the same inventory and frame. It participates only after freezing. Use the local macOS lab and trusted bpy environment. Set `OUT` to a new directory under ignored data/spine-lab. Keep the entire folder private, including images packed into Blender and embedded in HTML.

```sh
export TRASLUZ_THREADS=2 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1
"$P" "$E/reconstruct.py" "$MANIFEST" "$VOLUMES" "$BASE" "$OUT" --finish 0.5
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$OUT" "$GOLD"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$OUT"
bash "$E/scene.sh" "$OUT"
"$P" "$E/publish_shell.py" seal "$OUT"
```

The audit can reuse the initial geometry comparison with `--baseline-audit PREVIOUS_AUDIT` from a trusted earlier run. It checks the reference, both file hashes, source, key list, step and tolerance. Each candidate and every paired image score are evaluated again. Packaging the display and running the audit may proceed independently after freezing. Sealing requires both.

- **Geometry** uses float32 metre endpoints for both copies, [indexed edit checks](../gold07/README.md), Gate 5 against the initial prediction, assembled contacts and exact GLB position and triangle checks. Failed edits are damped and can revert to the initial surface. Unresolved contacts block export. The [studio template](../../../studio/scene_export.py) saves and reopens the file with script execution disabled and checks geometry, cameras and image card placement. Use `scene.blend` after sealing. The hidden **Image references** collection contains three registered cards.
- **Review** uses `review.html` for matched native sections with both outlines, a 3D view and the edit permission mask. Each displayed series retains only planes with visible intersections and uses a fixed display window. `informe.html` presents paired changes and disagreements. The full-contour comparison uses the same eligible slice numbers with both endpoints. The [local test](../gold08/README.md) scores changed crossings with displaced controls and reports missing support. The two tests can disagree. Neither detects labels that were missing at initialization. A geometric comparison with GOLD 03 uses both directions and the same part list for both candidates.
- **Limits** include a shared registration, possible prior reuse of the review images, uncertainty between sampled planes and the assumed blur model. Retain any regressions and abstentions. Selecting a different variant after observing the audit would make the audit retrospective.

## Grayscale experiments

The second experiment keeps a checked shell with finish 0.5 as its parent. Every candidate starts with that identical parent. The solver samples at the initial label surface, predicts **absolute** displacements from that origin and edits only newly supported vertices of the parent. A proposal may move at most 0.8 mm from either endpoint. Vertex locks are the union of the starting and parent protections. This avoids compounding two motion budgets. An abstention preserves every earlier error at that vertex.

### Evidence and alternatives

- The [BACPAC lumbar MRI recommendations](https://pubmed.ncbi.nlm.nih.gov/36069660/) motivate keeping acquisition views distinct. [Dietrich et al.](https://pubmed.ncbi.nlm.nih.gov/18440746/) describe how the reconstruction changes noise statistics. The [magnitude-noise model](https://pubmed.ncbi.nlm.nih.gov/8598820/) is just one synthetic challenge. [Truncation artifacts in spine MRI](https://pubmed.ncbi.nlm.nih.gov/3336724/) motivated rectangular in-plane Fourier truncation in a separate challenge. The experiment reads reconstructed images. It does not have raw frequency samples or an identified scanner noise model.
- **A** uses [Bayesian regression model averaging](https://doi.org/10.1198/016214507000001337) on [intensity profiles](bayes_gray.py). A transect gives 17 gray values across 4.8 mm. Center the values, divide by √2 to discount interpolation and compare constant, linear, one-step and two-step explanations. Give the families prior weights 1, 1, 1 and 0.1. Each step uses the same normal CDF as the original solver. For a rank r design and proportion R² of energy explained after adding six noise variances to total energy, use the relative score
  `101^(−r/2) (1 − 100 R² / 101)^(−7)`.
  This is an empirical fixed-g score. Marginalize competing locations within each family. In a pair at least 1.2 mm apart, weight membership by proximity to the starting surface. Reject an uncertain target with conditional standard deviation ≥ 0.55 mm or absolute mean ≥ 1.5 mm. The support weights are uncalibrated. Both polarities are possible.
- **B** looks for [maxima across scales](https://www.di.ens.fr/~mallat/papiers/MallatEdgeCharact92.pdf) with [smoothed differences](scale_gray.py). It multiplies same-sign slopes at two scales, compares competing peaks and interpolates the maximum parabolically. Its correction for nearby opposite edges is empirical.
- **C** replaces the quadratic shell by a [bounded graph solver](robust_shell.py). It minimizes a weighted [Huber loss](https://doi.org/10.1214/aoms/1177703732) with a 0.20 mm transition, a ridge term and an edge tension. Tension to a locked neighbour is one tenth of the other tension. A local outlier has bounded influence but coherent distractors can still win.
- **Plain** retains the original match and omits finishing. A, B and C also omit finishing. AC and BC combine a new estimator and C. ABC uses C with an agreement of at least two of the three intensity estimators per acquisition. Three estimators on the same image provide at most one vote. All eight arms share the motion budget and acquired views.

### First comparison

[Generator](gray_phantom.py) · [Protocol](compare_gray.py) · [Development](gray-results/development.csv) · [Frozen decision](gray-results/choice.json) · [Test](gray-results/test.csv)

The [new starting labels](gray_phantom.py) vary by seed on a warped ellipsoid and a rounded box. The paired stresses include a clean step, a tenth of the contrast, a stronger neighbouring step, one shifted image, magnitude from two Gaussian channels and truncated spatial frequencies. Three negative controls have no intended interface. The arrays within one seed share geometry and noise. We report mean absolute analytic field in approximate mm, weighted by the **original** face areas and then equally by shape and condition. P95 uses the same weights within each mesh. These are synthetic surface proposals before assembly gates.

For development seeds 113–116, minimize mean `MAE + 0.25 P95 + 0.4 worse` over six signal conditions, where `worse` is the area fraction deteriorating by more than 0.1 mm against the starting label mesh. Reject any flipped face, overshoot, any motion on a flat or ramp, or displacement of over 0.5% of vertices on the noise control. The selection was frozen before scoring seeds 411–418. All C variants failed the orientation rule in development. AC had the lowest raw objective. A won among eligible variants.

| Mean across six signals | Parent | Plain | A | B | C | AC | BC | ABC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Test residual | 0.34874 | 0.34084 | 0.31506 | 0.31693 | 0.32768 | 0.29912 | 0.30672 | 0.31138 |
| Faces reversed from origin | 0 | 1 | 0 | 0 | 10 | 3 | 7 | 9 |

A reduced the mean by 9.66% against the parent. Its larger local deterioration fraction (2.70% vs 1.95%) and occasional motion on noise warranted further tests. This experiment includes the removal of finishing. Plain isolates that contribution. The eight shapes are the units of replication.

### Why the final variant uses extra checks

[Correlated fields](stress_gray.py) · [Stress results](gray-results/stress.csv) · [Rejected A2](gray-results/rejected-a2.csv) · [A3 solver](guard_gray.py) · [Development](gray-results/guard/development.csv) · [Validation](gray-results/guard/validation.csv)

The exploratory test on seeds 731–738 samples smooth random fields on three different grids. There is no object signal. Each acquisition sees its own random field or all see the same field. With shared texture, A changed 20.48% of parent vertices on average. Requiring support from two adjacent vertices reduced this to 11.96%. Estimating a second noise scale at a longer lag reduced it to 6.31%. Combining both gave 3.82%. Coherence alone can mistake repeated texture for an interface.

A2 takes the maximum of the original noise floor and the median absolute difference at approximately 3 mm divided by `√2 × 0.67449`, averaged across the two axes. If the latter exceeds 1.5 times the former, set `ρ = 1 − (short / long)²`, inflate the longer scale by `√(1 + 2ρ)` and disable wide-profile rescue for that acquisition. The factor uses the variance inflation of three equally correlated samples as a heuristic for the median. True structure can also elevate this estimate. Two adjacent vertices must have supported targets within 0.35 mm of the vertex's own target. This rule may suppress weak interfaces and fine detail.

A2 failed on seed 852. Two successive individually acceptable changes reversed a face relative to the original in two conditions. **A3** halves motion locally when the cumulative area-vector projection is too small, checking the full, half and quarter edit against the origin as well as the immediate parent. A final check on exported coordinates is mandatory. Seeds 851–858 became development. Before testing A3 on seeds 961–968 we required lower average error than the parent in every signal condition, zero reversals, no motion on flat or ramp signals, both movement caps and at most 0.5% newly changed vertices per negative control. A3 passed both stages.

| Validation signal | Parent | A | A3 | A3 reduction vs parent |
| --- | ---: | ---: | ---: | ---: |
| Clean | 0.24452 | 0.23218 | 0.23256 | 4.89% |
| Weak | 0.47786 | 0.44777 | 0.45509 | 4.77% |
| Nearby decoy | 0.49635 | 0.43759 | 0.44065 | 11.22% |
| Offset | 0.30743 | 0.29509 | 0.29594 | 3.74% |
| Magnitude | 0.39084 | 0.33761 | 0.34069 | 12.83% |
| Ringing | 0.24807 | 0.22973 | 0.22952 | 7.48% |
| **Mean** | **0.36084** | **0.32999** | **0.33241** | **7.88%** |

A3 reduced the mean in all 48 paired signal cases, with mean P95 dropping from 1.03816 to 0.99018. Aggregate gains by shape ranged from 5.02% to 11.08%. The local deterioration fraction against the initial label mesh was 3.05% for A3 and 2.27% for the parent. A retained a slightly lower mean but reversed two faces and changed 22.21% of vertices on shared texture. A3 introduced zero changes on shared or independent smooth texture. The parent had already moved 7.40% on shared texture. On noise with slow bias A3 still changed 0.026% on average. These numbers describe particular simulations. They cannot estimate the accuracy of an individual reconstruction.

### Repeating the experiments

Use the same environment as the first benchmark. The selection scripts bind source hashes and regenerate the synthetic CSV files. The rejected A2 run used the A3 proposal before cumulative backtracking. The later holdout was unavailable when A2 was rejected.

```sh
export TRASLUZ_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1
"$P" "$E/compare_gray.py" out/gray-repeat
"$P" "$E/stress_gray.py" out/gray-repeat/stress.csv
"$P" "$E/guard_gray.py" out/gray-repeat/guard
```

After the first illustration is sealed, set `PREVIOUS` to its directory and choose a fresh `NEXT` under ignored lab storage. Omit the guard argument for A. Both use the same previous copy. Selecting A3 after the stress tests is a follow-up experiment. Any image review on the same exam is retrospective. The same GOLD 03 and acquisition split apply.

```sh
"$P" "$E/continue_gray.py" "$MANIFEST" "$VOLUMES" "$BASE" "$PREVIOUS" "$E/gray-results" "$NEXT" --guard "$E/gray-results/guard"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$NEXT" "$GOLD" --baseline-audit "$PREVIOUS/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$NEXT"
bash "$E/scene.sh" "$NEXT"
"$P" "$E/publish_shell.py" seal "$NEXT"
```

In the local viewer, **Perfil de gris** reads the unscaled 8-bit display PNG and plots 49 pixel centres along a chosen image axis. Purple shows absolute centred differences. The optional gradient map uses a square-root stretch of gradient magnitude. Vertical markers intersect the actual selected outlines. The plotted values reflect the display window. The solver works on the original series with oblique physical transects. **Restricciones del ajuste** shows the evidence class at each vertex with colour interpolation on triangles. A green vertex is permitted to move and can remain unchanged. No class is a probability of anatomical correctness.

## Conditional refinement of an A3 copy

[Solver](conditional.py) · [Paired experiment](compare_conditional.py) · [Additional challenge](probe_cases.py) · [Application](continue_conditional.py) · [Reverse check](reverse_check.py)

This pass keeps the first shell and its A3 descendant intact. The previous optimizer set unsupported **absolute** offsets to zero in its regularization even where the emitted parent had a nonzero displacement. For a connected supported patch this can pull the estimate toward the initial prediction. The new solver uses the actual parent displacements as boundary conditions. It inherits the verified A3 votes and masks, locks current contacts again and can only remove permissions.

### Reliability and optimization

For each vertex, compute a consensus strength `S = Σw exp(−V / (2 × 0.20²))`, with V the weighted variance of accepted shifts. The existing spread and minimum-vote requirements still apply. At up to 512 systematically spaced mesh indices, repeat the same fit 6 mm in each normal direction. Use the same physical positions across views so shared texture remains shared. Retain off-surface sites with at least two geometrically usable narrow profiles. A flat acquisition contributes no support. Compute

`r = (1 + count(S_control ≥ S_vertex)) / (1 + count(controls))`.

Retain ranks ≤ 0.15 and connected components of at least six admitted vertices. With no controls the rank is one and the procedure abstains. This is a competition against other image locations. Real interfaces, varying coverage and spatial correlations make the ranks unsuitable as calibrated probabilities. The control pool is per part.

Let p be the displacement of the A3 parent projected onto the original smoothed normal, u the new absolute normal displacement, and d and w the A3 shift and weight for each view. The convex objective on free vertices is

`Σᵢᵥ (1−rᵢ)² wᵢᵥ Huber₀.₂₀(uᵢ−dᵢᵥ) + ½ Σᵢ (0.095 + 0.85 rᵢ)(uᵢ−pᵢ)² + ½ Σᵢⱼ kᵢⱼ Aᵢⱼ (uᵢ−uⱼ)²`.

Each graph edge is counted once. The tension k is 0.33 between free neighbours and 0.075 at a fixed neighbour where uⱼ = pⱼ. A is the original inverse-squared edge weighting. The positive parent penalty gives a unique minimum. Each projected update divides the negative gradient by a diagonal upper curvature D. Before clipping, the update has nonnegative Jacobian entries with row sums bounded by `1 − minᵢ((0.095 + 0.85 rᵢ) / Dᵢ)`. Clipping is nonexpansive. This contraction supplies the stopping bound. The constraints are an absolute offset limit of 0.7995 mm and a 0.22 mm step from the parent (0.12 for the shorter comparison). The retained geometry can differ from the constrained minimum after backtracking, component damping and float32 conversion.

For each triangular face on a linear vertex path, the oriented area vector is quadratic in time. Project it onto the original, first-shell and A3 area vectors in turn. For each projection, recover the quadratic from its values at 0, ½ and 1. Check the endpoints and any interior minimum analytically. Halve affected steps locally until each projection retains at least 61% of its starting value. Require 60% after export and check the absolute 0.8 mm budget again. This certifies a projected area bound along the path to the accepted endpoint. Mesh intersections, assembly contacts and label roundtrips are checked on the endpoints only.

### Paired results

[Development](conditional-results/development.csv) · [Decision](conditional-results/choice.json) · [Validation](conditional-results/validation.csv) · [Reverse distances](conditional-results/reverse.csv)

Use the same hardware and versions as above. Freeze the method on seeds 1211–1214. Eligible methods were keeping A3 or either step limit with the additional controls. Two ablations, the old Huber solver and the conditional solver without competition, were reported separately. They cannot provide the new control veto. Each comparison uses three symmetric barycentric points per triangle (permutations of ⅔, ⅙, ⅙) with equal shares of the original area. Harm is the mean positive increase in absolute residual relative to A3 on the worst 5% of area. Use fractional mass at the last sorted sample. Select by `mean(MAE + 0.20 P95 + 0.08 harm)` across signal trials. Require no new motion on flat or ramp signals and at most 0.5% of vertices changed in any other negative control. Reject a method unless it also lowers the validation score and improves mean error on both shape groups.

The chosen 0.22 mm variant was tested on seeds 1431–1438. Each seed includes two additional signals on a separate smooth union of three lobes with oblique stacks and an extra signal-free test. The design of that challenge was delegated independently of the fitter. Repeated stresses share seeds, shapes and noise. The table shows mean absolute field in approximate mm. Lower is better.

| Condition | A3 | Conditional | Reduction | Paired wins |
| --- | ---: | ---: | ---: | ---: |
| Clean | 0.23815 | 0.22888 | 3.89% | 8/8 |
| Weak | 0.47081 | 0.45987 | 2.32% | 8/8 |
| Nearby decoy | 0.45418 | 0.44460 | 2.11% | 8/8 |
| Offset | 0.27765 | 0.26607 | 4.17% | 8/8 |
| Magnitude | 0.35565 | 0.33999 | 4.40% | 8/8 |
| Ringing | 0.23808 | 0.22969 | 3.52% | 8/8 |
| Oblique | 0.18094 | 0.17342 | 4.15% | 8/8 |
| Competing sheet | 0.23134 | 0.22272 | 3.73% | 7/8 |
| **All signal cases** | **0.30585** | **0.29566** | **3.33%** | **63/64** |

Across seeds the reduction ranged from 2.41% to 4.55%. Mean P95 fell from 0.91003 to 0.89926, with a regression on nearby decoys from 1.23089 to 1.23846. The Huber ablation gave a slightly lower error (0.29375) and aggregate score (0.47926 vs 0.48020) but more local harm (0.07387 vs 0.05869) and some motion in the oblique negative control. The conditional ablation gave 0.29545 and 0.05957 harm. The extra control and component filter together traded a little mean accuracy for less local harm and zero new motion across 48 negative controls. These data do not isolate the effect of the control rank from the component filter. Existing errors remain possible.

A secondary check after selection recomputed the forward residuals to within 1e−10. For each shape, it bracketed one zero of the analytic field on each of 2,048 nearly uniform directions from the centre and computed distances to the nearest actual triangle. The reverse mean dropped from 0.26105 to 0.24943 mm (4.45%, 64/64 comparisons). This angular sample can miss a hidden surface along a ray and weights directions rather than surface area. Neither comparison establishes patient accuracy.

### Reproduction

Run from the repository root with the same environment variables as the previous experiment. Use paths to fresh outputs. Set `OUT` to the first checked shell, `NEXT` to its checked A3 descendant and `FINAL` to a fresh directory under ignored lab storage. The reverse check reads the archived selection and validation.

```sh
"$P" "$E/compare_conditional.py" out/conditional-repeat
"$P" "$E/reverse_check.py" out/conditional-reverse.csv
"$P" "$E/continue_conditional.py" "$MANIFEST" "$VOLUMES" "$BASE" "$OUT" "$NEXT" "$E/conditional-results" "$FINAL"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$FINAL" "$GOLD" --baseline-audit "$NEXT/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$FINAL"
bash "$E/scene.sh" "$FINAL"
"$P" "$E/publish_shell.py" seal "$FINAL"
```

**Mapa de cambios 3D** uses the square root of the actual step length divided by the step limit, mapped to a common colour ramp. Geometry is unchanged by the toggle. **Restricciones del ajuste** marks the added veto in pink. The review compares the exact A3 endpoint and its descendant. Stored votes, displaced control strengths, ranks and permissions remain local. The same review series and fixed GOLD 03 are reused, so the comparison is retrospective.

## Ordered transitions and mixed differences

[Profile solver](branches.py) · [First trial](compare_branches.py) · [New shape](edge_cases.py) · [Noise estimator](mixed_noise.py) · [Second trial](validate_mixed.py) · [Application](continue_branches.py)

The rank pass sometimes increased P95 near a competing edge. A vertex can be closer to the wrong branch and all acquisitions may agree on it. These two follow-ups are sibling copies of the same checked rank reconstruction. Each rechecks inherited geometry locks and adds current contact locks. Long profiles can reconsider an earlier **signal abstention**. They cannot unlock a geometry constraint. The full 0.8 mm budget from the initial mesh, a 0.22 mm additional step limit and the continuous projected-area checks remain in force.

### How a transition is selected

1. Within a single acquired plane take three parallel profiles with 31 positions from −4.5 to +4.5 mm in the surface normal coordinate. Median-pool the three traces. Require complete coverage, sufficient projection, physical slice support and a gray range over 3.5 times the noise estimate. Quantize the approximate blur width to tenths of a millimetre.
2. Fit one or two signed normal-CDF steps plus an unknown affine intensity drift by variable projection. Remove the constant and linear terms from the observations and dictionary using the same orthogonal projector. For normalized atoms with projections a and b and correlation ρ, the two-step explained energy is `a² + (b − ρa)²/(1 − ρ²)`. Search a 0.2 mm lattice and require 1 mm minimum separation. Average `max(0.005, 1 − explained / total)^(−8)` across each model family with penalties of 10 and 100. Total includes the residualized signal energy and a noise allowance. These are empirical scores. Keep the two ordered location means separately. Never average the two competing locations into a fictitious midpoint.
3. For double transitions within an acquisition, join adjacent vertices only if **both** ordered locations agree within 0.65 mm. For a patch with at least six vertices, average `clip((|right| − |left|)/0.8, −1, 1)` using fit weights. Its sign selects the branch closest to the prior across the patch. Reject scores with magnitude ≤ 0.25. Smaller groups use individual preference at this stage. Reflection swaps branch identities. Contrast sign is unconstrained.
4. Require agreement across at least two acquisitions, two supporting neighbours and a connected support group of at least six vertices. Recompute the competition rank with off-surface profiles 7.5 mm away on both sides and threshold 0.12. Each negative control must have at least two geometrically usable profiles. It uses the local choice before spatial association. This asymmetry and other real boundaries in the control pool preclude a probabilistic interpretation.
5. For a previously unadmitted vertex, require either two usable double fits or total agreeing weight above 1.1. For a previously admitted vertex the selected rule requires two usable double fits and a target discrepancy over 0.60 mm from the parent. These are admission rules before the bounded conditional fit. The final geometry is checked against the origin, the first shell, A3 and rank. The display reconstructs branch selection from the stored fits and rechecks permissions. **Bordes dobles** distinguishes partial support, withheld pairs and admitted pairs. **Mapa de cambios 3D** shows the resulting motion.

### First trial

[Development](branch-results/development.csv) · [Choice](branch-results/development.json) · [Validation](branch-results/validation.csv)

Development seeds 1701–1704 selected between rank, extending support and additionally revisiting disputed double fits. The objective was mean absolute field + 0.30 times the mean over the worst 5% of original area + 0.10 times paired harm + 0.20 times reverse mean distance. Additional ablations used individual branch choices, a broad refit or only pairs at unadmitted vertices. Validation required zero motion on all negative controls and reductions in forward, reverse, worst-area, combined and paired-decoy worst-area averages. The score was fixed before seeds 1911–1918. The mirrored decoy reverses label perturbation and places the additional transition inside the target, reusing the clean image noise.

On validation, individual branch choice lowered mean error but increased average worst-area error from 1.06662 to 1.07570. The selected revisit rule reduced it to 1.05082 and reduced paired-decoy mean error by 9.30%. The worst-area mean in those two conditions fell 5.53%. All 56 negative controls were unchanged. The independent shape with a tetrahedral deformation and spatially varying contrast showed **no movement** for either spacing. A large long-lag estimate had suppressed even the strong profiles. Those cases subsequently became development observations.

### Secondary hypothesis and fresh evaluation

[Validation data](mixed-results/validation.csv) · [Source hashes](mixed-results/validation.json)

For row and column indices i and j, compute `I(i+2,j+2) − I(i+2,j) − I(i,j+2) + I(i,j)` inside each native plane. Any additive row and column functions cancel. For independent equal-variance noise its standard deviation is twice the pixel standard deviation. Divide the median absolute difference by `2 × 0.67449` as a robust Gaussian-scale proxy. Only reconsider the inflated scale when the long-lag estimate is at least twice the short estimate and the mixed scale is between 0.8 and 1.3 times the short one. In this case cap the long scale at 1.25 times the larger of the short and mixed scales. This rule only applies to the new profile pass. It cannot identify every type of correlated noise.

The follow-up used seeds 2161–2168, eight negative-control conditions including a new brightness drift, and eleven signals per seed. The acceptance rule required lower forward, worst-area and reverse means against revisit overall and on both new spacings pooled, with zero new motion in every control. The same software, hardware and quadrature as the conditional trial apply. Residuals below are in approximate synthetic mm.

| Signal group or statistic | Rank | Revisit | Mixed | Reduction vs rank |
| --- | ---: | ---: | ---: | ---: |
| Exterior competing edge | 0.44573 | 0.39395 | 0.39395 | 11.62% |
| Mirrored competing edge | 0.33434 | 0.30835 | 0.30835 | 7.77% |
| Near, varying separation | 0.45957 | 0.45957 | 0.41683 | 9.30% |
| Far, varying separation | 0.27974 | 0.27974 | 0.26316 | 5.93% |
| Mean over all signals | 0.31659 | 0.30894 | 0.30354 | 4.12% |
| Mean over worst 5% of area | 1.08022 | 1.06331 | 1.05391 | 2.44% |
| Mean P95 | 0.92355 | 0.90605 | 0.89563 | 3.02% |
| Reverse distance | 0.27061 | 0.26345 | 0.25829 | 4.55% |

Relative to revisit, mixed reduced the overall mean an additional 1.75%. Relative to rank, 72 of 88 forward comparisons improved and 16 tied. Weak contrast and magnitude noise tied throughout. Reverse error improved in 70 cases, tied in 16 and worsened in two. All 64 controls stayed at the parent. The conditions are correlated within seed and the field is only a first-order distance near the known surface. No claim about anatomical accuracy follows. A signal rule may produce exactly the same geometry as its sibling if the extra condition does not affect an accepted move.

### Reproduction

Use the previous environment and the three sealed directories `OUT` (first shell), `NEXT` (A3) and `FINAL` (rank). Choose a fresh ignored private `DEST` for each sibling. Omit the mixed argument for the first variant. Keep all audit and studio outputs private.

```sh
"$P" "$E/compare_branches.py" out/branch-repeat
"$P" "$E/validate_mixed.py" out/mixed-repeat
"$P" "$E/continue_branches.py" "$MANIFEST" "$VOLUMES" "$BASE" "$OUT" "$NEXT" "$FINAL" "$E/branch-results" "$DEST" --mixed "$E/mixed-results"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$DEST" "$GOLD" --baseline-audit "$FINAL/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$DEST"
bash "$E/scene.sh" "$DEST"
"$P" "$E/publish_shell.py" seal "$DEST"
```

## Native pixels, uncertainty and common intervals

[Paired results in Spanish](unanimous-results/estadisticas.html) · [Native estimator](weak_surface.py) · [Interval solver](unanimous.py) · [Paired statistics](paired_stats.py) · [Validation records](unanimous-results/validation.csv)

The weak and magnitude challenges had remained unchanged in the preceding experiment. Two new recipes use the same mixed reconstruction as their starting point. Version 09 supplies candidate motion in regions with low contrast. Version 10 applies an additional support test to that proposal and separately revisits the original long-profile votes. Each motion is estimated in physical coordinates. No generative fill, new anatomical labels or vote from a language model enter the fit.

### Weak transition model (09)

1. Exclude geometry locks, points admitted by the mixed rule and points with a detected double transition. In the nearest physical slice collect each native pixel once per local fit, requiring full coverage and at least 24 pixels. Use signed normal coordinate s and in-plane transverse coordinate t. Adjacent fits can share pixels. For a point with normal n and neighbours j, estimate curvature by the ratio of the weighted sums of `(pᵢ − pⱼ)·(nᵢ − nⱼ)` and `‖pᵢ − pⱼ‖²`. Clip to ±0.2 and diffuse twice. The corrected normal coordinate is `s + κr²/2` where r is the tangential distance in 3D. This is a local scalar curvature approximation.
2. The gray model is `y ≈ Xβ + a h(d)`, with `X = [1,s,t]` and `h = Φ((s + κr²/2 − d)/σ)`. The width σ combines 0.75 times the two in-plane pitches and thickness divided by √12 in quadrature along the normal. The through-plane term matches the variance of a uniform slice. These are engineering assumptions informed by [comparisons of MRI slice profiles](https://pmc.ncbi.nlm.nih.gov/articles/PMC4644155/). Quantize the corrected coordinate and width at 0.1 mm. Search 25 offsets at 0.15 mm spacing. Small search increments do not imply subpixel accuracy.
3. Use `Wᵢᵢ = exp(−tᵢ²/(2 × 1.85²))` and eliminate the affine drift with `R = W − WX(XᵀWX)⁺XᵀW`. The signed score is `z(d) = hᵀRy / (σₑ √(hᵀRh))`. The scale is the larger of the mixed noise floor and the weighted residual estimate at the best step. Preserving sign allows opposite transitions in adjacent patches to cancel.
4. A graph walk uses `0.28 I + 0.72 D⁻¹A` with self-loops at isolated vertices. Exclude edges crossing a lock or joining normals of cosine ≤ 0.8. Weights decay with squared distance and angular change. Smooth signed scores and support mass separately. Normalize by at least 0.45 mass. Convert the result into discrete weights proportional to `exp((b z)²/2)` with empirical factors b of 1.25 after one step and 1.5 after four. Compute their location means and standard deviations. The change of mean across scales is δ.
5. Require a local vote of consistent polarity and agreement across acquisitions. For weighted mean μ̄, use `U² = Σ wₖ(σₖ² + (μₖ − μ̄)² + δₖ²) / Σ wₖ`. The bound is U ≤ 0.50 in model mm. This dispersion index is uncalibrated. Keep a connected patch of at least 28 vertices supported by the **same pair** of views with constant contrast sign within each view. The two signs can differ. Use the conditional Huber fit with risk U² and an additional 0.20 mm budget.

### What failed

[Development](weak-results/development.csv) · [First evaluation](weak-results/validation.json) · [New warped phantom](weak_cases.py) · [Rejected repeat](unanimous-results/rejected.csv) · [Texture retest](unanimous-results/texture.csv)

The initial two-scale rule without the signed patch test moved three of 32 development controls. After adding the test, seeds 2501–2504 selected among the unchanged parent and two step limits with the stability test. The objective on weak contrast and magnitude was mean error + 0.20 worst-area error + 0.20 reverse error + 0.08 paired harm, requiring zero motion on controls. The single-scale and unsigned variants were ablations. The single-scale smoothed variant scored slightly better but cannot check sensitivity to the smoothing scale.

On 2701–2712 the selected weak rule reduced average error in the primary pair by 6.32% with a 95% paired bootstrap interval of 5.47% to 7.31%. The unseen warped ellipsoid added weak Gaussian signal, four independent complex channels combined by root sum of squares, and a matched background control. See the [magnitude model for multiple coils](https://pmc.ncbi.nlm.nih.gov/articles/PMC3796128/). This is a synthetic challenge. The experiment makes no assumption about actual coil combination. All 108 controls stayed fixed. **A further trial on 3111–3122 failed** on shared texture at 3114 and 3119. Both failures came from the weak proposal. That trial was discarded and became development evidence. Its CSV records the unfiltered weak rule and its combination with the interval update.

### Common interval model (10)

The weak signal must additionally cover at least 8% of each whole parent surface, using one third of each triangle's area per vertex. This heuristic can suppress true small patches. At vertices already admitted by mixed, take the residual `rᵢₖ = dᵢₖ − uᵢ` from the current position to each usable vote. Intersect the closed intervals `[min(0,rᵢₖ), max(0,rᵢₖ)]` across votes and with the ±0.14 mm step budget and remaining origin budget. A disagreement about sign forces zero. Ignore intervals at most 0.002 mm wide. These thresholds constrain a drawing. They have no clinical interpretation.

Let g be the far endpoint of the clipped common interval and L the mesh graph Laplacian. Solve

`minₓ ½ ‖x − g‖² + 0.09 xᵀLx` subject to all intervals and fixed zeros elsewhere.

The Hessian `I + 0.18 L` is positive definite. The projected Jacobi update is a contraction in the maximum norm, with row sums bounded by `0.18 degree / (1 + 0.18 degree)`. Zero lies in every interval, so subsequent damping preserves feasibility. Before rounding, each accepted strong update satisfies `|rᵢₖ − xᵢ| ≤ |rᵢₖ|` for every active vote. This constrains agreement with the selected positions. All votes could still point to the wrong interface. Export checks allow 0.0001 mm of numerical tolerance. The code tests simultaneous active votes against the cap, including the case where no view abstains.

The two masks are disjoint. Check projected areas throughout their joint linear update, the 0.8 mm total limit, the final round trip and the endpoint contacts. At review time **Acuerdo entre series** displays permissions, **Mapa de cambios 3D** displays realized motion and **Ver cambio** visits slices by decreasing sampled midpoint-to-segment discrepancy within the same part. This navigation aid considers only contours present in both versions.

### Final paired evaluation

[Complete run](compare_unanimous.py) · [Source hashes and statistics](unanimous-results/validation.json) · [Generator for the offline report](weak_report.py)

Fresh seeds 3451–3462 each supplied 13 signals and nine negative controls. The comparator labelled `covered` applies just the area-filtered weak proposal. Version 10 must improve the mean, reverse and worst-area errors against both comparators, with zero additional motion on controls, a positive lower bootstrap limit and two-sided exact sign p below 0.05 for each global mean comparison. Hardware and versions match the Apple M1 environment above. Units below are approximate synthetic mm.

| Metric | Mixed 08 | Filtered weak only | Joint 10 | Reduction vs 08 | Paired 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Area-weighted mean absolute field | 0.29502 | 0.28366 | 0.27865 | 5.55% | 5.11–6.01% |
| Mean on worst 5% of initial area | 1.02534 | 1.01380 | 1.00440 | 2.04% | 1.73–2.30% |
| Reverse distance | 0.25375 | 0.24311 | 0.23801 | 6.20% | 5.60–6.83% |

The interval correction added 1.77% reduction in mean error relative to filtered weak alone. Average conditions equally within each seed. Resample 12 **whole paired seeds** with replacement 20,000 times using a fixed RNG seed of zero. For each draw compute `100 (1 − mean(new) / mean(old))`. Treating the seeds as independent, all 12 improved on the global mean, giving exact two-sided sign p = 2/4096. The two mean comparisons share data. The raw p-values are unadjusted. The intervals describe seed variation conditional on the fixed generator mix and may be coarse. The 156 signal pairs share noise and geometry within seed. There were 14 ties and one loss for worst-area error, and three losses in reverse distance. The area mean hides local increases. Mean paired harm over the worst 5% was 0.03591. No added motion was detected in 108 controls. On the separate shared-texture retest including both prior failures and 48 new seeds, six moved without the area veto and zero with it. These tests cannot establish anatomical accuracy.

### Reproduce

Keep the previous environment and set the thread counts to one for the synthetic trials. The last trial uses two worker processes. The report reads the archived synthetic tables. Replace the destination variables with fresh private directories. `DEST` is the sealed mixed parent, `WEAK` stores the intermediate proposal and `JOINT` is a new copy of mixed with both updates. The second audit therefore uses mixed as baseline. Keep GOLD 03 fixed for this comparison.

```sh
export TRASLUZ_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1
"$P" "$E/compare_weak.py" out/weak-repeat
"$P" "$E/compare_unanimous.py" out/joint-repeat
"$P" "$E/stress_unanimous.py" out/texture-repeat.csv
"$P" "$E/weak_report.py"

"$P" "$E/continue_weak.py" "$MANIFEST" "$VOLUMES" "$BASE" "$OUT" "$NEXT" "$FINAL" "$DEST" "$E/weak-results" "$WEAK"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$WEAK" "$GOLD" --baseline-audit "$DEST/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$WEAK"
bash "$E/scene.sh" "$WEAK"
"$P" "$E/publish_shell.py" seal "$WEAK"

"$P" "$E/continue_unanimous.py" "$MANIFEST" "$BASE" "$OUT" "$NEXT" "$FINAL" "$DEST" "$WEAK" "$E/unanimous-results" "$JOINT"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$JOINT" "$GOLD" --baseline-audit "$DEST/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$JOINT"
bash "$E/scene.sh" "$JOINT"
"$P" "$E/publish_shell.py" seal "$JOINT"
```

## Withholding each vertex from its neighbourhood estimate (11)

[Interactive comparison](patch-results/estadisticas.html) · [Solver](patch_risk.py) · [Benchmark](compare_patch.py) · [New tilted solid](tilt_cases.py) · [Paired sign flips](simultaneous.py) · [Validation](patch-results/validation.json)

This pass starts from the sealed joint reconstruction (10). It reads its actual vertex positions, the earlier mixed positions (08), matched votes, the weak mask and the final permission mask. It retains all previous geometry locks, adds current contact locks and never expands the joint permission mask. This makes the pass sensitive to omissions in its parent. It does not read review scores, GOLD surfaces or any anatomical truth to fit a vertex.

### Two scales without direct self-contribution

Build a symmetric graph of admitted vertices using the origin mesh. Keep a link only if the two vertices use the same evidence class (weak or long profiles) and their unit normals have dot product above 0.8. Scale the inverse-squared edge weight by `exp(−5(1 − nᵢ·nⱼ))`. Use the row-normalized matrix `P = 0.28 I + 0.72 D⁻¹ A` with a pure self-loop at isolated vertices. For t equal to 2 and 8 let

`Kₜ = Pᵗ − diag(diag(Pᵗ))`.

For each vertex, w is the sum of agreeing weights, y the weighted location mean and v the variance across votes. Use the three columns `S = [w, wy, w(v+y²)]`. Form `Mₜ = Kₜ S`. Divide the second column by the first to get μₜ. The third column divided by the first minus μₜ² gives Vₜ, truncated at zero. Compute the diagonal efficiently as row sums of the elementwise product of `P^(t/2)` with its transpose. This removes all walks returning to the starting point, including paths via neighbours. A neighbour can share original pixels with the centre. This is a sensitivity check, not an independent acquisition.

Require at least two direct graph neighbours and more than 0.12 mass at t = 8. Use the two-scale prediction and empirical dispersion

`z = 0.3 μ₂ + 0.7 μ₈ − u₀₈`

`σ² = v + V₈ + (μ₂ − μ₈)²`

`g = sign(z) max(0, |z| − λσ)`.

The proposed change from 10 is `g − (u₁₀ − u₀₈)`. The selected rule uses λ = 0.32 for weak transitions and 2.6 for long profiles. This asymmetry was chosen experimentally. The forecast excludes the centre while v and the feasible intervals deliberately use the local votes. The two offsets u are measured in the original normal frame.

Advances are projected onto the unanimous interval recomputed at 10, with an effective cap of 0.14 mm. Weak edits can instead retreat towards 08 by at most 0.02 mm and cannot cross it. Retreat may worsen one or more individual vote residuals. Ignore requests at most 0.002 mm. The final increment solves the same constrained quadratic as 10 on intervals between zero and each clipped request. Disallow coupling across a normal break or between evidence classes for free vertices. Fixed neighbours impose a zero change at the rim. Apply the same area and export checks as 10, including the 0.8 mm origin budget. The 0.16 mm safety limit used for display and verification accommodates the larger rollback ablations in development.

### Selection, ablations and confirmation

[Development data](patch-results/development.csv) · [Locked rule](patch-results/development.json) · [Validation data](patch-results/validation.csv)

Pilot seeds 3951–3954 motivated limiting weak retreats. Six new development seeds 4001–4006 compared the parent, a repeated unanimous update, three ablations and four candidate rules. Candidates had to reduce area mean, worst-area mean, cumulative harm and reverse mean against 10. They also had to reduce incremental harm against the repeated update and limit the latter harm statistic on the near decoy to 0.012 mm. Minimize `MAE + 0.20 tail + 0.25 H₀₈ + 0.25 reverse + 0.12 H₁₀`. Two rules passed. The lower scoring rule, limited, was fixed before the validation runs.

For an endpoint j and baseline b at a common quadrature site i let `hᵢ = max(0, |fieldᵢ(j)| − |fieldᵢ(b)|)`. Hᵦ averages the largest hᵢ covering exactly 5% of initial surface area. Recompute H₁₀ from the actual paired locations. Subtracting two H₀₈ statistics would mix different subsets of sites. A reduction in H₀₈ can coincide with additional local errors against 10. The worst-area error instead averages the largest absolute field magnitudes for each version.

The held-out seeds 4251–4266 included all preceding conditions and a new tilted, skewed solid with a smooth fourth-order radial function. The additional clear and blurred images share a noise and drift field with the matched no-edge control. Each seed supplies 15 signals and 10 controls. These 240 signal pairs are correlated within seed. The table uses the same area and reverse quadrature and Apple M1 environment as the preceding trial. Entries are approximate synthetic mm, except the relative changes and p-values.

| Outcome | 10 | Repeated update | 11 | Reduction vs 10 (paired 95% interval) | Adjusted p |
| --- | ---: | ---: | ---: | ---: | ---: |
| Area mean | 0.2827005 | 0.2738355 | 0.2775551 | 1.82% (1.72–1.94%) | 0.0000305 |
| Worst 5% error | 1.0095181 | 0.9993665 | 1.0011130 | 0.83% (0.68–0.99%) | 0.0000305 |
| Cumulative H₀₈ | 0.0398115 | 0.0438027 | 0.0385837 | 3.08% (1.88–4.18%) | 0.0010071 |
| Reverse mean | 0.2428791 | 0.2340823 | 0.2380478 | 1.99% (1.87–2.13%) | — |
| Incremental H₁₀ | 0 | 0.0132880 | 0.0090654 | Undefined against zero | — |

The repeated update achieved lower forward, tail and reverse means. The selected rule reduced H₁₀ by 31.78% relative to that repeat (27.02–36.07%). It improved the mean against 10 in 163 pairs, tied in 72 and worsened in five. Four losses came from the mirrored decoy and one from the oblique condition. The H₀₈ mean improved for 14 of 16 seeds even though it rose for 67 individual pairs. No additional motion occurred in 160 controls. This is a trade-off between error magnitude and local regressions, with no implication of anatomical accuracy.

For each outcome, average conditions within seed and resample whole pairs 20,000 times for a marginal percentile interval. For the three primary outcomes compute `Tₖ = |Σₛ Δₛₖ| / √(Σₛ Δₛₖ²)`. Enumerate all 65,536 sign changes with one common sign per seed across outcomes. Compare each observed statistic against the maximum over outcomes for each draw. Include equality using integer comparisons after clearing denominators. An all-zero column has p = 1. This assumes independent seeds and joint sign symmetry for null differences. The approach follows the principles of [synchronized permutation tests and multiplicity correction](https://pmc.ncbi.nlm.nih.gov/articles/PMC4783210/). The intervals are unadjusted. Acceptance required positive lower limits and adjusted p below 0.05 on the three primary outcomes, lower reverse mean and lower H₁₀ than repeating the step, plus zero motion in every control.

### Reproduction and review

The synthetic benchmark uses two worker processes and the thread limits above. The report rebuilds from the archived tables. For the lab continuation, keep the previous sealed directories, select a fresh private directory for PATCH and reuse the same fixed GOLD 03. The viewer can switch both the mesh and the contour together with **Comparar 10 y 11**. **Decisión local** maps the decision before geometric damping. **Mapa de cambios 3D** uses actual exported positions. Reusing the same review series across iterations makes the image comparison retrospective.

```sh
"$P" "$E/compare_patch.py" out/patch-repeat
"$P" "$E/patch_report.py"
"$P" "$E/continue_patch.py" "$MANIFEST" "$BASE" "$OUT" "$NEXT" "$FINAL" "$DEST" "$JOINT" "$E/patch-results" "$PATCH"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$PATCH" "$GOLD" --baseline-audit "$JOINT/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$PATCH"
bash "$E/scene.sh" "$PATCH"
"$P" "$E/publish_shell.py" seal "$PATCH"
```

## Rereading native pixels at the current contour (12)

[Interactive comparison and failure example](margin-results/estadisticas.html) · [Reader](margin_reader.py) · [Geometric constraints](margins.py) · [Synthetic trial](compare_margin.py) · [Validation](margin-results/validation.json) · [Site experiment](margin_sweep.py)

This pass starts at the verified positions of 11. It keeps inherited geometric locks, adds current contact locks and can reconsider earlier signal abstentions. It reuses the normal frame of the origin to enforce a cumulative movement budget. It fits new observations at the positions exported by 11. The baseline and all prior editions remain available. The accepted fit stack inventory and file digests must match the parent. Only the fit stacks can supply a vote.

The [ACR lumbar acquisition criteria](https://accreditationsupport.acr.org/support/solutions/articles/11000061020-mri-exam-specific-parameters-spine-module) distinguish image contrast, plane, spatial resolution, thickness and slice gaps. They motivate treating registered acquisitions separately, with a signed amplitude in each. [Through-plane partial-volume experiments](https://pmc.ncbi.nlm.nih.gov/articles/PMC4644155/) motivate varying slice sensitivity. [Curtin et al.](https://pubmed.ncbi.nlm.nih.gov/2466397/) demonstrate how Fourier truncation can produce apparent rings in a different spinal imaging setting. These sources motivate stress tests. All thresholds, blur widths, priors and the decision rule here are experimental engineering choices.

### A local forward model

Take integer pixel centres in the nearest acquired plane only where the vertex is inside the physical slab. Require projected normal length p ≥ 0.70. For a pixel displacement Δ from the vertex, define the signed projection s = n·Δ, the transverse coordinate t along the in-plane tangent, slice thickness T and local curvature κ from the origin graph. Apply a second-order approximation

`r = s + κ (‖Δ‖² − s² + p² T²/12)/2`.

The last term averages a quadratic over a uniform slab. Both templates use that approximation. Let b be 0.8 times the norm of the in-plane normal components scaled by their pixel pitches and a = |n_z| T/2. Use Φ and φ for the standard normal CDF and density. Two hypotheses for a transition centred at d are

`F(x) = x Φ(x/b) + b φ(x/b)`

`h₁(x) = [F(x+a) − F(x−a)] / (2a)` with limit `Φ(x/b)` at a = 0

`h₂(x) = Φ(x / √(b² + (2a/2.355)²))`.

The first integrates the blurred step through a uniform slab. The second treats the projected thickness as a Gaussian full width at half maximum. The unknown scanner response may differ from both. The implementation bins r every 0.05 mm within ±6 mm and a,b every 0.1 mm, with a 0.3 mm floor on b. These spacings are computational settings and do not imply acquisition resolution.

For each template and each d from −1.6 to 1.6 mm in 0.1 mm steps, minimize over offset B, drift c,e and signed amplitude A

`Q(d) = Σᵢ wᵢ [Iᵢ − B − c sᵢ − e tᵢ − A h(rᵢ−d)]² + 0.65 c² Σᵢ wᵢ sᵢ²`.

Use w = exp(−t²/(2·1.2²)) on |s| ≤ 3.6 and |t| ≤ 2.1 mm. Require at least 22 pixels. Eliminate the linear terms by weighted projection and compare the gain with an unpenalized affine fit as a separate veto. At the best location estimate the noise variance by the larger of the adaptive noise floor squared and the residual divided by max(1, Σw − 4). Normalize exp(−[Q(d) − min Q]/(2σ²)) on the search grid to compute position and dispersion. These are relative weights, with no claim of posterior calibration. Reject minima at the search limits.

The selected rule requires absolute amplitude over noise ≥ 2.8, penalized partial R² ≥ 0.46, drift ratio 6|c|/|A| ≤ 0.35, dispersion ≤ 0.30 mm, absolute mean shift below 1.38 mm and signed standardized support against a free ramp above 3.2. Compare the weighted intensity difference from two disjoint flanks with A. Require a ratio strictly between 0.55 and 1.45 using at least three pixels each at 3.8 ≤ |s| ≤ 5.2 and |t| ≤ 1.65 mm. These extra pixels can still share noise with the fitted patch. Require matching amplitude signs and agreement within 0.20 mm across templates in the same view. Each view contributes at most one vote.

### Shrinkage and abstention

Require at least two usable acquisitions and a span ≤ 0.60 mm across all valid view means. Acquisition v has weight wᵥ equal to its lower quality divided by 1 + (its larger dispersion / 0.18)². For profile j use dᵥⱼ and sᵥⱼ for position and dispersion. With μ the weighted average of view means and W = Σ wᵥ, form

`σ² = Σᵥ wᵥ Σⱼ [(dᵥⱼ − μ)² + sᵥⱼ²] / (2 W)`

`g = sign(μ) min(0.14, max(0, |μ| − 0.50 σ))`.

Small directional disagreements can survive this rule. Require two graph neighbours with supported means within 0.35 mm. Refit the long [two-transition model](branches.py) at the current positions. Veto a point with a supported pair in any view or at least two such adjacent vertices. Keep connected groups with at least 14 supporting vertices. For requests above 0.004 mm, minimize ½‖x−g‖² + 0.09 xᵀLx inside the interval between zero and the budget-clipped request, with all other values pinned to zero. Verify the 0.8 mm origin limit, projected face area through the entire motion, unchanged topology, contact checks and the actual export. No agent finish is applied.

### Controlled results

[Selection](margin-results/development.json) · [Development table](margin-results/development.csv) · [Validation table](margin-results/validation.csv) · [Contour integration](margin_score.py) · [New five-lobed phantom](band_cases.py)

Pilot seeds 4511–4514 exposed the trade-off between suppressing linear drift and missing broad transitions. Penalizing drift alone admitted false motion on smooth negative controls. Testing against an unconstrained ramp and checking the disjoint flanks addressed that failure in the trial. The long-profile veto limits competing transitions. Four development seeds 4601–4604 compared 12 arms. Eligible candidates needed zero negative-control motion, lower plane, area, reverse and tail errors than 11, and lower H₁₁ than reusing cached votes. Seven passed. The selected rule, shrink, minimized 0.65 plane + 0.35 area + 0.20 reverse + 0.20 tail + 0.16 H₁₁.

Test seeds 4851–4862 supply 17 signal and 11 control conditions each. The added five-lobed solid includes a blurred boundary, an opposite-contrast outer band whose entrance is the target, and a matched background-only control. The generator samples eight slab midpoints. Recompute all parent steps on each synthetic input. The trial compares proposed motions before multi-part assembly. For each acquired view intersect the new mesh with its actual planes, clip to visible segments, integrate absolute analytic field error with two-point Gauss quadrature and weight by physical length. Average views equally. This one-way score can miss absent contours. The separate reverse score uses 2,048 angular samples. Area, tail and H₁₁ follow the preceding definitions. Entries are approximate synthetic mm on Apple M1 arm64, Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1 and VTK 9.7.3.

| Outcome | 11 | Reuse votes | Uniform profile | 12 | Reduction vs 11 (paired 95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Plane contour | 0.272108 | 0.265146 | 0.265525 | 0.265164 | 2.55% (2.42–2.68%) |
| Area mean | 0.285949 | 0.278837 | 0.279563 | 0.279280 | 2.33% (2.18–2.48%) |
| Reverse mean | 0.247480 | 0.240321 | 0.241033 | 0.240579 | 2.79% (2.56–3.01%) |
| Worst 5% error | 1.003244 | 0.997844 | 1.000122 | 0.999152 | 0.41% (0.34–0.47%) |
| Local increase H₁₁ | 0 | 0.012570 | 0.031200 | 0.010678 | Undefined against zero |

The first three outcomes were primary. Each improved for all 12 seed means with synchronized max-statistic p = 2/4096, using the joint sign-symmetry assumption above. Acceptance required all three adjusted p-values below 0.05, positive lower limits, lower average tail error and zero motion on all 132 controls. Marginal intervals use 20,000 whole-seed bootstrap draws and describe variation over this generator mix. There are 12 independent seed blocks. The 204 plane comparisons include 99 improvements, 100 ties and five losses, four on the mirrored competitor and one on faint contrast. The blurred five-lobed case improved by 14.31% on average. The band case tied. Reusing earlier votes had slightly lower means on the first four measures. Relative to reuse, 12 reduced H₁₁ by 15.05% (2.48–25.67%) but worsened it in 88 pairs and three seed means. This secondary comparison has a two-sided sign p of 0.146 and includes no multiplicity adjustment.

### A reproducible failure in the reader

The [exploratory sweep](margin-results/sweep.json) isolates the two-view reader after selection. It uses 512 paired random sites per setting, known noise scale, thickness 2.5 mm and 12 midpoint samples. Each site occupies its own plane. Measure the pooled location after the pointwise double-edge veto and before neighbour tests, shrinkage and motion limits. Inverting the gray scale with I′ = 480 − 1.75 I and rescaling the noise preserved all clean decisions and locations within 10⁻⁷ mm. At ten times the noise, the mean absolute localization error was 0.0305 mm on 512 accepted sites. With more blur it rose to 0.0656 mm on 492 accepted sites. At three times noise only 96 positions remained, with mean error 0.1041 mm. At twice noise and on the tilted background alone the reader abstained everywhere. Comparing errors conditional on acceptance can reward abstention.

With a 1.6-fold opposite transition at offsets ±1 mm the veto removed 207 of 211 eligible candidates across 1,024 trials. All four remaining estimates worsened localization. The interactive plot deliberately shows the first large error at +1 mm, with the same geometry and noise across conditions. These isolated estimates can exceed the allowed edit. The exercise exposes a limit of intensity alone. It does not assess anatomical fidelity or the frequency of such errors in real acquisitions.

### Reproduce and inspect

Use the same environment and thread limits as 11. The validation trial uses three worker processes. Choose a fresh MARGIN directory and keep the same reference for comparison. All review images, profiles and Blender assets stay local. **Leer margen** follows the separation of actual contours for navigation. The central line is perpendicular to the new segment in physical coordinates. The display interpolates five parallel lines within the original plane and plots their median and interquartile range on a local scale. The markers use the nearest intersections of the central line with each mesh. This visualization never feeds back into the fit. The held review series have been reused across versions, so the image comparison is retrospective.

```sh
export TRASLUZ_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1
"$P" "$E/compare_margin.py" out/margin-repeat
"$P" "$E/margin_sweep.py" out/margin-repeat/sweep.json
"$P" "$E/margin_report.py"
"$P" "$E/continue_margin.py" "$MANIFEST" "$VOLUMES" "$BASE" "$OUT" "$NEXT" "$FINAL" "$DEST" "$JOINT" "$PATCH" "$E/margin-results" "$MARGIN"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$MARGIN" "$GOLD" --baseline-audit "$PATCH/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$MARGIN"
bash "$E/scene.sh" "$MARGIN"
"$P" "$E/publish_shell.py" seal "$MARGIN"
```

## Separating a broad transition from competing edges (13)

[Interactive results](companion-results/estadisticas.html) · [Pixel fit](profile_fit.py) · [Surface update](companion.py) · [Comparison](compare_companion.py) · [Independent site stress test](companion_stress.py)

### What an image can support

The [ACR lumbar spine criteria](https://accreditationsupport.acr.org/support/solutions/articles/11000061020-mri-exam-specific-parameters-spine-module) cover contrast and sampling in sagittal and axial or oblique images. Plane orientation, thickness, gaps and the polarity of a local gray transition all matter. [Kakitsubata et al.](https://pubmed.ncbi.nlm.nih.gov/12488738/) studied high-resolution lumbar MRI against sections of cadaver specimens. [A review of lumbar disc MRI](https://pmc.ncbi.nlm.nih.gov/articles/PMC5219962/) explains how limited contrast on conventional sequences can obscure the interface between cartilaginous and bony endplates. [Kellner et al.](https://arxiv.org/abs/1501.07758) describe artifactual oscillations near sharp transitions caused by Fourier truncation. A second dark line can have several explanations. Preserve existing structure identities and lock ambiguous positions. The software cannot identify an invisible layer from grayscale. No new tissue labels or clinical inferences are made.

### An explicit test for a second transition

Start at the sealed endpoint of 12. Repeat its native reading in the original normal frame. Require a preliminary pair of usable views before adding the more expensive fit. Combine the centre pixels and disjoint flanks of the first pass for the new fit. Flanks checked the initial regression separately and now participate in the refit. They do not provide independent validation. Use weighted-centred intensities in noise units and the transverse weights of 12. Fit an affine plane plus its first uniform-slab step at d₀ with design X = [1, s, t, h(r−d₀)]. Let W denote the diagonal weights, A the step coefficient and e the residual. For shifted step templates at δ = ±0.8, ±1.2 and ±1.6 mm, compute

`Cδ = [I − X (Xᵀ W X + 10⁻⁹ I)⁻¹ Xᵀ W] h(r−d₀−δ)`

`Z = max(0, maxδ −sign(A) ⟨e, Cδ⟩W / ‖Cδ‖W)`.

Only the component of each template left after fitting the current edge contributes to the check. The opposing sign selects a reversal. A usable score ≥ 3.5 in any acquisition blocks the vertex. Z is a screening statistic with six correlated templates, adaptive centring and estimated noise. Its threshold has no calibrated Gaussian tail probability. The original two-transition veto remains active. A residual test limited to the inner patch missed most wrong assignments on additional pilots. Extending the test to the flanks improved rejection.

### Robust position and scale

Write h(x) for the integrated step of 12, x = r−d, z± = (x±a)/b. Use the exact uniform-slab derivatives

`∂h/∂d = [Φ(z−) − Φ(z+)]/(2a)`

`∂h/∂log b = b [φ(z+) − φ(z−)]/(2a)`.

At negligible a, use −φ(x/b)/b and −(x/b) φ(x/b). Fit the columns [1,s,t,h,∂h/∂d,∂h/∂log b] with diagonal penalties [0,1.5,0,0,0.08,0.28] and a 10⁻⁹ numerical floor. Divide derivative coefficients by signed amplitude with a magnitude floor of one. Apply two bounded updates, each at most 0.22 mm in position and 0.44 in log width. Restrict width to [0.65, 2.35] times its original in-plane estimate. After each update, attenuate the weight of residual eᵢ by the factor (1+(eᵢ/2.5)²)⁻¹ᐟ². A third linearization estimates uncertainty.

For the penalized inverse map K from intensities to linearized coefficients, let lᵢ = (XK)ᵢᵢ and uᵢ be the position row of K divided by amplitude. The variance proxy is

`V = max(Σ uᵢ², Σ [uᵢ eᵢ / max(0.12, 1−lᵢ)]²) + (remaining position update)²`.

The second term inside the maximum is a leverage-corrected sandwich estimate. The noise floor protects against small residuals. Robust weights, regularization and correlated pixels make this a local sensitivity measure. Do not interpret it as a confidence interval. Reject unstable or sign-flipped fits. The selected rule uses the shrink filter of 12 and the combination dᵥ = 0.30 d̄ᵥ + 0.70 d′ᵥ. The first estimate averages the two slice profiles and the second uses the robust fit. Require their difference to be at most 0.36 mm. Let

`Uᵥ = max(Vᵥ, maxⱼ sᵥⱼ²) + 0.21(d′ᵥ−d̄ᵥ)² + (dᵥ₁−dᵥ₂)²/4`.

Divide the earlier view weight by 1 + Uᵥ/0.04. Require at least two accepted acquisitions with maximum range 0.60 mm. Estimate their weighted mean μ and define σ² as the weighted mean of Uᵥ + (dᵥ−μ)². These correlated readings cast one vote per acquisition.

### Spatial competition

A direct veto or vetoes at two neighbours keep the point fixed. Let f be the combined binary flag across views and D the degrees of the unweighted adjacency A. Four iterations of f ← 0.20 f + 0.80 D⁻¹ A f identify isolated islands surrounded by ambiguous readings. Veto final values ≥ 0.12. The veto can only remove permission. It can propagate across fixed vertices. Require two agreeing neighbours and connected support of at least ten vertices. Let m be the average of supported neighbours weighted by inverse squared edge length, confidence and normal agreement, with a self term of 0.1 times confidence. Set c = 0.35 μ + 0.65 m and

`g = sign(μ) clip(min(sign(μ)c, |μ|) − 0.45 σ, 0, 0.14)`.

The neighbourhood can attenuate a request but cannot reverse it or push it past the site's estimate. Enforce the origin limit and projected quadratic solve of 12, then verify both the pre-export step and actual exported motion against their permitted intervals. No agent finishing pass is used.

### Selection and held-out results

[Development](companion-results/development.csv) · [Rule selection](companion-results/development.json) · [Validation](companion-results/validation.csv) · [Statistics](companion-results/validation.json) · [Paired profiles](companion-results/stress.json)

Pilot seeds 5121–5123 showed small supported islands near ambiguous transitions. The graph veto was added before development. Freeze the complete solver and generator sources. Rebuild the 12 parent on each synthetic case. Nine rules compete on seeds 5311–5314, all 17 prior signals and 11 negative controls. Require zero motion on controls, improved contour, area, reverse and tail means over 12 and H₁₂ at most 72% of the H₁₂ from repeating 12. This development constraint deliberately prioritizes limiting local regressions. Among seven eligible rules, smooth minimized 0.65 plane + 0.35 area + 0.20 reverse + 0.20 tail + 0.12 H₁₂.

Hold out seeds 5551–5562 and a [new curved shape](offset_scenes.py) with a smooth crest and an opposing recess. Its two signal conditions use blurred edges, nonlinear intensity bias and an optional competing layer over part of the surface. The extra control omits the shape. The 228 synthetic signal comparisons share 12 independent seed blocks. None of the 144 negative controls moved under 13. These are synthetic model steps before multi-part assembly. Compare the 12 endpoint, another full pass of 12, the 13 refit without the extra opposing-edge and diffusion vetoes, and all of 13. Both 13 variants retain the original double-edge check.

| Error, synthetic mm | 12 | Repeat 12 | 13 without extra vetoes | 13 | Relative reduction and marginal 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Plane contour | 0.267728 | 0.264215 | 0.264600 | 0.264693 | 1.13% (1.05–1.22%) |
| Area mean | 0.277912 | 0.274442 | 0.274870 | 0.274976 | 1.06% (0.98–1.13%) |
| Reverse mean | 0.240718 | 0.237094 | 0.237457 | 0.237588 | 1.30% (1.20–1.41%) |
| Worst 5% error | 1.003827 | 1.001834 | 1.001961 | 1.001938 | 0.19% (0.15–0.23%) |
| Local increase H₁₂ | 0 | 0.008660 | 0.005934 | 0.005330 | 38.45% (35.46–41.10%) vs Repeat 12 |
| Penalized truth to section | 0.533100 | 0.524752 | 0.525201 | 0.525349 | 1.45% (0.71–2.82%) |

Reductions compare 13 against 12 except H₁₂, defined as the largest positive absolute-error increases relative to 12 averaged over exactly 5% of the original area, counting improvements as zero. Its nonzero baseline is Repeat 12. A further pass of 12 yielded slightly smaller overall errors. The new model reduced local increases relative to that repeat in 120 cases, tied in 100 and worsened in eight. This comparison is secondary. The primary plane error improved for 123 signal pairs, tied in 104 and worsened in one mirrored competitor. For that condition the mean plane error rose 0.0032% with 13 and 0.1707% with its additional vetoes disabled. On the rounded crest, those vetoes reduced the mean gain from 3.80% to 3.08%.

As in 12, the first three outcomes were primary. Acceptance required positive lower limits and adjusted p below 0.05 on each, positive mean reductions for tail and H₁₂, and no new motion on controls. All three primary outcomes improved in every seed mean, with synchronized max-statistic p = 2/4096 each. This relies on independent seeds and joint sign symmetry under the null. Marginal 95% percentile intervals use 20,000 whole-pair bootstrap draws and condition on this fixed case mix.

The [additional reverse section score](section_target.py) is exploratory. Extract the analytic zero contour by linear interpolation on a triangulated grid with spacing up to 0.25 mm in each original plane. Integrate distances to the nearest predicted segment by two-point Gauss quadrature and weight by true arc length within view, then equally across views. Charge the full field-of-view diagonal when an entire predicted section is missing. This penalty can dominate the mean. Grazing contacts can escape the grid. Only the forward direction checks extra contours on planes without truth.

### Where a thin band defeats both readers

The [site experiment](companion_stress.py) first reproduces the sites of 5031, including the four previously accepted wrong estimates at ±1 mm. Reader 13 abstained on all four. Separately, three fresh seeds 6401–6403 give 1,536 paired sites per condition with known noise and opposite view polarities. On the 1,460 blurred sites accepted by both, the mean absolute localization error fell 14.85%. On clean sites the reduction was 4.84%. At three times noise only 264 sites were accepted by both. On the combined ±1 mm competitor trials, wrong acceptances above 0.5 mm fell from 11 to one. At ±0.6 mm they fell from 1,672 to 519 out of 3,072. **Every remaining acceptance at that spacing was wrong by more than 0.5 mm.** These errors concern candidate positions before graph vetoes and motion caps. The extra veto primarily increases abstention in this test. Neither method reliably identifies the intended member of an unresolved pair.

### Reproduce and compare registered planes

The trial used four workers on Apple M1 arm64, Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1 and VTK 9.7.3. The report renders the checked tables under companion-results. Use a fresh COMPANION directory and the prior MARGIN parent. Keep the fixed GOLD 03 and the original fit and review split. The review planes have been used before, so this is a retrospective comparison. The source, prior experiment and scene remain separate.

```sh
export TRASLUZ_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1
"$P" "$E/compare_companion.py" out/companion-repeat
"$P" "$E/companion_stress.py" smooth > out/companion-repeat/stress.json
"$P" "$E/companion_report.py"
"$P" "$E/continue_companion.py" "$MANIFEST" "$VOLUMES" "$BASE" "$OUT" "$NEXT" "$FINAL" "$DEST" "$JOINT" "$PATCH" "$MARGIN" "$E/companion-results" "$COMPANION"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$COMPANION" "$GOLD" --baseline-audit "$MARGIN/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$COMPANION"
bash "$E/scene.sh" "$COMPANION"
"$P" "$E/publish_shell.py" seal "$COMPANION"
```

Use **Leer margen** to inspect a changed contour. **Cruzar series** projects one anchor in the common rigid frame onto each available, physically covering slice. Clicking another thumbnail keeps the original anchor. The crosshair is the projection on that slice's central plane. Slice thickness, registration error and contrast can all affect apparent alignment. The viewer does not interpolate across gaps. On fit series, **Revisar veto** samples directly vetoed vertices, giving priority to opposing-transition evidence. Its examples are selected for inspection and do not estimate the frequency of competing transitions. **Bordes en competencia** includes the additional spatial vetoes. Only the final change map reflects the movement exported to Blender.

## When two transitions resemble one (14)

[Explore the paired trial](twin-results/estadisticas.html) · [Profile fit](twin_fit.py) · [Decision](twin.py) · [Synthetic trial](compare_twin.py) · [Site challenge](twin_stress.py)

### What the acquisition can show

A sharp change in intensity can be the combined response of more than one interface. In a specimen study, [Bae et al.](https://pubmed.ncbi.nlm.nih.gov/23192776/) found different sources of signal at the disk–bone junction with conventional and ultrashort echo imaging. [Fields et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC4314292/) describe orientation dependence and the possibility of partial volume even with very short echoes. A second transition can also come from [ringing around a real edge](https://www.ajnr.org/content/ajnr/10/1/19.full.pdf#page=7). These observations motivate tests of ambiguity. They do not supply the model's grid, thresholds or tissue labels.

The [ACR lumbar MRI criteria](https://accreditationsupport.acr.org/support/solutions/articles/11000061020-mri-exam-specific-parameters-spine-module) distinguish sagittal and axial coverage, slice thickness and gap. The solver compares actual samples in the coordinate system of each acquisition and leaves gaps unsampled. An acquisition can have the opposite contrast to another. A stronger competing fit in two acquisitions can stop a proposed correction. It cannot add a layer or identify which interface is anatomical. Agreement may reflect correlated blur, motion or registration error.

### Project out the background and amplitude

At points passing the local checks in 13, take original pixels from the central strip and two flanks. Let `s,t` be coordinates along and across the projected reference normal, `r` the curvature-corrected normal coordinate relative to the previous width fit, and `y` intensity in units of the estimated noise. Give each pixel weight `exp(−t²/(2 × 1.20²))`. In each candidate let `X = [1,s,t]`, `W` be the diagonal weights and `h` a step template. Minimize

`E(h) = min_{β,A} ‖W¹ᐟ²(y − Xβ − Ah)‖² + 12 β_s²`.

The template `H_p` is the Gaussian CDF at `(r − p)/b` averaged through the projected slice thickness. For one step use `h = H_p`. For a pair use `h = H_p − ρ H_q`. A single signed amplitude permits either polarity. The specified ratio `0.34 ≤ ρ ≤ 0.84` makes the step at `p` the stronger one.

Using [variable projection](https://doi.org/10.1088/0266-5611/19/2/201), define `R = W − WX(XᵀWX + diag(0,12,0))⁺XᵀW` and `⟨u,v⟩ = uᵀRv`. Set `P = ⟨y,H_p⟩`, `Q = ⟨y,H_q⟩`, `a = ⟨H_p,H_p⟩`, `c = ⟨H_p,H_q⟩` and `b₂ = ⟨H_q,H_q⟩`. After fitting amplitude, the reduction from the affine background is

`F(ρ) = (P − ρQ)² / (a − 2ρc + ρ²b₂)`.

For a nondegenerate template the maximum occurs at an endpoint or at `ρ* = (Pc − Qa)/(Pb₂ − Qc)` if admissible. The other stationary possibility has zero gain. Check both endpoints, skip near-zero template norms and use the fitted single-step baseline for comparison. [Independent tests](test_twin_fit.py) solve the augmented least-squares problems directly.

The grid uses 0.05 mm bins for `r` and 0.1 mm bins for nominal blur and projected half-thickness. Positions are 0.15 mm apart. The single step searches ±0.60 mm at 0.70, 1, 1.30, 1.65 and 2.10 times nominal blur. Pairs use the first three scales with separation 0.45–0.90 mm, `|p| ≤ 1.05`, `0.45 ≤ |q| ≤ 1.95` and `|p+q| ≤ 2.7`. Grid increments describe computation. They establish no spatial resolution.

For each order along the normal, use `G = (E_single − E_pair) / max(1, E_single / max(1, Σw − 5))`. Withhold the point when two distinct views have positive gains for the same order and the largest such sum reaches 6. The two views need not resolve the same gap. These are empirical scores. Searching many correlated templates precludes a simple chi-square interpretation.

### How a point can move

1. Keep the 13 pooled location `μ`. Normalize the profile weights `exp((E_min − E_p,b)/(2 scale))` over the single-step grid. For each view the new variance proxy is the larger of the old one and `Var_grid(p) + (mean_grid(position) − location_13)²`. Average this plus squared disagreement with `μ` using the original vote weights to obtain `σ²`. This prevents reuse of pixels from buying spurious precision.
2. Keep eligible connected groups of eight or more vertices. Start with `c = μ`. Each of three Jacobi steps uses `c_i ← 0.26 μ_i + 0.74 Σ_j w_ij c_j / Σ_j w_ij` with fallback `μ_i` for zero mass. Multiply the graph weight and neighbour confidence by `clip((n_i·n_j − 0.8)/0.2,0,1) / (1 + (μ_i − μ_j)²/(0.18² + σ_i² + σ_j²))`. A locked point contributes no mass.
3. Bound a signed request by `clip(min(sign(μ)c, |μ|) − 0.55 σ, 0, 0.14)` mm. Keep the previous obstacle solve, total 0.80 mm displacement bound, path and contact checks. The two-view test only vetoes. Additional shrinkage and the spatial solver can affect other points.

### Synthetic results and tradeoffs

Four development seeds 6831–6834 selected `detail` among seven rules. Eligible rules needed zero changes on controls, lower mean errors on three primary measures and the worst 5% of surface area, and at most 80% of the repeated pass's mean local increase. The objective weights those four errors and local increase by 0.65, 0.35, 0.20, 0.20 and 0.12. Freeze the choice before scoring 7361–7372. Each confirmation seed has 21 signal conditions and 13 controls. The [new shape](thin_phantom.py) adds a curved ridge with a notch, a partially competing step and a matched background. The comparison uses a common 13 endpoint. The ablation disables only the new paired veto.

| Mean synthetic error in mm | Frozen 13 | Repeat 13 | Ablation | 14 | Reduction and marginal 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| On acquired contours | 0.265534 | 0.264080 | 0.264378 | 0.264379 | 0.435% [0.386, 0.486] |
| Surface to field | 0.274776 | 0.273351 | 0.273638 | 0.273641 | 0.413% [0.379, 0.452] |
| Truth to mesh | 0.240106 | 0.238573 | 0.238885 | 0.238888 | 0.508% [0.468, 0.551] |
| Worst 5% of surface | 0.983770 | 0.983006 | 0.983019 | 0.983037 | 0.075% [0.053, 0.099] |
| Worst 5% of positive increase | 0 | 0.003649 | 0.002098 | 0.001901 | 47.911% [44.704, 50.804] vs repeat |
| Truth to section with missing-plane penalty | 0.575395 | 0.569343 | 0.573830 | 0.573835 | 0.271% [0.225, 0.325] |

Each reduction compares with frozen 13 except the increase measure. For that measure, take the positive part of the change from 13 at each matched quadrature point, then average the largest values over exactly 5% of initial area including zeros. Repeat 13 had slightly lower average contour error than 14. Version 14 had smaller local increases, including a 9.41% reduction compared with the ablation. The veto alone gave essentially no gain on average contour error. Version 14 improved that error on 147 of 252 pairs against frozen 13, tied on 104 and worsened on one. Omitting the fuzzy condition in an exploratory sensitivity check reduces the mean gain from 0.435% to 0.186%. All 156 controls were stationary with 14.

The first three rows passed the preselected positive lower bounds and adjusted p < 0.05 checks against 13. All 12 seed means improved on each primary measure. The joint maximum test gives p = 2/4096 for each, assuming joint symmetry under each seed's null and independence across seeds. Intervals use 20,000 paired whole-seed bootstrap draws with fixed conditions. These simulations share shape families. The small changes are numerical effects on analytic shapes. The [SPIDER benchmark](https://www.nature.com/articles/s41597-024-03090-w) also assesses surface error in lumbar MRI. No SPIDER data or expert labels were used here.

### The unresolved pair

Count an accepted site as wrong if the pre-graph location misses the synthetic target by more than 0.5 mm. The old ±0.6 mm replay withheld all 519 previously accepted errors. Fresh seeds 7511–7513 gave 527 wrong acceptances out of 3,072 paired-edge sites with 13. Version 14 abstained on all 3,072. On 1,536 clean sites it retained 1,533. The [alternate simulator](site_challenge.py) varies tilt, blur, noise, polarity and gap. At gaps from 0.4 to 0.9 mm it reduced wrong acceptances from 148 to 11 out of 1,536. All 11 retained layer estimates were wrong. With a single edge plus damped ringing it kept 1,414 of 1,517 previously accepted locations. Rejecting useful evidence is a real cost.

A [post hoc ideal-observer check](twin_oracle.py) uses the simulator's matched blank to recover the noise-free layer signal. Fit the closest single step on a 0.03 mm grid within ±2.4 mm with a common location across views. Each view gets its own affine background, amplitude and width from 0.24 to 1.52 mm in 0.08 mm steps. Let `D² = Σ_v ‖mean_pair,v − mean_single,v‖² / noise_v²` over the sampled pixels. For two fixed, known alternatives and independent Gaussian noise, projection onto their whitened difference gives equal-variance normal scores separated by D standard deviations. A midpoint decision with equal prior odds has error `Φ(−D/2)` under fresh noise. This follows the [known-signal observer model](https://www.aapm.org/meetings/04AM/pdf/14-2256-12944.pdf). Selection on a previous noise draw, known truth and the finite grid limit interpretation. The 11 retained cases had median D = 4.61 against 6.08 for the 137 withheld, with overlapping ranges. This comparison cannot establish a fundamental resolution limit or predict clinical performance.

### Reproduce and inspect

The synthetic runs used Apple M1 arm64, Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1 and VTK 9.7.3. Use fresh cache and result directories. The page renders the archived synthetic tables in `twin-results`. The local build uses a separate output, the verified 13 parent and the same fixed GOLD 03 reference. Its audit is retrospective. Previous iterations have seen the review acquisitions.

```sh
export TRASLUZ_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1
"$P" "$E/twin_parent.py" out/twin-cache
"$P" "$E/compare_twin.py" out/twin-cache out/twin-repeat
"$P" "$E/twin_stress.py" detail --output out/twin-repeat/stress.json
"$P" "$E/twin_oracle.py" detail --output out/twin-repeat/oracle.json
"$P" "$E/twin_report.py"
"$P" "$E/continue_twin.py" "$MANIFEST" "$VOLUMES" "$BASE" "$OUT" "$NEXT" "$FINAL" "$DEST" "$JOINT" "$PATCH" "$MARGIN" "$COMPANION" "$E/twin-results" "$TWIN"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$TWIN" "$GOLD" --baseline-audit "$COMPANION/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$TWIN"
bash "$E/scene.sh" "$TWIN"
"$P" "$E/publish_shell.py" seal "$TWIN"
```

Use **Comparar 13 y 14** for the meshes and registered contours. **Revisar veto** prioritizes direct paired vetoes. In **Cruzar series**, the two contributing thumbnails carry the label **Par** when their planes are available. A veto marks an unchanged vertex. Other vertices on the same outline can still move.

## Interpolating between parallel and intersecting slices (15)

[Interactive synthetic comparisons](cross-results/estadisticas.html) · [Grayscale reconstruction](weave.py) · [Tangent chart](cross_read.py) · [Kriging](cross_gp.py) · [Mesh update](cross.py)

### Two estimates in the registered physical frame

The grayscale path models signal acquisition. The contour path predicts displacements on a surface. Both read the original pixels in the accepted fit series. Estimated grayscale never becomes an acquisition or a vote. A regular lattice with two inserted planes in each gap improves sampling density. Its pitch does not establish resolving power.

[Shape-based interpolation](https://pubmed.ncbi.nlm.nih.gov/18222748/) motivated working with distances when intensity varies. [Robust reconstruction from acquired slices](https://pubmed.ncbi.nlm.nih.gov/20529730/) and [MRI partial-volume experiments](https://pmc.ncbi.nlm.nih.gov/articles/PMC4644155/) motivated modelling the slice footprint and projecting estimates back onto the acquired planes. [Graf et al.](https://proceedings.mlr.press/v250/graf24a.html) document the challenges of matching axial and sagittal spine MRI, including gap, movement, blur and intensity differences. These papers motivate the experiments. The thresholds below are engineering choices.

### Grayscale inverse problem

Use the sagittal T2 fit stack as reference, retaining every acquired plane over an in-plane crop around the frozen surface with a 16 mm margin. The extra views are registered axial T2 fit stacks. Keep the registered T1 and review series out of this scalar estimate. Rescale the reference by its 0.25th and 99.8th percentiles. The NIfTI estimate restores the reference intensity units. The display clips normalized values to [0,1] and uses eight bits. The NIfTI and coverage mask share the same voxel-centre affine. Original acquisitions remain unchanged.

Let `x₀` linearly interpolate available reference planes in physical space. Exclude withheld planes before computing `x₀` and fitting the other views. With `x` the latent volume, the objective is

`½ ‖A₀x − y₀‖² + Σᵥ cᵥ Σᵢ H₀.₁₀₅((Aᵥx − yᵥ)ᵢ) + 0.025/2 ‖x − x₀‖² + Σₑ λₑ δₑ² (√(1 + (Δₑx/δₑ)²) − 1)`.

* `A₀` integrates linear basis functions over each box exposure. Drop exterior taps and renormalize end rows. Build `Aᵥ` from the two affines, midpoint samples through the other slice's thickness and trilinear basis weights. Use complete rays only. Apply the sparse transpose to move residuals back into the reference grid. There is no extrapolation beyond the first and last reference centres.
* Map each intersecting stack to the reference scale with a robust median and 5–95% range match. Use clipped correlation to reject or downweight poor matches. Along the line of intersection, project the reference derivative onto the other image. If a linearized shift has magnitude at least 0.65 mm and explains at least 7.5% of squared residual energy, omit the stack. This tests one component of translation and cannot correct arbitrary misregistration.
* `H` is the Huber loss. For pitch `p` in mm set `δ = 0.065p` and `λ = 0.095/p²` across slices or `0.035/p²` in plane. Large differences receive less smoothing. Twelve updates use a positive diagonal bound from normalized row sums and twice the local edge conductances. Limit the normalized estimate to [−0.08,1.08]. The coverage mask shows where an accepted intersecting ray contributes directly. Regularization can also affect neighbouring voxels.

The [dense trial](weave_trial.py) generated independent continuous fields and integrated the truth over each exposure using 12 midpoint samples. Each of 12 test seeds 8481–8492 ran smooth, notch, internal bands, noise, gain and displacement conditions. For the hidden test the primary middle slice was replaced by NaNs and omitted from the operator. A separate run with all slices supplied tested the intermediate locations. Mean absolute errors use normalized grayscale units.

| Synthetic target | Linear | Parallel inverse model | With intersecting stack | Reduction vs linear, 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Newly inserted pixels | 0.03445 | 0.02996 | 0.02746 | 20.29% [19.88, 20.65] |
| Inserted pixels with truth gradient ≥ 0.12 | 0.10811 | 0.09295 | 0.06725 | 37.79% [37.46, 38.11] |
| Omitted plane, clean slab mean | 0.04468 | 0.03707 | 0.03275 | 26.71% [25.76, 27.85] |

The full estimator improved the edge error by 27.65% against the parallel inverse model. Under high noise the parallel model achieved lower average inserted and hidden errors. A shifted acquisition hurt withheld predictions in development, which motivated the translation check before the held-out run. The simulation has a simpler noise model, field and slice profile than a scanner.

### Interpolating boundary positions

For reference position `P` and unit normal `n`, a plane with unit slice axis `a` and signed distance `d` intersects the tangent plane closest to `P` at

`P + t` where `t = d (a − (a·n)n) / (1 − (a·n)²)`.

Use the nearest, preceding and following acquired planes in each stack. Reject grazing footprints, distant tangent projections and incomplete samples. Fit both exposure profiles and an adaptive-width step in the native plane, retaining contrast sign. Correct the observed shift by `κ ‖t‖²/2` with the local curvature from the original mesh. Increase its variance with distance and curvature. A coherent mismatch against at least 20 valid primary brackets can screen out a stack. Sign changes within one stack break correspondence in the mesh calculation. Opposite contrast polarities across stacks are permitted.

Predict the displacement at the origin of the local chart from observations `yᵢ` at tangent coordinates `xᵢ`. For `r = √3 ‖h‖ / 4` use the Matérn 3/2 variogram `γ(h) = 0.35²[1 − (1+r)exp(−r)]`. Include a common registration term for readings from one stack. The covariance of prediction errors is

`Eᵢⱼ = γ(xᵢ) + γ(xⱼ) − γ(xᵢ−xⱼ) + 0.10² I[stackᵢ = stackⱼ] + I[i=j](sᵢ² + bᵢ)`.

Here `bᵢ` is the positive part of the upper median excess squared pairwise contrast beyond 2.5 model standard deviations, with the self-contrast included. Fit `w = E⁻¹1/(1ᵀE⁻¹1)` by linear solves. Prune negative weights and refit to keep the estimate inside the observed range. This is an approximation to constrained ordinary kriging. The estimate is `μ = wᵀy` and model SD is `√(wᵀEw)`, conditional on data selection and estimated variances.

The [hidden-edge trial](cross_hidden.py) erased the entire first stack's centre plane. It used 128 sites per condition for seeds 8381–8392. On the 6,177 of 7,680 signal sites accepted by all methods, mean absolute position error was 0.23361 mm with bracketing alone, 0.13519 with the perpendicular and oblique stacks, and 0.10160 with the combined estimator. No method accepted a blank or noise-only site. On their own accepted sets the combined method had 447 errors above 0.5 mm versus 380 for the intersecting views alone. All 447 occurred at creases. A weighted average can round away a sharp change.

The [exploratory interval experiment](cross_calibration.py) kept all accepted positions unchanged. Increase the scale to `√(SD² + Δ²)` where `Δ` compares bracketing and intersecting predictions. Use 0.75 mm for the disagreement if either was unavailable. Choose the maximum across the 12 earlier seeds of the worst condition's empirical 90th percentile of absolute error divided by scale, giving 1.526. On new seeds 8751–8762, crease coverage increased from 2.92% to 94.29% while the mean half-width increased from 0.205 to 0.834 mm. Every test seed met the 90% target in each nonempty condition. The scale choice was informed by the earlier failures, so the fixed-rule exchangeability argument in the code is illustrative. These bands are a simulation diagnostic only.

### What reaches Blender

Start from sealed 14 and recompute its local admissible interval on the original fit acquisitions. For each eligible site select a primary stack preferring a bracket and remove its central estimate from the auxiliary predictor. This is a conditional check because the original evidence determines eligibility. It differs from the fully erased synthetic plane. Require a neighbour of the primary, two represented stacks, SD below 0.36 mm and either a full bracket or a transverse view with absolute axis cosine below 0.65. The selected `relay` rule blends a fallback of 82% of the local allowance with the projected kriging limit `clip(sign(goal) μ − 0.40 SD, 0, |goal|)`. Use 75% prediction weight with a bracket and transverse view, 60% with partial support. Otherwise use the fallback. The auxiliary estimate can only reduce a signed permission from 14. Recheck protected coordinates, the obstacle solve, face orientations and contacts before display.

[Mesh confirmation](cross-results/validation.json) used 12 seeds 8131–8142 with 21 signal conditions and 13 controls each. The four development seeds 7831–7834 selected one of six rules using the version 14 objective and eligibility thresholds against the updated baselines. Against frozen 14, contour, forward surface and reverse surface errors decreased by 0.221%, 0.217% and 0.255%. Adjusted p = 2/4096 for each under joint sign symmetry. No control moved. Repeating 14 had 0.046% lower average contour error relative to its own mean. Version 15 reduced mean positive worsening over the worst 5% of area by 40.50% against that repeat and 25.38% against the fallback alone. The extra mean contour gain over fallback was 0.0021% with interval [−0.0010, 0.0053]%. A mean gain attributable to context alone remains uncertain.

Intervals for mesh and grayscale comparisons resample whole paired seeds 20,000 times after averaging the fixed condition mix within seed. They capture variation under the simulators. The original registered-image audit and GOLD 03 comparison remain retrospective, with earlier versions having seen the review acquisitions. None of these tests establishes accuracy on an individual scan.

### Reproduce and review

The trials used Apple M1 arm64, Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1 and VTK 9.7.3. Run from the repository root with the variables defined above and fresh output directories. The checked report uses the archived `cross-results` tables. Finish the synthetic parent cache before scoring it. For the private experiment, keep `TWIN`, `CROSS` and `weave-15` as sibling directories. The comparison links the separate grayscale viewer only for matching input receipts.

```sh
export TRASLUZ_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1
"$P" "$E/cross_parent.py" out/cross-cache
"$P" "$E/compare_cross.py" out/cross-cache out/cross-repeat
"$P" "$E/weave_trial.py" out/cross-repeat/weave.json
"$P" "$E/cross_hidden.py" out/cross-repeat/hidden.json
"$P" "$E/cross_calibration.py" out/cross-repeat/calibration.json
"$P" "$E/cross_report.py"
"$P" "$E/weave_build.py" "$MANIFEST" "$VOLUMES" "$BASE" "$TWIN" "$(dirname "$CROSS")/weave-15"
"$P" "$E/continue_cross.py" "$MANIFEST" "$VOLUMES" "$BASE" "$OUT" "$NEXT" "$FINAL" "$DEST" "$JOINT" "$PATCH" "$MARGIN" "$COMPANION" "$TWIN" "$E/cross-results" "$CROSS"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$CROSS" "$GOLD" --baseline-audit "$TWIN/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$CROSS"
bash "$E/scene.sh" "$CROSS"
"$P" "$E/publish_shell.py" seal "$CROSS"
```

Use **Explorar interpolación** to compare acquired planes and both estimates with synchronized axes. **Marcar cobertura ortogonal** indicates intersecting rays. In 3D, **Apoyo entre cortes** shows the contextual inputs that qualified for the refinement. **Mapa de cambios 3D** shows the resulting motion.

## Fusion 16 · conservative contours and noise-adaptive reconstruction

[Interactive synthetic comparisons](fusion-results/estadisticas.html) · [Reusable pass](fusion_recipe.py) · [Grayscale solver](fusion_volume.py) · [Hidden-slice test](fusion_holdout.py) · [Verification](compare_fusion.py)

Fusion is a deterministic lab recipe for the registered series and the verified version 15 chain. The mesh inherits the initial learned segmentation, label identities and connectivity. It cannot add an absent structure. There is no generative completion, manual sculpt or external service in this pass. The same native profiles drive both the experiment and the local replay. The separate grayscale branch supplies **no** contour votes. This distinction matters when a sharper display contains a plausible but unsupported transition.

[Graf et al.](https://proceedings.mlr.press/v250/graf24a.html) describe the acquisition differences that complicate matching axial and sagittal spine MRI. The [partial-volume experiments](https://pmc.ncbi.nlm.nih.gov/articles/PMC4644155/) motivated explicit thickness integration. [Bilateral mesh denoising](https://www.sci.utah.edu/~shachar/Publications/bmd03.pdf) and [bilateral normal filtering](https://pubmed.ncbi.nlm.nih.gov/21173457/) motivated rejecting neighbors across sharp normal changes. The equations, coefficients and tests below are specific to this experiment.

### Three coupled sources of evidence

1. **Native transitions.** Re-read the original pixels at the current surface with the footprint, variable-width and competing-transition fits from 12–14. Keep inherited locks, neighborhood and connected-support tests and the veto for an opposing pair supported by distinct acquisitions. Recompute the final amplitude from the surviving support. A vertex can therefore pass the new amplitude test even where 14's amplitude would have been too small. Its displacement must agree with the measured direction and cannot exceed the measured magnitude.
2. **Nearby sections.** On sites eligible for 15's slice reader, screen displaced stacks, drop inconsistent polarity within a stack, then omit the chosen central observation. Use the two sides of the reference stack and intersecting planes when available. Compare version 15's kriging with [Bayesian model averaging](fusion_sites.py). For a tangent-plane design X, covariance C and response y, set G = Xᵀ C⁻¹ X + diag(0,1,…,1) and b = Xᵀ C⁻¹ y. Add one shared 0.04² mm² covariance term per acquisition and invert each block with a rank-one update. The intercept is unpenalized. For a plane and a footprint-averaged quadratic, the relative log evidence is ½(bᵀ G⁻¹ b − log det G). Mix intercepts by the logistic difference, cap the curvature correction, and include disagreement and residual spread in the scale. The footprint is empirical. Only disagreement can reduce a proposed update. Omitting the central observation in this calculation leaves the direct reader intact. The separate missing-plane experiment actually erases pixels.
3. **Nearby surface points.** For each supported vertex, [fit a quadratic](fusion_geometry.py) to the displaced neighbors in its tangent plane, excluding the vertex itself. Travel at most three graph edges through supported points, with adjacent normal dot products above 0.83. Weight by confidence, distance and normal agreement, solve a ridge system, then reweight residuals by 1/(1 + (r/0.15)²). Require effective sample size (Σw)²/Σw² ≥ 6 and bounded intercept leverage. Reject inadequate fits. This check never replaces a missing direct vote.

For the selected [sharp rule](fusion.py), let y be the pooled direct displacement, h the leave-one-out height with a bounded curvature correction, V the within- and between-reader variance, r the local RMS residual and L the intercept leverage. Let D be the larger excess disagreement with either eligible slice prediction, zero without eligible context.

```text
c = 0.84 h + 0.16 y
s² = 0.033² + 0.54² V + 0.21 (h − y)² + r² (L + 0.18) + 0.25 D²
a = min(|y|, |c|, 0.14, 3 max(0, sign(y)c − 1.85 s))
```

The interval from zero to sign(y)a is clipped to the remaining cumulative budget. Requests at or below 0.004 mm stay fixed. Constrain the graph solve and recheck the complete path, the 0.8 mm total cap, contacts, locks and quantized geometry. These settings bound the algorithm’s movements. They say nothing about uncertainty on an individual scan. The offline reviewer rebuilds both slice predictions and the geometric coefficients from archived evidence and rejects mismatches.

### Estimating intensity

Retain the physical grid, box exposures, trilinear ray operators, complete-ray check, contrast support and translation screen from 15. Refine admitted views by six robust inverse affine fits. Estimate noise σ from the median absolute in-plane second difference of retained slices, divided by 0.67449√6 and clipped to [0.005,0.10]. Use the notation from version 15 with a new prior

```text
E(x) = ½ ‖A₀x − y₀‖² + Σᵥ cᵥ Σᵢ H₀.₁₀₅((Aᵥx − yᵥ)ᵢ)
     + 0.005/2 ‖x − x₀‖² + ¾ σ^(4/3) Σᵢ qᵢ^(1/3).
```

Here qᵢ is 0.01² plus half the sum of squared forward and backward slopes in physical space. Triple the depth term if all intersecting views are unavailable. The gradient penalty is nonconvex. Each iteration uses a tangent upper bound in q and diagonal curvature bounds. The 12 extrapolated steps are a heuristic with no global optimality guarantee. The output samples the depth direction three times as densely. No acquisition gains physical resolution. The offline viewer compares the two versions recomputed on the same crop, with a linear baseline available in the center panel.

### What changed in controlled comparisons

The experiments below used Apple M1 arm64, Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1 and VTK 9.7.3. These are simulator results. A 95% interval resamples the **paired seeds** 20,000 times with equal weight per condition within seed. Individual pixels and vertices are correlated.

| Held-out target | Earlier mean | Fusion mean | Relative reduction and 95% paired interval |
| --- | ---: | ---: | ---: |
| Inserted grayscale planes | 0.027385 | 0.007876 | 71.24% [70.79%, 71.63%] |
| Grayscale on fixed edge mask | 0.066765 | 0.037538 | 43.78% [43.11%, 44.46%] |
| Hidden slab average | 0.032314 | 0.017361 | 46.27% [44.97%, 47.55%] |
| Predicted contour field error | 0.247521 | 0.247062 | 0.185% [0.171%, 0.198%] |
| Surface field error | 0.259684 | 0.259212 | 0.182% [0.167%, 0.195%] |
| True surface to mesh | 0.226091 | 0.225653 | 0.194% [0.174%, 0.214%] |

[Grayscale](fusion-results/volume.json) uses 12 seeds 9451–9462 with six conditions, normalized intensity and Weave as reference. Mean error fell in every condition for all three measures. [Hidden boundaries](fusion-results/sites.json) use 12 different seeds, 9551–9562. The same 7,533 of 7,680 signal sites were accepted by both kriging and Fusion. Pooled mean absolute offset error fell from 0.11871 to 0.06578 mm. Errors over 0.5 mm fell from 442 to 101. All remaining large errors were on creases. Neither reader accepted an empty control.

The [separate uncertainty experiment](fusion-results/calibration.json) used 12 calibration seeds 9651–9662 and 12 test seeds 9751–9762. The score uses the worst within-condition 90th percentile of absolute error divided by a scale combining raw spread, parallel versus transverse disagreement and disagreement with kriging. Use the maximum calibration score as multiplier. Under exchangeability the probability that one new seed exceeds that maximum is at most 1/13, marginal over the calibration and new seed. On creases, coverage rose from 78.35% to 92.78% while mean half-width increased from 0.479 to 0.530 mm. **Only 9 of 12 test seeds** reached 90% coverage in every condition. The display reports both results. The multiplier never grants mesh motion.

[Mesh development](fusion-results/development.json) evaluated 11 candidate rules and three references on four development seeds. The largest mean improvement came at the cost of more local worsening. Require no control motion, improvement over frozen 15 in the three primary errors and worst-area error, and at least 10% less mean local worsening than a repeat of 15. Rank survivors by the weighted error sum in [the selector](compare_fusion.py). Lock the rule before [confirmation](fusion-results/validation.json). The confirmation seeds 9161–9172 add a new quartic saddle, a shifted oblique view of it and a matched empty control. There were 276 signal cases and 168 empty controls. All controls stayed still. Field errors approximate mm near the zero set, while the reverse distance uses mm. Adjusted sign-flip p = 0.000488 for each of the three primary comparisons with frozen 15, assuming joint sign symmetry across independent seeds.

**Tradeoff.** Local worsening is the mean positive increase over the worst 5% of surface area. It fell 7.90% relative to repeating 15, below the 10% development margin. It fell 70.35% relative to removing the height fit while retaining eligibility. The latter comparison showed almost identical average contour error and slightly better reverse distance without the height fit. An extra pass of 14 also won on reverse distance and worst-area error. No method wins every outcome.

### Reproduce and inspect

Use the shell variables and thread limits from 15. Use fresh paths for a replay. The report and local pipeline verify the archived results in `fusion-results`. Keep all local outputs in ignored lab storage, with the previous run and the new directories as siblings.

```sh
"$P" "$E/fusion_parent.py" out/fusion-cache
"$P" "$E/compare_fusion.py" out/fusion-cache out/fusion-trial
"$P" "$E/fusion_bench.py" out/fusion-images
"$P" "$E/fusion_calibration.py" out/fusion-images/calibration.json
"$P" "$E/fusion_report.py"
"$P" "$E/fusion_build.py" "$MANIFEST" "$VOLUMES" "$BASE" "$CROSS" "$(dirname "$FUSION")/fusion-16"
"$P" "$E/fusion_holdout.py" "$MANIFEST" "$VOLUMES" "$BASE" "$CROSS" "$(dirname "$FUSION")/probe-16"
"$P" "$E/continue_fusion.py" "$MANIFEST" "$VOLUMES" "$BASE" "$OUT" "$NEXT" "$FINAL" "$DEST" "$JOINT" "$PATCH" "$MARGIN" "$COMPANION" "$TWIN" "$CROSS" "$E/fusion-results" "$FUSION"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$FUSION" "$GOLD" --baseline-audit "$CROSS/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$FUSION"
bash "$E/scene.sh" "$FUSION"
"$P" "$E/publish_shell.py" seal "$FUSION"
```

**Apoyo del ajuste** distinguishes missing support, insufficient geometry, proposals below threshold and eligible updates. Use **Mapa de cambios 3D** to see final movement. **Explorar interpolación** links to the separate image comparison after matching the acquisition and parent receipts. The local masked test removes every third interior slice before normalization and fitting. It compares all methods to acquired slab intensities, including a common mask at the 90th percentile of smoothed in-plane gradient magnitude per slice. Registration and the region come from prior processing of the full study. This test and the original-image audit against the fixed GOLD 03 edition are retrospective. Neither validates anatomical accuracy.

## Combining evidence when the geometric proposal is absent (17 and 18)

[Final comparisons](fusion-results/estadisticas.html#consensus) · [Version 18 update](consensus.py) · [Version 18 trial](consensus-results/comparison.json) · [Local runner](continue_hybrid.py)

The later passes are alternatives from the same frozen 15 input. Both use the Fusion 16 grayscale solver and leave it separate from the surface. Branching avoids accumulating repeated shifts. A version can be a useful synthetic challenger and still produce an identical mesh when every requested movement is vetoed. Keep an unchanged candidate as an experiment. Never manufacture a movement to satisfy a release check.

**Version 17** falls back to at most half a version 15 interval only in a connected region without a single eligible geometric fit. The [tile experiment](hybrid-results/comparison.json) added a lattice of protected vertices after preparing the same raw profiles. On 24 fresh saddle cases (seeds 9861–9872), about 0.017% of vertices qualified for this extra rule on average. It moves too rarely to resolve the general sparse-support problem. One estimable point can exclude an entire component.

**Version 18** retains every strong 16 interval. At each other point let r be the signed interval from repeating 15, z the geometric prediction, σg its scatter-based scale, and μ and σu the predicted offset and scale from averaging the two local slice models. Missing terms contribute zero. Use the worst standardized contradiction

```text
D = max(0, −sign(r) z / σg, −sign(r) μ / max(σu, 0.035))
σg² = 0.05² + V + scatter² (1 + leverage)
g = r / (16 (1 + D²))    if D < 1.3 and the repeat reader granted motion
g = 0                    otherwise
```

Version 18 solves the same constrained graph problem on the union of the strong and discounted intervals. The factor 1/16 is an engineering limit. It does not express posterior confidence. The [rejected pilot](consensus-pilot/rejected.json) used 1/4 on seeds 9961–9972 and on the earlier replay cases. On replay its local worsening rose to 0.000848 from 0.000770 for Repeat 15. This motivated reducing the factor. Reproduce that pilot in a separate copy by changing the factor in `consensus.py` to 0.25 and setting FRESH to `tuple(range(9961, 9973))` in `compare_consensus.py`.

| Version 18 test | Contour error reduction vs 15 | Surface error reduction vs 15 | Local worsening reduction vs Repeat 15 |
| --- | ---: | ---: | ---: |
| 252 reused signal cases | 0.187% [0.171%, 0.202%] | 0.184% [0.168%, 0.199%] | 4.25% [−2.81%, 10.30%] |
| 24 fresh oblique-strip cases | 0.137% [0.095%, 0.181%] | 0.125% [0.098%, 0.151%] | 1.51% [−64.57%, 37.64%] |

The intervals use the same paired-seed bootstrap and machine setup as 16. The 12 fresh seeds 10061–10072 each have a saddle, a displaced-view saddle and an empty control with the same oblique protected strips. All 12 fresh and 156 replay controls stayed fixed. The replay influenced the coefficient. Only the strip challenge remained fresh, and it covers one shape family. The observed difference in local worsening versus Repeat 15 remains uncertain. Local worsening increased 6.23% versus strict Fusion 16 on the fresh cases. Mean contour error fell only 0.004% relative to that strict pass. The main gains in this series are in intensity interpolation and missing-slice reading. A finer lattice and a validated file export cannot certify the location of an unseen boundary.

For a new run, use the version 15 parent, the 16 grayscale and hidden-plane steps above, and a new local output directory `FINAL18`. The earlier synthetic parent cache can be reused after hash verification. Omit `--consensus` and use `hybrid-results` for version 17. No agent or language model participates in a reconstruction.

```sh
"$P" "$E/compare_hybrid.py" out/fusion-cache out/hybrid-replay
"$P" "$E/compare_consensus.py" out/fusion-cache out/consensus-replay
"$P" "$E/fusion_report.py"
"$P" "$E/continue_hybrid.py" --consensus "$MANIFEST" "$VOLUMES" "$BASE" "$OUT" "$NEXT" "$FINAL" "$DEST" "$JOINT" "$PATCH" "$MARGIN" "$COMPANION" "$TWIN" "$CROSS" "$E/consensus-results" "$FINAL18"
"$P" "$E/assess.py" "$MANIFEST" "$VOLUMES" "$BASE" "$FINAL18" "$GOLD" --baseline-audit "$CROSS/audit.json"
"$P" "$E/publish_shell.py" build "$MANIFEST" "$VOLUMES" "$BASE" "$FINAL18"
bash "$E/scene.sh" "$FINAL18"
"$P" "$E/publish_shell.py" seal "$FINAL18"
```

In **Apoyo del ajuste**, green marks strong curved proposals and orange marks discounted local proposals. **Mapa de cambios 3D** shows the final displacement after the graph, contact and precision checks. The two maps can differ. **Cruzar series** links the same registered coordinates to native planes. Keep comparison and audit files offline.

## Ten experimental intensity models (19)

[Compare errors](ten-results/comparison.html) · [Explore planes](ten-results/explorer.html) · [Model API](ten_models.py) · [Follow-up blend](#can-one-estimate-retain-both-gains)

These experiments ask two separate questions. Can the model predict an acquired slice it never saw? Can it locate the boundary of a known synthetic object? The answers diverge. A method can improve the second score while making typical grayscale predictions worse. The synthetic objects make the location of a level set testable. They provide no anatomical labels or clinical validation. All experiments leave the mesh, label field and GOLD unchanged.

### What is held fixed

[Prepare the acquisition](ten_core.py) on the reference affine, preserving both end planes and inserting two planes in each gap. For normalized intensities, let A₀ integrate through retained reference slabs, y₀ be their observed intensities, and Aᵥ integrate along intersecting rays. Each admitted view has a contrast-adjusted target yᵥ and weight cᵥ. Apply the same complete-ray, polarity and alignment checks as Fusion 16. Spacing alone cannot account for [acquisition shifts between spine MRI orientations](https://proceedings.mlr.press/v250/graf24a.html).

```text
D(x) = ½ ‖A₀x − y₀‖² + Σᵥ cᵥ Σᵢ H₀.₁₀₅((Aᵥx − yᵥ)ᵢ)
H′δ(r) = clip(r, −δ, δ)
L = 1.00001 maxᵢ (A₀ᵀ1 + Σᵥ cᵥ Aᵥᵀ1)ᵢ
```

For a nonnegative row a summing to one, Jensen's inequality gives (aᵀu)² ≤ Σᵢ aᵢuᵢ². Summing over rays bounds the curvature of D by L, since the Huber derivative has Lipschitz constant one. This bounds the **data** step. It does not guarantee convergence of all ten finite algorithms. Write p for the frozen Fusion 16 estimate, σ for its retained-plane noise estimate and G for the discrete gradient. Every candidate starts at p. Linear interpolation of the nearest retained planes is the second baseline. Withheld intensities are removed before initialization and estimation.

### Ten different priors

The papers below motivate the operator families. The combinations, schedules and coefficients here are lab choices. They have no calibrated physical or probabilistic meaning.

[Spatial derivatives](ten_pde.py) use spacing in units of the median pitch, reflected or zero-flux boundaries, and an extra quadratic penalty on departure from p in low-contrast regions.

1. **[Second-order total generalized variation](https://pubmed.ncbi.nlm.nih.gov/21264937/)** fits a slope field w alongside x. Add λ Σ(‖Gx − w‖ + 2‖sym Gw‖F), with λ = L max(0.002, 0.18σ). Sixteen primal-dual updates allow ramps to persist.
2. **[Ambrosio–Tortorelli phase field](https://arpi.unipi.it/handle/11568/14155)** alternates 14 Jacobi sweeps of a continuous edge indicator v with image updates. Add 0.25L Σ[(v² + 0.005)‖Gx‖² + κ²((1 − v)² + 0.55²‖Gv‖²)], where κ = max(0.08, 1.5σ). Small v allows a jump.
3. **[Tensor diffusion](https://insight-journal.org/pdfs/953.pdf)** forms J by smoothing gradient outer products of a smoothed pilot. Set T = (I − J/(tr J + κ²))², κ = max(0.01, 0.30σ). Twelve steps penalize 0.065L Σ(Gx)ᵀT(Gx). At a single strong boundary, diffusion is weaker across the normal than along the tangent plane.

[Transform methods](ten_spectral.py) modify a correction to the pilot. Set e = ‖∇p‖² in grid units, w = 0.05 + 0.95e/(e + (0.06 + 3σ)²), z₀ = 0 and x = p + wz. Six times, apply the chosen operator to z − 0.6w∇D(x)/L. This limits unnecessary filtering in quiet regions.

4. **[Local low rank](https://pubmed.ncbi.nlm.nih.gov/38076916/)** unfolds shifted 4³ blocks into 4 × 16 matrices, centers their columns, and maps each singular value s to max(0, s − 0.65σ). Cycle through the three unfolding axes.
5. **[Starlet wavelets](https://www.cosmostat.org/wp-content/uploads/2014/12/chapter3d.pdf)** separate two undecimated cubic B-spline detail scales. Firm shrinkage zeros magnitudes below t and retains those above 4t, with t = 0.25σ times each scale's noise gain.
6. **[Fractional Laplacian](https://www.aimsciences.org/article/doi/10.3934/mcrf.2021048)** applies the cosine-domain multiplier 1/(1 + 4σλ³ᐟ²), λ = Σⱼ[2 sin(πkⱼ/(2nⱼ))/hⱼ]² for physical pitches h. Reflecting boundaries keep opposite faces separate.

[Statistical priors](ten_statistics.py) estimate populations or similarities once from p.

7. **[Empirical Bayes Gaussian mixture](https://jmlr.org/papers/v22/19-042.html)** fits four components with ten EM iterations on up to 8,192 order statistics. Combine 90% local and 10% global memberships. For a proposed z, the component shift is τ²(μₖ − z)/Vₖ, using marginal variance Vₖ and τ = max(0.005, 0.16σ). Average with posterior responsibilities. Five steps attenuate the correction where local activity or conditional variance is high. These populations do not identify tissues.
8. **[Nonlocal graph](https://pmc.ncbi.nlm.nih.gov/articles/PMC3969882/)** weights pairs using 3³ patch error, center intensity and physical distance at offsets reaching four grid steps. Normalize symmetrically to bound degrees by one. Six projected steps descend D/L + 10 Σ_(i<j) wᵢⱼ(xᵢ − xⱼ)² over unordered pairs.

[Motion methods](ten_motion.py) interpolate between pilot planes at retained positions. Both attenuate a proposed change r by 1/(1 + (r/0.14)²), reduce its weight under intersecting coverage, and make three data corrections. Brightness patterns can appear or disappear across a gap, violating either correspondence assumption.

9. **[Displacement interpolation](https://vccimaging.org/Publications/Bonneel2011DIU/Bonneel2011DIU.pdf)** interpolates quantiles Qₜ = (1 − t)F₀⁻¹ + tF₁⁻¹ at the union of cumulative mass knots. Invert the piecewise linear map at cell faces and interpolate total mass. Average the one-dimensional solutions over rows, columns, bright and dark densities. This approximates multidimensional transport.
10. **[Optical flow interpolation](https://pubmed.ncbi.nlm.nih.gov/17492116/)** solves local two-dimensional Lucas–Kanade systems (JᵀWJ + ρI)Δ = JᵀWδI at two scales. Warp both endpoints toward the target fraction and blend. Ridge regularization limits unstable updates where only one gradient direction is observed.

### How the ten compared

The [first simulation](ten_trial.py) used seeds 11531–11542 after development on 11001–11002. Each test seed supplied ten signal conditions and two controls. [All 1,728 rows](ten-results/scores.csv) include both baselines. The shapes include a twist and a thin shell, with additional tests for magnitude noise and no crossing view. None of the twelve methods generated a 0.5 crossing in the 24 blank or noise-only controls. The [second simulation](ten_transfer.py) held the recipes fixed on seeds 11901–11912. It changed to a split object, oblique view, 0.75 × 1.05 × 3.45 mm reference grid and two slice thicknesses, each with both polarities. [All 576 rows](ten-results/transfer.csv) include two additional isovalues.

- **Inserted** takes the mean absolute error on both new planes per gap against the known field. **Edge** restricts it to locations with known gradient magnitude at least 0.12 in grid units.
- **Hidden** erases a central reference plane before fitting. Integrate the resulting estimate through the original thickness and compare to the clean simulated slab average. Linear interpolation directly predicts the missing average.
- **Boundary** averages the two directional mean nearest-neighbor distances between 0.5 crossings of grid edges in physical coordinates. Linear interpolation places each crossing within its grid edge. **Tail** takes the worse directional 95th percentile. A missing contour incurs a grid-diagonal penalty. Sampling and threshold choice affect both metrics. These distances describe synthetic level sets.
- Average conditions equally within each seed. Error reduction is 100 × (1 − mean candidate error / mean reference error). Each 95% percentile interval resamples whole paired seeds 20,000 times. The intervals are pointwise and capture seed variation only. The [maximum-statistic test](simultaneous.py) flips each seed's joint error differences together in all 4,096 combinations. It assumes independent seeds and joint sign symmetry under the null. Correct within each suite separately over 50 and 70 comparisons, excluding the linear control. The [complete results](ten-results/summary.json) include losses. The same Apple M1 and software versions as version 16 were used.

| Error reduction vs Fusion 16 | Main test | Changed acquisition and shape |
| --- | ---: | ---: |
| Inserted, Gaussian mixture | 13.28% [11.96, 14.77] | 13.24% [12.50, 13.94] |
| Hidden, Gaussian mixture | 6.26% [5.50, 7.06] | 4.67% [4.32, 5.02] |
| Boundary, tensor diffusion | 9.53% [9.14, 9.87] | 9.53% [9.30, 9.80] |
| Tail, tensor diffusion | 9.40% [9.01, 9.82] | 6.69% [5.82, 7.62] |

**Where the models lost.** On the main test, tensor diffusion increased inserted-plane error by 5.83% and edge intensity error by 1.19%. Second-order variation increased inserted-plane error by 6.24%. The fractional Laplacian led on edge intensity with a 1.99% reduction. Under the changed acquisition, tensor diffusion led on that measure by 8.34% and kept the lowest mean boundary error at both 0.4 and 0.6. Transport and flow increased boundary error by 2.58% and 1.18% in the main test, then reduced it by 1.89% and 2.20% on the changed grid. The differences depend on the signal and geometry.

**Does the intersecting view help?** [Replay without the extra view](ten-results/parallel.csv) compares each method to itself on the same inputs. Excluding the already parallel-only condition leaves 108 pairs per method. Adding the view reduced mixture hidden-slab error by 50.40% and tensor boundary error by 47.61% on average. The displaced view produced no change on those measures. These are exploratory comparisons on reused seeds. The linear control and parallel-only inputs must reproduce exactly.

### Can one estimate retain both gains?

After the ten-way comparison, a [separate experiment](ten_blend.py) combined the mixture M and tensor estimate T using the pilot gradient in units of median pitch. Local contrast sets the weight continuously. A uniform region gets M, and a steep transition approaches T.

```text
w = ‖Gp‖⁴ / (‖Gp‖⁴ + (0.12 + 2σ)⁴)
x = M + w(T − M)
```

This rule is a heuristic. Noise can raise w and weak transitions can lower it. The comparison used 12 further seeds 12301–12312 across all 14 signal conditions, with Fusion 16, M, T and the simple average as controls. These are 168 new simulations of familiar shape families. [All 840 rows](ten-results/blend.csv) and [paired summaries](ten-results/blend.json) include 20 jointly tested comparisons. Positive numbers indicate less error with the adaptive blend.

| Error | vs Fusion 16, 95% paired interval | vs mixture | vs tensor | vs simple average |
| --- | ---: | ---: | ---: | ---: |
| Inserted | 15.18% [14.53, 15.78] | 2.25% | 17.41% | 5.98% |
| Hidden | 6.17% [5.72, 6.61] | 0.36% | 3.60% | 0.96% |
| Edge intensity | 3.09% [2.73, 3.42] | 3.18% | 0.48% | −1.20% |
| Boundary | 8.06% [7.90, 8.19] | 7.65% | −1.72% | 2.58% |
| Tail | 6.64% [6.40, 6.91] | 5.72% | −2.41% | 1.58% |

The blend had the lowest inserted and hidden errors of these five estimates. Tensor diffusion remained strongest for boundary position, while the simple average gave lower edge intensity error. No procedure here establishes which contour is anatomically correct in an acquired scan.

### Running the experiments

Use the project environment and thread limits from 15. The following commands run the synthetic tests into a fresh directory. The report and explorer commands verify and render the archived comparison in `ten-results`. The explorer uses the first test seed and rechecks each displayed method's inserted error before embedding its volume.

```sh
P=.venv/bin/python
E=experiments/spine-lab/variational
export TRASLUZ_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
"$P" "$E/ten_trial.py" out/ten-repeat
"$P" "$E/ten_transfer.py" out/ten-repeat
"$P" "$E/ten_ablation.py" out/ten-repeat
"$P" "$E/ten_blend.py" out/ten-repeat
"$P" "$E/ten_report.py"
"$P" "$E/ten_view.py"
"$P" -m pytest -W error -o addopts= -q "$E"/test_ten*.py
```

For individual normalized inputs, `ten_models.reconstruct(reference, others, method, hidden=())` returns the finer grid in X,Y,Z order, the reference affine with adjusted depth spacing, linear baseline, intersecting support mask and slab predictions. Pass registered `Slab` instances. Use `ten_core.prepare` once and `ten_blend.candidates` for the follow-up. These lower-level arrays use depth,X,Y order.

For the local-only replay, set TEN to a fresh sibling of the verified `fusion-16` directory. Use the same manifest, registered stacks, staged prediction and version 15 parent as the Fusion 16 image step. The first viewer compares all ten with two baselines. The second adds the two blends to a smaller selection after checking the component volumes and masked predictions. Keep the resulting pages and volumes together and offline.

```sh
"$P" "$E/ten_local.py" "$MANIFEST" "$VOLUMES" "$BASE" "$CROSS" "$TEN"
"$P" "$E/ten_view.py" "$TEN"
"$P" "$E/ten_followup.py" "$MANIFEST" "$VOLUMES" "$BASE" "$CROSS" "$TEN"
```

Open `compare.html` or `blend.html`. Select a row to show a method in B, choose a plane, then switch the last panel to the absolute difference enlarged eightfold. The first panel can show either acquired neighbor across a gap. Download B for the full floating-point NIfTI. The display clips to a fixed window, stores 16 bits and draws 8-bit grayscale.

The local table withholds every third interior plane before contrast scaling. It compares predictions with noisy measurements in units of the retained contrast range. Here the edge mask uses the top tenth of smoothed in-plane gradients in each withheld image. The crop and registration were derived earlier from full inputs. This retrospective check cannot validate missing anatomy or support new mesh edits.

## Synthesis 20

[Inspect known shapes and compare errors](synthesis-results/comparison.html) · [Recipe](synthesis-results/recipe.json) · [Solver](synthesis.py) · [Model API](synthesis_model.py) · [All confirmation scores](synthesis-results/scores.csv)

This is the current combined recipe for the Variational lab. It estimates grayscale between registered sections. It preserves the sealed version 18 geometry and its original GOLD 03 comparison. A lower intensity error cannot grant a surface edit. The Blender file contains the original version 18 image cards. The new volume is a separate NIfTI on the registered reference grid with two inferred planes per gap. Neither file is clinically validated.

### What survived earlier experiments

- Keep the physical slab integration, alignment checks and robust intersecting rays from Fusion 16. Parallel neighbors establish a fallback where there is no usable crossing view.
- Keep the adaptive version 19 blend of empirical Bayes shrinkage and directional diffusion as anchor a. A fixed average sacrificed grayscale accuracy. Tensor diffusion alone remained competitive for boundaries. Retain both component estimates to learn when the anchor needs correction.
- Use local contrast, curvature, sampling coverage and the acquisition residual to predict a bounded correction. Avoid forcing brightness correspondence across a gap. The transport and flow methods reversed their rankings under changed geometry. The earlier transform and variation experiments did not consistently lead on both grayscale and position.
- Keep the local cubic contrast proposal as one input. It can sharpen a transition and overshoot a textured edge. Test it separately as a challenger. All coefficients come from simulated acquisitions. No agent, clinical label or review image is needed during estimation.

### One fixed estimator

[The cubic proposal](synthesis_variant.py) estimates a range from neighboring values of the smoothed anchor. If t is position within this range, the reaction is proportional to (2t − 1)t(1 − t) times the range. Three steps combine this with residuals from the acquisition loss D defined in version 19. A fixed gate from the tensor estimate attenuates changes in low-contrast regions.

For a Gaussian neighborhood with mean m and variance v, take the following four quantities at widths 0.56 and 1.06 times the median voxel pitch. Gradients use spacing in units of that pitch. σ comes from the retained planes.

```text
a − m
E[(a − m)³] / (v + (σ + 0.04)²)
tr(Hm)
(∇m)ᵀ Hm (∇m) / (‖∇m‖² + (σ + 0.035)²)
```

Here Hm is the finite-difference Hessian. The last term estimates curvature of the intensity profile along its gradient. The trace includes tangential changes as well. Add offsets from the anchor to the cubic proposal, mixture, tensor and Fusion estimate, plus ∇D(a)/L. This gives 13 features. Include four interactions per feature with two gradient gates, a through-plane slope fraction and inverse local exposure mass. There are 65 coefficients and no intercept. The estimator does not receive absolute image coordinates or an object identifier.

[Fit](synthesis_fit.py) used seeds 13001–13003, fourteen conditions, full and central-plane-masked inputs, and 3,500 draws without replacement per field, giving 294,000 correlated examples. The supervised target is the simulated signal minus the anchor. The design matrix is Φ. Let uᵢ = 1 + 2 min(‖∇truthᵢ‖ / 0.3, 1). Six iteratively reweighted solves at each decreasing ridge coefficient use the preceding solution as initialization. This uses a [smooth robust loss](https://arxiv.org/abs/1701.03077) with residual scale 0.026.

```text
r = Φβ − target
Wᵢᵢ = uᵢ / √(1 + (rᵢ/0.026)²)
(ΦᵀWΦ + nλI) β_new = ΦᵀW target
```

[Selection](synthesis_select.py) evaluated three ridge coefficients, three gains and three projection steps on seeds 13101–13104. Let R be the vector of five mean error ratios against Adaptive 19 and M the largest ratio over individual condition means across those measures. Minimize mean(log R) + 0.5 max(log R) + 0.10 log M, requiring every mean ratio to beat one. The [record](synthesis-results/development.json) includes all 27 settings and three controls. Early feature and regularization experiments used the first two development seeds. The selected values were λ = 10⁻⁸, gain 1.3 and step 0.8. These are engineering choices. The independent tests below used the frozen recipe.

For each voxel, constrain the correction d to an interval K that keeps a + d in [−0.08, 1.08] and |d| ≤ min(0.08, 0.32 × local standard deviation). Use a Gaussian width of 0.78 median pitches for this standard deviation. The final correction takes one projected descent step on the [Bregman divergence](https://users.cecs.anu.edu.au/~xzhang/teaching/bregman.pdf) of the acquisition loss from its value at the anchor.

```text
B(d) = D(a+d) − D(a) − ∇D(a)ᵀd
d₀ = project_K(1.3 Φβ)
d₁ = project_K(d₀ − (0.8/L) [∇D(a+d₀) − ∇D(a)])
d = d₁ min(1, 0.4σ / RMS(A₀d₁))
x = a + d
```

When the denominator vanishes retain d₁. For fixed accepted rays D is convex with L-Lipschitz gradient. Since d₀ is feasible, projection gives ∇B(d₀)ᵀ(d₁−d₀) ≤ −(L/0.8)‖d₁−d₀‖². The quadratic upper bound therefore implies B(d₁) ≤ B(d₀). Scaling toward zero preserves this inequality by convexity. This limits changes that project back onto sampled rays. The RMS bound is global across the retained primary slabs. It provides no pointwise accuracy bound and cannot constrain every change in the null space.

### Confirmation and failures

[Confirmation](synthesis_trial.py) used 168 simulations of familiar shape families with fresh seeds 13501–13512, plus 48 simulations from a [separate generator](synthesis_challenge.py) with seeds 13801–13812. Each new object has a paired parallel-only and oblique acquisition with identical primary measurements. The tilted faint ring and textured solid use 20-point Gauss–Legendre integration. None of the seven tested models produced a 0.5 crossing on any of the [24 empty controls](synthesis-results/controls.csv).

| Reduction in mean error against Adaptive 19 | Familiar shapes, 95% interval | Unfamiliar shapes, 95% interval |
| --- | ---: | ---: |
| Inserted grayscale | 10.68% [10.23, 11.08] | 1.58% [1.44, 1.71] |
| Edge grayscale | 17.02% [16.60, 17.46] | 6.02% [5.16, 6.79] |
| Withheld slice | 14.16% [13.49, 14.89] | 2.27% [2.11, 2.44] |
| Boundary at 0.5 | 10.83% [10.52, 11.15] | 11.86% [11.48, 12.28] |
| Boundary tail | 9.29% [8.81, 9.78] | 10.00% [9.03, 10.93] |

**Limits of the win.** On the textured object with an oblique view, inserted error increased 0.13%, edge intensity error increased 1.60% and the 0.4 boundary error increased 4.30% relative to Adaptive 19. On the new shapes as a group, the standalone cubic proposal had lower inserted and mean 0.5 boundary errors than Synthesis 20. All comparisons remain available. Blurred boundaries, missing support and orientation errors remain unresolved sources of uncertainty.

The [paired summaries](synthesis-results/validation.json) use the version 19 metrics and environment, 20,000 whole-seed bootstrap draws, and exact joint sign flips for six baselines × seven measures in each suite. The two extra measures test 0.4 and 0.6 crossings. A missing crossing set incurs a grid-diagonal penalty, which can dominate the faint-object results. The intervals are pointwise and describe seed variability with fixed shape families. Neither these numbers nor the local withheld predictions measure mesh accuracy.

### Reproduce and inspect version 20

Use the variables from versions 15–19. Run in the lab environment at repository root. For a synthetic refit, choose a fresh destination. Code and table checks bind the selected coefficients to their inputs.

```sh
P=.venv/bin/python
E=experiments/spine-lab/variational
export TRASLUZ_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1
"$P" "$E/synthesis_select.py" out/synthesis-repeat
"$P" "$E/synthesis_model.py" out/synthesis-repeat
"$P" "$E/synthesis_trial.py" out/synthesis-repeat
"$P" -m pytest -W error -o addopts= -q "$E"/test_synthesis*.py
```

The lab recipe is specific to this solver. Use `synthesis_model.reconstruct(reference, others, hidden=())` for registered Slab inputs with primary intensities normalized using retained planes only. It returns the estimated intensity volume, native slab predictions, linear baseline, affine and coverage on the same axes as Fusion 16. The optional folder parameter accepts a checked refit. Running `synthesis_view.py` with no arguments rebuilds the archived synthetic viewer and checks its displayed estimates against the archived scores.

The local replay requires the verified 15 parent, 16 volume, 18 surface, GOLD 03 and complete 19 follow-up. Choose a fresh SYNTH directory beside FINAL18. All output stays in ignored lab storage.

```sh
"$P" "$E/synthesis_local.py" "$MANIFEST" "$VOLUMES" "$BASE" "$CROSS" "$FINAL18" "$GOLD" "$TEN" "$SYNTH"
"$P" "$E/synthesis_view.py" "$SYNTH"
```

Open `review.html` to compare Adaptive 19 in A with Synthesis 20 in B. Choose **Difference ×8** for subtle changes, or inspect the perpendicular reslices and acquired neighbors. The withheld table repeats the original 19 baseline predictions before scoring the new estimate. The earlier crop and registration make this retrospective. The local package contains the full-precision volumes, copied recipe and byte-verified Blender scene and GLB. The surface review and GOLD links open the original sibling pages. Keep the complete lab offline.

## Neural 21

[Open the offline synthetic viewer](support-results/explorer.html) · [Curve tests](support-results/profiles.json) · [Section tests](support-results/sections.json)

This experiment addresses short lumbar exit corridors. The amber line is a Tier D hypothesis. Its constant width is a drawing choice. A pair of local contrast samples cannot establish the identity, extent, diameter or continuity of a nerve. The experiment leaves the application, voxel labels, locked surfaces and GOLD unchanged.

In the viewer, choose **Merged signals**, then **Isolate**. **Matched points** hides all connecting lines. Step through the pairs with the slider or arrows. The circle and square identify the two crossings in 3D and in the image crops. The markers remain visible through the surfaces. Clear **Mark crossings on images** to inspect unobstructed pixels. In **Proposed paths**, turn on **Show known target** to compare a synthetic line with its generating curve. The four surrounding shapes are independent interpolation examples arranged for display. A and B use disjoint planes of the same simulated grid. The local version instead displays T1 and T2 and has no known target.

### How an edit earns a place in the illustration

1. [Build](nerve_local.py) the [Neural 03 search corridors](../neural03/README.md#decisions-and-failure-modes) on the checked version 18 geometry. Rank eligible options by unique T1/T2 plane pairs, summed capped contrast and aperture coverage. Match nearest first within 1.85 mm. A plane can vote once per path. Track the actual segment crossing each plane even when a curve doubles back. Only the geometry option can start without a pair.
2. [Refine](nerve_path.py) using Synthesis 20 as a search field. At 25 stations along the prior, transport two transverse axes and compare opposed radial samples. A discrete chain has 29 possible offsets inside a 1.35 mm disk. Its log weights combine ring response, squared offset and the squared change between adjacent offsets. Forward and backward sums give the mean displacement and spread at each station. The endpoints remain fixed. This spread describes a finite search model and has no calibrated probability interpretation.
3. Veto competing minima, abrupt switches and incompatible ends. For signals that merge, compute a weighted transverse covariance in a 3.2 mm disk. The weight is the positive dark deficit relative to the outer annulus after subtracting 22% of the peak deficit. A mixture with component weights *w* and *1 − w* adds *w(1 − w) d dᵀ* to the within-component covariance, where *d* separates the component centres. This motivates a widening test even if the image has one minimum. The thresholded finite disk only approximates that model.
4. Let *a ≤ b* be the two eigenvalues and *B* the median major variance at eligible end stations. Veto the edit if the mean of *b / √(aB)* exceeds 1.5 across five consecutive eligible profiles. Subtract the straight trend between the two end centroids from the sequence of transverse centroids. Require a cosine of at least 0.8 between these residuals and the proposed displacements, stacked across at least two active eligible stations. A dominant basin inside the exclusion distance cannot vote in these tests. The thresholds are synthetic heuristics.
5. Recheck the exported curve on the acquired planes. Each pair contributes the lesser of the two median contrasts, capped at 0.26. A revision must keep every previous plane pair, preserve each contribution within 0.00001 and increase the total by more than 0.00001. A prior still needs a pair to appear. The search and review reuse information. Neither synthesized planes nor repeated intersections supply independent observations.
6. Require a closed, outward-facing, self-crossing-free guide with clearance from the protected solids and earlier guides. Add only eligible [registered muscles, organs and vessels](nerve_context.py), checking contacts at float32 metre export precision. Omit conflicting context rather than move it. [The viewer builder](nerve_view.py) checks the Blender receipt and recomputes the exact crossings from the GLB against the registered source planes before embedding the crops.

### What improved and what remains uncertain

[Original trial](support-results/curves.json) · [New paired trial](nerve_trial.py) · [Generator](nerve_phantom.py)

Development included seeds 41–120, the earlier 32-seed trial and a 48-seed pilot (94501–94548). The pilot still had eight regressions for blurred pairs after testing width alone. Freeze the direction test and compare all three versions on seeds 95101–95164. Each condition uses the same 64 latent curves. The starting mean point error is 0.47607 synthetic mm. Each entry averages Euclidean errors at 97 corresponding curve indices, including unchanged cases. These tests evaluate the path solver before local image and assembly checks.

| Synthetic condition | Earlier guard | With profile | With both | Earlier worse | Both better / unchanged / worse |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single tube | 0.08668 | 0.08668 | 0.08668 | 0 | 63 / 1 / 0 |
| Midway competitor | 0.48116 | 0.47607 | 0.47607 | 1 | 0 / 64 / 0 |
| Parallel competitor | 0.47607 | 0.47607 | 0.47607 | 0 | 0 / 64 / 0 |
| Merged pair | 0.54134 | 0.47607 | 0.47607 | 63 | 0 / 64 / 0 |
| Broader blurred pair | 0.47023 | 0.47796 | 0.47129 | 33 | 5 / 59 / 0 |
| Broad single tube | 0.11876 | 0.11876 | 0.11876 | 0 | 63 / 1 / 0 |
| Competitor behind obstacle | 0.15051 | 0.15051 | 0.15051 | 0 | 61 / 3 / 0 |
| Missing central band | 0.36393 | 0.38354 | 0.38354 | 0 | 64 / 0 / 0 |
| Flat or noise, each | 0.47607 | 0.47607 | 0.47607 | 0 | 0 / 64 / 0 |

The combined rule trades useful edits for fewer regressions. It slightly increased mean error relative to the earlier guard on the broader blurred pairs and increased it in the gap condition. No method moved the missing central band in this trial. The solver can still confuse aligned signals, suppress a real widening or retain an incorrect prior. Zero observed regressions in these simulations does not certify future performance.

### Sparse soft-tissue outlines

[Moving-frame interpolation](support_shapes.py) · [Original results](support-results/shapes.json) · [Additional-section trial](support_trial.py)

For two single connected masks, interpolate the centre and apply the positive symmetric map *F* satisfying *F A Fᵀ = B* for the endpoint covariances. Pull the two signed-distance fields into this common intermediate frame and blend them. Keep the supplied planes exactly. The solver rejects incomplete outlines, splits, excessive displacement, disconnected fills and strong disagreements. An all-false rejected gap means unknown. Check the decisions before using the mask.

With every fifth plane available, the original oblique trial reduced errors from 10,793 to 4,193 voxels relative to the cubic control. Hidden bends increased errors from 40,010 to 40,722. A bend that vanishes at every observed section cannot be recovered from those sections alone.

The solver now accepts irregular integer plane indices. On seeds 24100–24115 we supplied one **additional observed mask** two or three planes into each gap. All methods were scored on the same 18 remaining hidden planes. The fixed-grid control linearly blends signed distances with those same additional observations. Counts pool tendon, muscle, organ and connective-sheet phantoms. Rejected gaps count as empty.

| Hidden voxel errors | Seven outlines, moving | Thirteen outlines, fixed | Thirteen outlines, moving |
| --- | ---: | ---: | ---: |
| Oblique | 6,336 | 10,283 | 6,040 |
| Aligned | 5,581 | 5,563 | 4,594 |
| Hidden bend | 54,372 | 25,527 | 17,270 |

For hidden bends, the additional outlines and moving frame reduced errors by 68.2% against sparse transport and 32.3% against equal-input fixed interpolation. On oblique tendons, errors rose from 552 to 685 relative to sparse transport. The denser interpolation skipped 17 gaps in that group. These phantoms test geometry only. The experiment has no source of tendon or connective-sheet labels for the local reconstruction.

### Reproduce Neural 21

The original paired trials used Apple M1 arm64, Python 3.12.16, NumPy 2.5.5 and SciPy 1.18.1. Run batch trials in the project container with Pillow. The current section solver uses the [version 23 boundary rule](#soft-tissue-boundaries). Open the generated HTML directly in a WebGL 2 browser with gzip decompression. Choose an unused output file.

```sh
P=.venv/bin/python
E=experiments/spine-lab/variational
"$P" "$E/nerve_trial.py"
"$P" "$E/support_trial.py"
"$P" "$E/nerve_demo.py" out/nerve-demo.html
"$P" -m pytest -W error -rs "$E"/test_nerve*.py "$E"/test_support_shapes.py
```

For the separate local illustration use the verified inputs from [version 20](#reproduce-and-inspect-version-20). Set NEURAL to a fresh directory under the ignored lab root. Keep the HTML, audit, GLB and Blender scene private. The approved offline template reopens the scene and checks the geometry.

```sh
umask 077
"$P" "$E/nerve_local.py" "$MANIFEST" "$VOLUMES" "$BASE" "$CROSS" "$FINAL18" "$GOLD" "$SYNTH" "$NEURAL"
bash "$E/scene.sh" "$NEURAL"
"$P" "$E/nerve_view.py" "$GOLD" "$VOLUMES" "$NEURAL"
```

Open `index.html` for the paired review or `scene.blend` for the grouped illustration. If no route qualifies, the viewer offers only the checked context.

## Cord 22

[Shell solver](cord_fit.py) · [Synthetic trial](cord_trial.py) · [Results](support-results/cord.json) · [Blender jobs](cord_local.py) · [Source check](cord_review.py)

Open `cord/scene.blend` first. The pale yellow object is the partial spinal cord. Use frames 1–4 for four camera views. Enable the **Image references** collection in the Outliner with the monitor icon and use Material Preview to inspect one original slice at a time. Each plane shows a cropped, windowed selection of native pixels. The rectangle follows the outer pixel edges in the registered frame. The largest complete section by summed absolute loop area selects each plane. This is a framing rule. It gives no indication of image quality.

Open `context/scene.blend` to see the identical mesh with the spine and any previously admitted hypothetical guides. Toggle collections to expose the cord. The close-up omits surrounding geometry. The context view omits the image planes and extra soft tissue. Both scenes are Tier D illustrations. Their ends delimit the displayed segment. They offer no evidence of the anatomical endpoints, internal tracts, roots or continuity beyond the supplied surface.

### What can change

The starting shell is the registered `spinal_cord` mesh that Neural 21 used for clearance, from the checked V14 assembly preserved with GOLD. Only that shell can move. The solver never substitutes the canal, joins an exit guide to the cord, fills gaps or extends either end. All processing stays in a new lab directory. GOLD, Neural 21 and the source labels remain unchanged.

1. For each connected component, find the dominant eigenvector of the area-weighted vertex covariance. Freeze components with an ambiguous axis and a 3 mm band at each end of the projected span. Also freeze field boundaries, coincident seams, fine crossing pairs and regions near other labels or displayed objects. These are algorithm settings.
2. Use the single-plane blurred transition fit described [above](#what-drives-a-vertex) with three profiles. Require at least two fit stacks to agree within 0.60 mm. Discard conflicting directions and steps within one search bin of zero. A candidate must belong to a triangle with all three corners supported in the same direction. The other registered stacks can veto vertices or lower their travel caps. They contribute no targets. Because they affect the solve, they cannot serve as independent validation. No synthesized volume votes.
3. Reject repeated fit stacks, including reindexed copies and affine changes of brightness. This check cannot prove independence. For each stack with at least 24 valid votes, regress the offsets on the three components of the surface normal using the vote weights. If a single translation explains over 70% of the weighted squared signal relative to zero, keep the whole starting surface. The check can also reject genuine local variation and miss shifts in sparse evidence.
4. Multiply each graph edge weight by `1 + 1.5 cos² θ`, where θ is its angle to the component axis. This penalizes abrupt changes along the long direction. For weighted graph Laplacian L, vote weights W and targets d, minimize

   `(u−d)ᵀW(u−d) + 0.12 uᵀu + 0.17 uᵀLu + 0.023 ‖Lu‖²`

   over the free scalar normal offsets, fixing the rest at zero. Project each result onto the agreed direction and cap it at the nearest valid vote with a 0.35 mm edit budget including export rounding. This budget describes the algorithm and gives no estimate of anatomical accuracy. Changing the free set can also change the solution at other free vertices.
5. Check the float32-metre coordinates that Blender receives. Try the full update, half, one quarter and finally zero. Each candidate must preserve indexing and orientation, respect locks, pass the label round trip and clear the simultaneous assembly contact checks. Reject the job if even zero fails. The private `review.md` records whether any edits survived. `audit.json` and `fields.npz` retain the decision, inputs, votes, locks and actual displacement.

### Synthetic results

The [paired trial](support-results/cord.json) uses 16 tapered, bent elliptical shells with known corresponding points, three independent noisy grids and a prescribed starting deformation. Two stacks supply targets and a third can veto. Each condition uses seeds 98201–98216. On the clean trials all 16 proposals improved mean point error. The across-seed mean fell from 0.15897 to 0.12916 synthetic mm (18.7%). The average maximum point error barely changed, from 0.47687 to 0.47681 synthetic mm. All 80 controls stayed fixed across flat images, one informative stack, opposed displacements, shared translation and exact starting geometry. These results describe proposals before export checks on generated shapes. The tests do not establish accuracy on a scan.

The run used Apple M1 arm64, Python 3.12.16, NumPy 2.5.5 and SciPy 1.18.1. Run from the checkout with the project environment.

```sh
P=.venv/bin/python
E=experiments/spine-lab/variational
"$P" "$E/cord_trial.py"
"$P" -m pytest -W error -rs "$E/test_cord.py"
```

For local use, take the same verified inputs as [Neural 21](#reproduce-neural-21). Set CORD to a fresh directory inside the ignored private lab. Keep the outputs there, including the packed original crops. The offline Blender template reopens each scene and checks mesh buffers, camera poses, image dimensions and placement. The last step independently checks the prior plus the saved update, unchanged context surfaces, native crop values and registered pixel boundaries.

```sh
umask 077
"$P" "$E/cord_local.py" prepare "$GOLD" "$VOLUMES" "$NEURAL" "$CORD"
bash "$E/scene.sh" "$CORD/cord"
bash "$E/scene.sh" "$CORD/context"
"$P" "$E/cord_local.py" verify "$CORD"
"$P" "$E/cord_review.py" "$GOLD" "$VOLUMES" "$NEURAL" "$CORD"
```

## Patterns 23

[Paired crop model](profile23.py) · [Synthetic test](profile_trial.py) · [Results](support-results/patterns.json) · [Offline viewer builder](profile_review.py)

Start with **Matched points**. The two marks locate the selected crossings on the acquired planes. Move the slider to inspect a different pair. **Proposed paths** adds the hypothetical lines. **View** switches between the partial spinal cord and surrounding soft tissues. Each view preserves a separately checked assembly. Combining all the meshes at once would require another contact check. Use the existing Neural 21 and Cord 22 files for Blender.

The packager verifies both scenes, their common source and reference receipts, shared vertices, triangles, paired crossings and the sealed Neural 21 viewer. It uses the existing windowed 8-bit crops and the original pixel pitch. Windowing can hide differences. This review checks image shape only. It cannot identify a nerve, infer missing branches or authorize surface edits. For comparison, a [published lumbosacral nerve-root dataset](https://www.nature.com/articles/s41597-024-03919-4) used dedicated high-resolution CISS alongside DESS and T2-TSE imaging. This experiment does not reproduce that acquisition.

### Competition between image patterns

For each crop, select pixel centres inside a disk of radius 4 mm around the stored crossing. Abstain if the disk is clipped or any quadrant has fewer than eight samples. Compare four families of templates at that fixed centre. A compact trough has a radial Gaussian shape. Competitors represent a long stripe, a blurred edge of either sign and two nearby troughs. All dimensions and decision thresholds are experimental settings.

1. Leave out one quadrant. On the other three, fit intensity as `y = Bβ + αg + ε` with `B = [1, x, z]`, a pattern column g and nonnegative gain α. Let R project away the affine background in the training set. Then `α = max(0, (Rg)ᵀ Ry) / ‖Rg‖²` with a numerical floor on the denominator. Pick the lowest training loss within each family and predict the omitted pixels.
2. Sum the four held-out squared errors for each family. The winner must reduce baseline error by at least 35% and beat the runner-up by more than 7% of baseline error. Weak baseline variation or a near tie leaves the crop unresolved. Nearby pixels are correlated and the crossings were already selected using the images.
3. Check whether the compact fit conceals elongation. Refit with a finer radial grid, first derivatives for small centring errors and a radial width term. Add the second angular harmonic `g(x² − z²), 2gxz`. Veto the compact result when `(1 + 10 / ν) RSS_full < RSS_reduced`, with ν equal to the number of pixels minus nine. This engineering threshold has no calibrated significance level.
4. Both crops must pass for the pair to receive the compact description. The two positions can differ. Neither an uninformative crop nor a precise fit changes the verified geometry or the fidelity tier.

The [paired trial](support-results/patterns.json) used 96 seeds per condition, 104301–104396. Seeds 41–56 informed development. Each synthetic pixel averages nine subpixel samples with varying orientation, drift, noise and pixel pitch. Each row starts with 96 pairs. The second column reapplies the earlier ring criterion to the same display pixels, without a 3D search. The last two columns count pairs described as compact after that criterion.

| Synthetic signal | Passed ring | Quadrant test | With symmetry check |
| --- | ---: | ---: | ---: |
| Single compact trough | 96 | 72 | 71 |
| Tilted single trough | 96 | 3 | 0 |
| Stripe | 96 | 0 | 0 |
| Two separated troughs | 96 | 0 | 0 |
| Strongly merged pair | 96 | 56 | 37 |
| Offset trough | 92 | 5 | 0 |
| Compact in one crop, stripe in the other | 96 | 0 | 0 |
| Edge or noise, each | 0 | 0 | 0 |
| Same pixels as the first row, different identity | 96 | 72 | 71 |

The symmetry check reduced confusion on merged pairs at the cost of losing a single compact example and the remaining tilted examples. Identical pixels with different identities give identical outputs. The experiment cannot estimate anatomical accuracy.

### Soft-tissue boundaries

The [original irregular-section replay](support-results/sections.json) on arm64 and a repeat on x86-64 disagreed on several counts. For example, the hidden-bend tendon trial skipped 18 gaps on arm64 and 17 on x86-64. Perturbing the zero boundary on the same CPU changed the decisions. Linear interpolation can place a pixel centre exactly on a contour, where tiny floating-point differences can change the sign and even disconnect a fill.

The [current solver](support_shapes.py) treats the zero contour as part of the closed foreground with a roundoff allowance of 10⁻¹⁰ pixel units. Apply the same rule to both projected endpoints, the blended distance and the equal-input fixed control. A regression test reverses the planes and perturbs each projected field by ±10⁻¹². It checks an exact half-pixel shift and keeps every observed mask intact. The original benchmark remains archived above.

The [new replay](support-results/sections23.json) keeps the same seeds and 18 hidden planes per shape. Counts are pooled voxel errors over simulated tendon, muscle, organ and connective-sheet masks. Skipped gaps count as empty. No new tissue labels enter the local scene.

| Condition | Seven outlines, moving | Thirteen outlines, fixed | Thirteen outlines, moving |
| --- | ---: | ---: | ---: |
| Oblique | 6,336 | 9,130 | 5,373 |
| Aligned | 5,581 | 5,274 | 4,314 |
| Hidden bend | 54,372 | 23,501 | 17,238 |

The oblique tendon examples skipped six gaps. Pooled errors fell from 552 with seven outlines to 543 with thirteen, although five of the sixteen seeds worsened. The extra outlines supply real information in this simulation. These numbers do not imply that synthesized sections can substitute for them.

### Reproduce Patterns 23

Both new trials ran twice with identical JSON on an AMD Ryzen 5 5500, x86-64, Python 3.12.16, NumPy 2.5.5 and SciPy 1.18.1. Cross-architecture equality of the full new run remains untested. Use a checkout in the project container for batch work. Keep the original and current result files separate.

```sh
E=experiments/spine-lab/variational
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
"$P" "$E/profile_trial.py"
"$P" "$E/support_trial.py"
"$P" -m pytest -W error -o addopts= -q "$E"/test_nerve*.py "$E"/test_profile23.py "$E"/test_profile_review.py "$E"/test_cord.py "$E"/test_support_shapes.py
```

For lightweight offline review, use the two verified private packages and a fresh private destination. Keep the resulting HTML and receipt private. No new render or volume reconstruction is needed.

```sh
umask 077
"$P" "$E/profile_review.py" "$NEURAL" "$CORD" "$PATTERNS"
```

## Projection 24

[Solver](projection24.py) · [Trial](projection_trial.py) · [Paired results](support-results/projection.json) · [Viewer builder](projection_review.py) · [Demo builder](projection_demo.py)

### Reading the viewer

Start with **Matched points** and step through the sample pairs. **Original** shows the two windowed source crops. **Zoom** enlarges their pixels without smoothing. **Predicted** displays a separate prediction at each pixel inside a disk. **Error** shows the absolute difference from the original normalized brightness multiplied by four, clipped at white. Black outside the disk is unused space. Select **Mark crossings on images** to hide or restore the markers. A missing fit has no predicted image. **Proposed paths** shows the Tier D drawing from Neural 21. Select either the cord or the surrounding tissue assembly below the model.

A single tube can project to an elongated spot. Patterns 23 tested for a compact spot and often rejected such examples. Projection 24 asks whether the proposed direction and the acquisition geometry can account for the pixels. The two tests can disagree. This pass never moves a surface, adds a branch, identifies tissue or promotes a fidelity tier. Neither a good fit nor a bright residual establishes a finding.

### Forward model and statistics

For a pair of registered crossings, take unit secants over five segments of the displayed curve. Reject a difference above 30 degrees. Normalize their mean to obtain a common local tangent t. Write U for two orthonormal rows spanning the plane perpendicular to t. For a sampled point x in a pixel prism relative to its marked crossing, the predicted deficit is based on

`g(x) = exp(−‖U x − c‖² / (2s²))`.

The fitted offset c and width s are nuisance parameters. Each crop has its own amplitude and affine brightness background. The prediction is conditional on the existing path. All thresholds below are experimental choices.

1. **Integrate each pixel.** Use a 2 × 2 × 5 Gauss–Legendre product rule over physical pixel pitch and slice thickness. The slice profile is a uniform box. Do not synthesize extra observations. Reject a clipped disk, insufficient sampling, thickness above 6 mm and grazing intersections with absolute direction cosine below 0.45.
2. **Predict hidden tiles.** Split a 4 mm radius disk into four interleaved sets of 2 × 2 pixel tiles. Fit three sets and predict the fourth. Project out the linear background, initialize width by a discrete search, then alternate linear least squares and bounded Gauss–Newton increments in c and log s. Five updates precede the final linear fit. A pixel has no influence on its own regression. The original path and crossing selection already used the images, so this is a conditional prediction test. It does not provide an independent validation of the reconstruction.
3. **Check location and residual shape.** Require adequate contrast and at least 42% reduction in prediction loss against the affine baseline. The fitted centres must remain within 0.5 mm of the drawing and agree to 0.37 mm. On the full crop, integrate the two angular terms `g(u² − v²)` and `2guv`, where (u,v) is the standardized transverse displacement. Remove variation explained by the background, amplitude, centre and radial width. With remaining columns H, residual r and noise scale σ, form score `q = Hᵀr/σ²` and information `J = HᵀH/σ²`. Require sufficient information. Reject a score statistic `qᵀJ⁻¹q` above 12 in either image or above 8 after summing q and J across images.
4. **Distinguish uncertainty from agreement.** Require `‖J⁻¹q‖ + 0.85 / √λ_min(J) ≤ 0.072` on the pair. The second term penalizes low precision in the least informative direction. Spatially correlated errors, selection and approximations in the forward model preclude interpreting this heuristic as a calibrated confidence bound.
5. **Check adjacent slices.** Only an already compatible pair is eligible. Require consecutive plane numbers, monotone in each stack, with no repeats or missing planes across three pairs. Parallel transport the neighboring normal frames by the shortest rotation onto the central tangent. The two angular coefficients transform by twice the frame rotation. Rotate scores and information matrices consistently, sum the three contributions and veto a pooled statistic above 9 or envelope above 0.056. Skip this check if an adjacent fit is unusable or the tangent changes by over 30 degrees. A neighbor can veto a pair, never rescue one.

### Controlled comparison

The generator uses a separate 3 × 3 × 13 midpoint integrator, randomized pitch and thickness, brightness drift, noise and an imperfect tangent. Perpendicular refers to the two image planes. Their normals are orthogonal and each is oblique to the simulated cylinder. The tilted condition uses two more closely aligned planes. The hidden centre section and its neighbors share the underlying signal family except in the short-overlap control. Each row uses 96 trials on seeds 117801–117896. Development used seeds 141–156 and 161–176. Two full runs on an AMD Ryzen 5 5500, x86-64, Python 3.12.16, NumPy 2.5.5 and SciPy 1.18.1 returned identical JSON.

Counts show how often the indicated test accepted the central example. All columns use the same initial ring check. The first column tests compactness. The next two compare a forced normal view with the supplied projection using the same angular veto. The fourth adds the uncertainty rule. The last adds neighboring pairs. Parentheses give 95% Wilson intervals in percent for the last column under independent synthetic seeds. Cases sharing a seed are paired. A higher count is desirable for single tubes and undesirable for overlaps.

| Synthetic input | Patterns 23 | Forced normal | Projected | With uncertainty | With neighbors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single, near normal | 80 | 87 | 93 | 87 | 85 (80.6–93.5%) |
| Single, tilted | 0 | 0 | 77 | 59 | 38 (30.4–49.6%) |
| Single, perpendicular planes | 0 | 0 | 88 | 75 | 71 (64.4–81.7%) |
| Merged pair, near normal | 41 | 48 | 37 | 21 | 3 (1.1–8.8%) |
| Merged pair, tilted | 0 | 0 | 37 | 25 | 13 (8.1–21.8%) |
| Very close pair, tilted | 0 | 0 | 75 | 52 | 33 (25.6–44.3%) |
| Overlap only in the centre | 0 | 0 | 37 | 25 | 15 (9.7–24.2%) |
| Separated pair | 2 | 1 | 0 | 0 | 0 (0–3.8%) |
| Stripe, offset, noise or wrong tangent, each | 0 | 0 | 0 | 0 | 0 (0–3.8%) |
| Tilted single, spatially correlated noise | 0 | 0 | 23 | 18 | 8 (4.3–15.6%) |
| Identical single, different identity | 80 | 87 | 93 | 87 | 85 (80.6–93.5%) |

The neighbor check removed 18 of 21 remaining near-normal overlaps. It also removed 21 of 59 remaining tilted singles. The model accepts more tilted overlaps than the previous compactness test. Near-coincident signals, spatially correlated noise and errors in the tangent remain important limitations. These are synthetic pattern counts, with no estimate of nerve detection accuracy. The offline demo reuses the separate, earlier synthetic Neural 21 example. Its alternating planes approximate point sampling with a 0.01 mm slab and do not form the held-out trial.

### Reproduce Projection 24

Run the batch trial and regression suite from the project checkout in the project container with the lab Python interpreter P. The trial needs only NumPy, SciPy and the local synthetic modules. The viewer tests use the existing lab dependencies.

```sh
E=experiments/spine-lab/variational
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
"$P" "$E/projection_trial.py"
"$P" -m pytest -W error -o addopts= -q "$E"/test_projection24.py "$E"/test_nerve*.py "$E"/test_profile23.py "$E"/test_profile_review.py "$E"/test_cord.py "$E"/test_support_shapes.py
"$P" "$E/projection_demo.py" out/projection24-demo.html
```

For lightweight private packaging, supply the bound GOLD reference and the original checked Neural 21 and Cord 22 packages. Choose a fresh destination under the private lab root. The builder checks the plane matrices against the existing crossing coordinates, pixel pitch and crop origins, then appends the derived image comparisons. Keep the resulting HTML and its receipt private.

```sh
umask 077
"$P" "$E/projection_review.py" "$GOLD" "$NEURAL" "$CORD" "$PROJECTION"
```
