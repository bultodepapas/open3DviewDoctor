# V5 · Axial T2 signal review

**Question.** Can a reader find small dark spots inside the estimated canal that survive modest filter changes and recur on an adjacent acquired plane? These observations carry no tissue identity, level, laterality, path or clinical interpretation. The experiment never changes a mesh. It cannot assess disc contact, compression or the absence of a finding.

## Run locally

From the repository root, with an existing V5 run in a private directory, use the staged base and output paths.

```sh
umask 077
.venv/bin/python experiments/spine-lab/v5/roots.py "$BASE" "$OUT"
.venv/bin/python -m pytest -q experiments/spine-lab/v5/test_roots.py
```

The CLI reads the accepted `axN` T2 series named by [the staging script](../stage.py), verifies their hashes against `BASE/registration.json`, and checks geometry against `OUT/acquisition.json`. It requires SHA-256 sidecars for the acquisition and `OUT/final.npz`. If `OUT/pose.json` exists it verifies that audit and its base registration hash too. A rejected stack is listed as rejected and its image never opens. No T1 or cross-stack observations enter this calculation.

Open `OUT/raices.html` offline. The current image appears between the previous and next native images on desktop. On phones the neighbours appear below. The crop uses one common centre per stack. Switch to full frame, hide the circles or show only points that passed all three trials. That last switch filters the visible observations independently on each plane. A hidden two-trial neighbour can still support a three-trial point. The displayed circles are locators with no physical diameter claim. The images use one 8-bit display window per stack, inherited from the [V4 locator](../v4/locator.py). Analysis uses the original stored intensities. **Keep both output files private.** The HTML embeds images and the JSON contains pixel locations and input digests.

## Why stop at spots?

Root cross-sections can appear individually or together as dark dots against brighter fluid in axial T2 [as described by Oh and colleagues](https://synapse.koreamed.org/upload/synapsedata/pdfdata/1016jkrs/jkrs-37-139.pdf). Low signal is ambiguous. CSF flow and vascular structures can cause similar appearances [in spinal MRI](https://pmc.ncbi.nlm.nih.gov/articles/PMC8805746/). The projected canal is an estimate that can include multiple tissue types. A false positive can persist across filters and planes. Partial-volume averaging, coarse sampling, motion, the wall exclusion and merging of neighbouring peaks can also hide signals.

[Liu et al., Scientific Data, 2024](https://doi.org/10.1038/s41597-024-03919-4) used dedicated CISS images for individual root trajectories, DESS for ganglia and T2-TSE for cord contours. They used manual annotations, Blender and manual intersection corrections. Their [public collection](https://doi.org/10.6084/m9.figshare.c.7372564) contains 14 healthy volunteers. The [raw scans, 1.13 GB](https://figshare.com/articles/dataset/Raw_MRI_data/26403595) and [markers, quality reports and models, 579 MB](https://figshare.com/articles/dataset/Markers_QC_results_and_generated_models/26403442) are listed separately under CC BY 4.0. The [authors' Blender code](https://github.com/Joshua-M-maker/SpineNerveModelGenerator) describes a different input regime. This experiment uses none of their images or geometry. Testing against the markers would first require checking their coordinate convention, registering CISS and T2 with independent landmarks, quantifying registration error and holding out whole participants. Transferring the trajectories of a reference subject into another examination would provide no individual validation.

## What reaches the screen

All numerical settings below are experimental operating choices. They have no validated clinical meaning.

1. Use [V4 fractional projection](../v4/forward.py) of the closed `spinal_canal` surface in LPS mm with the accepted rigid transform. Require both centre-plane inclusion and at least 85% occupancy along a rectangular slab of measured thickness at the pixel centre. Erode in millimetres by 1.6 mm plus half the pixel diagonal. Skip regions with fewer than 16 eligible pixels. Sampling step and slice thickness are separate quantities.
2. On each plane, scale intensities by its 1st to 99.8th percentile range, falling back to full range for a collapsed interval. Inspect positive responses of broad minus narrow Gaussian smoothing with narrow sigmas 0.30, 0.50 and 0.70 mm and ratio 2.4. Require both a fixed response floor and three times the scaled median absolute deviation inside the eligible region. Reject a peak unless at least seven of eight samples on a 1.4 mm ring are brighter than the centre by more than 65% of the fixed floor after 0.28 mm smoothing. Suppress peaks closer than 1.2 mm within each trial.
3. Compare the nominal trial (scale multiplier 1, floor 0.10) to a finer, looser trial (0.87, 0.08) and a broader, stricter trial (1.13, 0.12). Require the nominal peak and at least one mutual nearest match within 0.65 mm. Coincident ties receive no support. All three trials use the same pixels and correlated filters. Their agreement is a sensitivity check.
4. Retain a stable observation only if a stable mutual nearest neighbour lies within 1.5 mm **in plane** at index k−1 or k+1 of the same stack. Disable adjacency for centre spacing above 6 mm or a gap above 2 mm. No interpolation across missing signals, paths, lines or anatomical labels are generated.

In `roots.json`, `x,y,k` are zero-based native pixel-centre indices with x on the first array axis. The UI counts slices from one. `raw` counts nominal peaks, `stable` counts the repeated subset and `confirmed` counts the subset with geometric support. A signal on five planes contributes five observations. Each saved point has `repeats` (2 or 3 trials), `neighbors` (1 or 2 planes) and `contrast` (median ring minus centre in normalized intensity units). The status distinguishes constant intensity and insufficient interior from an evaluated plane with zero points. No output is a probability.

## Synthetic checks

The [tests](test_roots.py) average a translating Gaussian intensity depression with 0.55 mm sigma over 3 × 3 subpixel samples and 17 depth samples per rectangular slab. Seeded noise is added after integration. The five slices lie on an oblique left-handed grid. This is a controlled sampling exercise, without an MR pulse-sequence simulation or anatomical ground truth.

| Pixel pitch (mm) | Thickness / step (mm) | Retained in three trials | Median / maximum centre error (mm) |
|---|---|---|---|
| 0.30 × 0.30 | 1.8 / 2.0 | 5 of 5 | 0.060 / 0.120 |
| 0.36 × 0.48 | 3.0 / 4.0 | 5 of 5 | 0.100 / 0.171 |
| 0.65 × 0.51 | 5.0 / 5.5 | 5 of 5 | 0.058 / 0.143 |

These centre errors describe the chosen artificial locations relative to pixel centres. Their order varies with grid alignment. They cannot bound anatomical error.

With the middle sampling grid and lower amplitude 0.25, four nominal, five loose and zero strict detections yield three retained observations. At 0.20, only the loose trial detects anything and all are rejected. Separate noise, inverted contrast, ridge, near-wall, large-displacement, skipped-slice and large-gap controls produced no retained observations. A fixed synthetic blemish copied to all five planes passed on **all five**. Persistence alone cannot distinguish a tissue cross-section from a repeatable artefact.
