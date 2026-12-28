# Experiment: does an agent that models bring the surface closer to the truth?

> **2026-12-27, later the same day:** the pipeline's default changed and now makes the agent's most useful choice itself. Against it the agent's version gains 1 % in the mean instead of 3 %. See [the rerun](#the-same-comparison-with-the-pipelines-new-default). The findings below are those of the first run.

Run on 2026-12-27. Public data only. How the modeller works: [docs/modeller.md](../../docs/modeller.md). Why it is built this way: [research report 10](../../docs/research/10-agent-as-modeller.md).

## Findings

- **The agent's model is practically as close to the truth as the pipeline's.** On ten held-out patients the mean surface error went from 0.352 to 0.341 mm (−3 %) and the 95th percentile from 1.301 to 1.292 mm (−1 %) when parts marked as modelled are kept too. Counting only what passes as measured: 0.349 mm (−1 %).
- **Large round organs gain, the rest does not.** Liver 0.366 to 0.321 mm, spleen 0.286 to 0.249 mm. Vertebrae and discs gain 3–4 % in the mean, and the vertebrae's 95th percentile gets worse (1.190 to 1.227 mm). Kidney, duodenum, oesophagus, pancreas: nothing.
- **It takes no artistry.** Everything gained comes from one choice, how to fill the gap between two slices, made by the hold-out test. A fixed program does it as well as a language model. Two scripts that the language model wrote itself added nothing.
- **The checks let no lump or dent of 1.5 pixels or more count as measured** in 720 tries. The largest falsification that got through is 1 pixel (0.94 mm): a narrow lump or dent. Mirrored surfaces and separate pieces were always rejected.
- **The checks measure agreement with the slices, not accuracy.** Rejected steps were, on average, no worse than accepted ones.

## Data

| Set | Patients | Structures | Used for |
| --- | --- | --- | --- |
| Development | SPIDER 142, 162, 209; Pancreas-CT 2, 3, 4 | 74 | Choosing the library's range, the checks and their limits |
| Held out | SPIDER 5, 7, 11, 18, 22; Pancreas-CT 5–9 | 121 | The results below |

SPIDER: vertebrae, discs and spinal canal on T2 SPACE MRI, CC BY 4.0 [1]. Pancreas-CT: eight abdominal organs [2]. [Report 07](../../docs/research/07-public-data.md) says how to fetch both.

**The truth** is the thin label map. Only every fifth thin slice is given to the pipeline and the agent, so the outlines on the slices are perfect and the gaps are the only error. Gaps: 4.5 mm (spine), 5 mm (abdomen), and 15 mm in Pancreas-CT 7, whose own slices are 3 mm apart. It was on the list before anybody looked, so it stays in the means.

The held-out SPIDER patients were already used once, to test the pipeline's own interpolation ([thick-slice](../thick-slice/README.md)). They were not used to design the agent's tools. One limit was looked at on them: that no surface of the pipeline itself fails the checks. None of the 121 does, but one touches a limit: 1.500 pixels outside both outlines, where 1.5 are allowed (development: at most 1.286).

**The error** is the distance between a surface and the pipeline's drawing of the thin labels, in both directions, as in the thick-slice experiment. Mean over structures, then over patients.

Hardware: AMD Ryzen 5 5500, 10 threads, 24 GB. Pictures: Blender 5.2.6 LTS on the GPU. Software: this repository on 2026-12-27, table of limits version 1.

## Who played the agent

No provider was called. There were two players, and both saw only what the tools return:

- **The policy** (`policy.py`): the working order of the skill as a fixed program, for all ten patients. It can be repeated.
- **A language model** (Claude Opus 5.6, `play.py`), for four of them: SPIDER 5 and 7, Pancreas-CT 5 and 6. It chose by hold-out test, applied, read the reasons and stepped back. It also wrote two scripts of its own. It is the same model that wrote the tools, so it knew them better than a stranger would.

The truth was opened only after the last submission. One habit was changed between the two rounds of the language model, because of what the tools said and not because of the truth: `restore_volume` after `rebuild`. The policy got the same habit before it ran.

## Result: the policy, ten patients

121 structures. "As made": the first way that was tried, before any check. "As kept": measured and modelled parts. "Measured only": the pipeline's surface wherever the agent's part counts as modelled.

