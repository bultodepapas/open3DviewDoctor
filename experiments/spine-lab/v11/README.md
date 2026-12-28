# V11 · Two-pass MRI surface review

This research workflow lives alongside the application. It operates on registered lab derivatives. It never loads an external API, writes into a previous run or trains a new segmentation network.

Read the [two-pass skill](skills/mr-two-pass/SKILL.md), [English reviewer instructions](review_prompt.md) and [earlier method history](../v10/lineage.md). Keep the images and all study-level results inside the ignored data tree. The portable agent kit contains instructions only.

## Prepare a study

Use a verified transfer-format input directory under the private spine lab tree. It needs the original indexed reference in `baseline.npz`, the guarded hybrid in `trial-v9.npz`, and the previous per-part assembly in `candidate.npz`. The hybrid may omit parts without a proposal. Every other part must preserve its identity and ordered faces. The names refer to modelling stages, not to different subjects.

Supply `registration.json` with the home group and each stack's rigid transformation from the common frame, orientation, sequence, thickness, plane count and acceptance. Also supply `guide.json` with a part dictionary, `cards.json` with local grayscale card names, one-based indices, dimensions and pixel-centre matrices, the PNG files and matching NIfTI volumes under `ingest/volumes/`. All inputs require SHA-256 sidecars. Keep identifiers out of titles and labels. Mesh and image transforms use patient LPS millimetres.

Create a private JSON plan like this synthetic example. Only accepted groups may participate. The primary stack cannot also be a development or reserve group.

```json
{"title":"Synthetic example","review":["contrast_a","oblique_b"],"reserve":["other_c"]}
```

## Start and stop

From the repository root, use the existing editable environment. The start command requires a fresh output tag.

```bash
bash experiments/spine-lab/v11/run.sh start example-input example-output data/spine-lab/example-plan.json
```

The first command deliberately exits after writing the pass-one mesh, slices and pending request. Hand an independent local reviewer the request, its SHA-256 and the named sheets. The reviewer must return `review.json` in the output folder. The request includes the complete interface. No default answer allows an edit. Do not provide reserved images, prior evaluations or a preferred result to the reviewer.

## Resume once

```bash
bash experiments/spine-lab/v11/run.sh resume example-output
```

The wrapper uses a network-denied macOS Blender subprocess. It requires the local Blender runtime used by transfer10, archived lab modules and vendored Three.js. The viewer opens on the first pass. In Blender set V11_mix to 0 for the first pass or 1 for the second. MR_card selects a linked image. The embedded START HERE text lists the controls. If a stage stops, inspect its output and invoke only the remaining named stages. Never overwrite a frozen assembly or select against a revealed audit.

For a multi-study index use `report11.py INDEX_TAG OUTPUT_TAG ...` after creating a private index folder named `v11`. Place a copy of the reviewer instructions and a checked agent kit in that folder. The web viewer expects a sibling index there. The optional projection analysis is a separate private input and never drives a correction.

## Design choices and limits

* Pass 1 mixes two thirds of the guarded V9 motion and one third of V10 motion projected onto the original normals. This is a fixed experimental prior. The selection comparisons are retrospective.
* Pass 2 uses odd-numbered images, suppressing gradients on even slices. The inherited edge detector checks peaks at two smoothing scales. Conflicts over 0.45 mm or opposing directions veto a vertex. Vetoes also cover near-field ends, low clearance, and exhausted displacement budgets. Each step is capped at the smaller of 0.12 mm, 55% of the residual and the unused portion of the original 0.16 mm budget. These are conservative experimental limits on motion.
* Three local trials test separated angles, a smaller step, and a full guarded step where permitted. Selection weights center and the two quarter-thickness probes 60/20/20. It discounts repeated stacks and requires two positive family votes, positive average center and overall changes, a weakest weighted gain of at least −0.05 percentage points, score above 0.002 points and no more than 4% additional roughness.
* The frozen audit compares identical even slices at all depths. A hold records any nonpositive gain or margin, or insufficient coverage. Local matched-profile coverage and additional context checks remain separate. The stricter local comparison excludes a vertex that switches planes. Registration, masks and earlier revisions can reuse acquisitions. The audit does not establish independent clinical accuracy.
* The second pass is a review candidate. The first pass remains available. Fixed context can be partial. Sections show geometric intersections, not simulated MRI intensities. Review the raw input whenever a contour follows a plausible competing boundary.

## Verification

```bash
.venv/bin/python -m pytest -q -o addopts='' experiments/spine-lab
.venv/bin/ruff check experiments/spine-lab/v11
.venv/bin/ruff format --check experiments/spine-lab/v11
```
