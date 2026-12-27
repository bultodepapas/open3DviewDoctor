# Reconstruction methods and limits by modality

Scope: what each kind of medical image input can and cannot support as a 3D model, by which methods, and with what published accuracy.
Research date: 2026-12-26

How to read this document:

- Numbers in square brackets refer to [Sources](#sources).
- Error metrics differ between papers (mean surface distance, RMS, signed mean, Hausdorff). They are quoted as reported and are not interchangeable.
- Many papers were read as abstracts, not full text. The Sources section marks which.
- "Engineering judgement" marks our reasoning, not a published result. "(unverified)" marks a claim not confirmed in a primary source.

## Key findings

- **Thin-slice CT of bone is the best-documented route to sub-millimetre models.** Reported bone segmentation accuracy spans 0.04–1.9 mm, with plain global thresholding under 0.6 mm [1]. Typical errors against physical ground truth are about 0.2–1 mm [4][5][6][9].
- **Segmentation, not printing or meshing, is usually the largest error.** A review of 139 papers gives medians (of each paper's largest mean deviation) of 0.8 mm for segmentation, 0.26 mm for printing and 0.825 mm in total [2].
- **Slice thickness sets the limit.** Against dissected mandibles, RMS error was about 0.83–0.90 mm at 0.67–1.25 mm slices, 0.92–1.02 mm at 3 mm and 1.38 mm at 5 mm [6].
- **MRI can match CT for bone, but only with near-isotropic 3D sequences.** The supporting studies used optimised or 3D acquisitions [9][10][11]. They do not cover routine 2D MRI with 3–5 mm slices.
- **Anisotropic MRI is real data with missing data between slices.** In-plane contours are measured; the surface between them is interpolated. Super-resolution makes it look better but does not add measurements.
- **Some super-resolution tools remove pathology by design.** SynthSR replaces abnormalities with normal-looking tissue [33]. It must never feed a patient's lesion model.
- **Two-view X-ray to 3D works for specific bones.** An FDA-cleared knee product reports 1.05–1.14 mm RMSE for tibia and femur from AP and lateral views [44]. The result is a population shape model fitted to the patient's outlines, not a scan.
- **A single X-ray does not contain a 3D model.** Depth comes from the training population. The authors of a 2026 X-ray-to-CT diffusion model state that structures may be "plausible yet non-veridical" [57].
- **Published X-ray results are optimistic.** Many are tested on simulated radiographs rendered from the same CT used as truth, which a 2026 review rates as high risk of bias [43].
- **General image-to-3D models fail on medical slices.** Five current models scored below 0.26 voxel Dice on medical data and produced near-planar shapes [84].
- **JPEG, PNG and photo inputs lose scale, orientation and intensity calibration.** Scale can sometimes be restored by the user. Hounsfield units outside the exported window cannot.
- **A surface that matches the source image is not proof of accuracy.** For X-ray input, many different 3D shapes give the same projection, so reprojection checks cannot verify depth.

## 1. What a volumetric scan contains

### 1.1 CT

CT stores a calibrated quantity. For original CT images the DICOM rescale slope and intercept must give Hounsfield units (HU) [20]. This makes threshold-based bone extraction possible across scanners.

| Property | Effect on a derived surface |
|---|---|
| Voxel size and anisotropy | Detail smaller than a voxel is averaged. Thick slices blur surfaces that run roughly parallel to the slice plane. |
| Slice thickness vs spacing | They are separate DICOM attributes; spacing is centre to centre [21]. Compute spacing from Image Position (Patient), not from thickness. |
| Gantry tilt | Slices are sheared relative to the stacking axis. The tilt tag is "not intended for mathematical computations" [20]. 3D Slicer corrects this from per-slice geometry, if the option is enabled before loading [22]. |
| Reconstruction kernel | Bone kernels were prone to artefacts in segmentation; soft kernels were advantageous in a phantom study [3]. |
| Threshold choice | Higher thresholds give smaller models. Deviations varied more with thick slices [3]. |
| Contrast phase | Determines which vessels and organs separate from their surroundings. Enhanced vessels can overlap bone in HU (engineering judgement). |
| Metal, beam hardening, motion | These artefacts can make images unusable [12]. Surfaces near metal should be flagged as low confidence. |
| Partial volume | Thin bone (orbital walls, nasal bones) falls below threshold and appears as false holes (engineering judgement). |

**CBCT** has high spatial resolution but less reliable intensity. A meta-analysis found strong correlation between CBCT voxel values and HU, but high heterogeneity and no accurate conversion equation [13]. Do not apply fixed HU thresholds. Orbital CBCT models deviated 0.15–0.56 mm depending on head position [14]. Head motion increased landmark errors even when the surface looked normal [15]; a clean-looking mesh is therefore not evidence of a good scan.

### 1.2 MRI

- **No absolute intensity scale.** The same tissue has different values between scans, which complicates display and analysis [16]. Fixed thresholds do not transfer.
- **Bias field.** Slow intensity drift from field inhomogeneity needs correction, typically with N4 [17].
- **Sequence dependence.** T1 shows anatomy and marrow fat; T2 and STIR show fluid and oedema; PD shows cartilage and menisci; Dixon separates fat and water; FLAIR suppresses free fluid. Cortical bone gives almost no signal in conventional sequences, so its surface is inferred from neighbouring tissue (general MRI knowledge, not separately sourced).
- **2D multi-slice acquisition.** Routine protocols use high in-plane resolution with thick slices and often gaps. This also causes aliasing through-plane [31].
- **Geometric distortion.** Phantom studies report about 1–3 mm in clinically relevant regions, rising toward the edge of the field of view [18]. A UK audit found distortions under 2 mm for a brain-sized field, with one exception, and more than 10 mm in some large-field cases [19].
- **Multiple orientations.** Sagittal, coronal and axial series each measure different edges well. Combining them recovers real information (section 3.2).

### 1.3 Published surface accuracy

| Study | Input | Reference | Reported error |
|---|---|---|---|
| Review, 32 papers [1] | CT, bone | Various | 0.04–1.9 mm; thresholding < 0.6 mm; advanced thresholding < 0.38 mm |
| 20 distal radii with simulated fracture [4] | CT, 4 scanners | Surface scan | Mean absolute 0.03 ± 0.20 to 0.32 ± 0.23 mm |
| Femur, 7 research groups [5] | One CT | Optical scan | Average below 0.79 mm; RMSE 0.84 mm at neck/greater trochanter |
| Mandible, 6 cadaver heads [6] | CT, 0.67–5 mm slices | Surface scan | RMS 0.83 mm (0.67 mm) to 1.38 mm (5 mm) |
| Distal radius [7] | CT, > 0.625 mm slices | 0.625 mm CT | Mostly ≤ 0.2 mm |
| Cranium, 10 patients [8] | 4.8 vs 2.4 mm slices | 2.4 mm model | 0.516 ± 1.345 mm |
| Porcine mandible [9] | CT / MRI (0.6 mm isotropic) / CBCT | Optical scan | Mean 0.225 / 0.280 / 0.352 mm |
| Proximal femur, 1.5 T MRI [10] | MRI | Laser scan | Mean signed 0.07 mm |
| Knee, one cadaver, 3 T [11] | 3D MRI sequences | CT | Mean absolute < 1 mm; tibia 0.45–0.83 mm |

Three cautions apply:

1. **Mean values hide local errors.** Signed means cancel, so a small signed mean can coexist with large local errors. In the mandible study, 1.2% of points deviated by more than 2 mm at 0.67 mm slices, and 8–10% at 5 mm [6].
2. **Most of these are cadaver or phantom studies** without breathing, heartbeat or patient movement.
3. **Most used expert or semi-automatic segmentation.** They do not give the accuracy of a fully automatic pipeline.

**Error budget.** Segmentation dominates in the largest review [2]. A phantom study estimated a total error of 0.009 ± 0.227 mm for the best settings and 0.349 ± 0.800 mm for the worst [3]. Settings therefore matter as much as the algorithm.

## 2. Surface extraction from volumes

### 2.1 Segmentation before meshing

- **Thresholding** suits CT bone, but needs extensive manual clean-up [1]. Joints, thin bone and contrast-filled vessels are the usual failures.
- **Region growing and level sets** add connectivity and smoothness. They remain useful for interactive correction.
- **Learned segmentation** is the practical default. TotalSegmentator reports a Dice of 0.943 on its CT test set [29]. It covers 117 CT classes and 50 MR classes in its open tasks [28]; the MR model has its own paper [30].
- **Working resolution matters.** TotalSegmentator's standard model runs at 1.5 mm and its fast mode at 3 mm [28]. A mesh taken directly from its mask cannot reach the 0.2–0.5 mm accuracy above. Recommended: use the label to identify the bone, then refine the boundary on the native CT grid.

Dice is a poor measure for thin structures and does not report surface distance. Report surface metrics as well.

### 2.2 Meshing algorithms

| Method | Best input | Notes |
|---|---|---|
| Marching cubes | Continuous scalar field | Standard method. On binary masks it produces stair-steps. |
| Flying edges | Continuous scalar field | Faster method for the same task; VTK groups it with marching cubes as presuming a continuous field [23]. |
| Surface nets | Label maps | Handles many labels with shared boundaries and built-in constrained smoothing [23][24]. |
| Dual contouring | Fields with gradient data | Preserves sharp edges. Little benefit for anatomy (engineering judgement). |

**Sub-voxel accuracy** comes from interpolating a continuous field, not from the mesh algorithm. In partial-volume voxels, the grey value indicates where the boundary crosses. Binarising first discards that information. The order of preference is therefore (engineering judgement):

1. Isosurface on native HU, restricted by the segmentation mask, for CT bone.
2. Isosurface on the network's probability map, for soft tissue. Probabilities reflect model confidence rather than tissue fraction, so this gives smoothness, not proven accuracy.
3. Surface nets on the label map, for multi-organ scenes.

### 2.3 Smoothing and decimation

- Laplacian smoothing drastically shrinks airway geometry and loses small branches [26].
- In a cranium study, smoothing had generally low effect on measurements, while decimation was always detrimental to topology and measurements [25].
- VTK surface nets allow a hard limit on how far points may move during smoothing [23].
- Taubin and windowed-sinc filters are designed to reduce shrinkage. We found no clean comparison in millimetres on CT anatomy (unverified).

Recommended policy: keep an unsmoothed reference mesh for each structure. Measure the distance from the display mesh to it. Set a limit, for example half the smallest voxel dimension, and show the measured value. Run measurement tools on the reference mesh, never on the decimated one.

### 2.4 When a mesh is the wrong representation

A mesh asserts a sharp boundary. That is wrong for lung parenchyma, emphysema, oedema, infiltrative tumour margins, marrow signal and fat infiltration. Use direct volume rendering, or show the slice inside the 3D scene.

Cinematic rendering adds global illumination to volume rendering, with claimed advantages for complex vessels and depth perception [27]. Blender can render volumes with similar lighting. Two rules follow (engineering judgement):

- Photorealism raises perceived certainty without raising accuracy.
- The transfer function hides or shows tissue, so it must be recorded with the image.

## 3. Anisotropic and low-resolution data

### 3.1 Through-plane super-resolution

| Method | Training data | Reported behaviour | Practical notes |
|---|---|---|---|
| SMORE [31] | The scan itself | Better resolution, less aliasing | ECLARE's authors report an "over-sharpening" effect [32] |
| ECLARE [32] | The scan itself | Tested on 3–5 mm slices, 0–1.5 mm gaps, brain only; best at most resolutions | About 5 minutes and 1.16 GB on a V100; GPL-3.0. Fits our GPU. |
| SynthSR [33][34] | Synthetic brain data | Outputs 1 mm T1-like brain scans from any contrast | Inpaints abnormalities with normal-looking tissue [33]; ECLARE's authors report hallucinated sulci [32]. Apache-2.0. |
| X-Diffusion [42] | Population data | Generates a 3D MRI from one or a few slices | Generative. Not acceptable as measurement. |

Evidence for ECLARE outside the brain is missing; its authors list other organs as future work [32]. Its use on spine or knee must be tested by us.

**Why hallucination is a structural risk.** Reconstruction can be split into a part determined by the measurement and a "null space" part supplied by the prior. Hallucinations are false structures from the prior [35]. Methods trained to match a target distribution can add or remove disease features, and their authors advise against direct clinical interpretation [36]. Self-supervised methods reduce the population bias but still estimate unmeasured detail.

### 3.2 Combining several series

This is the preferred route because it uses more measurements instead of more prior.

- **Knee example:** seven 2D stacks (0.5 × 0.5 × 2.0 mm), rotated around one axis, gave a 0.5 mm isotropic volume. It had less edge blurring than a direct 3D sequence, though cartilage was more visible on the 3D sequence [37].
- **Fetal example:** slice-to-volume reconstruction builds isotropic volumes from motion-corrupted stacks. One protocol used 2.5 mm slices with 1.25 mm overlap in five planes [38]. SVRTK is an open implementation (Apache-2.0) [39].

Typical clinical studies differ. They have three stacks with 3–5 mm slices, gaps and often different contrasts. Series with different contrasts should not be averaged. Register them, segment each, then fuse the surfaces, giving each series more weight where its in-plane resolution is good (engineering judgement).

### 3.3 Interpolating segmentations between slices

- **Shape-based interpolation** converts each contour to a signed distance map and interpolates the distances [40].
- **Morphological contour interpolation** (Apache-2.0) matches overlapping shapes on adjacent slices. Its authors note that it works less well when overlap is low [41].

Both are deterministic and cannot invent texture or lesions. They fail for thin, oblique or branching structures such as nerves, small vessels and menisci edges.

**Geometric limit.** With centre-to-centre spacing *s*, the top or bottom of a structure can lie anywhere within one interval. A lesion smaller than the gap may be missed entirely. No processing recovers this. For 4 mm slices with a 1 mm gap, the end of a structure is uncertain by up to about 5 mm, however sharp it is in-plane.

### 3.4 Measured versus inferred

| Present as measured | Present as interpolated | Present as inferred |
|---|---|---|
| In-plane contours; surfaces from near-isotropic volumes; joint reconstruction where stacks overlap | Surfaces between slices; self-supervised super-resolution used for display | Output of population-trained super-resolution; anything outside the scanned field of view |

Measurements should be made on the original images. Super-resolved volumes may help segmentation or display, but the final contour must be checked on the original slices.

## 4. 3D from X-rays

### 4.1 Why it is ill-posed

A radiograph records total attenuation along each ray. Infinitely many 3D shapes give the same 2D image [43]. In addition:

- **Magnification is unknown.** A phantom study measured factors from 1.16 to 1.40 depending on geometry [62]. A fixed hospital-specific factor predicted hip head size to within one size in only 49% of patients [63]. DICOM distinguishes detector pixel spacing from calibrated spacing and states when it cannot be determined which applies [64].
- **Two ordinary radiographs are not a calibrated pair.** The patient moves between them and the relative angle is unknown.

### 4.2 Method families

| Family | Inputs | Anatomy | Reported error | Availability | Measured vs prior |
|---|---|---|---|---|---|
| Calibrated biplanar (EOS) | Two simultaneous orthogonal views, known geometry, trained operator [46] | Spine, pelvis, lower limb | Vertebra shape 1.1 ± 0.2 mm mean, 4.7 mm max, in 3 synthetic phantoms [45]; femur and tibia 1.3 mm [47]; rib cage parameters 1.3–6.3% from CT [49] | Commercial | Outlines and position measured; the rest from statistical models |
| Statistical shape/appearance models | 1–2 views, calibration preferred | Single bones | Review of 34 studies: best 0.45 mm RMSE [50]; femur 1.59–3.59 mm [51] | Mostly in-house models | Silhouette measured; other surface regions from population |
| 3D-DXA (3D-Shaper) | One AP DXA | Proximal femur | 0.93 mm by developers [52]; 1.16 mm independently, but density distribution poorly reproduced (r² = 0.48) [53] | Commercial | Strong prior, narrow anatomy |
| Commercial AI, two-view knee | AP + lateral | Femur, tibia, fibula | RMSE 1.14 / 1.05 / 0.94 (unit not printed, mm implied), 67 X-ray–CT pairs [44] | Commercial, prescription use | Outlines plus learned shape |
| Encoder–decoder to bone mask | Two orthogonal simulated views | Femur, hip, vertebra, rib | ASD 0.93 / 0.78 / 0.72 / 0.90 mm; Dice 94 / 86 / 84 / 54% (best model per metric) [54] | GPL-3.0 code; README lists pretrained weights as still to do [54] | Learned; simulated X-rays only |
| Swin-X2S | Two orthogonal simulated views | Femur, hip, spine, rib | Hausdorff 4.8 mm femur; 13.3 mm for all anatomies together [55] | MIT code | Learned |
| X-ray to CT volume, GAN | Two views | Chest | PSNR/SSIM only [56] | Code public, LGPL-3.0 per GitHub | Mostly prior |
| X-ray to CT volume, diffusion | One or two views | Chest | AXON on real X-rays: PSNR 21.2 dB, SSIM 0.54 (one view); 21.7 dB, 0.58 (two views) [57] | GPL-3.0 code; trained on an A100 at 128³ | Mostly prior |
| X-ray2CTPA [58] | One view | Chest | Goal is embolism classification, not geometry | MIT | Mostly prior |
| MedNeRF [59] | One or few views | Chest, knee | Image metrics only, no mm [43] | MIT | Mostly prior |

Other work reviewed at abstract level: a deep-learning EOS pipeline for tibial osteotomy planning, with a mean tibial slope difference of 4.33° despite 0.89–0.92 Dice [48]; DiffuX2CT [69], spine diffusion (SSIM 0.83) [70], BX2S-Net for spine [71], Xray2Xray [72] and X2BR, which aligns its result to a template skeleton [73]. Xray2Xray learns latent features for risk prediction, not patient geometry. We could not locate a primary source for X-CTRSNet, and did not verify the 3D reconstruction claims of Radlink, OrthoGrid or Brainlab products (unverified).

PSNR and SSIM do not measure surface accuracy. None of the X-ray-to-CT papers above, as read, reported organ surface error in millimetres against a real CT.

### 4.3 How far to trust the numbers

The 2026 systematic review of 2D-to-3D knee reconstruction covers 28 studies [43]:

- Recent methods report about 0.5–1.0 mm RMS error.
- Single-view methods report about 1.1–1.2 mm on selected knees, with worse out-of-plane accuracy.
- Patient selection had high risk of bias in 46% of studies. Some pivotal studies tested on two to five specimens.
- One EOS-based method showed 0.88 mm against another EOS model but 2.70 mm against CT.

Robustness is weak. In the open benchmark, Dice for the hip fell by 5–18 points on a different cohort, 9–13 points with fractures and 11–16 points with implants [54]. Better Dice did not always improve clinical measurements [54].

**The core problem is that average anatomy is predicted best.** A 1 mm average error means that a normal-shaped bone was predicted well. Fractures, osteophytes, deformity and tumours are what the patient cares about, and are what the prior handles worst.

### 4.4 Verdict for this project

**Single chest X-ray.** Do not produce a patient-specific 3D chest. What can honestly be offered:

- The original image, with 2D findings or segmentation overlaid.
- A generic chest model, clearly labelled, with 2D regions indicated as projections without depth.
- Possibly total lung volume as an estimate: one model reached a mean absolute error of 408 ml (8.1%) using frontal and lateral views [60]; another worked on real radiographs with r = 0.91 [61]. This is a number, not a shape.

**Single limb X-ray.** A shape model of a single long bone could be fitted. It would be inferred, and must not show a fracture in 3D as if the displacement had been measured.

**AP + lateral pair of a supported bone.** This is a reasonable research feature, but only with scale calibration, estimated pose and a visible uncertainty map. No open, validated, ready-to-use weights were found. It should come after CT and MRI in the roadmap.

**Uncertainty display.** Colour each surface region by whether an image contour constrained it. A matched silhouette is necessary but does not verify depth.

## 5. Sparse-view CT, C-arm and tomosynthesis (context)

Neural fields and Gaussian splatting reconstruct volumes from tens of calibrated projections. They need raw projections and known geometry, which users will almost never have.

- **R²-Gaussian:** synthetic data, 3D PSNR 38.9 / 38.0 / 35.2 dB at 75 / 50 / 25 views, about 8 minutes on an RTX 3090 [65]. It uses the Gaussian-Splatting licence from Inria and MPII, intended for research and evaluation.
- **SAX-NeRF** took about 13 hours in the same comparison [65] and is MIT-licensed [66].
- **NAF** took about 30 minutes [65] and is MIT-licensed [67].
- **X-Gaussian** targets novel X-ray views [68]. GitHub reports no licence.

These methods fit each scan without population training. Their good results at 25–75 views do not carry over to one or two radiographs. Tomosynthesis has a limited angle and therefore poor depth resolution; treat it as stacked 2D images, not as an isotropic volume.

## 6. Non-DICOM and degraded inputs

| Input | What is lost | What can be recovered | What cannot |
|---|---|---|---|
| Ordered PNG/JPEG slices | Spacing, orientation, HU, often bit depth | Scale from user entry, scale bar or known field of view; order from file names or slice text | HU outside the display window; exact slice position if not shown |
| Screen recording or video of scrolling | Same, plus compression and uneven or skipped frames | Slice images by removing duplicates; slice numbers by reading on-screen text | Missed slices; reliable spacing without text |
| Photo of film or screen | Perspective, glare, colour, resolution | Perspective from film corners; approximate scale from printed ruler | Fine detail, HU, uniform intensity |
| PDF report images | Usually a few selected images | The images | A volume |
| DICOM secondary capture | Often geometry and HU, though the wrapper looks valid | Same as PNG | Same as PNG |

Key points:

- **Windowing clips values.** All tissue outside the exported window maps to pure black or white. DCMTK forum guidance confirms that original Hounsfield information is lost in a JPEG export [76]. With a known window, values inside it can be approximated in 8-bit steps.
- **Left/right cannot be assumed.** Without orientation metadata or a visible marker, the image may be mirrored. Require user confirmation. This is a patient-safety issue.
- **Networks degrade on photos.** Several chest X-ray models dropped in performance on smartphone photos [75], and another study confirms the decline [74]. We found no study on 3D reconstruction from photographed CT or MRI films (unverified gap).
- **Detect fake DICOM.** Check Conversion Type [77], Image Type, Lossy Image Compression and Burned In Annotation [78]. The last two can be absent or wrong, so inspect the pixels too.
- **Burned-in text** may contain patient identity and can create false structures. Mask it before segmentation and before any external API call.

**Handling.** Ask first whether the user can obtain the original DICOM; this improves results more than any algorithm. Without scale, disable measurements and label the model "not to scale". Vision-language models can help read scale text, orientation markers and slice numbers, but the user must confirm each value.

## 7. Registration and fusion

### 7.1 Tools

| Tool | Type | Licence (per GitHub) |
|---|---|---|
| ANTs / ANTsPy | Classical rigid, affine, deformable | Apache-2.0 |
| elastix / ITKElastix | Classical, configurable | Apache-2.0 |
| NiftyReg | Classical, GPU option | BSD-3-Clause |
| SynthMorph | Learned; brain; contrast-independent [82] | Apache-2.0 (VoxelMorph repository) |
| uniGradICON | Learned; multi-anatomy, with per-case refinement [83] | Apache-2.0 |

### 7.2 Accuracy and failure modes

- **MR–CT spine:** a specialised deformable method achieved 1.3 mm median target error in phantoms and under 2 mm in 15 clinical cases. Error rose only to 2.9 mm with MR slices up to 9.9 mm [79]. Generic methods will likely do worse.
- **Abdomen CT between patients:** six tools gave low overlap and many outliers; the authors advise "great care" in local interpretation [80].
- **Spine posture:** each vertebra moves rigidly while discs deform. One global transform is therefore wrong; use one rigid transform per vertebra [81].

Rules for this project (engineering judgement):

1. Same session, same frame of reference: use the DICOM coordinates, then check for patient movement.
2. Bones: rigid registration only. Deformable registration of a bone can hide a real change.
3. Soft organs across phases or dates: deformable registration for display only.
4. **Never apply deformable registration and then report growth or shrinkage of a lesion from the warped image.** Measure each date on its own images.
5. Never let one modality overwrite another. Record the source series of each structure.
6. Always show a checkerboard or overlay. AAPM TG-132 stresses communicating the uncertainty of a specific registration [87].

Good fusion examples are CT for bone with MRI for discs and nerves, arterial with venous phases for vessels, and T1 with contrast plus FLAIR for tumour and oedema.

## 8. Which structures from which input

Ratings are engineering judgement informed by the cited sources. **G** good; **P** partial or protocol-dependent; **S** poor, usually only suggested; **–** not feasible; **T** inferred from a template or prior only.

| Structure | CT plain | CT contrast | CBCT | MRI T1 | MRI T2/PD/STIR | MRA | X-ray (1–2 views) | US | PET |
|---|---|---|---|---|---|---|---|---|---|
| Cortical bone | G | G | G | P | P | – | T | S | – |
| Cartilage | S | S (P with arthrography) | – | P | G (3D sequences) | – | – | S | – |
| Muscle | P | P | S | G | P | – | – | P | – |
| Solid organs | P | G | – | P | P | – | – | P | S |
| Large vessels | P | G | – | P | P | G | – | P | – |
| Small vessels | S | P | – | S | S | P | – | S | – |
| Peripheral nerves | S | S | – | P | P (neurography G) | – | – | P | – |
| Airways | G | G | P (upper) | S | S | – | S | – | – |
| Brain structures | S (ventricles P) | S | – | G | G | – | – | – | S |
| Tumours | S | P | S | P | P (+contrast G) | – | – | P | P (activity, not edge) |

Supporting evidence:

- **Cartilage:** elbow MRI at about 0.4 mm voxels gave thickness close to laser scans [91]. An automatic knee tool overestimated thickness by 0.7–0.9 mm before calibration [92]. Cartilage is often only 1–2 mm thick, so 3 mm slices do not support a thickness map.
- **Nerves:** 3D MR neurography combined with zero-echo-time MRI can render nerves and bone together [90]. Routine MRI usually shows short segments only. TotalSegmentator's README lists optic nerves but no general peripheral-nerve task [28].
- **Tumours:** an open liver-lesion model reached 0.658 Dice on CT and 0.337 on MRI, and missed about a quarter of CT lesions [93]. Automatic tumour surfaces need human confirmation.
- **Vessels:** an open portal/hepatic vein model reached about 0.72 and 0.66 centreline Dice on public external cases [95].
- **Ultrasound:** ordinary 2D ultrasound has no 3D position data. Tracked ultrasound with a shape model reached 1.02–1.07 mm RMS for knee bones [89].
- **PET:** shows activity at low spatial resolution [96]. Display it as a colour overlay on CT or MRI, not as an anatomical surface.

## 9. Generative image-to-3D and template fitting

### 9.1 General image-to-3D models

These models learned surfaces of photographed objects. A medical slice is a cross-section, with no shading or perspective.

- Five models, including SAM 3D and Hunyuan3D-2.1, gave voxel Dice below 0.26 and near-planar results from single slices. Pathology was worse than normal anatomy [84].
- SAM 3D Body showed "regression to the mean" for scoliosis, muscle atrophy and pregnancy [85].
- They exceed our hardware: TRELLIS needs at least 16 GB of GPU memory and TRELLIS.2 at least 24 GB [86]. Hunyuan3D-2.1's licence excludes the EU, UK and South Korea [86].

**Decision: do not use them for patient anatomy.** They could at most produce non-anatomical scene props.

### 9.2 Templates and atlases

| Use | Acceptable? |
|---|---|
| Generic skeleton for orientation ("your scan covers this area") | Yes, if visually distinct from patient data |
| Shape model fitted to a patient's CT to fill a small field-of-view cut | Yes, if the filled part is marked |
| Atlas labels transferred by registration | Yes, for naming; not for boundary measurement |
| Shape model fitted to two calibrated radiographs | Yes, as inferred |
| Whole skeleton fitted from body surface | Education only: OSSO reports about 8 mm mean landmark error, about 20 mm at the iliac crest [88] |
| Template altered to show the patient's fracture or tumour from a text report | Only as a labelled illustration, never as the patient's image |

SKEL's licence allows only non-commercial scientific research [88], which conflicts with a permissive open-source release. Prefer templates with clear redistribution rights.

Patient-specific models do help understanding. In a randomised study of 45 lumbar patients, printed models improved understanding compared with CT/MRI images and on-screen 3D [94]. In a kidney and prostate cancer study, patients rated their understanding higher with printed models than with imaging alone [97]. This supports the project's purpose, although the evidence is strongest for printed models, not on-screen ones. It also increases the harm if a generic shape is mistaken for the patient's own.

## Input → achievable fidelity matrix

Accuracy values apply to bone or well-defined surfaces under good conditions. Where no source is cited, the cell gives a qualitative expectation, not a published number.

| Input | What can be reconstructed | Expected geometric accuracy | Nature | Recommended handling |
|---|---|---|---|---|
| CT ≤ 1.25 mm slices | Bone, airways, lungs; organs and vessels if contrast given | Bone about 0.2–0.9 mm mean/RMS [4][5][6][9] | Measured | Tier A. Refine on native grid. |
| CT 1.5–3 mm | Same, less fine detail | About 0.9–1.0 mm RMS, mandible [6] | Measured, partly interpolated | Tier B. Warn on thin bone and joints. |
| CT 5 mm | Large bones and organs | About 1.4 mm RMS, mandible [6]; worse along slice axis | Interpolated between slices | Tier B, low confidence. |
| CBCT | Jaw, teeth, facial bone | About 0.15–0.56 mm [9][14] | Measured | Tier A for bone; no fixed HU thresholds. |
| MRI 3D, ≤ 1 mm near-isotropic | Bone, cartilage, brain, soft tissue | Bone about 0.3–0.8 mm [9][11]; add distortion of 1–3 mm off-centre [18] | Measured | Tier A. |
| MRI 2D, several orientations | Discs, ligaments, organs, tumours | Not established for routine protocols; between in-plane and slice spacing | Measured plus interpolated | Tier B. Fuse series. |
| MRI 2D, one orientation, 3–5 mm + gap | Coarse shapes | In-plane good; up to one slice interval along slice axis (geometric limit) | Interpolated | Tier B, low confidence. Show slice planes. |
| PNG/JPEG full stack, scale confirmed | Coarse to moderate shapes | Limited by user-supplied scale; no study found | Measured shape, assumed scale | Tier B maximum. |
| PNG/JPEG stack, no scale | Shape only | No absolute accuracy | Relative only | Tier B maximum, "not to scale", measuring disabled. |
| Photos of films | Usually 2D only | No study found | Degraded | 2D view; 3D only if the stack is complete, low confidence. |
| Calibrated biplanar X-ray | Spine, pelvis, long bones | About 1–2 mm mean; up to 4.7 mm max [45][47] | Outline measured, shape inferred | Tier C. |
| Uncalibrated AP + lateral | Single supported bone | About 1 mm in selected knees [44]; unknown for our users | Mostly inferred | Tier C, research feature. |
| Single X-ray | No reliable patient 3D | About 1.2 mm for selected knee bones [43]; no mm data for chest | Inferred | 2D view plus Tier D illustration. |
| Few slices or report only | Nothing patient-specific | None | Illustrative | Tier D. |
| Standard 2D ultrasound | Nothing in 3D | None | – | 2D view. |

## Proposed fidelity tiers for this project

Tiers apply **per structure and per region**, not per study. One scene can contain a Tier A femur, a Tier B meniscus and a Tier D nerve. Thresholds are proposals to be tuned with hands-on tests.

| Tier | Name in the UI | Criteria | Method | Labelling |
|---|---|---|---|---|
| **A** | "Measured from your scan" | Original volumetric data; valid geometry; largest voxel dimension ≤ 1.25 mm; structure visible in this sequence; no major artefact nearby | Segmentation, native-grid refinement, isosurface, bounded smoothing | Solid material. Shows expected error and mesh deviation. Measuring allowed. |
| **B** | "Measured, with gaps filled in" | Real slices, but thick, gapped, lossy or with user-supplied scale | Multi-series fusion, contour interpolation, optional self-supervised super-resolution for display | Solid at slices, hatched or lighter between them. Slice planes can be shown. Measurements carry ± one slice interval along the slice axis. Disabled without scale. |
| **C** | "Estimated from flat images" | One or two projections with a validated model for that bone; or population-trained super-resolution | Shape model or learned 2D-to-3D | Semi-transparent, with uncertainty colours. Text: "Typical anatomy adjusted to your X-ray. Not a scan." No measuring. |
| **D** | "Illustration – not your anatomy" | Template, atlas or generative output | Generic model | Distinct flat style and colour, permanent watermark, also in exports and screenshots. No measuring. |

Rules:

1. **Lowest tier wins.** A structure derived from several steps takes the lowest tier of any step.
2. **Tiers can only go down automatically.** Raising one needs human review, recorded with name and date.
3. **Refusal is a valid result.** If criteria are not met, show the 2D images and explain why.
4. **Tier D never touches patient data silently.** Default is a separate scene or toggle.
5. **Absence is not evidence.** Always state which structures were not assessed. A missing tumour in the model does not mean no tumour.
6. **Provenance travels with exports.** Record source series, method, version, tier and error. For DICOM output, set Image Type to DERIVED [78]. Set Synthetic Data (0008,001C) to YES when content was "made artificially rather than being a faithful representation of acquired data" [98]; we propose this for tiers C and D and for super-resolved volumes.
7. **LLM APIs do not produce geometry.** They may read metadata, suggest a processing path, compare rendered overlays and write explanations. Surfaces come from image data and deterministic or validated segmentation code.

Verification per tier:

| Tier | Check | What the check cannot show |
|---|---|---|
| A | Mesh contours overlaid on all three planes; surface distance to a refined mask | Errors shared by mask and image, such as distortion |
| B | Overlay on original slices; leave-one-slice-out interpolation test; agreement between orientations | Features lying entirely between slices |
| C | Rendered projection against the X-ray; spread of plausible shapes | Depth and unseen surfaces |
| D | Label presence | Any patient accuracy |

## Open questions / things to verify hands-on

1. **Native-grid refinement gain.** How much does refining TotalSegmentator bone masks at native resolution reduce surface error? Test against scans with physical ground truth, if a public set exists.
2. **Tier A/B threshold.** Resample thin CT to 1, 1.25, 2, 3 and 5 mm and measure surface error per bone.
3. **ECLARE beyond the brain.** Downsample 3D knee and spine MRI and compare with plain contour interpolation. Reject it if surface error does not improve.
4. **Three-stack fusion.** Typical error for routine sagittal, coronal and axial MRI has no published figure we could find.
5. **Smoothing limits.** Measure Taubin, windowed-sinc and constrained surface nets in millimetres on thin bone, vessels and airways.
6. **8 GB GPU.** Run the full segmentation set on the RTX 3060 Ti and record peak memory. No published figure for this card was found.
7. **Two-view X-ray prototype.** Can the open benchmark be trained and then tested on real, uncalibrated radiographs? This is a research task with uncertain outcome.
8. **Film photos and screen recordings.** Rephotograph a known study and measure the loss, since no published 3D evaluation was found.
9. **Patient understanding of tiers.** Test whether lay users can tell Tier A from Tier D without reading the label.
10. **Licences.** X-Gaussian has no detected licence, and X2CT's needs checking in its files. TotalSegmentator has restricted subtasks, including MR appendicular bones and thigh/shoulder muscles [28].
11. **Regulation.** Several two-view X-ray products are regulated medical devices [44]. Whether this project's intended use triggers regulation is outside this document.

## Sources

Full text or page read (at least the relevant sections): 2602.09407, 2603.26509, 2503.11787, 2309.13587, 2405.20693, 2501.05961, OSSO, [6], [33]–[35], [43], [44], DICOM pages, repository READMEs and licences. Other papers: abstract only. The forum thread [76] and the ITK paper [41] were read through search summaries. Licence statements come from the GitHub API or licence files on 2026-12-26.

1. van Eijnatten et al. 2018, CT segmentation for bone. https://pubmed.ncbi.nlm.nih.gov/29096986/
2. Quality assurance of 3D-printed anatomical models, review 2024. https://pmc.ncbi.nlm.nih.gov/articles/PMC10967057/
3. Geometric deviations of medical 3D printing, phantom study 2024. https://pmc.ncbi.nlm.nih.gov/articles/PMC11583775/
4. Accuracy of 3D bone fracture models 2024. https://pmc.ncbi.nlm.nih.gov/articles/PMC11300728/
5. Interlaboratory femur comparison 2018. https://pmc.ncbi.nlm.nih.gov/articles/PMC5833145/
6. CT pixel and voxel size, mandible 2024. https://pmc.ncbi.nlm.nih.gov/articles/PMC11202317/
7. CT slice thickness, distal radius 2024. https://pmc.ncbi.nlm.nih.gov/articles/PMC11476685/
8. Slice thickness, cranium 2017. https://pubmed.ncbi.nlm.nih.gov/28112048/
9. MRI vs CT vs CBCT, porcine mandible 2021. https://pubmed.ncbi.nlm.nih.gov/34318580/
10. 1.5 T MRI proximal femur models 2020. https://pubmed.ncbi.nlm.nih.gov/31976569/
11. Knee bone models, CT vs 3 T MRI 2017. https://pubmed.ncbi.nlm.nih.gov/28668413/
12. Artifacts in CT 2004. https://pubmed.ncbi.nlm.nih.gov/15537976/
13. CBCT voxel value vs HU, meta-analysis 2026. https://pmc.ncbi.nlm.nih.gov/articles/PMC13428513/
14. CBCT head positioning and model accuracy 2022. https://pmc.ncbi.nlm.nih.gov/articles/PMC9522982/
15. Head motion in CBCT 2016. https://pmc.ncbi.nlm.nih.gov/articles/PMC4827810/
16. Standardizing the MR intensity scale 1999. https://pubmed.ncbi.nlm.nih.gov/10571928/
17. DeepN4 / N4 bias correction 2024. https://pmc.ncbi.nlm.nih.gov/articles/PMC11182041/
18. MRI geometric distortion, review 2026. https://pubmed.ncbi.nlm.nih.gov/42431046/
19. MRI distortion audit, UK 2020. https://pmc.ncbi.nlm.nih.gov/articles/PMC7607582/
20. DICOM PS3.3 C.8.2 CT modules. https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.8.2.html
21. DICOM PS3.3 C.7.6.2 Image Plane. https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.2.html
22. 3D Slicer forum, gantry tilt correction. https://discourse.slicer.org/t/gantry-tilt-correction-in-ct-dicoms/19443
23. VTK vtkSurfaceNets3D documentation. https://www.vtk.org/doc/nightly/html/classvtkSurfaceNets3D.html
24. High-performance SurfaceNets 2024. https://arxiv.org/abs/2401.14906
25. Surface smoothing and decimation 2018. https://pubmed.ncbi.nlm.nih.gov/29446075/
26. Airway mesh smoothing 2024. https://pubmed.ncbi.nlm.nih.gov/38341897/
27. Cinematic rendering in CT angiography 2026. https://pmc.ncbi.nlm.nih.gov/articles/PMC13194854/
28. TotalSegmentator repository. https://github.com/wasserth/TotalSegmentator
29. TotalSegmentator CT paper. https://arxiv.org/abs/2208.05868
30. TotalSegmentator MRI paper (background). https://arxiv.org/abs/2405.19492
31. SMORE 2021. https://pmc.ncbi.nlm.nih.gov/articles/PMC8053388/
32. ECLARE 2025. https://arxiv.org/abs/2503.11787 ; code https://github.com/sremedios/ECLARE
33. SynthSR 2023. https://pmc.ncbi.nlm.nih.gov/articles/PMC9891693/ ; code https://github.com/BBillot/SynthSR
34. SynthSR 2021. https://pmc.ncbi.nlm.nih.gov/articles/PMC8354427/
35. On hallucinations in tomographic reconstruction 2021. https://pmc.ncbi.nlm.nih.gov/articles/PMC8673588/
36. Distribution matching losses can hallucinate 2018. https://arxiv.org/abs/1805.08841
37. Super-resolution knee MRI from 2D TSE 2020. https://pubmed.ncbi.nlm.nih.gov/32404629/
38. Slice-to-volume fetal brain MRI 2025. https://pmc.ncbi.nlm.nih.gov/articles/PMC12453519/
39. SVRTK. https://github.com/SVRTK/SVRTK
40. Shape-based interpolation 1990. https://pubmed.ncbi.nlm.nih.gov/18222748/
41. ITK morphological contour interpolation. https://github.com/KitwareMedical/ITKMorphologicalContourInterpolation ; paper https://www.insight-journal.org/browse/publication/977
42. X-Diffusion 2024. https://arxiv.org/abs/2404.19604
43. 2D-to-3D knee reconstruction, systematic review 2026. https://pmc.ncbi.nlm.nih.gov/articles/PMC13513995/
44. FDA 510(k) K202487, HealthJOINT 2020. https://www.accessdata.fda.gov/cdrh_docs/pdf20/K202487.pdf
45. EOS vs CT, spine phantoms 2012. https://pubmed.ncbi.nlm.nih.gov/22415001/
46. EOS review 2016. https://pmc.ncbi.nlm.nih.gov/articles/PMC4763151/
47. Lower limb from biplanar radiographs 2013. https://pubmed.ncbi.nlm.nih.gov/23938086/
48. Lower limb from EOS by deep learning 2024. https://pmc.ncbi.nlm.nih.gov/articles/PMC11365828/
49. Rib cage from biplanar radiographs 2010. https://pubmed.ncbi.nlm.nih.gov/20414812/
50. Statistical shape model accuracy, review 2023. https://pubmed.ncbi.nlm.nih.gov/36722297/
51. Femur from planar X-ray 2023. https://pmc.ncbi.nlm.nih.gov/articles/PMC10039582/
52. 3D-DXA 2017. https://pubmed.ncbi.nlm.nih.gov/27448343/
53. Independent evaluation of 3D-Shaper 2023. https://pmc.ncbi.nlm.nih.gov/articles/PMC10014626/
54. Biplanar X-ray to 3D benchmark 2023. https://arxiv.org/abs/2309.13587 ; code https://github.com/naamiinepal/xrayto3D-benchmark
55. Swin-X2S 2025. https://arxiv.org/abs/2501.05961
56. X2CT-GAN 2019. https://arxiv.org/abs/1905.06902 ; code https://github.com/kylekma/X2CT
57. AXON 2026. https://arxiv.org/abs/2603.26509 ; code https://github.com/ai-med/AXON
58. X-ray2CTPA 2025. https://pmc.ncbi.nlm.nih.gov/articles/PMC12259909/ ; code https://github.com/NoaCahan/X-ray2CTPA
59. MedNeRF 2022. https://arxiv.org/abs/2202.01020 ; code https://github.com/abrilcf/mednerf
60. Total lung volume from radiographs 2022. https://pmc.ncbi.nlm.nih.gov/articles/PMC9545721/
61. Lung thickness maps from radiographs 2025. https://pubmed.ncbi.nlm.nih.gov/40434310/
62. Radiograph magnification and marker placement 2021. https://pmc.ncbi.nlm.nih.gov/articles/PMC8424328/
63. Hip templating from magnification alone 2022. https://pmc.ncbi.nlm.nih.gov/articles/PMC9356085/
64. DICOM PS3.3 10.7 Pixel spacing calibration. https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_10.7.html
65. R²-Gaussian 2024. https://arxiv.org/abs/2405.20693 ; code https://github.com/Ruyi-Zha/r2_gaussian
66. SAX-NeRF 2023. https://arxiv.org/abs/2311.10959 ; code https://github.com/caiyuanhao1998/SAX-NeRF
67. NAF 2022. https://arxiv.org/abs/2209.14540 ; code https://github.com/Ruyi-Zha/naf_cbct
68. X-Gaussian 2024. https://arxiv.org/abs/2403.04116 ; code https://github.com/caiyuanhao1998/X-Gaussian
69. DiffuX2CT 2024. https://arxiv.org/abs/2407.13545
70. Spine CT from biplanar X-rays via diffusion 2024. https://arxiv.org/abs/2408.09731
71. BX2S-Net 2023. https://pubmed.ncbi.nlm.nih.gov/36739821/
72. Xray2Xray 2025. https://arxiv.org/abs/2506.19055
73. X2BR 2025. https://arxiv.org/abs/2504.08675
74. Chest X-ray photographs and recalibration 2021. https://pmc.ncbi.nlm.nih.gov/articles/PMC7884693/
75. CheXphotogenic 2020. https://arxiv.org/abs/2011.06129
76. DCMTK forum, Hounsfield values and JPEG. https://forum.dcmtk.org/viewtopic.php?p=15292
77. DICOM PS3.3 C.8.6 Secondary Capture. https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.8.6.html
78. DICOM PS3.3 C.7.6 General Image. https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.html
79. MIND Demons MR–CT spine 2016. https://pmc.ncbi.nlm.nih.gov/articles/PMC5217769/
80. Six registration methods, abdomen CT 2016. https://pmc.ncbi.nlm.nih.gov/articles/PMC4972188/
81. SpineRegNet 2023. https://pubmed.ncbi.nlm.nih.gov/36878160/
82. SynthMorph 2024. https://pmc.ncbi.nlm.nih.gov/articles/PMC11247402/ ; code https://github.com/voxelmorph/voxelmorph
83. uniGradICON. https://pubmed.ncbi.nlm.nih.gov/43138667/ ; code https://github.com/uncbiag/uniGradICON
84. Single slice-to-3D benchmark 2026. https://arxiv.org/abs/2602.09407
85. Anthropometric fidelity in SAM 3D Body. https://arxiv.org/abs/2601.06035
86. TRELLIS https://github.com/microsoft/TRELLIS ; TRELLIS.2 https://github.com/microsoft/TRELLIS.2 ; Hunyuan3D-2.1 licence https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1/blob/main/LICENSE
87. AAPM TG-132 2017. https://pubmed.ncbi.nlm.nih.gov/28376237/
88. OSSO 2022. https://arxiv.org/abs/2204.10129 ; SKEL and licence https://github.com/MarilynKeller/SKEL
89. 3D ultrasound of knee bones 2021. https://pmc.ncbi.nlm.nih.gov/articles/PMC8153510/
90. MR neurography and ZTE rendering 2025. https://pubmed.ncbi.nlm.nih.gov/40590699/
91. Elbow cartilage MRI vs laser scan 2026. https://pmc.ncbi.nlm.nih.gov/articles/PMC13341216/
92. Automated knee cartilage measurement 2026. https://pubmed.ncbi.nlm.nih.gov/42823317/
93. Liver segment and lesion segmentation 2026. https://pmc.ncbi.nlm.nih.gov/articles/PMC13481620/
94. Personalized models, lumbar disease, randomised 2019. https://pubmed.ncbi.nlm.nih.gov/31113688/
95. OpenPVHV portal and hepatic veins, preprint 2026. https://doi.org/10.21203/rs.3.rs-11500369/v1
96. High-resolution brain PET 2025. https://pmc.ncbi.nlm.nih.gov/articles/PMC12582179/
97. 3D models for kidney and prostate cancer patients 2019. https://pmc.ncbi.nlm.nih.gov/articles/PMC6743040/
98. DICOM PS3.3 C.12 SOP Common, Synthetic Data. https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.12.html

Registration tools without a numbered citation: https://github.com/ANTsX/ANTsPy , https://github.com/InsightSoftwareConsortium/ITKElastix , https://github.com/SuperElastix/elastix , https://github.com/KCL-BMEIS/niftyreg
