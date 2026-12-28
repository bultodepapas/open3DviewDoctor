# The modeller's bench

[Task index](guide/index.md) · [App recipes](recipes.md)

A bench recipe describes one candidate for one structure. Use the [portable format](recipes.md#importable-example) for the app catalogue.

Where an AI agent chooses how a structure is modelled, and scripts say what each choice is worth. It is the answer to a finding of 2026-12-27: two different language models, working through the [modelling tools](modeller.md), handed in the same model. The tools left them nothing to decide, and the only witness of their work was the segmentation model's outline on a grid of 1.5 mm, so nothing they did could add resolution.

The package is `src/trasluz/bench/`. What it achieves is measured in [experiments/agent-bench](../experiments/agent-bench/README.md). It is not yet offered to the agent inside the application: see [Not built](#not-built).

```mermaid
flowchart LR
  S[Study: every series, with the model's labels on each] --> A[survey]
  A --> B[build: a recipe makes a variant]
  B --> C[compare: every series that had no part judges]
  C --> I[inspect: where a variant and a series disagree]
  I --> B
  C --> K[keep] --> H{Held-back slices of the judges}
  H -->|a gain that lasts| V[Variant]
  H -->|anything else| M[Measured surface stays]
```

## The rule behind it

A choice is offered to an agent only where a script can tell a good use from a bad one. The agent may decide anything inside that; it cannot decide what its work counts as ([rule 3](../CLAUDE.md), [decision 28](decisions.md)).

Two things followed from measuring instead of assuming (three public cases whose true shape is known):

- **A freedom was taken away.** Letting a structure grow or shrink as a whole to the image's edge raised every edge number and the true error alike, in six of six structures. No witness that the bench has could tell that use from a good one, so the choice is not in the recipe.
- **A stronger model did worse with the first version.** It searched harder for a high edge number and found variants that were further from the truth than the pipeline's own surface. The second version holds half of every judge back.

## The parts

| Part | File | What it does |
| --- | --- | --- |
| Case | `case.py` | Every series of a study with the segmentation model's labels drawn on it. The first is *home*: the series the measured model was built from. How the person lay in another series is found once, by registration (`trasluz.fuse`) |
| Survey | `survey.py` | Image analysis before any modelling |
| Recipe | `recipe.py` | What may be chosen for one structure, each with a range |
| Build | `build.py` | A recipe to a surface, with the pipeline's own functions |
| Judge | `judge.py` | A surface cut on the slices of a series, slice by slice, and two surfaces compared |
| Stress | `stress.py` | The same comparison under small errors of the registration and at other depths of the slice |
| Scores | `score.py` | What a script can say about a surface without knowing the truth |
| Layers | `layers.py` | Contours as vectors: per slice of every series, as an SVG sheet, and all of them in 3D |
| Sitting | `session.py` | The variants of one sitting, the verdicts, what is kept |

### Survey: image analysis first

Per series: direction, pixel, slice interval, grain, and how far the person had moved against the home series (shift, turn, and how much two halves of the registration disagree). Per structure and series: how many slices cross it, how much of the model's outline lies on an edge of the image against chance, which way the edge goes, which structures it touches, and hints such as `few_slices`, `edge_weak`, `edge_goes_both_ways`, `another_series_can_judge`.

### Recipe: what an agent can choose

| Choice | Range | Meaning |
| --- | --- | --- |
| `outline` | `model`, `image` | Keep the model's outline, or move it to the edge that the image shows |
| `reach_mm` | 0.2 to 3 | How far an outline may move |
| `edge` | `read`, `brighter_outside`, `darker_outside` | Which way the edge goes |
| `blur_px`, `image_weight`, `stay_weight`, `together` | ranges | How the outline follows the image |
| `views` | up to 3 series | Other series that say how the shape goes between the slices |
| `between` | `home_first`, `every_series` | The home series decides and another one helps where it predicts hidden slices better; or each series decides near its own slices |
| `smooth` | 0 to 60 | Smoothing steps |

A series that is not in `views` has no part in the variant. That makes it a judge.

### The witnesses

- **Edges in a judging series.** The share of the surface that lies on an edge of a series that had no part in it, less the same share for the surface pushed aside (`net`). An outline drawn with an image scores well on that image, so the home series and a used series only describe. How it is read is [below](#how-a-series-judges).
- **Hidden slices.** Slices of the home series are hidden and predicted. It compares ways of filling between slices. A difference below 5 % does not count. A better result here does not prove a better surface at the true spacing ([counter-example](modeller.md)).
- **Inspect.** Per slice of a series: how far the cut of a variant lies from the outline traced on that slice. It says where, which no average does.

A variant counts as `shown_better` when a witness shows a gain and none a loss; otherwise `not_shown_better`, `mixed` or `worse`.

### How a series judges

1. The surface is cut exactly in the planes of that series (`simulate.section.contours`). Every millimetre of the cut counts the same, however the surface is divided into triangles.
2. Along the cut the image is read across the line, 4 mm either way. A function decides for each of these profiles whether the line lies where it should, and the same for the line pushed 1.5 mm in and out. This function (`Judge`) is the only part with an opinion about images, and `Bench(case, judge=...)` exchanges it. It gets all profiles of one slice at once, from inside to outside, and never another slice. The one in use, `neighbourhood_edge`, takes the direction of the edge from the line's surroundings, as `verify.image_edges` does.
3. **The slice is the unit.** The points of one slice share its position and its noise. Each slice gives one number. Two surfaces are compared slice by slice, only on slices that both reach; `length_lost_pct` says how much of either cut lies on the others. `spread` is the standard error of the difference, from its scatter over the slices, and the answer says how many slices there were. A difference counts from 0.02, or from its spread times Student's factor for 95 % where that is more (2.2 for 12 slices, 4.3 for 3). With fewer than three slices there is no answer.

Neighbouring slices are not fully independent, and an error of the registration is common to all of them. The spread does not hold that; the next step does.

### Does a gain last?

`keep` repeats every comparison that shows a gain with both surfaces shifted along and turned about the three axes of the judging series, by as much as its registration may be wrong (12 changes). A ranking that turns round under any of them, in any series, gives `mixed`, and the measured surface stays. A series without a gain is not asked again.

The size is the disagreement between two halves of the registration, and at least 0.4 mm. Two halves that agree do not prove a registration right, because they share its images. Measured on eight registrations with a known movement ([registration.py](../experiments/agent-bench/registration.py)):

| | Halves differ by | 95 % of the structure is off by less than |
| --- | --- | --- |
| Phantom, six registrations | 0.09 to 0.20 mm | 0.37 to 0.41 mm |
| Public case 209, axial series | 0.19 mm | 0.29 mm |
| Public case 209, coronal series | 0.30 mm | 0.90 mm |

The floor covers seven of the eight. In the last one the error is three times the disagreement, and no rule here would have noticed.

The surfaces are also cut a quarter of the slice's thickness above and below its middle. That reads the same picture again: it is a sensitivity of the cut and not a second witness, and the record says so. Where the thickness is not known the slice interval stands in for it.

### What the judge does not know

**It does not know whose edge it found.** Two invented images show it (upright tube, pixels of 0.5 mm, slices of 4 mm; from [the review of the spine lab](research/15-spine-lab-review.md), whose own measure fails on both as well):

| Image | Surface | `net` |
| --- | --- | --- |
| The structure's own faint edge at 15 mm, a neighbour's strong edge at 17 mm | right, 15 mm | −0.48 |
| The same | wrong by 2 mm, 17 mm | 1.00 |
| A dark rim from 15 to 16.5 mm, as compact bone gives | inner side, 15 mm | 1.00 |
| The same | outer side, 16.5 mm | 1.00 |

In the first a right surface scores below its own displaced copy. In the second both sides of the rim are equally good. No spread, no matching of slices and no stress repairs this: the wrong answer is a stable one. Both images are in `tests/bench/test_judge.py` as known weaknesses, and a judge that passes them makes the suite ask for the mark to be removed.

### What cannot be kept

| Reason | Limit | Where it comes from |
| --- | --- | --- |
| `does_not_give_back_its_outlines` | Gate 5; with `every_series`, 1 mm or a pixel on the home slices | Gate 5 takes a thick voxel for the truth through its whole thickness, which a surface shaped by another series must be free to leave |
| `too_far_from_measured` | 95 % within 2 voxels of the model | Choice |
| `volume_changed_too_much` | 3 % | Just above what refinement does by itself on the development cases |
| The held-back slices do not show it to be better | – | A judge is shown on its even slices; `keep` reads the odd ones. Unless they say `shown_better` and the gain lasts, the measured surface stays. No difference is not a reason to change a model |
| `shape_changed_since_it_was_judged` | bit for bit | The coordinates are not those that were scored |

`from_measured_p95_mm` cannot see a small place that went far: one corner of the mesh raised by 1.5 mm leaves it at 0. So every row also gives the largest distance in both directions with its place, in patient LPS millimetres (`farthest_from_measured`, `measured_farthest_from_it`). It is reported and has no limit yet.

### What is kept is what was judged

`keep` leaves a record with two digests (SHA-256 of coordinates and triangles): the shape that the held-back slices judged, and the shape that is kept. `the_kept_shape_is` says how they relate:

| | |
| --- | --- |
| `as_judged` | The same shape |
| `judged_again` | A helping series had given half its slices, and the recipe was built again with all. A series that still had no part in it judged the new shape too, on the same held-back slices, and shows it to be better than the measured surface. `judges` names it. This is not fresh evidence |
| `not_judged` | Built again with all slices, and no series was left. The verdict is about the other shape; `apart_from_the_judged_shape_mm` says how far the two are apart |
| `measured` | The pipeline's own surface |

Where a series is left and does not speak for the new shape, the judged one is kept. `result` compares the digests again and refuses a shape that is not the recorded one.

### Neighbours

Structures are built together but kept one by one, so two of them can come from recipes that were never fitted to each other. `Bench.neighbours` names every pair that runs into each other, with the depth and the place (`trasluz.mesh.contact`: crossings, and also a surface that lies wholly inside another). It reports and refuses nothing.

### Layers

`slice_svg` writes one slice as a sheet in millimetres: the image below, and one group per layer (`model`: the stepped outline the segmentation model gave; `traced`: the outline moved to the image's edge; `variant`: a surface cut at that slice). The sheet carries the matrix that places it in the body. `cage` gives every outline of every registered series in the millimetres of the home series, and `cage_obj` writes them as an OBJ file that Blender reads as edges: the wire frame a modeller works to.

A sheet with the image in it is a study image and is kept like one.

## What was measured

On three development cases of a public lumbar MR collection, a fixed recipe (trace the image edge, fill from the other series) lowered the error of the vertebrae against a fine truth segmentation by 8 to 17 %, and agents that chose their own recipes ended within a few hundredths of a millimetre of it. Twice an agent that searched for a high witness number kept discs that were worse than the measured model. The tables, the rounds and what the agents asked for are in [experiments/agent-bench/README.md](../experiments/agent-bench/README.md).

Two consequences are built in: the last word belongs to slices of a judging series that the agent has not seen (`keep`), and a difference counts only when it is larger than its spread allows. Two more followed. A structure is always built with every other structure of the case present, because the discs that came out worse had been built without the vertebrae beside them. And a helping series gives only every second slice while a recipe is tried: its other slices judge the variant in `keep`, and a recipe that is kept is built again with all slices. Where no series at all is left to judge (a study with one series), `keep` answers `no_independent_judge` and the measured surface stays.

### The corrected judge

Until 2026-12-27 the judge read the corners of the mesh, unweighted, and took its spread from a random split of them. Before and after, on upright tubes with an edge at a known place (Apple M1, `tests/bench/test_judge.py` holds the bounds):

| | Before | Now |
| --- | --- | --- |
| Half of the contour on the edge, one half with six times the triangles: share on the edge, by which half has them | 0.85 or 0.14 | 0.52 or 0.51 (by length: 0.52 or 0.51) |
| 40 series, 20 slices, each slice off by 0.6 mm (standard deviation, two ways): `net` really varied by | 0.085 | 0.081 |
| The spread said | 0.015 | 0.082 |
| Difference to a tube 0.8 mm wider: varied by / the spread said | – | 0.092 / 0.092 |
| The same surface in other triangles and another order moved `net` by | 0.003 | 0.004, a single slice by 0.012 |

On public case 209 every one of 14 recipes was put before `keep`, for vertebrae and discs ([table](../experiments/agent-bench/README.md#after-the-review-a-judge-by-sections)). 14 of the 28 were kept. All 7 kept vertebrae are nearer to the truth than the measured model (0.711 to 0.797 against 0.856 mm). Of the 7 kept discs 2 are nearer (1.398 and 1.404 against 1.415 mm), one is equal and 4 are farther by 0.007 to 0.017 mm. 12 of the 14 that were not kept would have been nearer. So the judge is stricter and its numbers now mean what they say, but on discs it still does not follow the truth: that is the fault described under [What the judge does not know](#what-the-judge-does-not-know). One development case.

## The drawings

A sheet (`slice_svg`) is a slice in millimetres with the model's outline, the traced outline and the section of a variant as layers, and the matrix that places it in the body. Outlines are written as cubic curves that stay within a quarter of a pixel of the points they were found at; the model's own outline is drawn as it is, steps and all. `inspect` writes such sheets, also as pictures, for the slices where a variant and a series disagree most.

## Not built

- **The bench is not in the application.** It needs the segmentation model's labels on every series of a study. The pipeline makes them for one; the stage that makes them for the others (`trasluz.fuse`) is being wired into the run.
- **Tools and a skill inside `trasluz.tools`.** The functions an agent calls live in `experiments/agent-bench/tools.py` for now.
- **Pictures.** `inspect` writes sheets for a person; an agent gets its numbers. The reviewed pictures of [`model_look`](modeller.md) are not connected.
- **The cage inside the modelling box**, for a script in Blender to model to.
- **A judge that knows whose edge it is.** Two candidates are being tested against a truth in `experiments/spine-select`.
- **Neighbours as a rule.** `Bench.neighbours` measures overlaps; nothing refuses a choice because of one.
- **Recipes by region** of one structure.
