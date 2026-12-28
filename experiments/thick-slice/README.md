# Experiment: the shape between thick slices

Run on 2026-12-26 and 2026-12-27. Public data and generated phantoms only.

A routine 2D MRI has fine pixels and slices several millimetres apart. Repeating each slice until the next one gives a model that looks like stacked blocks. This experiment measures which deterministic processing brings the surface **between** slices closer to the truth, and by how much. The result is the stage `trasluz.prepare`.

## Findings

- **Shape-based interpolation reduces the mean surface error by about 40 % on 4.5 mm slices.** Vertebrae: 0.37 to 0.23 mm. Discs: 0.20 to 0.12 mm. Canal: 0.41 to 0.23 mm. Mean of eight patients, simulated slices, perfect outlines.
- **Linear interpolation of a label map does nothing.** Its label map equals the repeated slices voxel for voxel, because the larger share is always that of the nearer slice.
- **The worst point does not improve.** The largest error on vertebrae went from 3.3 to 3.6 mm. What lies entirely between two slices stays lost.
- **Narrow structures lose volume.** A 6 mm rod lying in 4.4 mm slices loses about 15 %, a 10 mm rod about 6 %. Repeating slices is right on average. Volumes must therefore come from the label map *before* this stage.
- **Fusing three stacks could halve the remaining error on vertebrae (0.24 to 0.13 mm), but only if they line up.** With 1 mm of misalignment the gain is gone. With 2 mm the result is worse than one stack alone.
- **Choosing the reach per structure, by hiding measured slices, brings the surface a little closer:** 3.0 % in the mean on ten held-out patients, 5.4 % on ten more, 1.6 % on eight torsos. It helps large rounded organs most (liver 13–18 %) and leaves discs, the canal and the pancreas as they were. The worst point gets slightly worse. Ribs get worse in the 95th percentile. [Details](#choosing-the-reach-per-structure).
- **Outlines moved to the image's own edges cut the surface error by 40 % on six held-out CT specimens** (0.396 to 0.236 mm in the mean). On MRI a second series, which had no part in the outline, confirms it in 31 of 32 structures. Against the SPIDER masks the gain is within noise. [Details](#outlines-at-the-resolution-of-the-image).
- **A registered second and third series bring vertebrae 6 % closer** (0.846 to 0.799 mm, five held-out patients, real model). Discs hardly change.
- **The result is tier B.** Nothing here adds a measurement.

## Data

SPIDER lumbar spine MRI, CC BY 4.0 [1][2]: eight patients with a T2 SPACE scan (slices 0.87–0.91 mm apart, pixels 0.45–0.52 mm) and masks of vertebrae, discs and spinal canal; 131 structures.

| Set | Patients | Used for |
| --- | --- | --- |
| Development | 142, 162, 209 | Choosing the rule |
| Held out | 5, 7, 11, 18, 22 | Looked at once, after the rule was fixed |

The held-out patients are the five lowest-numbered ones with a SPACE scan. Only their masks were fetched.

**The truth is the thin-scan mask.** Thick stacks are made from it, so outlines on the slices are perfect and the only error left is the one between slices:

- *4.5 mm*: every fifth thin slice (4.36–4.55 mm), three starting positions;
- *3.6 mm*: every fourth thin slice (3.49–3.64 mm), two starting positions;
- *published 3.3 mm*: the T2 mask of the dataset, for the four patients where it equals the resampled thin mask (Dice at least 0.997: 7, 18, 22, 162). In the other patients it does not (0.57–0.97), so it would mix in other errors;
- *with thickness*: as 4.5 mm, but each slice holds the most frequent label across its whole thickness.

## Method

Error is the exact distance between the surface of the result and the surface of the thin mask, in both directions, from 6,000 points drawn by area. The mean averages both directions. The 95th percentile (p95) and the largest value take the worse one. Two runs with identical surfaces but different points differ by about 0.01 mm in the mean. Values are averaged over structures and positions within a patient, then over patients.

| Candidate | Rule |
| --- | --- |
| Nearest | Repeat each slice. What the pipeline did until now |
| Linear | Interpolate each label's 0/1 map; the largest share wins |
| Surface | Smooth the blocky surface, moving points only across slices, at most half an interval |
| Shape, classic | Interpolate signed distances to the outline [3]; the largest positive one wins |
| Shape, limited | The same with distances limited to a multiple of the slice interval |
| Shape, limited, cubic | The same through four slices (Catmull-Rom) instead of two |
| Union first | Decide "any structure" first, then which one |
| Following shifts | Also match parts that moved sideways, up to one or two intervals |

## Choosing the rule (development patients)

Mean surface error in mm / volume change in %, 4.5 mm slices:

| Candidate | Vertebra | Disc | Canal |
| --- | --- | --- | --- |
| Nearest | 0.354 / +0.1 | 0.188 / 0.0 | 0.409 / +0.3 |
| Linear | 0.345 / +0.1 | 0.180 / 0.0 | 0.400 / +0.3 |
| Surface | 0.342 / +0.1 | 0.179 / 0.0 | 0.395 / +0.3 |
| Shape, classic | 0.243 / −5.3 | 0.133 / −3.6 | 0.342 / −10.1 |
| Limit 0.5 interval | 0.223 / −2.8 | 0.124 / −2.9 | 0.260 / −3.9 |
| Limit 0.5, union first | 0.231 / −1.6 | 0.128 / −1.9 | 0.284 / −0.3 |
| Limit 0.5, following shifts | 0.219 / −2.3 | 0.117 / −1.8 | 0.259 / −3.8 |
| **Limit 0.5, cubic (chosen)** | **0.205 / −1.5** | **0.117 / −1.8** | **0.244 / −2.5** |
| Limit 0.75, cubic | 0.194 / −1.9 | 0.119 / −1.9 | 0.233 / −3.3 |
| Limit 1, cubic | 0.193 / −2.0 | 0.123 / −2.0 | 0.242 / −4.1 |
| Limit 0.5, cubic, following shifts | 0.205 / −1.0 | 0.114 / −0.9 | 0.244 / −2.4 |

The volume change of the surface candidate is that of its label map; its mesh was not measured.

Why this one: wider limits gain at most 0.011 mm, close to the noise of the measurement, and cost more volume and shorter ends. Half an interval also has a plain meaning: a structure ends at most about half an interval past its last outline. Following sideways shifts did not lower the error enough to justify the extra code. It does reduce the loss of volume in vertebrae and discs, so it is the first thing to try again if thin processes matter more later.

## Result

All eight patients, mean / p95 / largest in mm (largest averaged over structures):

| Slices | Structure | Nearest | `trasluz.prepare` | Dice |
| --- | --- | --- | --- | --- |
| 4.5 mm | Vertebra | 0.370 / 1.38 / 3.29 | 0.227 / 1.09 / 3.62 | 0.929 → 0.953 |
| | Disc | 0.198 / 0.89 / 1.88 | 0.124 / 0.66 / 2.02 | 0.944 → 0.961 |
| | Canal | 0.411 / 1.50 / 16.0 | 0.233 / 1.05 / 16.4 | 0.925 → 0.955 |
| 3.6 mm | Vertebra | 0.309 / 1.21 / 2.23 | 0.211 / 0.87 / 2.52 | 0.941 → 0.960 |
| | Disc | 0.175 / 0.64 / 1.43 | 0.123 / 0.53 / 1.62 | 0.953 → 0.967 |
| | Canal | 0.348 / 1.32 / 18.1 | 0.231 / 0.93 / 18.4 | 0.937 → 0.960 |
| Published 3.3 mm (4 patients) | Vertebra | 0.344 / 1.04 / 2.80 | 0.269 / 0.84 / 3.01 | 0.938 → 0.955 |
| | Disc | 0.256 / 0.74 / 1.62 | 0.220 / 0.62 / 1.70 | 0.937 → 0.948 |
| | Canal | 0.354 / 1.04 / 10.1 | 0.259 / 0.75 / 10.2 | 0.939 → 0.958 |
| 4.5 mm with thickness | Vertebra | 0.363 / 1.35 / 3.33 | 0.225 / 1.06 / 3.51 | 0.931 → 0.954 |
| | Disc | 0.192 / 0.88 / 1.87 | 0.122 / 0.66 / 1.99 | 0.946 → 0.961 |
| | Canal | 0.416 / 1.49 / 22.9 | 0.242 / 1.10 / 23.4 | 0.926 → 0.955 |

Held-out patients alone, 4.5 mm: vertebra 0.380 → 0.240, disc 0.204 → 0.129, canal 0.413 → 0.226. The rule did not do worse on patients it was not chosen on.

The published masks also have coarser pixels (0.59 mm) than the thin scan, which adds an error within the slice that no interpolation between slices can remove.

Split by direction, vertebrae at 4.5 mm: across slices 0.200 → 0.116 mm, within the slice 0.189 → 0.126 mm.

The large values for the canal are not between-slice errors. In several patients its thin mask holds a few voxels far to the side, some separate from the canal, and thick slices miss them.

### The smoothed mesh a person sees

Here each display mesh is compared with the display mesh of the thin scan, so that smoothing is on both sides. Display smoothing as in the working tree of 2026-12-27 (`smooth.py`, SHA-256 starting `f732698c`); it was still being changed. Mean / p95 in mm, eight patients:

| Slices | Structure | Nearest, smoothed | `trasluz.prepare`, smoothed |
| --- | --- | --- | --- |
| 4.5 mm | Vertebra | 0.448 / 1.70 | 0.313 / 1.27 |
| | Disc | 0.256 / 1.12 | 0.177 / 0.70 |
| | Canal | 0.499 / 1.87 | 0.315 / 1.23 |
| 3.6 mm | Vertebra | 0.337 / 1.30 | 0.246 / 0.99 |
| | Disc | 0.198 / 0.79 | 0.145 / 0.53 |
| | Canal | 0.381 / 1.46 | 0.260 / 1.09 |

Strong smoothing of the blocky mesh does not replace interpolation. For scale: smoothing the thin scan's own mesh moves its surface by 0.11–0.13 mm on average.

`look.py` draws case 162 the three ways side by side. With repeated slices the blocks are plain to see. Filled in, they are gone and the shapes resemble the thin scan, except that fine relief is missing and some processes end bluntly.

### Phantoms

`tests/prepare/` checks spheres, tilted cylinders, a cone that ends between slices, a fork and two halves in contact against their formulas, at intervals of 3, 4.4 and 5 mm and four slice positions. The mean error falls by 16–58 %. The smallest gain is for a cylinder tilted 20° at 3 mm, whose flat ends dominate.

## Where it fails

| Case | What happens | Where it shows |
| --- | --- | --- |
| Lies between two slices | Absent from the result, as from the scan | No entry in the record |
| Flat end | Up to half an interval too long or too short, never known which | Test: errors of both signs up to 0.5 interval |
| Narrow, lying in the slice plane | Loses volume (table below) | `volume_change_pct` in the record |
| Thin and steeply oblique | Moves more than its width between slices and breaks into pieces | Test: 3 mm rod at 60° |
| Seen on a single slice | Becomes a small lens | `measured_slices` is 1 |

Rod lying in the slice plane, slices 4.4 mm apart (simulated), 16 positions, volume change in % / mean error in mm:

| Width | Nearest | `trasluz.prepare` |
| --- | --- | --- |
| 4 mm | +7.4 / 0.74 | −19.6 / 0.60 |
| 6 mm | −0.8 / 0.67 | −15.6 / 0.53 |
| 8 mm | +1.8 / 0.68 | −8.6 / 0.46 |
| 10 mm | +0.8 / 0.66 | −6.4 / 0.43 |
| 16 mm | +0.1 / 0.63 | −3.3 / 0.40 |
| 24 mm | +0.2 / 0.59 | −1.5 / 0.37 |

The surface comes closer to the truth while the volume moves away from it. Vessels are the structures this concerns. SPIDER has none, so this was found on phantoms, after the rule was chosen.

## Choosing the reach per structure

Added on 2026-12-27. Every figure above was measured with one reach for all structures: a distance counts up to half a slice interval. The table of development patients already showed that a longer reach suits some structures and not others. The study itself can say which, because its slices are measured.

**The test.** For each structure, every slice of the scan with a neighbour on both sides is hidden in turn and predicted from the slices one and three steps away, by the same rule that fills the real gaps. The error is the mismatched area divided by the length of the measured outline. Three reaches compete: 0.5, 0.75 and 1 interval. Another reach than 0.5 is used only if it predicts at least 5 % better. A structure with fewer than five outlines is not tested and keeps 0.5. The measured slices stay unchanged whatever is chosen.

The hidden gaps are twice as wide as the real ones, so the test's error is not the accuracy of the model. It ranks the reaches.

**Where two structures touch.** With two different reaches a thin gap can open between them. So where one structure follows on another with a different reach, and neither claims a voxel, the usual reach decides it. A first version filled every voxel that carried a label on both slices. It harmed the canal on the development patients (0.316 to 0.328 mm) and was dropped.

**Data.** The truth is a thin label map, slices are left out of it, and the outlines are perfect. Errors compare the display mesh with the display mesh of the thin map.

| Set | Patients | Slices | Used for |
| --- | --- | --- | --- |
| Development | SPIDER 142, 162, 209; Pancreas-CT 2–4 | 4.4–5 mm, one position | Choosing the 5 % and the rule for touching structures |
| Held out | SPIDER 5, 7, 11, 18, 22; Pancreas-CT 5–9 | 3.6–5 mm (patient 7: 12 and 15 mm), five positions | Opened after the rule was fixed. The patients of [report 10](../../docs/research/10-agent-as-modeller.md) |
| Fresh | Pancreas-CT 10–14, 16–20 | 5 mm, three positions | Never used before |
| Torsos | 8 subjects of the TotalSegmentator small subset | 4.5 mm from a 1.5 mm grid, three positions | Vessels, ribs, hip bones, colon. Never used before |

**Result.** Reach 0.5 for all (before) → chosen, in mm. Averaged over structures and positions within a patient, then over patients:

| Set | Structure | Mean | p95 | Worst point |
| --- | --- | --- | --- | --- |
| Held out | Vertebra | 0.306 → 0.295 | 1.20 → 1.19 | 3.55 → 3.72 |
| | Disc | 0.175 → 0.175 | 0.64 → 0.64 | 1.86 → 1.86 |
| | Canal | 0.283 → 0.283 | 1.00 → 1.00 | 10.7 → 10.7 |
| | Liver | 0.353 → 0.307 | 1.40 → 1.28 | 5.60 → 5.72 |
| | Spleen | 0.275 → 0.249 | 0.91 → 0.81 | 3.20 → 3.29 |
| | Stomach | 0.630 → 0.594 | 2.28 → 2.26 | 7.07 → 7.13 |
| | Left kidney | 0.289 → 0.284 | 1.06 → 1.05 | 4.61 → 4.70 |
| | Gallbladder | 0.447 → 0.441 | 1.64 → 1.63 | 4.55 → 4.54 |
| | Duodenum | 0.323 → 0.321 | 1.20 → 1.20 | 4.51 → 4.54 |
| | Pancreas | 0.663 → 0.663 | 2.31 → 2.32 | 6.77 → 6.78 |
| | Esophagus | 0.423 → 0.427 | 1.83 → 1.86 | 4.39 → 4.43 |
| | **All** | **0.334 → 0.324** | **1.25 → 1.23** | **4.16 → 4.23** |
| Fresh | Liver | 0.327 → 0.267 | 1.24 → 1.07 | 5.00 → 5.12 |
| | Spleen | 0.281 → 0.248 | 0.93 → 0.82 | 2.59 → 2.66 |
| | Stomach | 0.426 → 0.366 | 1.53 → 1.41 | 3.96 → 3.99 |
| | Left kidney | 0.286 → 0.282 | 1.08 → 1.09 | 5.39 → 5.64 |
| | Gallbladder | 0.481 → 0.474 | 1.59 → 1.58 | 3.47 → 3.54 |
| | Duodenum | 0.338 → 0.335 | 1.24 → 1.24 | 4.28 → 4.37 |
| | Pancreas | 0.666 → 0.665 | 2.30 → 2.30 | 6.48 → 6.48 |
| | Esophagus | 0.436 → 0.437 | 1.94 → 1.94 | 4.92 → 4.96 |
| | **All** | **0.405 → 0.383** | **1.48 → 1.42** | **4.51 → 4.59** |
| Torsos | Colon | 0.289 → 0.260 | 0.92 → 0.82 | 2.96 → 3.10 |
| | Hip bone | 0.302 → 0.298 | 0.98 → 0.97 | 2.98 → 3.02 |
| | Kidney | 0.331 → 0.327 | 1.07 → 1.07 | 2.78 → 2.85 |
| | Aorta, vena cava | 0.217 → 0.216 | 0.83 → 0.82 | 2.34 → 2.42 |
| | Iliac vessels, portal and splenic vein | 0.316 → 0.313 | 0.95 → 0.95 | 3.46 → 3.56 |
| | Rib | 0.291 → 0.288 | **0.88 → 0.94** | 6.00 → 6.21 |
| | **All** | **0.291 → 0.287** | **0.92 → 0.93** | **3.78 → 3.90** |

- **The mean repeats.** It fell in 26 of the 28 patients. One did not change (patient 7, with gaps of 12 and 15 mm) and one got 0.5 % worse (spine 11).
- **The 95th percentile repeats on the two sets of organs and spines, not on the torsos.** There the ribs get worse, by 0.06 mm: 80 of 96 took the longest reach, which their hidden slices favoured.
- **The worst point gets slightly worse on every set,** by 0.07 to 0.12 mm on average.
- **Per structure and position,** of 1,218: 290 came closer by more than 5 %, 17 moved away by more than 5 % (8 vertebrae, 7 ribs, an esophagus, a gallbladder).
- **One longer reach for all is no substitute.** Reach 1 for all has a similar mean (0.329, 0.383, 0.285 mm for the three sets) but a worse 95th percentile (1.29, 1.46, 0.94), a worse worst point and more lost volume.

**Volume of narrow structures,** the known weak point. Change of the filled map against the thin map, in %:

| Structure | Reach 0.5 | Chosen | Reach 1 for all |
| --- | --- | --- | --- |
| Iliac vessels, portal and splenic vein (torsos) | −0.5 | −0.5 | −2.1 |
| Rib (torsos) | −4.9 | −5.1 | −5.2 |
| Canal (held out) | −2.2 | −2.2 | −3.5 |
| Esophagus (held out / fresh) | −2.0 / −2.4 | −2.1 / −2.5 | −2.6 / −3.3 |
| Pancreas (held out / fresh) | −1.6 / −1.2 | −1.7 / −1.2 | −2.4 / −2.2 |
| Vertebra (held out) | −1.5 | −2.0 | −2.2 |
| All (held out / fresh / torsos) | −1.3 / −0.8 / −1.7 | −1.4 / −0.9 / −1.7 | −1.7 / −1.2 / −2.3 |

Phantom rods 3 to 16 mm wide, slices 4.4 mm apart, tilted 0 to 90°: the choice is never more than 0.5 points worse, and better at 30 to 45° (6 mm at 45°: −6.3 to −3.6 %). It does not repair the weak point. A rod in the slice plane loses what it lost before, and rods of 3 to 4 mm at 45° or more still lose 13 to 32 %. Volumes still come from the label map before this stage.

**Few slices.** In the sets above, 10 of 1,218 cases had fewer than five outlines, all of them on torsos. They keep the reach they had.

**Run time.** Three torsos of 107 to 109 structures, 510 × 510 to 622 × 622 pixels of 0.75 mm, 144 to 175 slices 4.5 mm apart: 11.3–13.0 s without the choice, 21.5–23.0 s with it, so 9 to 11 s more. A lumbar spine of 15 structures (272 × 120 × 54): 0.2 s and 0.4 s. Median of three runs, one thread; other work kept about three of the ten CPUs busy.

**Record.** `interpolation.json` holds, per structure, `reach_intervals` and `hold_out`: the result (`other_reach_predicts_better`, `usual_reach_kept`, `too_few_slices`), how many slices were hidden, and the error of each reach. The gate `measured_slices_unchanged` carries the two counts.

**Not measured:** outlines from a segmentation model, whose errors differ from slice to slice and could disturb the choice; real thick scans; limbs and heads.

## Three stacks: how much could fusion add?

Sagittal, coronal and axial stacks were cut from the same thin mask, 4.2–4.6 mm apart, each interpolated by the chosen distance limit with straight lines between slices. Mean surface error in mm, eight patients:

| Combination | Vertebra | Disc | Canal |
| --- | --- | --- | --- |
| Sagittal alone | 0.244 | 0.124 | 0.241 |
| Best single stack | 0.227 (coronal) | 0.124 (sagittal) | 0.114 (axial) |
| Union / intersection | 0.239 / 0.417 | 0.273 / 0.456 | 0.242 / 0.376 |
| Two of three agree | **0.126** | 0.112 | **0.114** |
| Weighted by distance to the slice | 0.144 | 0.163 | 0.139 |
| Weighted, sagittal and coronal | 0.153 | **0.090** | 0.205 |
| Two of three, 1 mm misaligned | 0.260 | 0.296 | 0.246 |
| Two of three, 2 mm misaligned | 0.389 | 0.437 | 0.335 |

The misaligned rows move the coronal stack along the body and the axial stack front to back, directions in which each is sharp.

This is an upper limit: perfect outlines, full coverage by all three stacks, no distortion. Real axial stacks often cover only some levels. Fusion is worth building only after a registration step that is shown to reach well below 1 mm. A shared scanner coordinate system does not promise that, because people move between series.

## How to state the uncertainty

Error of the two ends of a structure along the slice axis, in slice intervals, after `trasluz.prepare`:

| Slices | Structure | Median | p95 | Largest | Within half an interval |
| --- | --- | --- | --- | --- | --- |
| 4.5 mm | Vertebra | 0.20 | 0.40 | 0.60 | 98 % |
| | Disc | 0.20 | 0.40 | 0.60 | 99 % |
| 3.6 mm | Vertebra | 0.13 | 0.38 | 0.58 | 98 % |
| | Disc | 0.13 | 0.38 | 0.38 | 100 % |

Proposal, for the owner of [accuracy-and-verification.md](../../docs/accuracy-and-verification.md) to decide:

1. **Keep "± one slice interval" for measurements along the slice axis.** With perfect outlines half an interval covers 98–100 % of the ends of vertebrae and discs. Real outlines are not perfect: missing a structure on its last slice moves the end by one more interval. The canal shows that thin parts can be off by much more.
2. **Interpolation does not shrink that figure.** It improves the surface on average, not the knowledge of where something ends.
3. **Keep tier B, "measured, with gaps filled in".** The wording is exact.
4. **Let the viewer mark the measured slices.** The surface now looks continuous, so the reader can no longer see where the slices were. `measured_output_slices` in the record gives their positions. At 4.5 mm filled to 0.9 mm, four fifths of the length is filled in. An optional overlay of the slice outlines is enough; it needs no change to the surface.

## Use in the pipeline

```python
done = interpolate_labels(labels, target_spacing_mm=1.0)  # done.volume, done.record
gate = check_measured_slices(labels, done)  # hard gate
```

- The check that labels and image share a grid, the orientation and anatomy gates, volumes and slice views use the **original** label map.
- Meshes and gate 5 use the **filled** map. Gate 5 then says only that the mesh matches the filled map. `check_measured_slices` supplies the other half: on every slice of the scan, the filled map equals the original.
- `needs_filling(labels, 1.25)` says when to run it.

The output fills the same box, keeps pixels, axis order and determinant sign, and never uses a label that both neighbouring slices lack.

## Limits

- **Perfect outlines.** Everything here isolates the error between slices. With a segmentation model, its own error comes on top and is usually larger.
- **One region.** Eight lumbar spines, one dataset. Nothing was measured on organs, vessels or limbs beyond the phantoms.
- **The truth has steps too**, about 0.9 mm across slices. Differences of a few hundredths of a millimetre mean nothing.
- **The published thick masks were made from the thin ones**, so they are not an independent second opinion.
- **Largest values are from sampled points**, not a strict maximum.
- **Not tested:** slices with gaps wider than their thickness, sheared grids (interpolation follows the grid axis there), registration of real stacks, whether readers understand marked slices.

## Outlines at the resolution of the image

Added on 2026-12-27. Everything above starts from perfect outlines. A segmentation model works on a 1.5 mm grid, and copied to pixels of 0.3 to 0.7 mm its outlines are staircases. Three changes were measured, each against a truth, before any became a default.

| Change | What it does | Where |
| --- | --- | --- |
| A. Refinement | Moves each outline, as one sheet, to the nearest edge of the image; by 1.5 mm at most. What a neighbourhood of about 20 mm moves in common is taken back: where a structure ends on average stays the model's decision. Where the image is flat, the outline stays | `trasluz.prepare.refine` |
| B. Fusion | Registers series in other planes, segments each by itself, and uses them between the slices only | `trasluz.fuse` |
| C. Surface between voxel centres | Draws the surface where the outline runs, not on voxel faces, and smooths within half a voxel of it | `trasluz.mesh.smooth` |

### Data and split

| Data | Truth | Start | Development | Held out |
| --- | --- | --- | --- | --- |
| Clinical CT of dry lumbar vertebrae (lumbarsr, CC BY 4.0 [6]), averaged to voxels of 0.53 x 0.53 x 1.05 mm with 20 HU noise added | Micro-CT of the same bone, 0.105 mm, used at 0.21 mm | Truth pushed about by a smooth random field of 0.5 mm, then sampled at 1.5 mm | 08 | 02, 05, 12, 17, 23, 27 |
| Knee MRI, 0.35 mm voxels (kneebones3dify [7]), thick series of 4 mm simulated in three planes | Masks drawn by a specialist | The same | 1 case | none |
| SPIDER [1], thick series of 4.5 mm simulated in three planes from T2 SPACE, coronal and axial after a made-up movement of up to 2 mm and 1.5 degrees per axis | Mask of the thin scan | The real model (TotalSegmentator `vertebrae_mr`, `total_mr`) | 142, 162, 209 | 5, 7, 11, 18, 22 |

The held-out data were measured more than once, because the code changed twice afterwards. The smoothing of C was changed for its looks (CT, mean 0.246, then 0.237 mm). Then a defect was removed: where two structures touch, the distance to the outline was taken to each structure's own outline and not to their common border. It showed on a public CT, where 7 of 47 structures failed gate 5; now none does. The table holds the last measurement. The defect changed the means here by 0.002 mm at most. The degraded start is easier than a real model's error: it has no gross mistakes.

### Result on held-out data

Distance to the true surface in mm, both directions, mean of cases. Ryzen 5 5500, NumPy 2.5.5, VTK 9.7.3, `trasluz` 0.0.1.

| Data | Way | Mean | p95 | Largest | Dice of the labels | Volume |
| --- | --- | --- | --- | --- | --- | --- |
| CT, 6 vertebrae | Before | 0.396 | 1.024 | 2.00 | 0.931 | −0.5 % |
| | C alone | 0.385 | 1.025 | 2.12 | not measured | −0.5 % |
| | A and C | **0.236** | **0.665** | **1.76** | **0.960** | +0.7 % |
| MRI, vertebrae of 5 patients, general model (TotalSegmentator) | Before | 0.857 | 2.350 | 5.98 | 0.708 | not measured |
| | C alone | 0.857 | 2.349 | 5.99 | not measured | not measured |
| | A and C | 0.846 | 2.375 | 5.99 | 0.711 | not measured |
| | A, B and C | **0.799** | **2.244** | 5.96 | 0.711 | not measured |
| MRI, discs of 5 patients, general model | Before | 1.132 | 2.674 | 5.34 | 0.771 | not measured |
| | C alone | 1.136 | 2.640 | 5.32 | not measured | not measured |
| | A and C | 1.124 | 2.639 | 5.40 | 0.773 | not measured |
| | A, B and C | 1.115 | 2.622 | 5.41 | 0.773 | not measured |

The Dice is that of the label map on the slices, which B does not change. For the MRI only parts that the model and the masks both outline are compared (within 3 mm), because the two do not mean the same processes; the largest values are cut by that rule and a volume would say nothing.

- **A** improved every one of the six CT specimens. Against SPIDER it improved three of five patients. Those masks lie about 0.7 mm from the steepest edge of their own image (measured, development patients), so they cannot show a gain of that size. This is why the next test exists.
- **B** improved the vertebrae of all five patients over A and C. An axial series alone gives most of it (0.813). For discs the gain is within noise (0.01 mm). Every structure passed gate 5. If one does not, the run fills it again without the other series.
- **C** alone changes no error that can be told from noise. It removes the steps. It is a matter of looks, held to the same limits.

### Do the edges agree? A test without a truth

`trasluz.verify.image_edges` measures the share of an outline that lies within 0.5 mm (or one pixel) of the steepest edge along its normal. On the image the outline was drawn with, a good value proves little. So outlines were refined on the real T2 of SPIDER and judged on the real T1 of the same patient, and the other way round, after registration. As a control, outlines were refined on the same image with its slices shuffled.

| Set | Judged on | Model's outline | Refined | Refined on shuffled slices | Structures better than the model's |
| --- | --- | --- | --- | --- | --- |
| Held out (5 patients) | Same image | 0.437 | 0.589 | 0.400 | 98 of 98 |
| | **Second series** (4 patients) | 0.393 | **0.485** | 0.377 | **31 of 32**; shuffled 10 of 32 |
| Development (3 patients) | Second series | 0.425 | 0.533 | 0.392 | 57 of 58; shuffled 11 of 58 |

Only 32 of 98 could be judged by the second series: its slices must lie close to those of the first, or it shows other tissue. One registration was refused.

### The spine model: bones are refined, discs, canal and cord are not

On MRI the vertebrae and discs of a run come from TotalSpineSeg, which works at 1 mm and not at 1.5 mm. The test above was repeated with its outlines. Share on an edge of the **second series**, mean of structures, and how many are better than the model's own outline:

| Set | Part | Model's outline | All refined | Refined as for a 1 mm model | Refined on shuffled slices |
| --- | --- | --- | --- | --- | --- |
| Development (3 patients) | Bones | 0.443 | 0.543 (43 of 44) | 0.533 (44 of 44) | 0.414 (13 of 44) |
| | Discs | 0.265 | **0.226** (19 of 38) | 0.291 (26 of 38) | 0.235 (17 of 38) |
| | Canal and cord | 0.473 | 0.466 (5 of 9) | 0.455 (4 of 9) | 0.471 (4 of 9) |
| Held out (4 patients) | Bones | 0.436 | **0.509 (29 of 29)** | 0.505 (29 of 29) | 0.404 (6 of 29) |
| | Discs | 0.364 | 0.380 (14 of 23) | 0.397 (20 of 23) | 0.340 (8 of 23) |
| | Canal and cord | 0.398 | 0.385 (4 of 8) | 0.375 (2 of 8) | 0.342 (1 of 8) |

The rule was chosen on the development patients: refine the bones, leave the rest as drawn (`left_as_drawn`). The held-out patients confirm it for the bones, and for canal and cord. For discs they do not decide: refining as for a 1 mm model did better in both sets and is the next thing to try, on patients not used here. SPIDER is part of that model's training data, so its own outlines are at their best here. No surface error against a mask is given for that reason.

### Between the slices: the spine model's own 1 mm map

The spine model draws on an even grid of 1 mm. Until now a run read its labels at the slices and filled the gaps by itself. Now, for the vertebrae and discs that no other series helps with, the model's own map says how the shape goes on between two slices (`trasluz.fuse.own`). On the slices it changes nothing. It is the model's reading and not a measurement; `prepare/interpolation.json` marks it as `model_between`. Hidden slices cannot test it, because the model saw them all. Two other tests were made.

**Against a truth**, held-out SPIDER patients (5, 7, 11, 18, 22), sagittal slices of 4.5 mm. Mean distance to the true surface in mm, mean of patients per level. "Series" is a simulated coronal and an axial series. "1 mm map" is the model's map drawn as it is.

| Level | n | Before | Refined, plain fill | Refined, 1 mm map between | Refined, series between | 1 mm map |
| --- | --- | --- | --- | --- | --- | --- |
| T10 | 3 | 0.782 | 0.768 | 0.751 | 0.723 | 0.718 |
| T11 | 5 | 0.637 | 0.618 | 0.585 | 0.582 | 0.578 |
| T12 | 5 | 0.600 | 0.580 | 0.536 | 0.541 | 0.534 |
| L1 | 5 | 0.644 | 0.633 | 0.596 | 0.583 | 0.582 |
| L2 | 5 | 0.697 | 0.697 | 0.643 | 0.626 | 0.616 |
| L3 | 5 | 0.643 | 0.645 | 0.605 | 0.586 | 0.585 |
| L4 | 5 | 0.627 | 0.599 | 0.560 | 0.548 | 0.567 |
| L5 | 5 | 0.642 | 0.608 | 0.596 | 0.590 | 0.602 |
| **Vertebrae** | 38 | 0.652 | 0.637 | **0.602** (36 of 38 better than the fill) | 0.591 (37 of 38) | 0.592 (30 of 38) |
| T10–T11 | 3 | 0.553 | 0.563 | 0.542 | 0.548 | 0.506 |
| T11–T12 | 5 | 0.688 | 0.693 | 0.677 | 0.681 | 0.640 |
| T12–L1 | 5 | 0.570 | 0.574 | 0.555 | 0.553 | 0.528 |
| L1–L2 | 5 | 0.687 | 0.692 | 0.667 | 0.680 | 0.632 |
| L2–L3 | 5 | 0.618 | 0.619 | 0.599 | 0.604 | 0.557 |
| L3–L4 | 5 | 0.591 | 0.597 | 0.584 | 0.581 | 0.563 |
| L4–L5 | 5 | 0.545 | 0.547 | 0.531 | 0.537 | 0.505 |
| L5–S1 | 5 | 0.628 | 0.636 | 0.612 | 0.624 | 0.582 |
| **Discs** | 38 | 0.613 | 0.618 | **0.599** (36 of 38) | 0.604 (34 of 38) | 0.567 (37 of 38) |

SPIDER is part of that model's training data, so these gains are likely too good. With the other series in place the map adds next to nothing (vertebrae 0.591 to 0.588), so it is used only where they are not.

**Against images nobody drew on** (`between.py`). Public spine studies outside SPIDER; whether the model was trained on them was not checked. The sagittal series was segmented and filled both ways. Then the images of the axial series, which had no part in either, were read at the surface away from the sagittal slices. Share of the surface on an edge there:

| Study | Used for | Vertebrae | Discs |
| --- | --- | --- | --- |
| Lumbar (Hitachi) | choosing | 0.292 to 0.324, 5 of 6 better | 0.234 to 0.273, 3 of 4 |
| Cervical (Toshiba) | choosing | 0.217 to 0.219, 6 of 9 | 0.205 to 0.219, 6 of 7 |
| Thoracic (Philips) | held out | 0.300 to 0.323, 3 of 3 | none could be judged |

Together 14 of 18 vertebrae and 9 of 11 discs gained. The surface pushed 1.5 mm aside did not (0.150 to 0.144, 0.165 to 0.161). This is a small set: of six studies, one was too coarse to refine, in one the registration was refused, and in one the spine model found nothing. The held-out part is three vertebrae. The canal gained in two studies and lost in one, the cord gained in one and lost in two, so both keep the plain fill. So does the sacrum: it could be judged in one study only (0.257 to 0.269).

Every structure passed gate 5 both ways. The step adds about 1.6 seconds to a public lumbar MRI. At the size of a whole spine the change cannot be seen.

For discs the 1 mm map drawn as it is was better than anything the pipeline makes from it. The next section follows that up.

### Discs and canal: the 1 mm map as it is

Run on 2026-12-27 (`discs.py`). Above, the map only says how the shape *departs* from the plain fill. Here it gives the shape between the slices itself; the slices stay as they are, and an outline may still not go further than half a pixel past those of both neighbours. The patients above were used to choose; 34, 35, 45 and 50 had no part in any choice.

| Structure | Patients | n | Departures (before) | As it is (now) | Better | Map outside the pipeline |
| --- | --- | --- | --- | --- | --- | --- |
| Discs | chosen on | 39 | 0.602 mm | 0.592 mm | 35 of 38 | 0.570 mm |
| Discs | **held out** | 31 | 0.605 mm | **0.590 mm** | 31 of 31 | 0.565 mm |
| Canal | all nine | 9 | 0.766 mm (plain fill) | **0.709 mm** | 9 of 9 | 0.701 mm |

"Better" counts pairs that could be compared. The canal's held-out part alone, in a first form of the rule: 0.743 to 0.686 mm, 4 of 4. So about a third of the gap to the map itself is closed. The rest is on the slices, where the labels are read from the map by the segmentation stage. Another blur of the map (0.3, 1.0, 1.5 mm) and a level that keeps the number of voxels were tried on the first five patients: none was clearly better.

Three more judges:

- *Edges of the thin scan*, which no model and no mask had a part in. Discs: 0.256 to 0.259 of the surface on an edge, better in 35 of 69. That is no evidence either way. Canal: 0.549 to 0.582, 9 of 9.
- *An axial series nobody used* (`between.py`, three studies): the canal gained in all three against the plain fill (0.409 to 0.522, 0.231 to 0.271, 0.362 to 0.373). Discs could be judged in one study only: 0.183 to 0.201, and 0.222 with the departures; three discs.
- *Gate 5*: no disc refused, one canal of nine. A refused structure goes back to the slices alone, as before.

**The cord stays with its slices.** There is no truth for it. On the edges of the thin scan the map was worse in all three development patients that could be judged and better in two of four others; on the axial series it gained in three of three. That does not decide it. A canal from the map beside a cord from the slices squeezed the cord in two of nine patients, so much that it was shown in steps. The canal is therefore taken from the map whole, cord included, and gets all of that but what the cord holds. After that no cord was shown in steps.

**Vertebrae** keep the departures. "Other series" and "map as it is" were tied (0.591 and 0.592 mm). A choice per structure by hidden slices cannot be made: the model saw every slice, so none can be hidden from its map.

SPIDER is training data of the spine model. All figures against its masks are likely too good.

### Muscles with ridges: labels put back beside their slice

Run on 2026-12-27. On thick sagittal series the back muscles come out with ridges one slice interval apart. A large part of that was not the model. TotalSegmentator 2.18.0 takes the images to its 1.5 mm grid with the centres of the first and last sample kept in place, and brings the labels back with the outer edges kept in place. On thick slices the two differ, so a slice gets the outline that the model saw beside it: by nothing in the middle of the series and by up to half the difference between interval and grid at the ends, in opposite directions. `there_and_back.py` shows it without a model:

| Slices | Second | A quarter in | Middle | Three quarters | Last but one |
| --- | --- | --- | --- | --- | --- |
| 23, 4.5 mm apart | +1.42 mm | +0.79 mm | 0.00 | -0.79 mm | -1.42 mm |
| 17, 5.0 mm apart | +1.56 mm | +0.84 mm | 0.00 | -0.84 mm | -1.56 mm |
| 15, 3.3 mm apart | +0.79 mm | +0.50 mm | 0.00 | -0.50 mm | -0.79 mm |
| 120, 1.5 mm apart | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |

The spine model does not have this fault: `there_and_back_spine.py` finds 0.000 mm on the way to its grid, and its labels are read by place.

**The remedy.** The images are filled in along the slice axis before the model gets them (cubic; an odd number of samples per slice, as near to 1.5 mm as that allows), and the labels are read at the slices of the scan (`trasluz.segment.handover`). The filled images are a private input of the model. They are not a measurement and are not kept.

Error is the distance between outlines on the slices of the scan (`handed_over.py`). "Better" and "worse" count changes above 0.01 mm. First, muscles outlined by hand: MyoSegmenTUM [8], ten people, a sagittal series of 17 slices, 5 mm apart, simulated from axial images.

| Muscles outlined by hand | People | n | Before | After | Better | Worse |
| --- | --- | --- | --- | --- | --- | --- |
| Back muscles | chosen on (4) | 8 | 11.44 mm | 9.59 mm | 7 | 1 |
| Psoas | chosen on (4) | 8 | 8.31 mm | 6.24 mm | 8 | 0 |
| Back muscles | **held out (6)** | 12 | 11.06 mm | **9.68 mm** | 11 | 1 |
| Psoas | **held out (6)** | 9 | 10.29 mm | **8.81 mm** | 7 | 2 |

The errors stay large. These are water images, blurred along the body by their 4 mm slices, and the model draws the muscles much smaller than the hand did. They say which way is better, not how good the model is on a clinical series.

Second, everything the model draws, on simulated 4.5 mm sagittal series of SPIDER patients. The goal is what the same model finds in the thin scan the series was made from. That is not a truth, but it has no thick slices. Held out (34, 35, 45, 50, 142):

| Group | n | Before | After | Better | Worse | Before to after, patients chosen on (5, 7, 11, 18, 22) |
| --- | --- | --- | --- | --- | --- | --- |
| Muscles | 22 | 4.00 mm | 2.82 mm | 14 | 8 | 3.54 to 2.07 mm, 14 better, 7 worse |
| of these, back muscles | 10 | 5.79 mm | 3.11 mm | 10 | 0 | 3.38 to 2.20 mm, 10 better |
| of these, iliopsoas | 10 | 1.47 mm | 1.49 mm | 3 | 7 | 1.63 to 1.71 mm, 3 better, 7 worse |
| Organs | 22 | 2.10 mm | 1.61 mm | 18 | 4 | 4.15 to 3.28 mm, 19 better, 9 worse |
| Vessels | 24 | 2.25 mm | 1.76 mm | 18 | 6 | 3.02 to 2.01 mm, 21 better, 6 worse |
| Other bones (hip) | 7 | 7.17 mm | 5.03 mm | 6 | 1 | 4.45 to 3.76 mm, 4 better, 1 worse |
| Spine, before the spine model | 20 | 0.90 mm | 0.83 mm | 11 | 6 | 0.80 to 0.75 mm, 16 better, 4 worse |

No group got worse, so the change holds for all of them. Within the groups some kinds did. The iliopsoas moved away from the model's own reading of the thin scan by 0.02 to 0.08 mm, and towards the hand's outline by 1.5 to 2 mm (15 of 17 muscles). Discs as `total_mr` draws them went from 0.55 to 0.60 mm on the held-out patients (one better, three worse); the spine model replaces them. The gluteus maximus went from 7.75 to 7.99 mm, two muscles that the scan cuts.

**What did not help** (`across.py`, SPIDER patients chosen on, 10 muscles each):

| Tried | Back muscles | Iliopsoas |
| --- | --- | --- |
| As it was | 3.38 mm | 1.63 mm |
| Outlines smoothed across slices, moved at most 0.3 mm | 3.39 mm | 1.64 mm |
| the same, at most 0.5 mm | 3.69 mm | 1.83 mm |
| the same, at most 1.5 mm | 3.98 mm | 2.09 mm |
| Mean with a mirrored run | 4.54 mm | 1.90 mm |
| Mean with a run shifted by half a voxel of the model | 4.32 mm | 1.86 mm |
| *Filled in before the model (adopted)* | *2.20 mm* | *1.71 mm* |
| Images taken to the model's grid on all three axes | 2.30 mm | 1.76 mm |
| Filled in, then smoothed by at most 0.5 mm | 2.45 mm | 1.87 mm |

Smoothing flattens ridges and makes the outline wrong: the muscle shrinks at its sides. It loses on the hand-outlined muscles too. The last row but one also removes a smaller mismatch within the slices, up to 0.45 mm at the border of an image with 0.6 mm pixels, and was no better.

Smoothing by less than half a pixel does not change a label, so it was tried on the finished surface in 3D (`even.py`, after the remedy). Held-out patients: back muscles 1.577 to 1.584 mm (3 of 10 better), iliopsoas 0.751 to 0.743 mm (7 of 10). The surface gets about a tenth less rippled. It was not adopted: for the back muscles, where the ridges are, it does not bring the surface nearer to anything.

**Back muscles and iliopsoas are no longer moved to the image's edges** on MR (`left_as_drawn`). That step made them less even from slice to slice, and no nearer:

| | As drawn, then moved (before) | As drawn (now) | Better |
| --- | --- | --- | --- |
| Surface, SPIDER chosen on: back muscles, iliopsoas | 1.249, 0.818 mm | 1.210, 0.794 mm | 8 of 10, 9 of 10 |
| Surface, SPIDER **held out** | 1.577, 0.751 mm | **1.553, 0.725 mm** | 8 of 10, 10 of 10 |
| Outline, by hand, chosen on | 9.75, 6.36 mm | 9.59, 6.24 mm | |
| Outline, by hand, **held out** | 9.69, 10.63 mm | **9.68, 10.44 mm** | |

The gain is about 2 to 3 % against the model's own reading of the thin scan and next to nothing against the hand. Other muscles were not measured and are still moved.

**What is left.** On the hand-outlined set a slice stands out from its neighbours by 2.3 mm in the back muscles (2.8 mm before; the hand 1.0 mm; held-out people, median second difference along the slices). So ridges get smaller and do not go away; on a public clinical lumbar series they can still be seen. Nothing tried here removes them without moving outlines away from the reference. A picture should show these muscles as context, faint or translucent, and not as a solid surface whose relief looks measured.

Not measured: CT with thick slices, where the same code of TotalSegmentator runs, and series in other planes than sagittal.

Filling takes 0.3 seconds for a series of 400 x 500 x 23, most of it writing the larger file (Ryzen 5 5500). The model's own grid does not grow. Its jobs took 17 to 87 seconds before and 17 to 53 after (RTX 3060 Ti, ten series each, other work on the card the whole time), so no difference can be given beyond "none seen".

### Two series that disagree

`second_series` says how far apart the outlines of two series are. Does that say how wrong the chosen one is? Same five patients, spine model (`apart.py`); 38 vertebrae and 38 discs, each against two series.

| | Mean distance apart, mm | Largest | Over the limit (2.1) | Rank correlation with the error | Same, patient means removed |
| --- | --- | --- | --- | --- | --- |
| Vertebrae, axial | 1.03 | 1.24 | 0 | 0.30 (p 0.064) | 0.29 (p 0.075) |
| Vertebrae, coronal | 0.82 | 1.01 | 0 | 0.50 (p 0.001) | 0.34 (p 0.040) |
| Discs, axial | 1.05 | 1.87 | 0 | 0.29 (p 0.081) | 0.18 (p 0.289) |
| Discs, coronal | 0.54 | 1.10 | 0 | 0.33 (p 0.041) | 0.25 (p 0.126) |

There is a weak link. The quarter farthest apart had a mean error of 0.68 to 0.71 mm, the rest 0.59 to 0.62. That is too little to tell a person to take care, and no structure here crossed the limit, so what crossing it means is unknown. The distance is therefore recorded and shown, keeps the other series from shaping that structure, and does not lower its state.

### Muscles from another series

Tried, not used. With perfect outlines (iliopsoas and back muscles of 12 subjects of the TotalSegmentator CT subset, slices of 4.5 mm, `muscles.py`), axial slices give the iliopsoas better than sagittal ones (0.349 against 0.387 mm) and the back muscles worse (0.390 against 0.363). With a registration wrong by 1 mm the axial slices were worse for all 48 muscles. On the public lumbar MRI the two series drew the back muscles 19 to 21 mm apart, and the rule refused them. The rule is in `trasluz.fuse.source`; nothing calls it.

### Registration

Known movements of 2 to 3 mm were found with 0.02 to 0.09 mm left on two SPIDER cases and 0.17 to 0.21 mm on the knee (development data). The start of the search was changed afterwards; `tests/fuse` holds the present code to 0.35 mm on a phantom. A result is refused when registrations on every other slice differ from the whole by more than 1 mm.

### Seconds added

One public lumbar MRI (5.5 mm slices, one series in another plane used) and one public CT (pixels of 0.33 mm, 2.5 mm slices, 47 structures), each run before and after, one after the other. Ryzen 5 5500, 6 threads, segmentation taken from an earlier run.

| Step | MRI before | MRI after | CT before | CT after |
| --- | --- | --- | --- | --- |
| Refinement, with the check against the image | none | 2.5 | none | 46.6 |
| Registering and preparing the other series | none | 12.7 | none | one series only |
| Filling between slices | 1.1 | 3.4 | 12.7 | 22.7 |
| Surfaces | 11.9 | 10.8 | 77.8 | 45.6 |
| Gate 5 | 5.7 | 6.2 | 40.8 | 43.0 |

Each other series also has to be segmented once, which is not in the table: 91 seconds with the spine model on the public lumbar MRI (31 and 60). A later run of the same study takes those labels from the earlier one when images, models, versions and code are the same: the whole fusion step then took 13.5 seconds. On the CT no structure changed its state (7 consistent, 40 to check with care). On the MRI one went from consistent to "check with care": its refined outline agrees less with the second series than the model's did.

### Tried and dropped

Region statistics and gradient flux, solved voxel by voxel, carved holes into the structures. Refinement without taking back the common movement was biased towards the strongest edge near the bone, which is not where people draw it. The model's own probabilities, interpolated, were no better than its labels. The code of the first two is in `refiners.py`.

### To repeat

`series.py` (simulated series), `fine_truth.py` (knee and CT), `soft.py` (the model's outlines), then `surfaces.py` (errors in 3D), `outlines.py` (on the slices), `edges.py` (second series as judge), `register_test.py`, `shots.py` and `overlay.py` (pictures). With the spine model: `surfaces.py --spine` (ways with `+own` use its 1 mm map), `between.py`, `apart.py`. `discs.py` for discs, canal and cord. `muscles.py` for muscles sliced in two directions; `there_and_back.py`, `stepped.py`, `handed_over.py`, `across.py` and `even.py` for the ridges. `soft.py` needs a GPU.

## Reproduce

Lab container: AMD Ryzen 5 5500, 10 virtual CPUs; Python 3.12 or later, NumPy 2.5.5, SciPy 1.18.1, VTK 9.7.3, SimpleITK 2.6.0, `trasluz` 0.0.1. Phantoms also on an Apple M1, 8 GB. No GPU.

```bash
cd experiments/thick-slice
python compare.py <spider> dev.jsonl --cases dev                     # choosing the rule
python compare.py <spider> all.jsonl --cases all --methods nearest prepare
python compare.py <spider> published.jsonl --cases all --plan published --methods nearest prepare
python compare.py <spider> slab.jsonl --cases all --plan slab --methods nearest prepare
python compare.py <spider> smooth.jsonl --cases all --methods nearest+smooth prepare+smooth truth+display
python tables.py all.jsonl && python ends.py prepare all.jsonl
python fusion.py <spider> fusion.jsonl
python narrow.py
python look.py <spider> look.png

# Choosing the reach per structure
python reach.py <spider> <pancreas-ct> held.jsonl --set held          # also dev, fresh (--plan three)
python torso.py <Totalsegmentator_dataset_small_v201.zip> torsos/
python reach.py - - torsos.jsonl --set torso --torso torsos --plan torso
python reach_tables.py held.jsonl                                     # --margins: other thresholds
python narrow_reach.py
python reach_time.py torsos/s0011-all.nii.gz
```

`compare.py` measures `prepare` with the usual reach for every structure, as it was when the tables above were made. `look.py` shows the stage as it is now.

`<spider>` holds `case-<n>/masks/<n>_t2_SPACE.mha` and `<n>_t2.mha`. [Research report 07](../../docs/research/07-public-data.md) says how to fetch single files.

`candidates.py` keeps the losing rules, so they can be measured again.

## Sources

1. SPIDER dataset, version 10159290. https://doi.org/10.5281/zenodo.10159290 (CC BY 4.0)
2. van der Graaf J. W. et al. Lumbar spine segmentation in MR images: a dataset and a public benchmark. Scientific Data, 2024. https://doi.org/10.1038/s41597-024-03090-w
3. Raya S. P., Udupa J. K. Shape-based interpolation of multidimensional objects. IEEE Transactions on Medical Imaging, 1990. https://pubmed.ncbi.nlm.nih.gov/18222748/
4. Roth H. et al. Pancreas-CT, The Cancer Imaging Archive; multi-organ labels by Gibson E. et al. https://zenodo.org/records/1169361
5. Wasserthal J. et al. TotalSegmentator dataset, small subset, version 2.0.1. https://doi.org/10.5281/zenodo.10047263 (CC BY 4.0)
6. LumbarSR: A Paired Clinical CT and Photon-Counting Micro-CT Dataset for Human Lumbar Vertebrae. Zenodo, record 19404387. https://doi.org/10.5281/zenodo.19404387 (CC BY 4.0)
7. Soscia E., Romano D., Maddalena L., Gregoretti F. KneeBones3Dify-Annotated-Dataset v1.0.0. Zenodo, 2024. https://doi.org/10.5281/zenodo.10534328 (CC BY 4.0)
8. Burian E. et al. Lumbar muscle and vertebral bodies segmentation of chemical shift encoding-based water-fat MRI: the reference database MyoSegmenTUM spine. BMC Musculoskeletal Disorders 20:152, 2019. https://doi.org/10.1186/s12891-019-2528-x (article CC BY 4.0; data CC0 according to its data statement). Subject 02 was left out: one of its mask files is cut short at the source.
