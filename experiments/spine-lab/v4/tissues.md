# Lumbar MRI tissue experiments

The useful first addition is a set of **muscle contours on the original axial planes**. Keep the per-plane observations, model predictions and interpolation in separate Blender collections. Geometry that looks continuous between stacks can be almost unconstrained there. This note describes candidate experiments and published resources. It contains no measurements from a private study.

## Local options and scope

| Source | What it can supply | What to check |
| --- | --- | --- |
| [TotalSegmentator](https://github.com/wasserth/TotalSegmentator) | Its `total_mr` task includes paired deep back muscle and iliopsoas groups, plus the aorta and inferior vena cava. The upstream README lists this task under Apache-2.0. | Use the combined map and its class table. A broad muscle group cannot establish a boundary between its constituent muscles. |
| [TotalSpineSeg](https://github.com/neuropoly/totalspineseg) | Levelled vertebrae, sacrum, discs, canal and cord on MR. The [repository review](../../../docs/research/11-spine-segmentation.md) records LGPL-3.0 terms and the limitations of the training sources. | Keep it as the existing separate program. The canal label provides a search region. It does not resolve individual roots, dura or cerebrospinal fluid. |
| [MuscleMap](https://musclemap.github.io/MuscleMap/muscle-segmentation/) | The whole-body model accepts axial T1, T2 and Dixon images. The [original implementation and label dictionary](https://github.com/MuscleMap/MuscleMap) use MIT-licensed software. CPU inference is available. | Pin the model and check the output against the native grid. The [model registry](https://github.com/MuscleMap/MuscleMap/blob/main/scripts/mm_util.py) associates v1.4 with [Zenodo 21929873](https://zenodo.org/records/21929873). |
| [MuscleMap for Apple Silicon](https://pypi.org/project/musclemap-mlx/) | Optional 2D inference via MLX on a 3D NIfTI volume. The [converted model card](https://huggingface.co/MedMLX/musclemap-mlx) lists MIT for the v1.4 checkpoint, with LICENSE and NOTICE in the bundle. | Preserve both notices and verify the downloaded revision. The port compared output with its source implementation. That comparison does not establish agreement with human muscle annotations. |
| [LPM Segmentator](https://github.com/johnnydfci/LPM_Segmentator) | An alternate nnU-Net for erector spinae and multifidus on T1, T2 or Dixon. The authors provide a model download and a manual level selection procedure. | The repository uses Apache-2.0. I could not independently verify separate terms for the externally hosted weights. Keep those out of redistribution pending verification. |

The existing [segmenter](../../../src/trasluz/segment/totalseg.py) writes `labels.nii.gz`, `structures.json` and `provenance.json`. Look up `autochthon_left`, `autochthon_right`, `iliopsoas_left`, `iliopsoas_right`, `aorta` and `inferior_vena_cava` in this table. A class may be absent or cropped. [Spine merging](../../../src/trasluz/segment/spine.py) retains surrounding classes outside the spine prediction. The spine-only map omits that context.

### Testing a muscle model offline

Version 0.5.1 of the MLX port uses a separate Python 3.13 or 3.14 environment. Pre-fetch the public package and weights without providing images. Verify the package, weights and notices before running locally with networking disabled. Use one continuous axial stack at a time. An example with the [documented CLI](https://pypi.org/project/musclemap-mlx/) follows.

```sh
musclemap-mlx download --model-dir "$WEIGHTS"
# In the offline process
musclemap-mlx segment --image-path "$AXIAL_NIFTI" --output-dir "$NEW_OUTPUT" \
  --weights-path "$WEIGHTS" --precision source-fp32
```

Keep the output as at least 16-bit integers. Paired labels are 5101/5102 for thoracolumbar multifidus, 5111/5112 for erector spinae, 5121/5122 for psoas major, 5131/5132 for quadratus lumborum and 5141/5142 for latissimus dorsi. Use the publisher's label table and the image affine to verify side assignment. The port retains the largest connected component of each label. Inspect for missing islands, especially near cropped boundaries. Run a public example first to check the dimension order, orientation and spacing. A separate CPU implementation is available through `mm_segment -i "$AXIAL_NIFTI" -o "$NEW_OUTPUT" -v 1.4 -g N` with weights cached in advance.

## Where nerve reconstruction becomes uncertain

Routine thick slices can mix fine structures. The [CISS review](https://pmc.ncbi.nlm.nih.gov/articles/PMC6603258/) illustrates the spatial resolution and fluid contrast used to identify small rootlets. [Liu and colleagues](https://www.nature.com/articles/s41597-024-03919-4) combined T2 turbo spin echo and DESS landmarks with manual high-resolution CISS tracing in 3D Slicer, then reconstructed lumbosacral anatomy in Blender. Their [Figshare collection](https://doi.org/10.6084/m9.figshare.c.7372564) and [model generator](https://github.com/Joshua-M-maker/SpineNerveModelGenerator) provide a separate public benchmark. Check terms for each item before copying any material.

The available [RootletSeg model](https://www.nature.com/articles/s41598-026-49164-0) covers C2 through T1. Its labels have no lumbar correspondence. I could not verify a released model with documented terms and appropriate validation for identifying individual lumbar roots on routine thick-slice MRI. Preserve ambiguous regions as inspectable image planes. A projected overlap, a dark spot in the canal or an atlas curve cannot establish a particular root, its course or physical contact.

## Ten experiments and decision criteria

| Experiment | Evidence that could support retaining it |
| --- | --- |
| 1. Compare the two broad muscle groups with the detailed masks on the same axial slices. | Report area bias and boundary distance for matching definitions only. Use a union for an approximate comparison and retain the disagreements. |
| 2. Segment T1 and T2 independently, then map their masks through a fixed accepted registration. | Calculate symmetric boundary distance and overlap only within shared coverage. Reject a fusion if a small perturbation of the registration reverses its apparent benefit. [Earlier controls](../../thick-slice/README.md) found this sensitivity in muscle reconstruction. |
| 3. Compare separate muscles with two blinded manual outlines. | Apply the [PILLAR protocol](https://doi.org/10.1186/s12891-023-07029-x), including a consistent rule for peripheral fat. Compare model error with inter-rater variation and flag uncertain interfaces. |
| 4. Fit a surface from every other acquired plane, then cut it at the missing planes. | Compare the predicted contours with hidden annotations using Dice, mean boundary distance and the 95th percentile of distances in mm. Repeat with the other parity. |
| 5. Test the effect of slice thickness independently of spacing. | Compare centre-plane cuts and slab occupancy against manually outlined images. Propagate uncertain thickness as a range of plausible contours. |
| 6. Deliberately crop a public volume to an oblique short stack. | Check whether cropped surfaces stay marked as partial. Count false caps and false bridges between disjoint stacks. |
| 7. Test cross-sequence transfer on [MyoSegmenTUM spine](https://doi.org/10.1186/s12891-019-2528-x). | Score the provided psoas and erector groups under the dataset's own definitions. Check training overlap. The water-fat acquisitions differ from routine T2. |
| 8. Evaluate vessel continuity separately from muscle boundaries. | Inspect cross-sections on adjacent acquired planes and log split or missing segments. Keep uncertain ends open in the review layer. |
| 9. Downsample the annotated public CISS volumes through a simulated thick-slice profile. | Compare recovered centreline distance, missed branches and identity swaps with the original annotations. Report unresolvable segments. This tests sampling loss alone, since CISS and conventional MR have different contrast. |
| 10. Trace short candidate paths from independent reader landmarks on the public dataset. | Remove one landmark at a time and compare predicted intersections at excluded planes. Show competing paths separately or abstain where branch identity changes. Keep all interpolated spans visually distinct. |

For every comparison, record the version, input hash, accepted transforms, physical coverage, excluded planes and per-structure failures in private storage. Freeze the selection method before examining evaluation images. Avoid labelling signal intensity on conventional T1 or T2 as a quantitative fat fraction.