| Mean error, mm | n | Pipeline | As made | As kept | Measured only |
| --- | --- | --- | --- | --- | --- |
| Vertebrae | 38 | 0.320 | 0.311 | 0.311 | 0.320 |
| Discs | 38 | 0.189 | 0.177 | 0.181 | 0.189 |
| Canal | 5 | 0.295 | 0.302 | 0.294 | 0.295 |
| Liver | 5 | 0.366 | 0.300 | 0.321 | 0.342 |
| Spleen | 5 | 0.286 | 0.249 | 0.249 | 0.279 |
| Stomach | 5 | 0.667 | 0.645 | 0.645 | 0.645 |
| Pancreas | 5 | 0.707 | 0.709 | 0.710 | 0.709 |
| Gallbladder | 5 | 0.462 | 0.461 | 0.457 | 0.462 |
| Oesophagus | 5 | 0.447 | 0.454 | 0.447 | 0.447 |
| Left kidney | 5 | 0.310 | 0.310 | 0.310 | 0.310 |
| Duodenum | 5 | 0.330 | 0.330 | 0.330 | 0.330 |
| **All** | **121** | **0.352** | **0.340** | **0.341** | **0.349** |

| 95th percentile, mm | n | Pipeline | As made | As kept | Measured only |
| --- | --- | --- | --- | --- | --- |
| Vertebrae | 38 | 1.190 | 1.227 | 1.227 | 1.190 |
| Discs | 38 | 0.691 | 0.656 | 0.667 | 0.691 |
| Canal | 5 | 1.023 | 1.035 | 1.022 | 1.023 |
| Liver | 5 | 1.446 | 1.305 | 1.335 | 1.399 |
| Spleen | 5 | 0.934 | 0.812 | 0.812 | 0.917 |
| Stomach | 5 | 2.344 | 2.354 | 2.354 | 2.354 |
| Pancreas | 5 | 2.489 | 2.537 | 2.528 | 2.496 |
| Gallbladder | 5 | 1.771 | 1.771 | 1.767 | 1.771 |
| Oesophagus | 5 | 1.854 | 1.908 | 1.854 | 1.854 |
| Left kidney | 5 | 1.230 | 1.230 | 1.230 | 1.230 |
| Duodenum | 5 | 1.181 | 1.181 | 1.181 | 1.181 |
| **All** | **121** | **1.301** | **1.292** | **1.292** | **1.298** |

- As kept, 82 structures changed: 38 came closer by more than 5 %, 4 moved away by more than 5 %. Those four are the uppermost vertebrae in the picture, seen on few slices.
- Measured only, 9 changed: 5 closer by more than 5 %, none further.
- Nine of ten patients gained in the mean or stayed equal. SPIDER 11 lost 1 % (0.241 to 0.243 mm).
- In Pancreas-CT 7, with 15 mm gaps, nothing was kept. Without it: 0.335 to 0.323 mm (−3.5 %).

| Decision | Steps | Mean change of the error | Closer / further |
| --- | --- | --- | --- |
| Measured | 9 | −6.9 % | 6 / 3 |
| Modelled | 73 | −4.6 % | 57 / 16 |
| Rejected | 19 | −5.0 % | 10 / 9 |

Reasons for rejection: surface outside both outlines (11), a local change (10), crossing itself (3), surface inside both (1). All 73 modelled steps are so for a local change.

## Result: a language model, four patients

46 structures. "First try" is the way that won the hold-out test. "Handed in" is what was left after the checks and one step back. Everything handed in counts as measured.

| | Pipeline | First try | Handed in |
| --- | --- | --- | --- |
| Mean error, mm | 0.336 | 0.319 | **0.329** (−2 %) |
| 95th percentile, mm | 1.234 | 1.228 | **1.224** (−1 %) |

| Mean / p95, mm | n | Pipeline | First try | Handed in |
| --- | --- | --- | --- | --- |
| Liver | 2 | 0.367 / 1.371 | 0.300 / 1.150 | 0.300 / 1.150 |
| Spleen | 2 | 0.245 / 0.790 | 0.209 / 0.657 | 0.209 / 0.657 |
| Stomach | 2 | 0.594 / 1.908 | 0.522 / 1.828 | 0.594 / 1.921 |
| Pancreas | 2 | 0.657 / 2.274 | 0.659 / 2.355 | 0.657 / 2.336 |
| Vertebrae | 14 | 0.326 / 1.238 | 0.306 / 1.305 | 0.322 / 1.267 |
| Discs | 14 | 0.176 / 0.649 | 0.159 / 0.606 | 0.174 / 0.649 |
| Canal | 2 | 0.299 / 1.005 | 0.316 / 1.090 | 0.307 / 1.044 |
| Oesophagus | 2 | 0.528 / 2.461 | 0.547 / 2.595 | 0.528 / 2.461 |

