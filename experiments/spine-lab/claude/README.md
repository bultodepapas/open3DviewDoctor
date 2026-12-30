# Claude Ortho: one volume from every T2 stack

[Task index](../../../docs/guide/index.md) · [Core](ortho_core.py) · [Intersection bars](ortho_cross.py) · [Several exams](#several-exams) · [Tests](test_ortho.py), [union tests](test_ortho_union.py) · [Synthetic trial](claude-results/trial.json) · [Blender scene](ortho_blender.py)

Claude Ortho is a parallel lab model. It sits beside the [Variational lab](../variational/README.md) and changes none of its files. It estimates one grayscale volume from the sagittal, coronal and axial T2 stacks together, states a deviation for every voxel and builds a Blender scene in which each measured plane sits in its own place.

It is a model for pictures. It has no clinical validation, names no tissue and measures nothing in a body. The real-scan numbers below come from one person: a lumbar study on which the model was built, and later a pelvis exam and a second lumbar exam. All outputs from that study stay in ignored folders or in the lab.

## What the earlier model left open

The Variational lab has 24 passes. Passes 15 to 20 estimate gray values between the sagittal planes. Reading its records gave four observations.

1. **Passes 16 to 20 score the same on the real scan.** The lab hides every third sagittal plane and predicts it. Linear interpolation scores 0.0739. Fusion 16 scores 0.0646. The ten models of pass 19 and Synthesis 20 score between 0.0646 and 0.0647. The same passes gained 10% to 70% on their simulated scenes. The simulator rewarded changes that the scan does not reward.
2. **The coronal stack never enters the estimate.** It is kept as a permanent test stack. A coronal plane crosses every gap between sagittal planes. It is the only direct measurement of what lies inside them.
3. **The stored pixels are interpolated.** Every stack is zero-filled in k-space to about twice its acquired matrix. Neighbouring pixels are copies of one another to a large degree. Noise estimates and pixel counts that treat them as independent are too optimistic.
4. **The surface passes work at the limit of the image estimate.** They move vertices by at most 0.8 mm under many hand-set thresholds, and late passes change the score by fractions of a percent. A better image estimate is the remaining lever.

Claude Ortho addresses 2 and 3 and tests 1 with a different kind of evidence.

## The model

All quantities are in millimetres and in the registered patient frame. Intensities are divided by the 0.25 to 99.8 percentile range of the retained reference planes.

**Lattice.** The unknown is a field `x` on a lattice. Its in-plane nodes are the reference stack's pixel centres after the zero-filling has been undone. `steps` nodes divide each plane spacing. A reference pixel then needs no in-plane interpolation.

**Undoing the zero fill.** [`acquired_matrix`](ortho_core.py) finds where the k-space energy of a stack stops. [`deinterpolate`](ortho_core.py) resamples each plane to that matrix in the Fourier domain. On the real stacks the acquired matrix is close to half the displayed one, and the round trip back to the displayed matrix has a mean absolute error of 0.0014.

**Observation.** Pixel `p` of stack `s` is

`y = g_s(p) · (A_s x)_p + e`, with `e ~ N(0, σ_s(p)²)`.

Row `p` of `A_s` is a point sample at the pixel centre, averaged by midpoint quadrature across the slice thickness. The reference stack has `g = 1`. Every other stack has a smooth quadratic gain `g_s`.

**Prior.** `x` has a Gaussian first-order prior on lattice differences with deviation `τ` per step along the gap and precision multiplied by 0.1 in the plane:

`−log p(x) = (1 / 2τ²) Σ (0.1 d₁² + 0.1 d₂² + d₃²)`.

**Solver.** The posterior mode solves one sparse symmetric system by conjugate gradients with a Jacobi preconditioner, started from linear interpolation of the reference planes. Posterior draws perturb every datum and every prior factor and solve the same system again.

### Intersection bars

A plane of one stack and a plane of another share a line. Around that line both stacks measured the same bar of tissue, each with its own thickness and without any interpolation between planes. [`bars`](ortho_cross.py) collects these pairs. Three things come from them.

- **Gain.** A robust polynomial fit of one stack against the other on the bars gives `g_s`. It does not depend on the reconstruction.
- **Error.** The absolute difference on the bars, blurred with a 6 mm Gaussian and converted to a deviation, is the local error `σ_s(r)` of one stack as a predictor of the other. It contains thermal noise, slice profile mismatch, flow, residual motion and gain error together.
- **A check that needs no hidden plane.** Bars are measured twice, so their agreement tests registration and gain before any model is fitted.

## What the scan showed

Each row is an experiment in [ortho_plans.py](ortho_plans.py). Scores are the mean absolute error on withheld sagittal planes 1, 4, 7, 10 and 13, the same on the strongest tenth of in-plane gradients, and the 95th centile. Linear interpolation scores 0.0739 / 0.1144 / 0.2387 and Fusion 16 scores 0.0646 / 0.1047 / 0.2105. These planes were used to choose the recipe.

| Plan | Question | Result | Kept |
| --- | --- | --- | --- |
| `first` | Does a 1 mm lattice with box pixels and an isotropic prior work? | 0.082 to 0.090. Worse than linear. | No |
| `diagnose` | Are the stacks registered well enough? | A rigid refit moves each stack by less than 0.3 mm and 0.6°. | Registration left as it is |
| `blur_or_slab` | Is the loss caused by the lattice, the slice model or the solver? | Lattice on the reference pixels and point sampling remove the in-plane loss. The sagittal stack alone still scores 0.0851. | Lattice and sampling |
| `coupling` | Does the isotropic prior erase detail in the gap? | Yes. Its interpolant is harmonic. With in-plane precision 0.1 the sagittal stack alone scores 0.0722. | Anisotropic prior |
| `flat_error`, `flat_error_grid` | What error should the other stacks carry? | At thermal noise they hurt. One flat error of 0.055 gives 0.0638 / 0.0981 / 0.2041. | Replaced by the next row |
| `bar_error` | Does the local error from the bars help? | 0.0606 / 0.0958 / 0.1909. Student-t residuals with 2 degrees of freedom give 0.0639. They clip the residuals that carry the information. | Bar error. No robust residuals |
| `tails_and_width` | Heavy-tailed prior? Wider slice profile? | Student-t prior 0.0597. Thickness 5 mm 0.0602 / 0.0934. Neither is clearly better than the Gaussian recipe at 0.0602. | No |
| `shading_and_motion` | Gain from the bars? A shift per plane? | Gain from bars 0.0601 / 0.0950 / 0.1889. Shifts per plane 0.0602 / 0.0939. | Gain from bars |
| `stack` | Does a blend with Fusion 16 beat both? | Weights 0.90 and 0.12. Mean error falls by 0.3% to 0.6% and the 95th centile rises on both sets that did not fit the blend. | No |

On the real scan the sagittal and coronal stacks agree on their bars with correlation 0.84 and a robust deviation of 0.057. Thermal noise alone would give about 0.008. The sagittal and axial stacks agree with correlation 0.95 and deviation 0.046. The disagreement is not uniform. By coronal plane it ranges from 0.025 to 0.11.

### Confirmation

The recipe was then frozen: `τ = 0.08`, in-plane precision 0.1, gain and error from the bars, five lattice steps per plane spacing. It was run on two other sets of withheld planes that had played no part in choosing it. [`ortho_rival.py`](ortho_rival.py) runs the unchanged Fusion 16 solver on the same planes. It reproduces that solver's recorded score on the first set exactly.

| Withheld planes | Linear | Fusion 16 | Sagittal only | All stacks, thermal error | **Claude Ortho** | Against Fusion 16 |
| --- | --- | --- | --- | --- | --- | --- |
| 1, 4, 7, 10, 13 (used for choices) | 0.0739 / 0.1144 / 0.2387 | 0.0646 / 0.1047 / 0.2105 | 0.0722 / 0.1124 / 0.2291 | 0.0707 / 0.1118 / 0.2354 | **0.0601 / 0.0950 / 0.1889** | −7% / −9% / −10% |
| 2, 5, 8, 11, 14 | 0.0768 / 0.1178 / 0.2487 | 0.0662 / 0.1085 / 0.2139 | 0.0745 / 0.1152 / 0.2361 | 0.0702 / 0.1153 / 0.2350 | **0.0599 / 0.0971 / 0.1883** | −10% / −10% / −12% |
| 3, 6, 9, 12, 15 | 0.0765 / 0.1199 / 0.2506 | 0.0662 / 0.1097 / 0.2167 | 0.0744 / 0.1179 / 0.2367 | 0.0699 / 0.1148 / 0.2280 | **0.0609 / 0.0977 / 0.1915** | −8% / −11% / −12% |

With sagittal and axial stacks only, the same recipe scores 0.0639, 0.0653 and 0.0657. Fusion 16 uses those same stacks. Most of the gain over it comes from letting the coronal stack in.

Three sets from one scan are not three independent trials. They share the person, the session and the neighbouring planes.

## Synthetic trial

[`ortho_trial.py`](ortho_trial.py) simulates a session with [`ortho_phantom.py`](ortho_phantom.py): a trapezoid slice profile, k-space truncation, zero filling, Rician noise, a gain field and a rigid offset for each stack. Twelve seeds, four scene families, every method on the same data. `withheld` hides every third reference plane. `lattice` compares the whole estimate with the scene. The table gives the mean absolute error over seeds. The record holds every row and bootstrap intervals over seeds.

| Scene family | Score | Linear | Reference only | All, thermal error | All, robust residuals | **All, bar error** | Bar error, isotropic prior |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Blobs | withheld | 0.0328 | 0.0291 | 0.0196 | 0.0189 | **0.0170** | 0.0142 |
| Blobs | lattice | 0.0240 | 0.0232 | 0.0241 | 0.0237 | **0.0214** | 0.0174 |
| Blobs, conflict | withheld | 0.0328 | 0.0291 | 0.0223 | 0.0208 | **0.0185** | 0.0159 |
| Blobs, conflict | lattice | 0.0240 | 0.0232 | 0.0258 | 0.0253 | **0.0215** | 0.0177 |
| Sheets | withheld | 0.0549 | 0.0697 | 0.0678 | 0.0677 | **0.0586** | 0.0781 |
| Sheets | lattice | 0.0375 | 0.0414 | 0.0589 | 0.0671 | **0.0414** | 0.0700 |
| Sheets, conflict | withheld | 0.0549 | 0.0697 | 0.0752 | 0.0735 | **0.0611** | 0.0815 |
| Sheets, conflict | lattice | 0.0375 | 0.0414 | 0.0666 | 0.0734 | **0.0419** | 0.0714 |

Read it with care.

- The bar error beats thermal error and robust residuals in every family, by about 10% to 43%. That part of the recipe holds across scenes.
- The prior ranking depends on the scene. Smooth blobs favour the isotropic prior. Thin oblique sheets favour the anisotropic one by 25% to 41%.
- On sheets Claude Ortho does not beat linear interpolation. It is 7% to 11% worse on withheld planes and 10% to 12% worse on the lattice. The interval for the first figure runs from 16% worse to 2% better. There the bars report a large disagreement, the other stacks get little weight, and what remains is close to the reference-only estimate.

The scene family decides the result, so the simulator cannot stand in for the scan. The claim rests on the withheld real planes, with the limits listed below.

## Stated deviation

[`ortho_build.py`](ortho_build.py) writes a deviation for every lattice node. It is the expected error of a sagittal slice of the acquired thickness centred on that node, in units of the contrast range. A withheld plane can check that quantity and no other. It is not the deviation of a point value, which the scanner never measures.

Two terms make it up.

- `spread` is the deviation of the slice average across 16 posterior draws.
- `travel` is the through-plane slope of the estimate times the distance to the nearest measured sagittal plane. It is the first-order error of carrying a value across the gap.

`sd² = a · spread² + b · travel²`. A Gaussian likelihood on the first set of withheld planes gives `a = 1.35` and `b = 0.26`. One factor, 0.95, then makes ±1.645 sd cover 90% of the errors on that set. The other two sets check it.

| Withheld planes | Coverage of the 90% interval | From the draws alone | Rank correlation with the error | From the draws alone |
| --- | --- | --- | --- | --- |
| 1, 4, 7, 10, 13 (fitted) | 0.900 | 0.753 | 0.47 | 0.13 |
| 2, 5, 8, 11, 14 | 0.903 | 0.755 | 0.47 | 0.12 |
| 3, 6, 9, 12, 15 | 0.897 | 0.751 | 0.46 | 0.13 |

The draws alone understate the error and barely rank it. They know where the planes are and nothing of what lies between them. The second term carries the ranking.

The order is right. The level is rougher. On planes 2, 5, 8, 11 and 14 the fifths of the stated deviation average 0.054, 0.059, 0.065, 0.082 and 0.150. The mean absolute errors there are 0.024, 0.039, 0.056, 0.078 and 0.095. A normal error has a mean absolute value of 0.8 deviations, so the lowest fifth is overstated about twofold and the highest by about a quarter. A monotone map fitted on the first set brings stated and observed root-mean-square error within 0.003 of each other on the other two sets. The delivered volume does not use that map. Its gaps are half as wide as the withheld ones and most of its deviations fall below the range the map has seen.

In the delivered volume the stated deviation is 0.017 on the measured planes, close to the thermal noise of 0.015, and about 0.06 halfway between two planes. Its median is 0.032. The linear growth of `travel` with distance was tested at one distance only. It is an assumption everywhere else.

## Several exams

Everything above uses one exam. The same person has two more: a pelvis exam, called P here, and a lumbar exam of the same day, called M. The exam the model was built on is L. [`ortho_dicom.py`](ortho_dicom.py) reads P and M from their single-frame series. A series with several separately angled groups of planes becomes one stack per group. [`ortho_exams.py`](ortho_exams.py) holds the plans and [`ortho_union.py`](ortho_union.py) the steps they share.

### The frozen recipe on the other exams

The recipe was not changed. One stack is the reference and every third plane of it is withheld, three times over. Scores are the mean over the three sets.

| Exam and reference | Linear | Reference only | All stacks, thermal error | Frozen recipe | Against linear |
| --- | --- | --- | --- | --- | --- |
| P, axial, 45 planes | 0.0531 / 0.0920 / 0.1863 | 0.0530 / 0.0995 / 0.1768 | 0.0582 / 0.1144 / 0.1942 | **0.0508 / 0.0988 / 0.1687** | −4% / +7% / −9% |
| P, coronal, 24 planes | 0.0667 / 0.1228 / 0.2437 | 0.0626 / 0.1211 / 0.2199 | 0.0686 / 0.1609 / 0.2446 | **0.0545 / 0.1200 / 0.1890** | −18% / −2% / −22% |
| M, coronal, 15 planes | 0.0889 / 0.1548 / 0.3044 | 0.0842 / 0.1459 / 0.2829 | 0.0903 / 0.1726 / 0.3091 | **0.0774 / 0.1417 / 0.2555** | −13% / −8% / −16% |
| M, sagittal, 15 planes | 0.0809 / 0.1454 / 0.2831 | 0.0789 / 0.1427 / 0.2686 | 0.0864 / 0.1745 / 0.2917 | **0.0708 / 0.1350 / 0.2361** | −12% / −7% / −17% |

The mean error and the 95th centile fall on all four references. The error on the strongest gradients falls less, and on the axial reference of exam P it is 7% above linear interpolation. That reference has only one other T2 stack beside it. Other stacks at thermal error do harm on every reference, as they did on exam L. The error from the bars is what makes them useful.

### One frame for two exams

The person lay down again for each exam, so the scanner frames are unrelated. On the bars between exam P and the other two the correlation is 0.07 and 0.09 with the frames as they are.

[`coarse`](ortho_union.py) tries 63 rotations on 3 mm volumes and finds the best shift for each by masked correlation. [`refine`](ortho_union.py) then searches the six rigid parameters for the highest correlation on the intersection bars. Bars compare measured pixels with measured pixels and never interpolate across a gap.

| Moved exam | After the coarse search | After refinement | Robust deviation on the bars, by pair of stacks |
| --- | --- | --- | --- |
| M, same day | 0.705 | 0.733 | 0.063 to 0.169 |
| L, another day | 0.502 | 0.597 | 0.110 to 0.196 |

The two T2 stacks of exam P agree with each other at correlation 0.94 and deviation 0.058. No rigid move brings a second exam that close. In checkerboard pictures of the moved sagittal planes against exam P the sacrum, the vertebrae and the canal line up and the bowel and bladder do not. A rigid move can match one rigid part and not a body that lay down twice.

### Does a second exam lower the error?

`mix` moves every exam into the frame of one home exam and fuses them. A guest pixel carries its thermal noise, the bar error inside its own exam and, where the home reference measured, the local bar error between the two exams. Scores are on withheld planes of the home reference, mean of three sets.

| Home | Own exam | With exam P | With exam M | With exam L | With both |
| --- | --- | --- | --- | --- | --- |
| P | 0.0508 / 0.0988 / 0.1687 | | 0.0554 / 0.1025 / 0.1801 | 0.0544 / 0.1031 / 0.1772 | 0.0580 / 0.1057 / 0.1864 |
| M | 0.0708 / 0.1350 / 0.2361 | 0.0692 / 0.1326 / 0.2271 | | 0.0755 / 0.1387 / 0.2391 | 0.0744 / 0.1370 / 0.2350 |
| L | 0.0603 / 0.0966 / 0.1896 | 0.0604 / 0.0973 / 0.1886 | 0.0631 / 0.0996 / 0.1936 | | 0.0636 / 0.1006 / 0.1941 |

One guest exam raises the mean error in four pairings of six and leaves it unchanged in one. Two guests are never better than the better one. The exception is exam P as a guest of exam M: same day, and the exam with the most planes. There the mean error falls by 2%, and by 5% where exam P covers the withheld pixels.

The between-exam error is not independent from pixel to pixel. Posture differs smoothly, so neighbouring guest pixels are wrong together and a sum of independent errors understates them. `doubt` multiplies that term. The table gives the mean error.

| Home and guest | Doubt 1 | 2 | 4 | 8 | 16 | Own exam |
| --- | --- | --- | --- | --- | --- | --- |
| P with M | 0.0554 | 0.0515 | 0.0506 | 0.0507 | 0.0507 | 0.0508 |
| M with P | 0.0692 | 0.0699 | 0.0706 | 0.0708 | 0.0709 | 0.0708 |
| L with P | 0.0604 | 0.0600 | 0.0602 | 0.0603 | 0.0604 | 0.0603 |

More doubt removes the harm to exam P and also the gain to exam M. No pairing at any doubt is more than 2% below its own exam. Inside the slab that an exam measured, a second exam adds almost nothing to the intensity estimate. What it adds is the region the first exam never covered.

### Union

`union` builds one volume in the frame of exam P that also holds exam M. The lattice of exam P grows along its plane normal until it holds the guest stacks. Doubt is 4, the smallest value at which exam M did no harm on the first withheld set of exam P. Where exam P did not measure, exam M is trusted as in its own exam.

The first build kept the prior of the single-exam model everywhere: stiff along the plane normal of the home reference, loose in its plane. Above exam P that is the wrong way round. The stack that measured there is the coronal stack of exam M, and the prior smoothed along its planes and left its gaps loose. A cut through that build showed the blur. [`prior_weights`](ortho_union.py) now gives each lattice node the stiff axis of the stack that leads there: the home reference on its own lattice, elsewhere the first guest stack that measured. `beyond` withholds every third plane of the coronal stack of exam M and scores it where exam P did not measure.

| Withheld coronal planes of exam M | Linear | Prior of the home reference | Prior of the leading stack |
| --- | --- | --- | --- |
| 1, 4, 7, 10, 13 | 0.0961 / 0.1622 / 0.3309 | 0.0883 / 0.1550 / 0.2848 | **0.0817 / 0.1407 / 0.2675** |
| 2, 5, 8, 11 | 0.0848 / 0.1512 / 0.2895 | 0.0829 / 0.1459 / 0.2618 | **0.0748 / 0.1335 / 0.2385** |
| 3, 6, 9, 12 | 0.0954 / 0.1521 / 0.3225 | 0.0867 / 0.1529 / 0.2769 | **0.0793 / 0.1362 / 0.2511** |

The change was made after looking at a picture and then scored on all three sets. None of them chose it. On the lattice of exam P the two priors are the same, so the scores of the earlier sections stand.

The lattice has 186 × 208 × 441 nodes of 1.06 × 1.11 × 0.88 mm and spans 196 × 230 × 388 mm. Exam P reaches the lowest 211 mm. Exam M alone fills 36% of the nodes, exam P alone 21%, both 30% and neither 13%.

**Stated deviation.** `calibrate` fits the two weights on the first withheld set of exam P: 0.43 for `spread`, 0.79 for `travel` and a factor of 0.91. On the other two sets the 90% interval covers 0.902 and 0.901 of the errors and the rank correlation with the error is 0.56. Beyond exam P the same model is used with two changes. The slice lies across the stack that leads at each node, and `travel` is measured from that stack's planes. `reach` checks this on withheld coronal planes 1, 4, 7, 10 and 13 of exam M, where exam P did not measure. The 90% interval covers 0.870 of the errors and the rank correlation is 0.53. The fifths of the stated deviation average 0.036, 0.042, 0.056, 0.088 and 0.205 and the mean absolute errors there are 0.025, 0.042, 0.058, 0.082 and 0.128. The model carries over roughly. It is a little short in the middle and it was checked on one set only.

In the delivered union the stated deviation has a median of 0.016 on the lattice of exam P, with 5% of nodes below 0.008 and 5% above 0.081. Beyond exam P the median is 0.028, with 5% below 0.020 and 5% above 0.071. An earlier build measured `travel` from the nearest plane of any guest stack, trusted or not, and stated a median of 0.021 there.

**What the pictures show.** The Blender scene of the union was rendered with every measured plane beside the estimate on the same rectangle.

- Inside exam P the estimate matches the axial and coronal cards of exam P closely.
- The vertebrae, discs and canal of exam M continue those of exam P across the upper edge of exam P without a step in position. There is a step in brightness. One number ties the brightness of exam M to exam P, and the two exams were shaded differently.
- Above exam P the estimate matches the coronal cards of exam M. On the sagittal and axial cards of exam M the same structures are in the same places, and the estimate is visibly coarser than the card. It has the resolution of the coronal stack there: about 1 mm in its planes and 5.2 mm across them. The sagittal stack is weighted by its bar error and sharpens little.
- In front of and behind the coronal slab of exam M only its sagittal planes measured, and to the sides of those nothing did. The estimate there is blocks.
- Below the upper edge of exam P, oblique edges show steps at the 4.4 mm spacing of the axial planes of exam P when cut coronally or sagittally.
- The haze volume saturates. Fat is bright over the whole pelvis and the haze adds along the line of sight.

Exam L is not in the union. Outside exam P nothing would settle the disagreement between two guest exams, and the model has no term for it.

## Blender scene

[`ortho_blender.py`](ortho_blender.py) runs inside Blender 4.4 or later and needs only NumPy and the bundled `openvdb` module. The scene is in metres in the frame where the project's glTF models land after import: x to the patient's left, y to the back, z up.

- **Cut planes.** Three planes carry a material that converts the world position of each shaded point to lattice coordinates and reads the fused volume from an image atlas with trilinear interpolation. Move or rotate a plane and it shows the estimate at its new place. Scrubbing the timeline sweeps the three planes through the volume. A second material tints the stated deviation in orange.
- **Measured planes.** Every plane of every T2 stack is an image card at its own position with its own pixels. A build from several exams has cards for every stack of every exam, named by exam and series. Each card has a twin on the same rectangle that shows the fused estimate. Toggle between them to compare a measurement with the estimate at the same place.
- **Volume.** The fused volume and its deviation are written as OpenVDB grids named `density` and `deviation`. The haze material is for context. It adds signal along the line of sight.
- **Level surface.** [`ortho_surface.py`](ortho_surface.py) extracts one intensity level of the fused volume. The colour is the first-order positional deviation `sd / |gradient|` in millimetres. The surface is a picture of bright signal and names no tissue. Where bright signal is a thin layer the surface shows teeth at the plane spacing. They are the gaps between planes made visible. The surface is hidden when the file opens.
- **Context.** An earlier model can be imported beside the volume with `--context`.
- **Cameras.** Front, back, left, right, above and two oblique views, all orthographic.

Gray values are emitted as stored, under the `Standard` view transform. Each stack's cards use that stack's own display window, so brightness is not comparable across stacks.

Placement was checked on the real scan by rendering each measured card and its fused twin from the same camera. The same structures fall in the same places for the sagittal, coronal and axial stacks, from the front and from the back. The check is visual.

## Reproduce

Light checks, on any machine:

```sh
.venv/bin/python -m pytest experiments/spine-lab/claude -W error -o addopts=
.venv/bin/ruff check experiments/spine-lab/claude
```

The synthetic trial runs 48 sessions with seven methods each. Run it in the lab container.

```sh
cd experiments/spine-lab/claude && python ortho_trial.py
```

Private runs need a registration table, a folder with one NIfTI file per stack and the crop of the reference stack. `TABLE` is a JSON file with `stacks.<name>.matrix`, `thickness`, `seq` and `accepted`. `CROP` is a JSON file with `crop_affine` and `crop_shape`. Write `OUT` to an ignored folder or to the lab.

```sh
python ortho_local.py TABLE VOLUMES CROP OUT --steps 5 --plan confirm
python ortho_build.py TABLE VOLUMES CROP OUT/build
python ortho_cards.py TABLE VOLUMES CROP OUT/build
python ortho_surface.py OUT/build --level 0.8
blender -b -P ortho_blender.py -- OUT/build OUT/scene --context model.glb --shots
```

The plans for several exams take two folders of single-frame series beside the inputs above. They need `pydicom`. Run them in this order, because `register` writes the moves that the later plans read.

```sh
python ortho_exams.py alone OUT --pelvis SERIES_P --second SERIES_M --table TABLE --volumes VOLUMES --crop CROP
python ortho_exams.py register OUT ...
python ortho_exams.py mix OUT ...
python ortho_exams.py doubt OUT ...
python ortho_exams.py beyond OUT ... --only M --doubt 4
python ortho_exams.py calibrate OUT ... --only M --doubt 4 --draws 16
python ortho_exams.py union OUT ... --only M --doubt 4 --follow --draws 16
blender -b -P ortho_blender.py -- OUT/union-PM-follow OUT/scene --shots
```

`ortho_local.py --plan rival` and `--plan stack` also need the Variational lab and `src` on the Python path. `--only NAME` after `--shots` renders only the pictures whose name starts with `NAME`.

## Limits

- One person and three exams. The recipe was chosen on one exam and run unchanged on the other two.
- Exams are joined by one rigid move each. Soft tissue that lay differently is not matched, and the union shows the guest exam where it lay after that move.
- Above exam P the union is exam M alone, led by its coronal stack. Withheld coronal planes of exam M score it there. Nothing scores it on sagittal or axial planes.
- The stated deviation on measured planes of exam P is below that exam's thermal noise. The fit puts a weight of 0.43 on the draws and no withheld plane can check a measured one.
- The first set of withheld planes chose the recipe. Only the other two sets are confirmation, and they are not independent of the first.
- Hiding a plane doubles the gap to 8.8 mm. The delivered volume fills 4.4 mm gaps, which no test here scores directly.
- The score is intensity error on sagittal planes. It says nothing about the shape of any structure.
- The lattice covers the strip that the sagittal planes cover. The coronal and axial stacks extend beyond it and are not used there.
- The coronal stack is no longer an independent test once it enters the estimate.
- The gain is a smooth quadratic. The bar error mixes several causes and cannot tell them apart.
- No language model takes part in any estimate.

## Not done

- A prior aligned with image structure across the gap. The Variational flow variants gained nothing on the real scan, so this was not repeated.
- Gaussian primitives in place of a lattice. The published methods need a GPU and many more views than five thick stacks.
- A union in which the stacks of the guest exam are peers. Splitting each bar error between the two stacks that made it, or leading with the sagittal stack, might sharpen the sagittal view above exam P.
- A smooth brightness field between two exams in place of one number.
- A non-rigid move between exams.
- T1 and STIR stacks. They share the sagittal planes, so they add no information inside the gaps.
- A new segmentation of the fused volume.
