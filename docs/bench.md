# The modeller's bench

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
  H -->|speak for it| V[Variant]
  H -->|speak against it| M[Measured surface stays]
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

- **Edges in a judging series.** The share of the surface that lies on an edge of a series that had no part in it, less the same share for the surface pushed aside (`net`). An outline drawn with an image scores well on that image, so the home series and a used series only describe. `spread` says how much `net` varies between separate parts of the surface; a difference below twice the spread, or below 0.02, does not count.
- **Hidden slices.** Slices of the home series are hidden and predicted. It compares ways of filling between slices. A difference below 5 % does not count. A better result here does not prove a better surface at the true spacing ([counter-example](modeller.md)).
- **Inspect.** Per slice of a series: how far the cut of a variant lies from the outline traced on that slice. It says where, which no average does.

A variant counts as `shown_better` when a witness shows a gain and none a loss; otherwise `not_shown_better`, `mixed` or `worse`.

### What cannot be kept

| Reason | Limit | Where it comes from |
| --- | --- | --- |
| `does_not_give_back_its_outlines` | Gate 5; with `every_series`, 1 mm or a pixel on the home slices | Gate 5 takes a thick voxel for the truth through its whole thickness, which a surface shaped by another series must be free to leave |
| `too_far_from_measured` | 95 % within 2 voxels of the model | Choice |
| `volume_changed_too_much` | 3 % | Just above what refinement does by itself on the development cases |
| The held-back slices speak against it | – | A judge is shown near its even slices; `keep` reads the odd ones. If they say `worse` or `mixed`, the measured surface stays |

### Layers

`slice_svg` writes one slice as a sheet in millimetres: the image below, and one group per layer (`model`: the stepped outline the segmentation model gave; `traced`: the outline moved to the image's edge; `variant`: a surface cut at that slice). The sheet carries the matrix that places it in the body. `cage` gives every outline of every registered series in the millimetres of the home series, and `cage_obj` writes them as an OBJ file that Blender reads as edges: the wire frame a modeller works to.

A sheet with the image in it is a study image and is kept like one.

## What was measured

On three development cases of a public lumbar MR collection, a fixed recipe (trace the image edge, fill from the other series) lowered the error of the vertebrae against a fine truth segmentation by 8 to 17 %, and agents that chose their own recipes ended within a few hundredths of a millimetre of it. Twice an agent that searched for a high witness number kept discs that were worse than the measured model. The tables, the rounds and what the agents asked for are in [experiments/agent-bench/README.md](../experiments/agent-bench/README.md).

Two consequences are built in: the last word belongs to slices of a judging series that the agent has not seen (`keep`), and a difference counts only when it is larger than twice its spread. Two more followed. A structure is always built with every other structure of the case present, because the discs that came out worse had been built without the vertebrae beside them. And a helping series gives only every second slice while a recipe is tried: its other slices judge the variant in `keep`, and a recipe that is kept is built again with all slices. Where no series at all is left to judge (a study with one series), `keep` answers `no_independent_judge` and the measured surface stays.

## The drawings

A sheet (`slice_svg`) is a slice in millimetres with the model's outline, the traced outline and the section of a variant as layers, and the matrix that places it in the body. Outlines are written as cubic curves that stay within a quarter of a pixel of the points they were found at; the model's own outline is drawn as it is, steps and all. `inspect` writes such sheets, also as pictures, for the slices where a variant and a series disagree most.

## Not built

- **The bench is not in the application.** It needs the segmentation model's labels on every series of a study. The pipeline makes them for one; the stage that makes them for the others (`trasluz.fuse`) is being wired into the run.
- **Tools and a skill inside `trasluz.tools`.** The functions an agent calls live in `experiments/agent-bench/tools.py` for now.
- **Pictures.** `inspect` writes sheets for a person; an agent gets its numbers. The reviewed pictures of [`model_look`](modeller.md) are not connected.
- **The cage inside the modelling box**, for a script in Blender to model to.
- **Neighbours.** Structures are built together, but each is judged alone, and two structures kept from different recipes are not checked against each other: nothing measures a gap or an overlap between a vertebra and the disc beside it.
- **Recipes by region** of one structure.