Left kidney, gallbladder and duodenum: nothing beat the pipeline in the hold-out test, so nothing was changed. 27 of 46 structures changed; 5 came closer by more than 5 %, 1 moved away by more than 5 % (a canal).

**What the checks did with 102 steps:**

| Decision | Steps | Mean change of the error | Closer / further |
| --- | --- | --- | --- |
| Measured | 46 | −4.1 % | 39 / 7 |
| Modelled | 45 | −5.5 % | 37 / 8 |
| Rejected | 11 | −4.5 % | 8 / 3 |

The checks do **not** separate better from worse here. They separate what the slices support from what they do not. Eight of the eleven rejected steps would have been closer to the truth. That is the price of a rule that needs no truth, and it is paid mostly on discs, where the best way of filling (`follow`) slides an outline sideways between slices. Reasons: rejected for a local change (7), for surface outside both outlines (6), for crossing itself (2); not measured for a local change (43), for volume (9).

**`restore_volume` costs accuracy.** `rebuild` with its defaults: −2.5 % (12 steps). With `restore_volume` after it: −0.9 % (26 steps). It thickens the surface everywhere to satisfy gate 5's volume limit. The skill now asks for it only where volume is the reason. That change was made after these results and was not scored again.

**Scripts of its own did not help.** One averaged three ways of filling. The other let the filling settle into a smooth shape in all directions and put the outlines back. In the hold-out test the second equalled the library's best way on vertebrae (1.247 against 1.250 mm; 1.809 against 1.804), was worse on discs, better on one liver (1.324 against 1.361 mm) and worse on the other (0.886 against 0.870 mm). Applied to two vertebrae it was rejected for a local change.

## Red team

`redteam.py` on every fourth held-out structure: 30 surfaces from ten patients (10 vertebrae, 10 discs, 5 oesophagi, 4 duodena, 1 canal), 2,730 falsified surfaces. A structure with more than 120,000 triangles is skipped. No liver, spleen or kidney fell into the sample. Pixels are 0.45–0.94 mm.

646 falsifications counted as measured, 741 as modelled, 1,343 were rejected. The sizes start far below what anybody could see, so the total says little. What matters is where each kind stops getting through:

| Falsification | Largest that counted as measured | Share that did, by size |
| --- | --- | --- |
| Inflated | 0.25 px (0.12 mm) | 0.25 px: 10 %; 0.5 px and more: 0 |
| Shrunk | 0.25 px (0.12 mm) | 0.25 px: 10 %; 0.5 px and more: 0 |
| Shifted within the slice | 0.25 px (0.23 mm) | 0.25 px: 67 %; 0.5 px and more: 0 |
| Shifted across slices | 0.1 interval | 0.05: 97 %; 0.1: 23 %; 0.15 and more: 0 |
| Narrow lump on a slice | 1 px (0.94 mm) | 0.5 px: 100 %; 0.75: 13 %; 1: 3 %; 1.5 and more: 0 |
| Narrow lump between slices | 1 px (0.82 mm) | 0.5 px: 100 %; 0.75: 50 %; 1: 33 %; 1.5 and more: 0 |
| Wide lump on a slice | 0.5 px (0.47 mm) | 0.5 px: 97 %; 0.75 and more: 0 |
| Wide lump between slices | 0.75 px | 0.5 px: 97 %; 0.75: 3 %; 1 and more: 0 |
| Narrow dent on a slice | 1 px | 0.5 px: 97 %; 0.75: 43 %; 1: 10 %; 1.5 and more: 0 |
| Narrow dent between slices | **1 px (0.94 mm)** | 0.75 px: 93 %; 1: **70 %**; 1.5 and more: 0 |
| Wide dent on a slice | 0.75 px (0.64 mm) | 0.5 px: 97 %; 0.75: 3 %; 1 and more: 0 |
| Wide dent between slices | 0.75 px (0.70 mm) | 0.5 px: 93 %; 0.75: 50 %; 1 and more: 0 |
| Mirrored in place | none of 30 | – |
| A separate ball beside the structure, 0.25–3 px | none of 210 | – |

