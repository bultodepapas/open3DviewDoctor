# 15. A review of the spine lab's ten rounds

**Date:** 2026-12-27. **Question (the lead's):** a second developer built ten experimental rounds of MRI-to-Blender reconstruction in `experiments/spine-lab/`. What do they do, are the methods sound, and what should the application take from them? **Status:** read from the code in the working tree of that day; rounds 7 to 10 were not in git yet. No Blender script and no scan was used. Every figure below comes from public data, phantoms or invented inputs, each with its source.

## Short answer

The lab built good instruments and weak evidence. Its own advice, "test rather than adopt", is right: take the inspection and checking tools, leave the surfaces.

**Five things to take, in order**

1. **The section judge**: exact cuts of the mesh on the acquired planes, weighted by contour length, compared only on planes that every candidate reaches (`round3_linecheck.py`). With it, a spread taken from slices and not from single points.
2. **Freeze, then replay**: the judged shape, and no other, is the one that is delivered (`v9/compare9.py frozen`, `v10/seal10.py replay`).
3. **Stress of a ranking**: the same comparison under small shifts of the registration and at other depths in the slice; a ranking that flips is not a gain (`v6/stress.py`, `v7/trial.py recommend`, `v10/choose10.py`).
4. **The largest local change and where it is**, in both directions, beside the 95th percentile, and a test for crossings between neighbours (`v6/distances.py`, `v6/validate_scene.py`).
5. **The analytic slab projection** (`v4/forward.py project`), more exact and faster than ours.

**Three faults of method**

1. **The score does not know whose edge it found.** It takes the strongest edge within 2.5 mm, whatever its direction and whichever tissue made it.
2. **The reserve was spent.** The series kept for checking were scored again in every round; a later split of them into odd and even slices does not make them unseen.
3. **The effects are smaller than the instrument.** From V5 on no point may move by more than 0.10 to 0.22 mm, and the surfaces are judged with a tolerance of 0.5 mm and chosen by margins with no estimate of their noise.

Two of these faults have a counterpart in our own bench. See [What the review found in our own code](#what-the-review-found-in-our-own-code).

## Round by round

| Round | What the code does | How it decided | Judgement |
| --- | --- | --- | --- |
| V1 `surface.py`, `witness.py` | Contours a blurred occupancy field, with a higher threshold against a competing tissue; blends a second registered segmentation where overlap and coverage suffice; `anchor` moves vertices by a vote of image gradients | A language model picked bounded parameters and one method per family from development scores | Field and blending are sound. `anchor` reads each vertex on the nearest slice, up to half an interval away from where it lies |
| V2 `axial.py`, `promote.py` | One smooth displacement field on a 1 mm lattice, driven by a second image plane | `promote.py` checks digests, closure and overlap | Not evidence: no image score takes part in the promotion. The field also moves structures that gave no observation |
| V3 `round3_fit.py`, `round3_linecheck.py` | Exact triangle–plane sections; profiles across the contour; a lattice field solved by conjugate gradients, optionally tangent to constant volume | Model picks among eligible recipes | The geometry is right: the condition is taken along the in-plane normal and projected correctly. The section code is the best of the lab. The score has fault 1 |
| V4 `v4/forward.py`, `v4/refine.py`, `v4/crossings.py` | Integrates occupancy through the slice along each pixel's ray; refits after each pass; compares series along the lines where their planes cross | Script limits, then a model | `project` is very good. The comparison of slice profiles is confounded: only the box profile got several passes. `crossings.py` checks a registration from the images alone |
| V5 `v5/fit.py`, `v5/pose.py`, `v5/roots.py` | Disc profiles need agreement from another orientation; opposing shifts are vetoed; a registration proposal is fitted on even planes and tested on odd ones and on a third view | Development score plus phantom means, then a model | Veto and `pose.py` are good designs. `roots.py` marks repeated dark spots; its own control shows that a copied blemish passes |
| V6 `v6/distances.py`, `v6/support_map.py`, `v6/stress.py`, `v6/review_agent.py` | Two-way point-to-triangle distances with the maximum; classes of support per vertex; seven poses; a scripted rule with a model beside it | Script | The most useful round. The support map is built from the views used for fitting, so it can describe and never confirm |
| V7 `v7/bone_fit.py`, `v7/trial.py` | Moves vertebrae by our own `prepare.refine.outline_field`, in three variants, with a veto per vertex | Script: every reserved series must gain at every pose | The strictest and best decision rule of the ten |
| V8 `v8/native8.py`, `v8/skills/` | Geometry unchanged. Reading guides, and the rank of a structure's signal within its slice | Three prompts, one synthetic deck, equal full marks | The deck cannot tell the prompts apart. The rank must stay out (below) |
| V9 `v9/fit9.py`, `v9/compare9.py` | Seven smoothing and fitting variants under one guard: pinned within 0.60 mm of a neighbour, free from 1.85 mm | Script, development series first, then a freeze | The guard and the freeze are good. The weights of the hybrid (0.82, 0.45, 0.28) are set by hand |
| V10 `v10/fusion10.py`, `v10/choose10.py`, `v10/seal10.py` | A pool per structure from all earlier rounds, with the unchanged one kept; chosen on odd slices, checked on even ones | Script | Clean bookkeeping. The statistics are faults 2 and 3 |

Where documents and code differ, the code counts:

- The V10 tag "V1 · Anchored" names what was an assembly of different methods per family.
- V10's "historical fields" are not independent opinions. Each round started from the one before, so a median over them (`robust_field`) mostly votes on undoing the latest step, and a small deviation is not agreement. The duplicate test removes identical fields only.
- The self-contact checks skip triangles that share a corner, so a fold between adjacent faces is missed, and no test of crossings sees one closed surface lying wholly inside another.

Checked and found correct: LPS millimetres against Blender metres, the pixel centre against the corner, refusal of mirrored registrations, thickness kept apart from spacing, and the reading back of scene and GLB. The exporter marks everything as modelled.

## The faults in detail

### Whose edge?

`round3_linecheck._profiles` takes the absolute gradient and `_peak` the strongest maximum in the window. Two invented images show the result (upright cylinder, 0.5 mm pixels, 4 mm slices; repository environment, Apple M1). The score is the share within 0.5 mm of an edge, less the same share for the contour pushed 1.5 mm aside.

| Image | Surface | Lab score | Our `edge_agreement` |
| --- | --- | ---: | ---: |
| Own faint edge at 15 mm, a neighbour's strong edge at 17 mm | right, 15 mm | −0.32 | −0.47 |
| The same | wrong by 2 mm, 17 mm | 1.00 | 1.00 |
| Dark rim from 15 to 16.5 mm, as cortical bone gives | inner side, 15 mm | 1.00 | 1.00 |
| The same | outer side, 16.5 mm | −0.50 | 1.00 |

A right surface can score below its own displaced copy. Our measure takes the direction of the edge from the surroundings, but in the first case both edges fall the same way, so it fails too. In the second it accepts both sides of the rim. **Neither measure establishes identity.** This agrees with [bench.md](../bench.md): growing whole outlines to the edge raised every edge number and the true error alike, in six of six structures.

### Phantoms that can only pass

The phantoms of V3 to V5 start from a true shape and *shift* it. The solver's strict mode forbids a first-order change of volume, and a shift is exactly what that allows. On an invented ball of 15 mm radius, `round3_fit.solve` recovered 99 % of a 0.3 mm shift, and 16 % of a uniform growth of 0.3 mm (99 % without the constraint). A segmentation that is evenly too wide or too narrow cannot be corrected, and no phantom would have shown it.

One result deserves more attention than the lab gave it. `v5/simulate.py` disturbs ten discs of five patients of the public SPIDER collection and also tests one image stack that is misaligned by about 1.7 mm. Mean error along the normal, from the lab's stored output (hardware not recorded there):

| | Start | After two passes | Best variant |
| --- | ---: | ---: | ---: |
| Images aligned | 0.342 mm | 0.183 mm | 0.153 mm |
| One of three stacks misaligned | 0.342 mm | 0.504 mm | 0.424 mm |

With this stack misaligned, **every variant left all ten discs worse than the start**. A second run (`--axes`) shows that it matters which stack is off: the best variant went from 0.361 to 0.445 mm with the sagittal stack displaced, but still improved to 0.236 mm with the coronal and 0.202 mm with the axial one. The first finding matches ours, that fusing three stacks harms at 2 mm.

The phantoms used SPIDER patients 5, 7 and 11, and V5 all of 5, 7, 11, 18 and 22. These are the held-out patients of [experiments/thick-slice](../../experiments/thick-slice/README.md). They no longer count as held out for anything that descends from the lab.

### Selection

- V10 chooses the best of up to a dozen shapes per part. The best of many noisy scores is too high by construction; without a noise estimate the threshold of 0.025 percentage points has no meaning. Our bench asks for 2 points and twice the spread.
- A family mean above zero can hide a part that lost, and a missing plane is not always kept apart from a loss.
- Series of the same orientation share position errors and slice gaps. Two of them are two contrasts, not two views. Depth offsets re-read the same pixels.
- Pose stress used shifts of ±0.5 mm only, never a rotation, and V10 dropped it.

### Language models

In V1 and V3 to V5 a model made the last choice within limits set by scripts. Where only one option passes the limits the choice is a formality, and where several do, nothing shows that the model chooses better than the score. From V6 on scripts decide, as rule 3 of [CLAUDE.md](../../CLAUDE.md) asks. The recorded model name is a label, not a proof of which model answered.

## Tool by tool

| Lab tool | Ours | Verdict |
| --- | --- | --- |
| Exact sections with length-weighted profiles, `round3_linecheck` | `simulate.section.contours` and `resampled` cut and weight; `bench.score.witness` does not use them and reads mesh corners | Better than our judge, equal to our cutter. Join the two |
| Slab projection, `v4/forward.project` | `simulate.section.coverage`, seven layers | Better. Invented ball, 9 mm radius, 4 mm slab, no blur: largest error 0.007 against 0.129; 0.04 s against 0.60 s for five slices. The Gaussian profile is new to us; no evidence yet that it helps |
| Two-way distances, `v6/distances.compare` | `mesh.distance`, `compare`: both directions, exact, with maximum | Equal in `compare`. Our bench reports mean and 95th percentile only. The lab's control: a 1.5 mm bump at one vertex gives a 95th percentile of 0 |
| Support map, `v6/support_map.py` | `modeler.classes`: on a slice, between slices, inferred | Complementary. Ours says whether a slice saw the place; the lab's whether two orientations agree. For display and abstention |
| Pose stress, `v6/stress.py` | None; `fuse.register` gives a disagreement in mm | New. Scale it with that disagreement and add rotations |
| Displaced controls | `verify.image_edges`, `simulate.edges.by_chance` | Equal |
| Depth at ±¼ slice, `v10/choose10.measured` | `contours(height=…)` can cut there | New as a check. A sensitivity, not a second witness |
| Reversible scene, `v6/build_scene.py`, `v9/studio9.py` | None in `studio/` | New and good: frozen Basis, same triangles, one key |
| Reopening scene and GLB | `export.read_glb` | Equal for GLB; new for the scene |
| Crossings between objects | `modeler.measures.crossings`, within one mesh | New between neighbours |
| Guard near neighbours, `v9/fit9.taper`, `clearance` | Building all structures together | Worth a test; the two distances are unproven |
| Pool per part, V10 | `Bench` variants with `measured` kept | Equal in idea; ours has the stricter margin |
| Frozen digest and replay | Digests of run files; not between verdict and kept shape | Better |
| Linked slices and slab band, `v9/slab9.js` | `web/js/slices.js`: linked crosshair, no slab | Better for thick slices |
| Registration read at plane crossings, `v4/crossings.py`, `v5/pose.py` | `fuse.register`: two half registrations | Complementary: it reads images only |

## Skills and prompts

Useful, and not yet in our skills:

- Look at the image with every contour off first. Start a review with the largest loss.
- A reformat of one series is no second witness. Two series of the same plane are two contrasts, not a second view.
- Slice thickness and slice spacing are different numbers. A slanted border is a broad ramp in a thick slice.
- Fat shifted against water, and ringing beside a sharp edge, draw a second line. One stripe is not a layer.
- Where two layers merge into one dark band, keep one interface.
- For the auditor: judge a hard failure before missing evidence, and a new choice made after opening the audit needs new evidence.

Already said by ours: compare an edge with chance, the nearest edge may be the neighbour's (`model-eyes`); people move between series, brightness has no scale, bone has a dark rim (`kind-mr`); do not chase a number (`model-spine`); the auditor only takes away (`model-auditor`).

To be kept out:

- Every passage on the brightness of marrow, discs or muscle, on fat within muscle, or on flow and patency (B04, B08, B09, M08, M09, N09 in `v8/skills/`). They are carefully worded, but they ask a model to look at a tissue's state. The images cannot establish it and rule 4 forbids showing it.
- Naming a level by counting, a nerve root by its course, or a side by an anatomical neighbour (B01, N05, N08). Names come from the software.
- The signal rank per structure in `v8/native8.py`, and the marked spots of `v5/roots.py`.

The skills also send the agent to outside pages. Ours should stay complete without a network.

## What failed, and why

| Approach | Mechanism |
| --- | --- |
| Voting by gradients (V1) | Reads the wrong slice height; unsigned edge |
| Field driven by one more plane (V2, V3) | Moves neighbours without evidence; takes a small registration error for a difference of shape |
| Repeated reprojection (V4) | Converges to the same edge the score looks for; error of identity remains |
| Agreement across orientations (V5, V6) | Two views can agree on the same wrong border; a misaligned stack does harm before the veto acts |
| Transfer of our in-plane refinement (V7) | The step is capped at 0.10 to 0.16 mm, below the pixel and below the shifts of 0.5 mm it is tested with; no such test can tell it from a shift |
| Smoothing under a guard (V9) | It optimises the shape's own numbers; no truth was there to say whether the smoother surface is nearer |
| Mixing old candidates (V10) | A chain of dependent steps treated as votes; the best of many by chance |

## Against our own measurements

| We measured, on public data with a truth | The lab |
| --- | --- |
| Refining on the edge helps vertebrae slightly (0.857 to 0.846 mm), not in every patient | Cannot speak: no truth, and steps too small for its score to resolve |
| A second plane helps between slices (0.846 to 0.799 mm) | Cannot confirm a gain in mm; its misaligned phantom shows the condition for it |
| The spine model's own 1 mm map helps between slices | Consistent. `retention.py`: Dice 0.975 straight from 1 mm labels, 0.954 through simulated 4 mm slices (SPIDER, resampling only) |
| Edge agreement rose for discs without a confirmed gain in truth | Agrees, and explains it: the score does not know whose edge it is |
| A fitted reference shape is nearer the truth than the fill in 92 of 95 fits | Silent: no shape prior was tried |
| Smoothing muscle across slices made the error larger | Silent on truth: its muscle surfaces were never compared with one |

Nothing in the lab contradicts a measured result of ours.

## What the review found in our own code

- **The spread in `bench.score.witness` is far too small.** It splits points at random, but points of one slice stand or fall together. On 40 invented series whose slices were each off by a random amount (0.6 mm standard deviation), the net share varied by 0.174, our spread said 0.006, and a split by slice 0.151. "Twice the spread" therefore protects from little, and the fixed margin of 0.02 does the work.
- **Its points are mesh corners without weights.** With half a contour on the edge and half off it, the share came out as 0.85 or 0.14, depending on which half had six times the triangles. The lab's sections gave 0.47 and 0.46.
- **`Bench.keep` keeps an inconclusive result.** `not_shown_better` on the held-back slices does not return to the measured surface.
- **The kept shape is not the judged one.** After the verdict the recipe is built again with all slices; the new mesh is checked for objections and not judged, and the record does not say that it is another object.

## Work items, in order

| | Take from | Put into | Rewrite | Test that proves it |
| --- | --- | --- | --- | --- |
| 1 | — | `bench/session.py keep` | Inconclusive keeps the measured surface; the rebuilt shape is judged again where a judge is left, or recorded as not judged, with its own digest | Phantom without any difference: `measured` stays. Changed coordinates after the verdict: refused |
| 2 | `round3_linecheck._sample`, `_pair` | `bench/score.py`, on `simulate.section.contours` and `resampled` | Keep our edge direction; matched planes; difference per slice, spread over slices; coverage lost by matching is reported | The two invented cases above; retriangulation leaves the score alone; the spread covers repeated phantoms |
| 3 | `v6/stress.py`, `v7/trial.recommend`, `choose10.DEPTH` | new `bench/stress.py` | Shifts and rotations scaled by `Registration.disagreement_mm`; a flip gives `mixed` | Phantom with a gain that a 0.5 mm shift undoes; one with a stable gain |
| 4 | `v6/distances.compare`, `validate_scene` contact idea | `bench/score._apart`, `modeler/measures.py` | Maximum and its place; crossings and containment between neighbours, without bpy | The 1.5 mm bump; two overlapping boxes; a ball within a ball |
| 5 | `v4/forward.project` | `simulate/section.py` | Return one `Plane`; blur off by default; keep `coverage` for open meshes | Ball and slanted box against the closed form |
| 6 | `v4/crossings.py`, `v5/pose.py` | `fuse/register.py`, as a check | Reports or lowers trust; never moves a series by itself | Two phantom stacks with a known shift; flat images give no answer |
| 7 | `v9/slab9.js`, `v10/audit10.js` | `web/js/slices.js` | Band of a slice's thickness in the other plane; a number links to its slice | Known planes in the web tests, tilted and mirrored |
| 8 | `v6/support_map.py` | `modeler/classes.py`, a look | Agreement or conflict of orientations; never raises a class | Phantom with one shifted view: conflict, and nothing is raised |
| 9 | Skill sentences above | `kind-mr`, `model-eyes`, `model-auditor` | In our words, one layer each | Skill tests; planted faults for the auditor |
| 10 | `v6/build_scene.py`, `mr_review.py`, `v9/studio9.py` | `studio/` | A reviewed template: frozen Basis, one key, cards from derived pictures | Reopen and compare coordinates; the asymmetric phantom |

Items 1 and 2 come first because every later comparison rests on them. After them, one experiment is worth its cost: the guard of V9 and the veto of V7 on public patients that neither line has used, against the truth in mm.

**Not to integrate:** any of the lab's surfaces or its choice per level; `robust_field`; the hybrid's weights; edge-driven deformation of discs; `gradient_vote`; the muscle consensus as a displayed shape (two outputs of one model are not two witnesses); signal ranks and spot markers; recipes chosen by a language model; the macOS sandbox scripts.

## Licences

- 17 Python files of the lab import `bpy` or `mathutils`. They follow Blender's GPL and may be taken over into `studio/` only (GPL-3.0-or-later). The contact checks use Blender's BVH trees and must be written anew for the core.
- The files named for `src/trasluz` (items 2 to 6 and 8) use NumPy, SciPy, VTK and our own modules. No copied third-party code was seen in them, and they carry no licence note; the author should confirm the project's licence.
- The viewers embed Three.js with its licence text. The code to take over does not need it.
- The muscle rounds use MuscleMap, which `v4/tissues.md` gives as MIT. That was not checked here.

## What was run

Pure functions on invented inputs: `round3_linecheck.evaluate`, `round3_fit.solve`, `v4/forward.project`, and ours beside them; and the lab's tests for projection, distances and support map (61 passed). Python 3.12.16 on an Apple M1. The other tests, the Blender scripts and the browser viewers were not run, and the builders of scenes and reports were read only in part.
