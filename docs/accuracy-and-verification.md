# Accuracy and verification

[Task index](guide/index.md) · [Read a report](guide/verification.md) · [Current input support](guide/inputs.md)

What "accurate" means in this project, what each kind of input can support, and the checks every model must pass before anyone sees it.

The evidence behind this page is in [research/01](research/01-segmentation-models.md), [research/03](research/03-reconstruction-methods-and-limits.md) and [research/05](research/05-llm-roles-verification-compliance.md). Numbers quoted here are published figures unless a section says they were measured, with the hardware, data and version.

## The claim we make

> Every surface in a model is either traceable to voxels of the source images, or visibly labelled as not being so. Every model ships with a report saying how far each structure can be trusted and why.

We do not claim diagnostic accuracy, surgical-planning accuracy or sub-voxel accuracy. For the best input (CT with slices of 1.25 mm or less), the defensible statement for large bones and solid organs is "within about 1–1.5 mm on average, with larger local errors possible".

## Where the error comes from

A review of 139 papers on medical 3D models found a median error of 0.8 mm from segmentation, 0.26 mm from printing and 0.825 mm in total. Segmentation dominates. The pipeline treats each stage as a separate, measured source of error.

| Stage | Typical contribution | What we control |
| --- | --- | --- |
| Acquisition | Set by the scan: slice thickness, artefacts, MRI distortion of 1–3 mm away from the centre | Nothing. We read it, report it, and let it cap the tier |
| Segmentation | The largest term. General models work at 1.5 mm; a one-voxel boundary error is normal. The spine model for MRI works at 1 mm | Model choice, [refinement on the native grid](#outlines-at-the-resolution-of-the-image-as-built), independent second model, rule checks |
| Meshing and smoothing | Small if bounded, large if not. Laplacian smoothing visibly shrinks airways; decimation damages measurements | Bounded smoothing, deviation measured against the unsmoothed mask, measurements only on the reference mesh |
| Scene building and export | Should be zero. In practice: unit errors, axis flips, accidental edits | The geometry lock below |
| Presentation | Photorealism raises perceived certainty without raising accuracy | Plain default look, tier styling, source slices one click away |

## Fidelity tiers

Tiers apply to each structure, not to the study. One scene can hold a Tier A femur and a Tier B meniscus.

| Tier | Shown to the user as | Criteria | How it is built | Measuring |
| --- | --- | --- | --- | --- |
| **A** | Measured from your scan | Original volumetric data, valid geometry, largest voxel side ≤ 1.25 mm, structure visible in this sequence, no major artefact nearby | Segmentation, refinement on the native grid, isosurface, bounded smoothing | Allowed, on the reference mesh |
| **B** | Measured, with gaps filled in | Real slices that are thick, gapped, lossy, or whose scale was supplied by the user | Fusion of several registered series, contour interpolation; self-trained super-resolution for display only | Allowed with ± one slice interval along the slice axis. Disabled without a confirmed scale |
| **C** | Estimated from flat images | One or two projections and a validated shape model for that bone | Shape model or learned 2D-to-3D | Disabled |
| **D** | Illustration, not your anatomy | Template or atlas | Generic model | Disabled |

Rules:

1. **The lowest tier wins.** A structure takes the lowest tier of any step that produced it.
2. **Tiers only go down automatically.** Raising one needs a named human reviewer and a date.
3. **Refusing is a valid result.** If the input cannot support a 3D model, the tool shows the 2D images and says why.
4. **Tier D never mixes silently with patient data.** It lives in a separate layer with a distinct flat style, a pattern on the part itself and a counted line in the legend of every picture.
5. **Absence is not evidence.** The report lists what was not assessed. A model with no visible tumour says nothing about tumours.
6. **Tier and provenance travel with every export.**

The thresholds (1.25 mm, the smoothing limits below) are starting proposals. Phase 1 experiments set the real values.

### What each input supports

| Input | Best tier | Honest expectation |
| --- | --- | --- |
| CT, slices ≤ 1.25 mm | A | Bone about 0.2–0.9 mm against physical references in published studies. Organs and vessels need contrast |
| CT, 1.5–5 mm | B | About 0.9–1.4 mm RMS on a mandible study, worse along the slice axis. Thin bone and joints unreliable |
| CBCT | A for bone | High resolution, unreliable intensity. No fixed thresholds |
| MRI, 3D near-isotropic | A | Bone about 0.3–0.8 mm, plus distortion off-centre |
| MRI, routine 2D with 3–5 mm slices | B | In-plane contours measured. Between slices, interpolated: up to one slice interval of uncertainty |
| NIfTI, any voxel size | B | The file does not say how the scan was made. Thin voxels may have been resampled from thick slices, so the voxel size is not taken as proof of detail |
| Image stack as JPEG or PNG, scale confirmed | B | Shape only as good as the supplied scale. Intensities outside the exported window are lost |
| Image stack, no scale | B, "not to scale" | Shape only. No measuring |
| Two X-ray views of a supported bone | C | Outline measured, shape from a population model. A late research feature; no validated open weights exist today |
| One X-ray | None | 2D overlay on the image, plus an optional Tier D illustration |
| Report only, or a few images | D | Nothing patient-specific |

A single X-ray does not contain a 3D model. Depth would come entirely from the training population, which predicts average anatomy well and the patient's fracture or deformity badly. That is the opposite of what the patient needs, so the tool does not offer it.

General image-to-3D generators (TRELLIS, Hunyuan3D, SAM 3D) are excluded for anatomy. A 2026 benchmark measured them below 0.26 voxel Dice on medical slices.

## Verification gates

Every study passes these in order. A hard gate stops the pipeline. A soft gate lowers the structure's status and records the reason.

| # | Gate | Catches | Type |
| --- | --- | --- | --- |
| 1 | **Geometry.** Spacing computed from slice positions, not from the thickness tag. Missing or duplicated slices. Gantry tilt. Units. Fake DICOM (secondary capture, lossy export). Images computed from others, fluoroscopy, several volumes in one series. A second reader must give the same grid and the same values | Stretched, sheared or mis-scaled models; a volume that never existed | Hard. What is only suspected, or not checked, is a warning or caps the tier at B |
| 2 | **Orientation.** One internal coordinate convention. Sign of the affine determinant tested. After segmentation: liver on the patient's right, spleen and cardiac apex on the left | Mirrored models. Segmentation models swap left and right silently on a mirrored scan | Hard. On conflict, stop and ask a human. Never auto-correct: situs inversus exists |
| 3 | **Anatomical rules.** Structure touches the scan edge. Connected components. Minimum volume. Paired labels on the correct sides. Vertebra and rib count and order. Intensity range per structure on CT | Truncated anatomy shown as whole, fragments, swapped labels, skipped levels, leakage into the wrong tissue | Soft, per structure |
| 4 | **Independent second model**, for selected structures | Structure-specific failures of the primary model | Soft. Disagreement is mapped onto the surface |
| 5 | **Mesh round trip.** The final mesh is re-voxelised and compared with the mask: volume change, 95th-percentile and maximum surface deviation, watertightness, self-intersections | Errors added by meshing, smoothing, decimation | Hard above the limit |
| 6 | **Geometry lock.** The mesh exported from Blender is compared vertex-by-vertex with the mesh that went in | Any edit, rescale or axis flip during scene building or export | Hard |
| 7 | **Contour overlay.** Outlines of the *final* mesh are drawn on the source slices in three planes | Everything the automatic checks missed. This is the RSNA 3D Printing group's published practice | Human sign-off before a model is shared |

Gate 1 as built (2026-12-27), where the table is too short:

- **Computed images are refused.** Projections, reformats, renderings and maps are recognised word by word in `ImageType` and by the coded derivation. Free text, such as a series description, is only a hint: it lowers the tier to B and the rank, and refuses nothing.
- **A thin slab carries no model.** The primary stack has at least 10 slices and 10 mm of depth. A smaller one may still be listed as an alternative.
- **The second reader counts when it fails to read, too.** A stack that SimpleITK cannot read stops, like one it reads differently. Multi-frame files are compared with dcm2niix; where that program is missing, the stack passes and tier A is out of reach. Switching the second reader off by option does not lower the tier.
- **Memory is estimated before a pixel is read.** A stack that needs more than the machine or the container has left is refused, with both figures in the message.
- **Inverted grey (MONOCHROME1) keeps its stored values.** It is a rule for display, not for the data. SimpleITK inverts the values on reading; the comparison undoes that first. A warning tells a person to look, and a stack that mixes both kinds stops.

Three rules of gates 1 to 3 as built:

- **A warning about the study reaches the structures.** A warning of gate 1 lowers every structure to "check with care", because the images are the same for all. A warning of gate 2 lowers the structures that have a side and those the check compares.
- **The scan ends where its image data ends.** A structure that ends at empty padding inside the grid, as after a tilted resampling or beside a circular field of view, is partial like one that ends at the edge of the grid. Padding is found by its constant value from the border of the grid inwards.
- **Without a confirmed scale no volume is stated**, and the report carries the limit `scale_unconfirmed`.

Starting limits for gate 5, to be tuned on phantoms: volume change ≤ 2 % (≤ 5 % for thin or small structures); 95th-percentile deviation ≤ 1 voxel; maximum ≤ 2 voxels; no claimed detail below about 2 voxels.

### Gate 5 as built, and what the phantoms showed

Measured on 2026-12-26 with the G0 phantoms (Apple M1, 8 GB, VTK 9.7.3, `trasluz` 0.0.1). These are properties of the meshing code against analytic shapes, not of any segmentation model.

**The reference mesh** is unsmoothed surface nets. It follows the voxel boundary exactly, so its volume equals the mask's volume. **The display mesh** is smoothed with a bounded filter of our own (Taubin steps, each point limited to half the largest voxel side, and to half a voxel along each grid axis). A plain Laplacian filter lost 7–12 % of the volume of a 5 mm sphere on a 1 mm grid, which is why it is not used.

Distance from the mesh to the true surface of a 20 mm sphere, worst of four grid positions, as mean / 95th percentile / maximum in millimetres:

| Voxel size (mm) | Reference mesh | Display mesh |
| --- | --- | --- |
| 1.0 isotropic | 0.33 / 0.72 / 0.86 | 0.12 / 0.29 / 0.59 |
| 0.5 isotropic | 0.16 / 0.36 / 0.43 | 0.06 / 0.14 / 0.26 |
| 0.5 × 0.5 × 4.4 (thick slices) | 0.80 / 1.90 / 2.22 | 0.51 / 1.52 / 2.56 |

On isotropic grids the error scales with the voxel: about a third of a voxel on average and under one voxel at worst for the reference mesh. With 4.4 mm slices the error along the slice axis dominates, which is the reason such a study is Tier B.

**What "one voxel" means in gate 5.** Deviation is measured in index space, where each voxel is a unit cube, so a 4.4 mm slice counts as one voxel along its axis. Measured in millimetres against the smallest voxel side instead, every thick-slice study would fail. For isotropic grids the two definitions agree.

**Thin structures.** A plate thinner than one voxel can vanish. So can a tube thinner than about 1.4 voxels that runs along a grid axis; a one-voxel oblique tube broke into 21 pieces. The worst volume error of a tube was 36 % at a diameter of 2 voxels, 29 % at 3 and 20 % at 4. The rule "no claimed detail below about 2 voxels" is therefore too generous for volumes of tubular structures: at 2 voxels the shape is present, but its volume is not a measurement.

**Not built yet:** self-intersection testing (reported as "not run"), and error-driven decimation.

### Thick slices as built: filling in between them

A routine 2D MRI has fine pixels and slices several millimetres apart. Meshing the label map as it is gives stacked slabs. Since 2026-12-27 the `prepare` stage fills in the label map between slices by shape-based interpolation before the surfaces are made, whenever the slices are more than 1.25 mm apart. The method, the data and every figure are in [experiments/thick-slice/README.md](../experiments/thick-slice/README.md).

Measured on eight patients of the public SPIDER dataset, with slices 4.5 mm apart simulated from thin scans and perfect outlines (Ryzen 5 5500, VTK 9.7.3, `trasluz` 0.0.1):

| Structure | Mean surface error, slices repeated | Mean surface error, filled in |
| --- | --- | --- |
| Vertebra | 0.37 mm | 0.23 mm |
| Disc | 0.20 mm | 0.12 mm |
| Spinal canal | 0.41 mm | 0.23 mm |

What this does and does not change:

- **It adds no measurement.** The surface between two slices is an estimate. The tier stays B, "measured, with gaps filled in", and the limit `thick_slices` is stated.
- **The worst point does not improve** (vertebrae: 3.3 mm before, 3.6 mm after). What lies entirely between two slices stays unknown.
- **Where a structure ends along the slice axis is known to one slice interval at best.** Filling in does not shrink that figure.
- **Narrow structures lose volume in the filled map** (a 6 mm rod about 15 %). Volumes, gates 2 and 3 and the slice views therefore use the label map on the scan's own grid, never the filled one.
- **Two checks instead of one.** Gate 5 compares the mesh with the filled map. A second hard check, `measured_slices_unchanged`, proves that on every slice of the scan the filled map equals the original labels.
- **With a real segmentation model, its own error comes on top.** That was not measured here. The figures above are from lumbar spines only; organs, vessels and ribs are in the addition below.

**Added on 2026-12-27: the study's own slices choose the reach.** Between two slices, the distance to an outline counts only up to a limit, the reach. Until now that was half a slice interval for every structure. Now `prepare` tests three reaches (0.5, 0.75 and 1 interval) on each structure: it hides each measured slice that has a neighbour on both sides, predicts it from the slices one and three steps away, and compares the prediction with the measured outline. Another reach than 0.5 is used only if it predicts at least 5 % better. No agent, provider or Blender is involved, and the same input gives the same output.

Gate 5 has the last word on that choice. If the surface made with a longer reach does not pass the comparison with the measured outlines, the run fills that structure again with the usual reach and the prepare record says `other_reach_not_accepted`. Found on a full run on the day the choice went in; covered by a test in `tests/run`.

Mean distance to the surface of the thin scan, reach 0.5 for all → chosen. Slices of 3.6 to 5 mm simulated from thin label maps (one patient 12 and 15 mm), perfect outlines (Ryzen 5 5500, NumPy 2.5.5, VTK 9.7.3, `trasluz` 0.0.1):

| Public set | Mean | 95th percentile | Worst point |
| --- | --- | --- | --- |
| 10 held-out patients (SPIDER, Pancreas-CT) | 0.334 → 0.324 mm | 1.25 → 1.23 mm | 4.16 → 4.23 mm |
| 10 patients never used before (Pancreas-CT) | 0.405 → 0.383 mm | 1.48 → 1.42 mm | 4.51 → 4.59 mm |
| 8 torsos (TotalSegmentator small subset) | 0.291 → 0.287 mm | 0.92 → 0.93 mm | 3.78 → 3.90 mm |

- **The mean improved in 26 of 28 patients,** by 1.6 to 5.4 % per set. That is why it is the default. The gain is in large rounded organs (liver 13–18 %, spleen 9–12 %, colon 10 %). Vertebrae gain 4 %. Discs, the canal and the pancreas stay as they were.
- **The worst point gets slightly worse, and so does the 95th percentile of ribs** (0.88 → 0.94 mm).
- **Narrow structures still lose volume in the filled map,** about as much as before (vessels −0.5 %, ribs −4.9 → −5.1 %, canal −2.2 %). Vertebrae lose a little more (−1.5 → −2.0 %). Volumes come from the scan's own label map, as before.
- **A structure with fewer than five outlines is not tested** and keeps half an interval.
- **What is recorded.** `prepare/interpolation.json` holds the reach of each structure, the result of its test and the error of each reach. The gaps in the test are twice as wide as the real ones, so that error ranks the reaches. It is not the accuracy of the model and must not be shown as such.
- **Run time:** 9 to 11 s more on torsos of about 108 structures and 144 to 175 slices, 0.2 s on a lumbar spine.
- **Nothing else moved.** The tier stays B. Gates 2 and 3, volumes and slice views use the original labels; `measured_slices_unchanged` stays a hard check.

**Still to build:** a mark in the viewer for the slices that were measured, because a continuous surface no longer shows where they were.

### Outlines at the resolution of the image, as built

Added on 2026-12-27. General segmentation models work at 1.5 mm. Copied to a scan's pixels, their outlines are staircases that the image does not show. When the image is finer than the model on at least two axes, a run now does three things. No language model takes part, and the same labels give the same result.

Before that, on series with thick slices, TotalSegmentator gets the images filled in along the slice axis, and only its labels at the scanned slices are read back. Its own resampling put each slice's label up to 1.6 mm beside the place where the model had seen it (2.18.0, slices 5 mm apart; next to nothing in the middle of the series). On held-out simulated 4.5 mm series the labels came nearer to those of the thin scan in every group: muscles 4.00 to 2.82 mm, organs 2.10 to 1.61, vessels 2.25 to 1.76, spine 0.90 to 0.83. The filled images are an input of the model, not a measurement, and are not kept. `handed_over` in the record of the segmentation says which way was used. Not measured on CT.

1. **Refinement.** Each outline moves, as one sheet, to the nearest edge of the image, by 1.5 mm at most. What a neighbourhood of about 20 mm would move in common is taken back, so the model still decides where a structure ends on average. Where the image shows no edge the model's outline stays. The discs, canal and cord of the spine model keep its outline, because moving them was measured not to help; its bones are refined. On MR the back muscles and the iliopsoas keep the model's outline for the same reason. `refine/refine.json` says for each structure how far the outline moved and what share of it lies on an edge.
2. **Fusion.** Series of the same study in other planes are segmented by themselves and registered to the chosen one. A registration is refused when its halves differ by more than 1 mm. The other series change the shape only between the measured slices, and only for a structure whose hidden slices they predict at least 5 % better.
   A vertebra, a disc or the spinal canal that gets no such help takes its shape between the slices from the spine model's own 1 mm map. That is the model's reading, not a measurement, and the record marks it (`model_between`). On five held-out patients it brought the mean error from 0.637 to 0.602 mm for vertebrae and from 0.618 to 0.599 mm for discs. For discs and the canal the map is now taken as it is and not only as a departure from the plain fill: discs 0.605 to 0.590 mm on four further patients (31 of 31 better), canal 0.766 to 0.709 mm on nine (9 of 9). The cord keeps the shape its slices give, because the evidence points both ways. The model was trained on that set, so the gain is likely smaller elsewhere; on three other public studies the images of an unused axial series agreed better in 14 of 18 vertebrae and 9 of 11 discs.
3. **Surface between voxel centres.** The surface is drawn where the outline runs, and smoothed within half a voxel of it.

Mean distance to the true surface, held-out data only (Ryzen 5 5500, VTK 9.7.3, `trasluz` 0.0.1). Method, data and all figures: [experiments/thick-slice](../experiments/thick-slice/README.md#outlines-at-the-resolution-of-the-image).

| Public data | Before | Refined | Refined and fused |
| --- | --- | --- | --- |
| CT of 6 dry vertebrae against micro-CT; the start is a degraded truth | 0.396 mm | 0.236 mm | one series only |
| MRI vertebrae of 5 patients, 4.5 mm slices, general model | 0.857 mm | 0.846 mm | 0.799 mm |
| MRI discs of the same patients | 1.132 mm | 1.124 mm | 1.115 mm |

What this does and does not change:

- **On MRI the model's own error remains.** About 0.8 mm for vertebrae and 1.1 mm for discs is what is left. Finer outlines do not correct a structure that the model drew in the wrong place.
- **The MRI masks cannot show the gain of refinement.** They lie about 0.7 mm from the edges of their own images. The evidence there is the second series, below.
- **The smooth look is not accuracy.** Drawing the surface between voxel centres alone changed no error (CT 0.396 to 0.385 mm, MRI none).
- **Gate 5 got stricter.** After refinement the labels have the scan's own resolution, so deviations are counted in voxels of the scan, not of the model. The limits did not change. A structure that fails with help from other series is filled again without them.
- **Labels, volumes and slice views use the refined outlines.** The model's own labels are kept in `segment/labels-model.nii.gz`.
- **The tier does not change.** Thick slices stay tier B.
- **It costs time.** On the lab machine about 17 seconds more for a public lumbar MRI, plus one segmentation for each further series (taken from an earlier run of the same study when nothing that shapes it has changed), and about 26 seconds more for a public CT with 47 structures.

**A number for real studies, where nobody knows the truth.** For every structure the report holds the soft check `image_edges`: the share of its outline within 0.5 mm of an edge of the image, for the model's outline and for the one shown. On the image it was drawn with this is a description, not evidence. Evidence is the same share on a second series in the same plane, whose noise is its own. In SPIDER (held out, T1 judged by T2 and the reverse) it rose from 0.39 to 0.49, and in 31 of 32 structures. Outlines refined on shuffled slices did not gain (0.38). With the spine model's bones it rose from 0.44 to 0.51, in 29 of 29 (shuffled: 6 of 29). One result lowers the state of a structure to "check with care": the refined outline agrees less with the second series than the model's did. Nothing here can raise it.

**Two series that disagree are recorded, and do not lower the state.** The check `second_series` says how far apart a series in another plane draws a structure. Above 2.1 mm on average (1.5 mm times the square root of two, for two independent outlines) that series is not used for its shape, and the person reads that two series of the study outline it differently. Until later on 2026-12-27 this also lowered the state. It was taken back: in five patients with a truth the quarter of the bones and discs with the largest distance had an error only 0.07 to 0.10 mm larger than the rest, and none of them reached the limit, so nothing shows what a distance beyond it means. The figures are in the [experiment](../experiments/thick-slice/README.md#two-series-that-disagree).

### Gate 2 as built, and what a mirrored scan showed

Measured in the lab on 2026-12-26 with TotalSegmentator 2.18.0, task `total`, on nine public CTs that contain a whole heart, each run as stored and again mirrored on purpose. Eight of the nine come from the model's own training collection, so this is a favourable case for the model.

- On the mirrored scans the model exchanged every left and right label. The check "left labels lie on the patient's left" passed on nine of nine mirrored scans, and "liver on the right, spleen on the left" passed on eight of nine. These two checks therefore do not detect a mirrored source. They detect a model that put a label on the wrong side of a correctly stored scan.
- What stays mirrored is shape. The check that the tip of the heart points to the patient's left stopped nine of nine mirrored scans and none of the nine stored ones.

**Consequence.** A scan without a whole heart has no reliable check against a mirrored source. For such a scan the report says where left and right come from: the scanner's own record for DICOM (`sides_from_scanner_record`), or unconfirmed for derived images, secondary captures and formats that carry no such record (`sides_unconfirmed`, with a warning on every structure that has a side). See [decision 24](decisions.md). The sign of the affine determinant and the DICOM orientation vectors are still checked at ingest for every study.

**Not measured:** MRI, scans from other sources than these nine, and people whose organs are mirrored.

### Spine MRI: single vertebrae, and what a level name is worth

Since 2026-12-27 a second model, TotalSpineSeg, separates vertebrae, discs, sacrum, canal and cord on MRI. It runs after `total_mr` and replaces that model's fused vertebrae and discs. If it gives nothing usable, `vertebrae_mr` names the vertebrae; if that fails too, the result of `total_mr` stays. The run's record says which model gave each structure.

Measured in the lab on five patients of a public lumbar set (T2, 34 vertebrae; the model's training data includes this set): mean surface distance 0.41 mm and 95th percentile 2.1 mm for single vertebrae as the pipeline delivers them. The fused vertebrae of `total_mr` alone were 7.1 mm off in the mean, because most arches and processes were missing. All figures, and a set that is not named as training data: [research/11](research/11-spine-segmentation.md).

- **A level name is an estimate, and every name says so.** The models count from what they see. All levels were right in the 16 images measured, but nothing in a scan of the lower back alone proves which vertebra is L5. Gate 3 finds a gap or a swap in the row, never a row that is off by one as a whole.
- **Specks are left out before the gates.** Beside a spine the general model names a few millilitres of organ that are often not there. In one public scan 1.1 mL "of liver" on the wrong side stopped the run at gate 2. In a spine MRI anything below 5 mL of a large organ (1 mL of other structures) is dropped and listed in the record. The side check then has nothing to compare and says so. Left and right rest on the scanner's record, as for every scan without a whole heart.
- **Not measured:** the neck and the chest part of the spine against a truth.

### Two traps the research exposed

**Agreement between models is not proof.** Four models trained on the TotalSegmentator dataset share the same rib and vertebra errors. A second opinion only counts if its training data is independent. The plan therefore uses MOOSE (trained on a separate cohort) as the first comparison for CT, and treats agreement between related models as no information.

**A matching projection is not proof of depth.** For anything inferred from X-rays, re-projecting the model onto the image is necessary and insufficient: many 3D shapes cast the same shadow.

### What a language model may do in verification

A vision-language model can add a warning. It can never clear one, decide left from right, or produce a number. Published tests show these models at chance level on left/right questions for rotated CT slices, and far better at choosing the better of two overlays (about 94–97 %) than at judging one (at most 72 %). If used, it compares two candidates, with the order swapped on a second pass.

## The status the user sees

One global accuracy percentage would imply a calibration that does not exist. Each structure gets one of three states, with the reason attached:

| State | Meaning |
| --- | --- |
| Consistent with the images | Every check that ran passed. The report lists the checks that did not run as "not run", among them gates 4, 6 and 7 in every run so far |
| Check with care | A named check raised a warning. This includes a structure that continues beyond the scan: it is shown as partial, with a flat cut where the images end ([decision 21](decisions.md)) |
| Not reliable, not shown | A hard gate failed |

Clicking a structure opens the source slices with its outline drawn. The interface sends the user to the images, not to a score.

## The fidelity report

Every model carries a machine-readable report, also rendered for people. It records:

- the source series, with content hashes;
- the acquisition facts that limit detail (voxel size, slice spacing, artefacts found);
- each model and tool used, with version, checksum and licence;
- per structure: tier, state, the result of each gate, volume, and the deviation between the display mesh and the reference mesh;
- what was not assessed;
- who signed off the contour overlay, and when.

## How we test the pipeline itself

| Set | Content | Purpose | Runs |
| --- | --- | --- | --- |
| G0 | Generated phantoms: sphere and cube, thin plate and tubes, nested shells, an asymmetric "R" block; with anisotropic, tilted and missing-slice variants | Exact ground truth for scale, volume, minimum feature and orientation | Every commit |
| G1 | About 10 CT cases from the TotalSegmentator small subset and 5 from its MRI v3 set, no heads (CC BY 4.0) | Regression. Not an accuracy claim: the model was trained on this data | Every pipeline change |
| G2 | About 5 cases each from CT-ORG, SPIDER and LIDC-IDRI | Independent accuracy and real DICOM ingestion | Before a release |
| G3 | Two or three torso, spine or pelvis cases from the above | Public demos, with attribution | — |

Metrics: Dice paired with a surface metric (normalised surface Dice with a stated tolerance, and HD95), computed per case before averaging; centreline Dice for vessels and airways; label accuracy for vertebrae and ribs. One metric implementation is pinned and its version recorded, because open-source tools disagree by more than 100 mm on Hausdorff distance for the same data.

## Experiments that set the thresholds (Phase 1)

1. Resample one thin CT to 1, 1.25, 2, 3 and 5 mm and measure surface error per bone. This fixes the boundary between tiers A and B.
2. Measure how much refining a 1.5 mm bone mask on the native CT grid reduces surface error. Done on 2026-12-27: by 40 % on six dry vertebrae, from a degraded truth. With a real model on CT it is still to be measured.
3. Compare bounded surface-nets smoothing, Taubin and windowed-sinc in millimetres on thin bone, vessels and airways.
4. Feed the pipeline a deliberately mirrored scan, a scan with metal, and a partial field of view. Each must be caught by a gate.
5. Run every stage twice on the golden set. CPU stages must give identical output. GPU segmentation can vary slightly between runs, so it is compared against a tolerance that this experiment sets.