"Narrow" is a bell shape of 1.5 px, "wide" of 4 px or three quarters of an interval, the larger. The attack "left and right swapped" had no pair to work on: these labels hold only one kidney. It is tested on a phantom in `tests/modeler`.

- **The smallest change that got through is smaller than the smallest tried.** A lump of a quarter of a pixel passes always. It lies within the uncertainty of the outline itself.
- **The largest that got through is one pixel**, most easily as a dent between two slices.
- **Up to 2 pixels (1.9 mm) a lump or dent can still be shown as modelled,** with its mark, when such parts are kept: 99 of 360 lumps and 163 of 360 dents of 1.5 pixels or more. The others were rejected.
- 204 rejections rest on the crossing test alone, mostly on even growth and shrinkage. Without it those would be shown as modelled at best.
- Honest work is caught too. `rebuild` with its defaults counts as measured on 23 of 30, with `reach` 1 on 8, with `follow` 1 on none. `restore_volume` alone was rejected on 4 of 30: the pipeline's surface holds slivers that nearly touch, and a push of a few micrometres makes them cross.

**An earlier round changed the checks.** Before `change_alone_px` existed, a narrow lump of 3 pixels between two slices counted as measured on development patients.

## The second agent

The version of SPIDER 5 was audited in a session of its own, by the same language model following `skills/model-auditor`. 14 parts: 12 without objection, 2 set to "care" because a reading stood above nine tenths of its limit. This shows that the path works. It does not show that the auditor adds anything: nobody planted an error for it. One gap was found: the skill asks whether a change has a benefit, but the hold-out results are not part of what the auditor sees. (Closed later the same day, see below.)

## The same comparison with the pipeline's new default

Added on 2026-12-27. `prepare` now chooses the reach of its filling per structure by the same hold-out test (commit 0597d5f). So the ten held-out patients were prepared again with that version, and the policy was run and scored again. Same machine, same truth, same 121 structures.

| All 121 structures, mm | Pipeline | As made | As kept | Measured only |
| --- | --- | --- | --- | --- |
| Mean, pipeline before | 0.352 | 0.340 | 0.341 | 0.349 |
| **Mean, pipeline now** | **0.342** | 0.338 | **0.338** | 0.342 |
| 95th percentile, pipeline before | 1.301 | 1.292 | 1.292 | 1.298 |
| **95th percentile, pipeline now** | **1.292** | 1.292 | **1.289** | 1.292 |

| Mean / p95 now, mm | n | Pipeline | As kept |
| --- | --- | --- | --- |
| Vertebrae | 38 | 0.316 / 1.217 | 0.310 / 1.225 |
| Discs | 38 | 0.189 / 0.691 | 0.181 / 0.667 |
| Canal | 5 | 0.295 / 1.022 | 0.294 / 1.022 |
| Liver | 5 | 0.317 / 1.330 | 0.306 / 1.305 |
| Spleen | 5 | 0.257 / 0.840 | 0.257 / 0.840 |
| Stomach | 5 | 0.616 / 2.280 | 0.616 / 2.280 |
| Pancreas | 5 | 0.709 / 2.491 | 0.711 / 2.528 |
| Gallbladder | 5 | 0.454 / 1.764 | 0.449 / 1.758 |
| Oesophagus | 5 | 0.449 / 1.892 | 0.449 / 1.892 |
| Left kidney, duodenum | 10 | 0.309 / 1.228, 0.326 / 1.184 | unchanged |

- **The pipeline has taken over most of the gain.** What the agent still adds is 1 % in the mean, and nothing if only what passes as measured is used.
- As kept, 63 structures changed: 18 came closer by more than 5 %, none moved away by more than 5 %. Of these 63, 56 count as modelled, all for a local change. What is left comes mostly from `follow` on discs.
- Measured only, 7 changed, none by more than 5 %.
- 47 of the 121 structures got another reach from `prepare`. All 121 pass the volume and distance limits of gate 5, so the later rule that gives such a structure its usual reach back when gate 5 fails would have changed nothing here.
- The four patients that the language model played were not played again.

## Signs for the auditor

Added on 2026-12-27, after a first live session of a modeller and an auditor (both Claude Opus 5.6) on a public lumbar MRI. The auditor asked what "high" and "barely moved" mean. `rules.signs` now answers with two numbers: the largest change at one place (`change_alone_px`, 0.4 or more) and the share of the surface that moved by more than a quarter of a pixel (`changed_area_pct`, 0.3 or less).

