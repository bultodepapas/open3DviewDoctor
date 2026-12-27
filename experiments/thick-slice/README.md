# Experiment: the shape between thick slices

Run on 2026-12-26 and 2026-12-27. Public data and generated phantoms only.

A routine 2D MRI has fine pixels and slices several millimetres apart. Repeating each slice until the next one gives a model that looks like stacked blocks. This experiment measures which deterministic processing brings the surface **between** slices closer to the truth, and by how much. The result is the stage `trasluz.prepare`.

## Findings

- **Shape-based interpolation reduces the mean surface error by about 40 % on 4.5 mm slices.** Vertebrae: 0.37 to 0.23 mm. Discs: 0.20 to 0.12 mm. Canal: 0.41 to 0.23 mm. Mean of eight patients, simulated slices, perfect outlines.
- **Linear interpolation of a label map does nothing.** Its label map equals the repeated slices voxel for voxel, because the larger share is always that of the nearer slice.
- **The worst point does not improve.** The largest error on vertebrae went from 3.3 to 3.6 mm. What lies entirely between two slices stays lost.
- **Narrow structures lose volume.** A 6 mm rod lying in 4.4 mm slices loses about 15 %, a 10 mm rod about 6 %. Repeating slices is right on average. Volumes must therefore come from the label map *before* this stage.
- **Fusing three stacks could halve the remaining error on vertebrae (0.24 to 0.13 mm), but only if they line up.** With 1 mm of misalignment the gain is gone. With 2 mm the result is worse than one stack alone.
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
```

`<spider>` holds `case-<n>/masks/<n>_t2_SPACE.mha` and `<n>_t2.mha`. [Research report 07](../../docs/research/07-public-data.md) says how to fetch single files.

`candidates.py` keeps the losing rules, so they can be measured again.

## Sources

1. SPIDER dataset, version 10159290. https://doi.org/10.5281/zenodo.10159290 (CC BY 4.0)
2. van der Graaf J. W. et al. Lumbar spine segmentation in MR images: a dataset and a public benchmark. Scientific Data, 2024. https://doi.org/10.1038/s41597-024-03090-w
3. Raya S. P., Udupa J. K. Shape-based interpolation of multidimensional objects. IEEE Transactions on Medical Imaging, 1990. https://pubmed.ncbi.nlm.nih.gov/18222748/