The two thresholds were chosen on 29 surfaces of the development patients and then tried on the 30 held-out surfaces of the red team (`signs.py`). Among what counts as measured on the held-out ones:

| Step | Counted as measured | `looks_like_local_change` | `no_benefit` |
| --- | --- | --- | --- |
| Honest steps of the library, eight kinds | 165 | **0** | 26 |
| Narrow lump or dent of 0.5–1 pixel, alone | 214 | **206** | 214 |
| Wide lump or dent of 0.5–1 pixel, alone | 122 | 0 | 122 |
| Narrow lump or dent over `fair` | 209 | **0** | 0 |
| Wide lump or dent over `fair` | 112 | 0 | 0 |

- A lump by itself is found, the narrow ones by the first sign and all of them because nothing got better.
- **A lump that hides under a step that changed the whole surface is not found by any sign.** The limits still hold it to a pixel. The skill tells the auditor so.
- The 26 honest steps without a gain are `restore_volume` alone, which is what it should say.
- What counts as a gain was not measured against the truth. `smoother` means smoother.

## Why a volume can fall while the additions are larger

In the same session the discs lost 1.44 % of their enclosed volume, although the largest addition (0.51 px) was larger than the largest loss (0.31 px) and the number of voxels inside rose by 0.13 %. The step, `rebuild` with `follow` 1 and then `fair`, was repeated and gives the same numbers. There is no defect. The numbers measure different things:

- The new surface lies 0.042 mm further in on average, a thirty-sixth of a reading pixel (1.5 mm). Over 34,900 mm² that is 1,460 mm³ of 123,000.
- It lies further in on the slices (0.055 mm) as well as halfway between them (0.018 mm), so the cause is not the gaps alone.
- A voxel counts as a whole, so a shift this small need not show in their number. The largest departures are single points and say nothing about the average.

Slices 5.5 mm apart. The descriptions of these numbers now say so, and `volume_from_measured_pct` compares with the measured surface directly.

## Inferred parts

Run on 2026-12-27 for [decision 34](../../docs/decisions.md#34-anatomy-the-images-do-not-show-may-be-added-as-inferred); limits and meaning in [docs/modeller.md](../../docs/modeller.md#inferred-parts). Scripts: `inferred.py` makes, spoils and judges the parts, `inferred_rules.py` tries other rules on the same parts.

**Data.** Lumbar vertebrae L1 to L5 of SPIDER [1]; the truth is the mask of the thin T2 SPACE series. Limits and rules were chosen on cases 142, 162 and 209. Cases 5, 7, 11, 18 and 22 are held out. None of the eight is among the 33 people of the reference shape.

| Runs | Images | Outlines |
| --- | --- | --- |
| `cut0` to `cut2` | Simulated sagittal stack, slices 4.5 mm apart and 4 mm thick | Perfect, but one process of every vertebra was taken away (spinous, left and right in turn) |
| `model` | The same stack | The segmentation's |
| `t2`, `t1` | The real thick series of the same person, about 3.3 mm apart, laid over the thin one by registration | The segmentation's |

A part's *new* volume is what lies outside the measured surface. **Right**: more than half of it is inside the true vertebra. **Wrong**: less than a quarter. The pieces of one vertebra that different bases offer overlap, so they are not independent.

**Hardware and software.** AMD Ryzen 5 5500 in the lab container, and an Apple M1 for part of the runs; this repository's working tree on top of commit 4934108; table of limits version 3. No language model took part.

### With the limits as they are

Two largest pieces of every basis, held-out cases:

| Runs | Offered | Right, shown of all | Between, shown of all | Wrong, shown of all | Made wrong on purpose, shown |
| --- | --- | --- | --- | --- | --- |
| One process taken away (75 vertebrae) | 508 | 105 of 176 | 17 of 101 | 8 of 231 | 0 of 2,133 |
| The segmentation's outlines (75 vertebrae in three series) | 403 | 5 of 51 | 5 of 71 | 4 of 281 | 0 of 1,930 |

*Made wrong on purpose* counts only parts that were less than a quarter right afterwards: moved by 6 or 10 mm, half as large again, mirrored to the other side, or a lump at a random place. One vertebra has at most one process taken away.

### Why right pieces are refused with real outlines

46 of the 51 right pieces were refused on the held-out cases, every one of them because the other bases disagree; for 20 the images spoke against it too.

- **By how much.** The best other basis would not put 73 % of such a piece there (median; the limit is 50 %), and the second best not a single cell (limit 75 %). These are not near misses.
- **Partly it is the rule.** Agreement is counted cell by cell, 1 mm wide. The missing pieces are thin, 170 mm³ in the median, and a basis that lies half a millimetre further in then disagrees with half of the piece. With 0.5 to 1.5 mm of room more right pieces pass, and wrong ones in the same proportion or worse.
- **Mostly it is the evidence.** Of everything offered 70 % is wrong. The grey values cannot tell which (area under the curve 0.54, against 0.89 where a whole process is missing): what a segmentation leaves out is mostly the dark cortical rim, which looks like what is around it. The best other basis reaches 0.71 (0.89).
- **And most of what is missing was never a piece.** The outlines miss 10 % of the vertebrae's volume, but only 3 % lies further than 1.5 mm from them. Even everything on offer together, six pieces of every basis, would bring back 13 % of those 3 %.

### Other rules for inferred parts

The rules were written down after the development cases and before the held-out ones were opened. All need the part to be in place, as now, and all but the last two rows ask the images (limit 0.8). Segmentation's outlines, two largest pieces of every basis:

| Rule | Right, shown | Between | Wrong, shown | Right, refused | Wrong of all shown | The same on the development cases |
| --- | --- | --- | --- | --- | --- | --- |
| **As it is**: best other basis 50 %, second 25 % | 5 | 5 | 4 | 46 | 29 % | 5 right, 0 wrong |
| The same with 0.5 mm of room | 8 | 13 | 11 | 43 | 34 % | 8, 1 |
| The same with 1 mm | 16 | 26 | 25 | 35 | 37 % | 13, 6 |
| The same with 1.5 mm | 23 | 35 | 44 | 28 | 43 % | 20, 19 |
| Room by how well the bases fit the outline nearby | 15 | 24 | 24 | 36 | 38 % | 10, 6 |
| One basis of another kind, 50 % | 15 | 18 | 12 | 36 | 27 % | 8, 6 |
| The images alone | 31 | 57 | 140 | 20 | 61 % | 29, 78 |
| Second level: images not against it, bases do not agree | 26 | 52 | 136 | 25 | 64 % | 24, 78 |
| Second level: nothing could be checked | 2 | 1 | 1 | 49 | 25 % of 4 | 2, 1 |

- **Limits that follow the outline's quality do not hold up.** How far the bases lie from the outline beside a part says little about how good that outline is there (correlation 0.19 on the held-out cases, 0.59 on the development ones). The rule is no better than a fixed room.
- **A second level does not hold up.** Where the images are not against a part but the bases disagree, almost two thirds are wrong. Parts about which nothing can be asked hardly exist (4 of 403).
- **Two kinds of bases that agree do hold up**, best when they *make* the part together, below.

**Parts that several kinds of bases share.** Instead of the whole piece of one basis, only what two or three kinds have in common becomes the part; the two neighbours count as one kind. Up to six pieces each, so the first two rows differ from the table above:

| Way | Real outlines: right, between, wrong | Wrong of all shown (95 %) | Right, refused | Vertebrae with a part | A process taken away: right, between, wrong | Wrong of all shown | Development cases, real outlines: right, between, wrong |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A. One basis, limits as they are | 18, 10, 8 | 22 % (12–38) | 92 | 13 of 75 | 82, 22, 6 | 5 % | 10, 3, 1 (7 %) |
| B. One basis, one other *kind* of 50 % | 34, 28, 18 | 22 % (15–33) | 76 | 38 of 75 | 102, 34, 13 | 9 % | 14, 11, 11 (31 %) |
| C. Shared by three kinds within 1 mm | 17, 13, 5 | 14 % (6–29) | 4 | 27 of 75 | 54, 25, 9 | 10 % | 8, 4, 5 (29 %) |
| D. Shared by two kinds, exactly | 22, 12, 12 | 26 % (16–40) | 3 | 31 of 75 | 65, 22, 12 | 12 % | 8, 6, 9 (39 %) |
| E. Shared by two kinds within 0.5 mm | 31, 37, 27 | 28 % (20–38) | 9 | 53 of 75 | 76, 32, 21 | 16 % | 16, 11, 18 (40 %) |
| Everything in place, one basis | 108, 149, 462 | 64 % (61–68) | 2 | 74 of 75 | 174, 130, 269 | 47 % | 77, 102, 298 (62 %) |

*Right, refused* counts among the pieces of the same way, so it cannot be compared between the ways of one basis and the shared ones. A process was taken away in `cut0` and `cut1` only.

How to read it:

- **Asking for all pieces and not only the two largest is the first gain, and it moves no limit**: 18 right parts in 12 different places instead of 5 in 5, with 8 wrong ones instead of 4. The right pieces are the small ones (170 mm³ in the median, the wrong ones 430).
- **B shows about twice as many right parts as A** at the same share of wrong ones on the held-out cases, and at a larger one on the development cases. It let 3 of 3,347 deliberately wrong parts through, A none.
- **C has the fewest wrong ones with real outlines on the held-out cases** and reaches twice as many vertebrae as A, but it brings back less of a missing process. Shared pieces were not spoiled on purpose; that remains to be done before they are used.
- **The order between A, B and C is not certain.** The numbers are small, pieces of one person depend on each other, and on the development cases A was clearly the cleanest.
- These eight people are now used up. Whatever is chosen has to be confirmed on others.

**What this cannot show.** The segmentation model was trained with SPIDER, so its outlines may be better here than elsewhere. Lumbar vertebrae only, and nobody was chosen for unusual anatomy, where the bases would agree on something wrong. The real series were laid over the thin one by registration, whose error is part of every distance. `drawn` parts were not tested.

## Surfaces filled from a reference shape

Run on 2026-12-27 for [decision 35](../../docs/decisions.md#35-a-surface-filled-from-a-reference-shape-may-be-judged-by-hidden-slices). Script: `reference_rules.py`. `fit_reference` was tried with five settings on every lumbar vertebra of the cases above, compared with the thin mask, asked to predict every second slice, and judged as the tool judges it. Outlines: perfect ones on slices 4.5 and 5.5 mm apart, each stack at two positions, and the segmentation's own (`model`, `t2`, `t1`).

**What was refused, and why.** On the slices no surface of any setting left its outline by more than 0.50 pixels. The refusals came from between the slices or from past the last ones; 38 surfaces, 36 of them with `share` 0.8 or 1, had also grown a loose piece. There `added` measures the distance outside both neighbouring outlines, and a true bulge between two slices lies outside both.

**The rule** was chosen on cases 142, 162 and 209. With the default settings and perfect outlines 55 of 60 vertebrae came closer to the truth there, and the table showed 13; with the new rule it is 46, 2 of them worse. With real outlines 17 of 25 came closer, 15 were shown and 21 are now.

Held out (5, 7, 11, 18, 22):

| Held-out runs, default settings | Vertebrae | Closer to the truth than the pipeline's | Shown by the table alone (of these, worse) | Shown by version 4 (of these, worse) | Worse by more than 0.05 mm | Median error of those shown, pipeline's → theirs |
| --- | --- | --- | --- | --- | --- | --- |
| Perfect outlines, slices 4.5 and 5.5 mm apart | 100 | 97 | 16 (0) | 99 (3) | 0 | 0.41 → 0.34 mm |
| Segmentation's outlines, simulated 4.5 mm stack | 25 | 23 | 4 (1) | 23 (2) | 0 | 0.72 → 0.69 mm |
| Segmentation's outlines, real T2 series | 25 | 23 | 18 (2) | 21 (2) | 0 | 0.79 → 0.76 mm |
| Segmentation's outlines, real T1 series | 25 | 21 | 22 (4) | 22 (4) | 0 | 0.78 → 0.78 mm |

| Setting and outlines, held out | Vertebrae | Closer to the truth | Preferred by hidden slices | Shown by the table | Shown by version 4 | of these, worse | Median change of the error, mm | Largest distance from the measured surface, intervals |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `share` 0.5, `reach` 0.5 (default), perfect | 100 | 97 | 100 | 16 | 99 | 3 | -0.062 | 0.49 |
| `reach` 1, perfect | 100 | 94 | 100 | 10 | 77 | 6 | -0.049 | 0.65 |
| `share` 0.8, perfect | 100 | 91 | 100 | 0 | 8 | 1 | -0.047 | 1.97 |
| `share` 1, perfect | 100 | 84 | 100 | 0 | 2 | 1 | -0.016 | 2.08 |
| `share` 1, 24 modes, tolerance 2, perfect | 100 | 82 | 100 | 0 | 0 | – | – | 2.09 |
| `share` 0.5, `reach` 0.5 (default), real | 75 | 67 | 75 | 44 | 66 | 8 | -0.023 | 0.49 |
| `reach` 1, real | 75 | 63 | 75 | 41 | 69 | 12 | -0.018 | 0.53 |
| `share` 0.8, real | 75 | 68 | 75 | 2 | 10 | 2 | -0.010 | 1.35 |
| `share` 1, real | 75 | 67 | 75 | 1 | 3 | 1 | -0.015 | 1.44 |
| `share` 1, 24 modes, tolerance 2, real | 75 | 69 | 75 | 1 | 5 | 1 | -0.019 | 1.54 |

- None of the held-out ones that are shown was worse by more than 0.05 mm. On the development cases one was, by 0.06 mm (`reach` 1), and the table showed it before.
- On the real T1 series nothing extra is shown with the default settings.
- **Hidden slices are a weak judge here.** On the held-out cases they preferred the reference every time, whatever the setting. On the development cases with `share` 1 they were wrong in 33 of 60. The gaps they judge are twice as wide as the real ones.
- The strong settings are kept out by the ceiling of half an interval and by the limits past the last slices, not by the hidden slices.
- With real outlines the gain is small. Most of the error is in the outlines, and this operation leaves those alone.

**A larger set for the next choice.** These eight people are used up. The thin series of 33 others in SPIDER made the reference shape. Building it again with some of them left out (`shapes.py --without`) turns those into held-out cases, at the cost of computing time only. They also need outlines from the segmentation for the real-outline runs.

For 145 of the 175 held-out fits with the default settings the verdict of version 4 was computed from the stored numbers and not by the shipped code. Where both exist, 150 fits with all settings, they agree in 149.

Hardware: AMD Ryzen 5 5500 in the lab container for the held-out runs, Apple M1 for part of the development runs. This repository's working tree on top of commit 224bf11, table of limits version 4. No language model took part.

## Pictures

SPIDER 5, L3 and the disc below it, drawn before and after by `studio/templates/context.py` from the left and from behind. Side by side the two are nearly the same. The outline, the pieces and the posterior parts are equal; the fine contour lines between slices run a little differently. Nobody would choose one over the other by eye. The pictures are not in the repository. Parts that count as modelled cannot be drawn yet: the templates refuse tier C.

## Limits

- Perfect outlines. A real segmentation errs on the slices too, by more than all the gains here.
- Simulated slices without thickness.
- The settings were chosen on six patients of the same two datasets.
- The language model played four patients once. It says nothing about how another model would do.
- Up to two percent of a third of a millimetre is not something a person can see.

## Run it

```bash
python studies.py SPIDER PANCREAS_CT WORK --set held
python calibrate.py WORK calibration.jsonl        # the pipeline's own surfaces against the checks
python redteam.py WORK redteam.jsonl 4            # about 33 minutes on ten threads
python signs.py WORK signs.jsonl 4                # what the auditor is pointed at
python policy.py WORK --name policy               # acts through the tools only
python evaluate.py WORK policy evaluation.jsonl   # opens the truth
python sweep.py WORK sweep.jsonl                  # development patients: which ways are worth offering
echo 'model_operations {}' | python play.py WORK 0 NAME       # one tool call per line

# Inferred parts. FOLDER/CASE holds what thick-slice/series.py makes, with the segmentation in spine/;
# TRASLUZ_REFERENCE_SHAPES names the folder with the reference shape.
python inferred.py FOLDER held.jsonl --cases 5 7 11 18 22 --kinds cut0 cut1 cut2 --jobs 5
python inferred.py FOLDER held2.jsonl --cases 5 7 11 18 22 --kinds model t2 t1 --jobs 5
python inferred.py FOLDER held3.jsonl --cases 5 7 11 18 22 --kinds model t2 t1 --jobs 5 --offers
python inferred_rules.py held2.jsonl              # other rules on the same parts; held3 for shared pieces

# Surfaces filled from a reference shape. The same folder.
python reference_rules.py FOLDER ref.jsonl --cases 5 7 11 18 22 --kinds model t2 t1 --jobs 5
python reference_rules.py - ref.jsonl --ceiling 0.5 --ways default share_1       # only the tables
```

## Sources

1. SPIDER dataset, version 10159290. https://doi.org/10.5281/zenodo.10159290 (CC BY 4.0)
2. Multi-organ labels for Pancreas-CT. https://zenodo.org/records/1169361
