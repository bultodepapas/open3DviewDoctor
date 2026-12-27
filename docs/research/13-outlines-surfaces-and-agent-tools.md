# 13. Techniques for outlines, surfaces between slices, image quality and agent tools

**Date:** 2026-12-27. **Made by:** five research agents (Claude Sonnet), one topic each, distilled by the lead. **Status:** a reading list with verdicts. Nothing in it was run. Licences were read from project pages, READMEs or search results on that day, and some from memory (marked "nc" or "mem" in the notes): **read the LICENSE file before adopting anything.** Effort figures are the agents' estimates.

The question was the owner's: the outlines drawn on the slices looked rough, and an agent that models needs better material and better tools "without reinventing the wheel".

## What to do first, across the five topics

| # | What | Why | Where it lands |
| --- | --- | --- | --- |
| 1 | **Per-point confidence of every outline point** (the spread of the edge search that `prepare/refine.py` already computes; later a fitted blurred step per profile) | An outline that says where it is sure can be drawn, fused and judged honestly | `prepare/refine.py`, `bench/layers.py` |
| 2 | **Curves, not polylines, in the drawings**, held to a tolerance in pixels; non-scaling strokes; faint where confidence is low | The roughness the owner saw was pixel steps drawn as they are | Done for the tolerance and the strokes on 2026-12-27 (`bench.layers.curve`); confidence still open |
| 3 | **Measure how far the planes disagree before fusing them**: where a sagittal and an axial slice cross, their outlines should meet on the shared line | Without it "honour every outline" cannot be met; a person moves between series | `fuse/` |
| 4 | **Per-vertebra rigid refinement** after the global registration, bounded, accepted only if it beats the global one | The thick-slice experiment gained 0.244 → 0.126 mm with perfect alignment and lost the gain at 1 mm of misalignment | `fuse/register.py` |
| 5 | **One implicit surface fitted to the outline points of all series at once**, with the normal kept inside its slice and thick slices treated as bands | Replaces blending of voxel grids; every measured point has a residual | New, beside `prepare/interpolate.py`. Try SciPy's RBF interpolator first, then `jizai` (MIT) or VIPSS (MIT) on one case |
| 6 | **Label every vertex by geometry**: seen (on a slice), between (bracketed), inferred | Method-independent, and it is the distinction the owner asked to be visible | Exists in the modeller's readings (`seen_pct`, `between_pct`, `inferred_pct`); extend to fused surfaces |
| 7 | **Forward-model check**: integrate a candidate surface over the slice thickness, re-slice it into every original series, report the mismatch per slice | A candidate must reproduce the images it claims to come from; also a tool for the agent | `verify/`, bench |
| 8 | **Signed residuals per patch as a tool**, numbers instead of renders; hidden slices decide | Numeric, executable tests beat pictures for an agent; a vision model must not pick winners | Bench `inspect` does part of this |
| 9 | **A second segmentation model as a second opinion**, the disagreement painted on the mesh as low trust | Disagreement between models is a measured warning, never proof | `segment/`, viewer |
| 10 | **Shape models as prior plus residual**, trained on data with commercial rights (SPIDER, TotalSegmentator CT: CC BY 4.0) | A reference fills gaps; the residual keeps the person's own shape; accept only on leave-one-slice-out and leave-one-series-out | `modeler/references.py` |
| 11 | **Handle-based edits with checkpoints** for the modelling agent (as-rigid-as-possible, libigl MPL-2.0) and **best-of-n with a script as verifier** | More freedom for the agent, with a script deciding | Modelling workspace |

## Verdicts by topic

**Outlines and drawings.** Adopt: confidence per point, weighted spline fit with corners kept, anti-aliasing of the coarse mask (ITK `AntiAliasBinaryImageFilter`, VTK `vtkSurfaceNets2D`) as an alternative to blurring it. Traps: the IPOL Devernay code is AGPL and potrace is GPL (ideas only); vtracer is MIT.

**Image quality.** The gain is in geometry and alignment, not in prettier pixels. Adopt for A/B on edge finding only: N4 bias correction and mild curvature diffusion (SimpleITK), with the raw image staying the judge. Try: ITK morphological contour interpolation as a baseline; UniRes (MIT) as a viewing aid only. Skip: learned super-resolution and frame interpolation as measurement (they invent intensities); BM3D/BM4D (non-commercial); ECLARE (GPL); SMORE (no licence).

**Surfaces from sparse outlines, shape models.** No permissive, maintained library was found that takes outlines on non-parallel planes. No openly licensed, ready-made vertebra, pelvis or knee shape model with commercial rights was confirmed. Skip: the MPI spine model and SKEL (non-commercial), VerSe for training (share-alike; evaluation only), implicit neural priors (can invent anatomy), PyMeshLab in the core (GPL).

**Blender and agents.** Most Blender add-ons are GPL and stay outside the core. Numeric, executable checks beat rendered pictures; an agent that repeats runs and keeps the consensus is more stable than one long run.

**Segmentation tools and verification.** Adopt: TotalSegmentator `vertebrae_body` and other tasks its README lists as Apache-2.0; `surface-distance` (Apache); DiffDRR (MIT) for scoring a pose against a radiograph of the same person. Try: SAM 2 (Apache code and weights) as a proposal that scripts judge, with modest expectations; TotalSpineSeg and SPINEPS once their weight licences are answered. Skip or comparison only: nnInteractive, VoxTell, MedSAM2, FleXray, CTSpine1K weights (non-commercial). A published finding to keep as a rule: vision-language models are at chance on left and right away from the standard view.

## Not found

- A study of sagittal plus axial reconstruction for the adult spine that reports surface accuracy.
- Evidence that denoising or bias correction lowers surface error.
- A test of vision-language models as judges of segmentation overlays. "A vision model must not pick winners" is caution, not a measured result.

## Appendix: the running notes of the five agents

Unedited, with their links, costs and limits.


---

### Topic 1: outlines to clean SVG contours (running notes, 2026-12-27)

Our code, as read: src/trasluz/prepare/refine.py `outline_field` (blur to unstair, soft-min edge search along normals,
spread() smoothness), src/trasluz/bench/layers.py `slice_svg` (writes "M x y L x y ... Z", 2 decimals); contours via
skimage find_contours. Licence "(nc)" = from general knowledge, not checked in this session.
Fields: what | gain for us | effort | limits | verdict.

#### Sub-pixel edge position
1. Blurred-step (erf) fit per normal profile. https://iuks.in.tum.de/_media/members/steger/publications/1998/isprs-comm-iii-98-steger.pdf | own code on scipy (nc BSD)
   fit contrast, offset, position, blur width | position + sigma per point | days | needs both plateaus; fails on thin walls or two edges in reach | ADOPT: gives the honesty measure
2. Soft-min posterior spread, already in our code. refine.py: share @ t**2 - shift**2 | own code
   variance of the chosen offset | per-node confidence for free | hours | temperature-dependent, must be calibrated on phantom | ADOPT first
3. Canny/Devernay (IPOL 2017) https://www.ipol.im/pub/art/2017/216/ | code AGPL-3.0-or-later (read on page)
   chained sub-pixel edge points | independent check of our positions | days (reimplement from paper) | unguided by mask; do not copy code | SKIP code, idea only
4. Partial-area effect (Trujillo-Pino 2013) https://accedacris.ulpgc.es/bitstream/10553/43474/1/accurate_subpixel_edge_location.pdf | MATLAB code licence not visible
   sub-pixel position, normal and curvature from pixel coverage | curvature-aware estimate | days | noise sensitivity not assessed by me; MR blur breaks area model | TRY later
5. Curved-surface PSF bias (Bouma et al., TPAMI 2005) https://publications.graphics.tudelft.nl/papers/632 | paper
   edges of curved objects are displaced by the PSF; correct using isophote curvature | small round/thin structures | days | assumes Gaussian PSF, homogeneous objects (per authors) | TRY with phantom
6. Steger line detector (thin structures) https://iuks.in.tum.de/_media/members/steger/publications/1998/eemcv-98-steger.pdf | paper
   models line with two edges, removes width bias | thin bright/dark walls | days | ridge-like structures only | TRY later

#### Fixing the coarse mask
7. ITK AntiAliasBinaryImageFilter https://docs.itk.org/projects/doxygen/en/stable/classitk_1_1AntiAliasBinaryImageFilter.html | Apache-2.0 (nc), in SimpleITK (nc: check exposed)
   level set under curvature flow constrained by the binary voxels | replaces/compares with the 0.4-voxel blur | hours | run on model grid (1.5 mm) before upsampling; rounds thin tips | ADOPT/try against blur
8. vtkSurfaceNets2D https://vtk.org/doc/nightly/html/classvtkSurfaceNets2D.html | VTK BSD-3 (nc)
   multi-label contours, constrained smoothing, shared edges between labels | no gaps/overlaps between neighbours | days | polylines only; constraint set on GetSmoother() | TRY
9. PyMCubes smooth https://github.com/pmneila/PyMCubes | BSD-3 (read)
   smooth embedding of a binary 2D/3D array | alternative to 7 | hours | exact guarantees not verified | TRY

#### Boundary optimisation
10. Optimal path / graph search on normal columns (DP; Li-Wu-Chen-Sonka idea) | own code
    globally optimal offset per slice with max jump between neighbours | replaces iterative spread, keeps sharp corners with truncated penalty | days | 2D per slice loses between-slice coherence | TRY
11. skimage random_walker https://scikit-image.org/docs/stable/api/skimage.segmentation.html | BSD-3 (read)
    probability map from seeds; spacing supported | second opinion + soft boundary | days | leaks on weak edges | TRY
12. Morphological GAC / Chan-Vese (same page) | BSD-3
    level-set evolution | rescue rough masks | hours | binary and iterative: not sub-pixel, smoothing is not error-bounded | SKIP
13. skimage active_contour (snake) | BSD-3
    spline-like snake alpha/beta | | hours | shrinks, rounds corners, fixed point count, poor concavities | SKIP
14. Live-wire / intelligent scissors (Cornerstone3D LivewireContourTool) https://cornerstonejs.org/docs/api/tools/classes/LivewireContourTool | MIT for core (read on Yarn), tools pkg not checked
    minimal path between clicked points on edge costs | interactive correction in viewer | days | needs user seeds | SKIP for batch
15. Graph cuts: PyMaxflow https://pmneila.github.io/PyMaxflow/index.html | GPL | SKIP (licence)
16. Boundary networks: CascadePSP https://github.com/hkchengrex/CascadePSP ; SegFix https://arxiv.org/abs/2007.04269 ; BPR https://arxiv.org/pdf/2104.05239 | licences not verified
    learned refinement | trained on natural images | weeks | can invent edges; not deterministic evidence | SKIP
17. MedSAM2 https://huggingface.co/wanglab/MedSAM2 | conflicting (Apache-2.0 / CC-BY-SA in mirrors) | SKIP for outlines

#### Contour -> curves
18. scipy make_splprep, periodic, weighted https://docs.scipy.org/doc/scipy/reference/generated/scipy.interpolate.make_splprep.html | BSD (nc)
    s bounds sum((w*residual)^2); w=1/sigma, s ~ m±sqrt(2m); needs SciPy 1.15 | smooth only to noise level | 1 day | global budget: local check needed; corners must be split; correlated errors make s=m too tight/loose | ADOPT
19. Schneider cubic fitting https://github.com/volkerp/fitCurves (also sbliven/fitCurves) | licence of those repos not checked; gist port states MIT
    cubic Béziers with max error, splits at worst point | compact SVG C paths | 1 day (write own) | can leave odd short segments | TRY as writer
20. kurbo fit_to_bezpath(_opt) https://raphlinus.github.io/curves/2023/04/18/bezpath-simplify.html | Apache-2.0 OR MIT (read)
    near-minimal Bézier count within Fréchet tolerance | best-quality paths | weeks (Rust binding; none found) | _opt experimental, bound not rigorous | SKIP for now
21. VTracer https://github.com/visioncortex/vtracer | MIT (read)
    raster->SVG, corner threshold, simplify tolerance; pip | quick visual baseline on upsampled mask | hours | traces pixels, not our sub-pixel points; no uncertainty | SKIP (use as comparison)
22. Potrace https://potrace.sourceforge.net/ and potracer https://github.com/tatarize/potrace | GPL-2 | ideas: optimal polygon + corner alpha | SKIP
23. AutoTrace https://github.com/autotrace/autotrace | GPL-2+ (I/O LGPL) | SKIP
24. PolyFit (SIGGRAPH 2020) https://www.cs.ubc.ca/labs/imager/tr/2020/ClipArtVectorization/ ; DiffVG | licences not verified | learned for clip-art | SKIP
25. l1 trend filtering https://web.stanford.edu/~boyd/papers/l1_trend_filter.html | method
    piecewise-linear fit with breakpoints; applied to tangent angle/curvature would keep corners (my extrapolation, unsourced) | corner detection | days | needs solver | TRY later
26. skimage approximate_polygon / subdivide_polygon https://scikit-image.org/docs/stable/auto_examples/edges/plot_polygon.html | BSD-3
    Douglas-Peucker; B-spline subdivision | point reduction | hours | RDP keeps spikes; subdivision rounds corners with no error bound | SKIP subdivision, RDP ok
27. Shapely coverage_simplify https://shapely.readthedocs.io/en/stable/reference/shapely.coverage_simplify.html | BSD-3 (nc)
    Visvalingam-Whyatt keeping shared edges valid (GEOS>=3.12, Shapely>=2.1) | adjacent structures | hours | polygons only | TRY
28. simplification (Rust RDP/VW) https://pypi.org/project/simplification | BlueOak / MIT conflicting by version | SKIP (27 covers it)

#### Medical tools and display
29. Cornerstone3D smoothContours https://www.cornerstonejs.org/coverage/tools/src/statemanagement/segmentation/utilities/smoothcontours.ts | MIT (core)
    spline through ~30% of points | | - | no error bound, distorts small shapes | SKIP
30. 3D Slicer smoothing (median default, Gaussian shrinks, Taubin joint) https://apidocs.slicer.org/v5.6/SegmentEditorSmoothingEffect_8py_source.html | BSD-like
    voxel-domain smoothing | confirms: avoid plain Gaussian on labels | - | may lose thin structures (forum) | learn
31. DICOM RTSTRUCT: planar polygons per slice; anisotropic, no inter-slice shape https://discourse.slicer.org/t/dicom-rtstruct-changed-after-segment-editor/12833/2 | -
    export target; no curves, so sample Béziers back to points within tolerance | learn
32. ITK-SNAP https://www.wikipedia.org/wiki/ITK-SNAP | GPL-3 | learn only. MITK: licence not verified.
33. SVG vector-effect="non-scaling-stroke" https://developer.mozilla.org/en-US/docs/Web/SVG/Reference/Attribute/vector-effect | standard
    constant stroke width at any zoom | outlines stop looking thick/rough when zoomed | minutes | stroke then in screen px, not mm | ADOPT
34. SimpleITK LabelMapContourOverlay https://simpleitk.org/doxygen/latest/html/sitkLabelMapContourOverlayImageFilter_8h_source.html | Apache-2.0 (nc) | raster overlay | SKIP

Not found / unverified: corner-preserving smoothing with a proven bound; CSS corner detection and Taubin-on-curves primary
sources (not searched successfully); dual contouring 2D (not assessed); Inkscape tracer (not checked; potrace-based, nc).

---

### Topic 2: image definition before modelling (research notes, 2026-12-27)

#### Batch 1: multi-stack / super-resolution (licences read from GitHub API unless noted)
- NiftyMIC github.com/gift-surg/niftymic BSD-3, last push 2022. Slice-to-volume reg + robust SRR, fetal brain. try (as reference) / maintenance stale.
- NeSVoR github.com/daviddmc/NeSVoR MIT, last push 2023. INR SVR, rigid/deformable, per-pixel variance. GPU. PMC10287191
- SVRTK github.com/SVRTK/SVRTK Apache-2.0 (Docker images and auto-proc GPL-3). ~5 min CPU for 3 stacks (cited in arXiv 2601.07519). Fetal.
- MIRTK github.com/BioMedIA/MIRTK Apache-2.0.
- UniRes github.com/brudfors/unires MIT, push 2026-08. Multi-series joint SR+denoise+rigid reg, PyTorch, MR and CT; brain examples only. TRY.
- SIMS-MRI arXiv 2603.22627, github.com/abhshkt/SIMS-MRI licence NOASSERTION (check). Single-subject multi-view INR, sim brain + clinical prostate.
- SMORE gitlab.com/iacl/smore: licence unclear (Apache only in setup.py per third-party PR note medmcp-neuro-core#30). over-sharpening noted in ECLARE paper.
- ECLARE github.com/sremedios/eclare GPL-3.0. arXiv 2503.11787: <5 min V100, ~1.2-2 GB; brain only, simulated only.
- SynthSR github.com/BBillot/SynthSR Apache-2.0; brain only; "hallucinates cortical sulci" (ECLARE paper). skip.
- PCD arXiv 2612.14903: hallucination detection via data-consistent alternative reconstructions.
- Cycle-consistent zero-shot SR (IPMI 2025, Remedios): output exactly consistent with LR input.

#### Batch 2
- ITK MorphologicalContourInterpolation github.com/KitwareMedical/ITKContourInterpolation Apache-2.0, pip itk-morphologicalcontourinterpolation 2.1.0.
- BM3D/BM4D pypi: NON-COMMERCIAL. skip.
- N4 in SimpleITK (Apache-2.0): fit on shrunk, apply with GetLogBiasFieldAsImage at full res.
- arXiv 2204.05278: bias correction/denoising/hist matching unnecessary for U-Net seg (brain tumour).
- PoissonRecon MIT (API). pymusica GPL-3.0. Bone suppression repos (Rajaraman) NO licence.
- RIFE MIT; FILM Apache-2.0 archived.
- Variational implicit surfaces from non-parallel contours (freehand US literature); VIPSS paper cs.wustl.edu/~taoju/research/vipss.pdf.

#### Batch 3 and corrections
- SIMS-MRI LICENSE file = CC BY-NC-SA 4.0 (read directly): non-commercial -> skip code.
- SMORE: GitLab API reports no licence.
- UniRes page: PyTorch+nitorch, rigid reg inside, brain examples only, no published runtimes on page.
- greedy Apache-2.0; NiftyReg BSD-3; elastix/ITKElastix/ANTs/ANTsPy Apache-2.0; voxelmorph, uniGradICON Apache-2.0 code (weights licence not checked).
- MONAI, TorchIO Apache-2.0; scikit-image, DIPY BSD (LICENSE headers); CAREamics BSD-3; intensity-normalization MIT; SlicerSegmentEditorExtraEffects BSD-3; NSoL/SimpleReg BSD-3.
- RIFE MIT (frame interpolation: invents intensities).
- CT kernel: changes model dimensions (PMC search, no quantified sharp-vs-soft bone figure found).
- Repo already has: shape-based interpolation with hold-out, subpixel outline refine, rigid MI registration with split-half check, side views (slices as point samples), edge_agreement with judge series. experiments/thick-slice: two-of-three upper bound vertebra 0.244->0.126 mm; 1 mm misalignment removes gain.

---

### Topic 3: surfaces from sparse multi-plane outlines; shape models and templates (research notes, 2026-12-27)

#### Round 1 findings
- VIPSS github.com/adshhzy/VIPSS: MIT (repo page); C++ (Armadillo, NLOPT); unoriented points from 3D curves; slow surfacing, no multi-component tracker; Fast VIPSS paper cs.wustl.edu/~taoju/research/Fast_VIPSS.pdf.
- OReX github.com/haimsaw/OReX: NO licence on page; neural field from planar cross-sections (.csl with arbitrary planes); CUDA.
- Zou/Holloway/Carr/Ju 2015 topology-constrained: MPL2 per project page (search snippet; page itself failed TLS), C++ CLI. cs.wustl.edu/~taoju/zoum/projects/TopoInterp/
- Shhadi & Barequet VMV 2023 partial cross-sections (diglib.eg.org/handle/10.2312/vmv20231225), paper CC BY 4.0.
- Amiranashvili MIDL 2022 implicit shape from sparse slices (vertebrae, femur, 3 orthogonal slices); no code found.
- De Paolis arXiv 2409.07100 meta-learned INR for sparse CT/MRI; no code seen.
- arXiv 2603.27003 (2026) cardiac neural field from sparse planar contours.
- ShapeWorks sci.utah.edu/software/shapeworks.html MIT. Scalismo Apache-2.0.
- trimesh nricp_amberg/nricp_sumner: global per-step weights, landmarks; no per-vertex weights.
- pycpd MIT, numpy CPD rigid/affine/deformable.
- VerSe: data CC BY-SA 4.0 (share-alike FLAG), code MIT. SPIDER: CC BY 4.0 (HF mirror; verify on zenodo 10159290).
- MPI/INRIA full spine model (trained on VerSe): non-commercial (PS:License 1.0).
- BodyParts3D: CC BY-SA 2.1 JP (legacy) - a third-party file says now CC BY 4.0: verify. Z-Anatomy CC BY-SA 4.0 with NC components.
- SKEL/OSSO: "available for research"; licence text not seen.
- gpssi (pypi) GP contour uncertainty; Genest & Coeurjolly 2026 GPIS (perso.liris.cnrs.fr/david.coeurjolly/publication/gpgp-26/gpgp-26.pdf).

#### Assessments (effort: h = hours, d = days, w = weeks; effort and limits are my judgment unless sourced)
"mem" = from my own background knowledge, not checked today.

### Reconstruction from contours
1. Joint RBF/implicit fit, jizai (formerly polatory) github.com/polatory/polatory. MIT. pip install jizai (builds from source; macOS ARM64, Linux x64/ARM64, Windows); gradient + inequality constraints listed (API not seen). Improves: one field through all planes' contours; inequality constraints can express "inside/outside this region". Effort d. Limits: global smooth fit bulges/pinches between far slices; needs sign information; invents between slices like any interpolant. ADOPT-TRY.
2. Off-surface-point RBF with scipy.interpolate.RBFInterpolator (BSD, mem; no gradient constraints). Offsets p +/- d*n taken IN the slice plane. Effort h-d. Dense solve, subsample contours or use neighbors=. TRY (baseline, no new dependency).
3. Hermite RBF with contour normals. Caveat (geometry): a contour normal in a slice is only the projection of the 3D surface normal; used as a full gradient it forces the surface perpendicular to the slice. Use only the in-plane component. SKIP as naive form.
4. VIPSS github.com/adshhzy/VIPSS. MIT. C++ (Armadillo, NLOPT). Unoriented curve samples; slow surfacing; single component only; README tested on macOS. Effort d (subprocess). TRY on one vertebra as comparison.
5. Screened Poisson github.com/mkazhdan/PoissonRecon. MIT. Needs oriented normals (same projection problem); approximates, does not pass through contours; --pointWeight. Effort h. SKIP for sparse cages (hallucinates caps/holes across wide gaps, mem).
6. ITK MorphologicalContourInterpolation github.com/KitwareMedical/ITKMorphologicalContourInterpolation (archived; now in ITK main). Apache-2.0. pip itk-morphologicalcontourinterpolation. Header: Axis=-1 interpolates all axes; where interpolations disagree the label written last wins. README/paper: weak on topology change and shifted shapes. Effort h. TRY as a second baseline against our SDF interpolation.
7. VTK vtkVoxelContoursToSurfaceFilter (VTK BSD, mem): parallel stacks only; same family as what we have. SKIP.
8. Zou/Holloway/Carr/Ju 2015 topology-constrained reconstruction. MPL2 (project page via search; page fetch failed). C++ CLI, research use wording; arbitrary planes (mem). Controls genus/components. Effort d-w. SKIP for now (topology is not our main error).
9. Liu/Bajaj/Ju 2008 non-parallel curve networks cs.wustl.edu/~taoju/lliu/paper/ctr2suf/program.html. Windows binary; source on request for research; no open licence. SKIP.
10. Bermano 2011 arbitrary cross-sections: no code found. SKIP.
11. Shhadi & Barequet VMV 2023 partial cross-sections: paper CC BY 4.0, no code seen. SKIP (read: partial contours).
12. OReX github.com/haimsaw/OReX: no licence file seen => not usable; CUDA, .csl input with arbitrary planes. SKIP (idea: per-shape neural field fitted to inside/outside samples on planes).
13. Cardiac neural field arXiv 2603.27003 (CC BY-SA paper), no code. Abstract claims better than local interpolation at sparse sampling; no numbers in abstract. SKIP.

### Templates, registration, deformation
14. biv-me github.com/UOA-Heart-Mechanics-Research/biv-me. Apache-2.0 (code; template model licence not separately checked). Diffeomorphic template fit to short+long-axis contours, with slice-shift correction. ADOPT THE PATTERN (shift correction then template fit).
15. trimesh nricp_amberg / nricp_sumner (MIT, mem). Global per-step weights, landmarks; no per-vertex weights (docs). Effort d. TRY for template->contours. Limit: closest-point to sparse curves snaps wrongly; needs plane-restricted correspondences.
16. pycpd github.com/siavashk/pycpd MIT, numpy; rigid/affine/deformable CPD. Effort h. TRY for initial alignment only; CPD to sparse curves shrinks the template (mem).
17. Thin-plate spline / RBF residual warp (scipy, BSD mem): warp prior so contours are met, taper far away. Effort h-d. ADOPT.
18. ARAP / Laplacian editing (libigl MPL-2.0; python binding licence inferred). Keeps local anatomy while pinning contour points. Effort d. TRY. MPL is file-level copyleft, usable as dependency.

### Statistical shape models and priors
19. ShapeWorks sci.utah.edu/software/shapeworks.html MIT. Better correspondences for our own SSM. Effort w. TRY later.
20. Scalismo/GiNGR (Scalismo Apache-2.0; GiNGR licence unverified). Scala; GPMM posterior gives per-vertex variance given observed points. Effort w. SKIP the stack, ADOPT the maths in numpy (posterior shape model = linear Gaussian conditioning on our PCA; h-d).
21. statismo (BSD, mem): C++, little maintenance (mem). SKIP.
22. Deformetrica: LICENSE MIT per gitlab snippet; a SlicerSALT issue disputes commercial use. SKIP until checked.
23. pyssam arXiv 2301.04416: licence unverified. SKIP.
24. Neural implicit shape priors: Amiranashvili MIDL 2022 (vertebrae, femur, 3 orthogonal slices; no code found); De Paolis 2409.07100 (no code seen); ImplicitAtlas CVPR 2022 (no code found); DIF-Net github.com/microsoft/DIF-Net (MIT likely from a fork; archived; not medical). Effort w + training data. Can invent whole anatomy. SKIP now.
25. Vertebra shape completion: github.com/miruna20/Shape-Completion-in-the-Dark, github.com/miruna20/US-X-Complete, github.com/ReemShaban/roboUS-completion; SurgPointTransformer (no code seen). Licences/weights unverified; trained for ultrasound/RGB-D partiality. SKIP.
26. Biplanar X-ray: github.com/NBU-CVMI/bx2s-net (licence unverified), NAAMII benchmark arXiv 2309.13587; lumbar arXiv 2025 reports 0.80+/-0.15 mm (which paper of the hits not confirmed; do not cite); X2CT-GAN, MedNeRF licences unverified. Deep X-ray->3D invents most of the shape. SKIP; for X-ray use SSM fitted to silhouettes, label all inferred.

### Datasets / atlases
27. SPIDER zenodo.org/records/10159290: CC BY 4.0 (checked). 447 sagittal MRI series, 218 patients; vertebrae, discs, canal. Use for SSM of lumbar vertebrae AND discs/canal. ADOPT. Limit: low-back-pain population; sagittal masks, posterior elements' completeness not checked.
28. TotalSegmentator CT dataset zenodo.org/records/10047292: CC BY 4.0 (checked). 1228 CT. SSM for pelvis, femur, vertebrae. ADOPT (better bone detail than SPIDER). Limit: label resolution/smoothing (mem).
29. VerSe: data CC BY-SA 4.0 (FLAG share-alike), code MIT. TRY only for evaluation.
30. MPI/INRIA full-spine model is.mpg.de/code/learning-a-statistical-full-spine-model-from-partial-observations: NON-COMMERCIAL. SKIP.
31. SKEL skel.is.tue.mpg.de/license.html: NON-COMMERCIAL only (checked). OSSO "for research" (text not seen), BOSS unverified. SKIP.
32. BodyParts3D dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html: CC BY 4.0 (checked, updated 2025-02-27). One reference body; usable as template where no SSM exists. ADOPT as fallback template. Limit: one idealised individual; must be labelled inferred.
33. Z-Anatomy github.com/Z-Anatomy/Models-of-human-anatomy: CC BY-SA 4.0 (FLAG) with NC parts (FLAG). SKIP.
34. Knee/lower-limb SSMs: SMIR re-upload CC BY-NC-SA (FLAG); SimTK knee, DU knee dataset, Leeds lumbar (CC BY 4.0 deposit, unclear that it contains modes) unverified. SKIP.
Open Anatomy: not checked.

### Uncertainty / labels
35. Distance-and-slab labels computed on final vertices (no dependency). ADOPT.
36. GP implicit surfaces: gpssi (pypi, licence unverified); Genest & Coeurjolly 2026 (no code seen). Variance is a model assumption, not measurement. SKIP for now.

### Tools
point-cloud-utils MIT (repo page; vendored deps not audited). scikit-fmm BSD (clause variant unconfirmed). Open3D MIT (mem; page did not show text). PyMeshLab GPL-3.0 (FLAG: do not use in core). libigl MPL-2.0. VTK BSD (mem).

#### Ideas not tied to one library
- Before fusing series, measure disagreement where contour planes cross (two contours should meet on the intersection line); correct per-series/slice translation within a bound (biv-me does slice-shift correction).
- Thick slice: a contour is a slab average, so treat it as a band (inequality constraint / tolerance of part of slice thickness), not an exact curve.
- surface = prior (SSM/template) + residual field fitted to contour misfit; residual taper; acceptance by leave-one-slice-out AND leave-one-series-out.

---

### Topic 4: Blender, images->3D, AI agents in Blender (research notes, 2026-12-27)
Note: blender.org hosts return 403 to fetch; facts about them come from search snippets (unverified on primary).

#### Agents
- blender-mcp / "MCP for Blender" (ahujasid): GPLv3+ since 2.4.0 (MIT <=2.3.4). 14 tools: execute code, look (views/renders), scene info; safe mode off by default. github.com/ahujasid/blender-mcp
- Blender Lab official MCP: blender.org/lab/mcp-server, Blender 5.1+, ~26 tools (exec, screenshots, API doc search). From third-party guides only.
- BlenderAlchemy (arXiv 2404.17672): generator + visual evaluator, edit tree; gains plateau quickly.
- BlenderGym (2504.01786): VLM verifiers below human agreement (0.66 vs 0.79), position bias, hallucinated differences; repeated shuffled verification helps.
- SceneCraft (2403.01248): scene graph -> numeric constraints; library learning. 3D-GPT (2310.12945): procedural params. L3GO (2402.09052): step checks.
- 3DCodeBench (2606.01057): agent loop raises executability (0.75->0.97), not shape quality (Chamfer +0.001). Blender 4->5 API drift main error.
- BlenderWorld (2610.23986): more image views != better; self-check against a wrong target passes.
- LL3M (2508.08228, github threedle/ll3m): academic/eval licence, hosted server discontinued. critic + verifier agent.
- CADTests (2605.07807): multi-view renders do not improve; executable tests + logged intermediate geometry do (Claude abstract pass 0.715->0.810).
- DuetCrafter (2612.06105): agent places handles/displacements/anchors on renders, ARAP regularizes. ViSculpt (2608.24169); Fishbone (2605.24805) 10-tool control-rig API.
- MeshCoder (2508.14879): point cloud -> bpy via fine-tuned LLM; OOD weak; licence unverified.

#### Geometry methods
- VIPSS (github adshhzy/VIPSS, MIT): implicit surface from UNORIENTED points (wire cage!), C++, Armadillo+NLopt, single component, lambda tuning.
- signed-heat-3d (nzfeng, MIT, pip signed-heat-method): SDF from oriented broken meshes/point clouds; README says nothing about curve input in 3D.
- OReX (haimsaw/OReX): neural field from .csl plane contours (any plane eq), no licence shown, CUDA.
- CrossSDF (2412.04120): paper CC BY; no code found. Bermano 2011 arbitrary cross-sections: no code found. B-HRBF (Qin 2017) contours on arbitrary planes; no code.
- ITK MorphologicalContourInterpolation (Apache-2.0): parallel slices only baseline.
- NeSVoR (MIT): multi-stack slice-to-volume, NVIDIA GPU; fetal-brain oriented.
- QuadriFlow (MIT; Blender built-in remesh), Instant Meshes (BSD-3 style + enhancement clause), AutoRemesher (MIT per secondary report).
- Non-rigid ICP: rafcy/nonrigid_icp (MIT per snippet). TimoBolkart/TemplateFitting non-commercial.
- Blender 5.0 SDF grid nodes: Mesh/Points to SDF Grid, Grid to Mesh, boolean, offset, fillet, mean/median/laplacian (release notes snippet).
- Loft add-ons (Loft Curves, QuadLoft, Spline Surface, SplineWeave): GPL, mostly paid.
- Bioxel Nodes (GPL-3 current; MIT older 0.x): DICOM/NIfTI -> VDB. MedBlend: GPL per project CLAUDE.md; repo not found. Molecular Nodes GPL-3. Z-Anatomy CC BY-SA 4.0 (some parts NC). SlicerOpenAnatomy glTF export.
- PyMeshLab GPL; libigl MPL-2.0 (secondary).

#### Already in the repo (docs/bench.md, experiments/agent-bench)
survey, build(recipe), compare (held-back judges), inspect (per-slice distance), keep; layers.py (SVG per slice + 3D contours). New ideas below are on top of this.

#### Assessments  (link | licence | does | new ability | script check | effort | limits | verdict)
Effort figures are rough estimates, not measured. "[k]" = from general knowledge, not verified today.
1. Numeric test harness (CADTests) | arxiv.org/abs/2605.07807 | paper | executable checks + logged geometry as feedback | agent writes own assertions, sees numbers | the fixed gates stay the verdict; agent tests only guide | days | CAD domain, not anatomy; self-written test can target wrong thing (BlenderWorld) | ADOPT
2. Per-point signed residual + checkpoint (own design; Blender mathutils BVHTree [k], GPL runtime) | find where each outline leaves the surface | local fixes | held-back slices | days | only as good as outlines | ADOPT
3. Handle/anchor deform (DuetCrafter) | arxiv.org/html/2612.06105v1 | paper | ARAP/Laplacian from sparse constraints | free edit where evidence is | handle must cite an outline point; max displacement; held-back score; self-intersection | days | ARAP not built into Blender ops [k]; SciPy solver | ADOPT
4. VIPSS | github.com/adshhzy/VIPSS | MIT (sidebar) | surface from unoriented points | surface straight from wire cage, all series | held-back contours; component count; volume vs mask | days | dense solve scales badly [k]; single component; C++ build; lambda | TRY
5. Blender 5.0 SDF grid nodes | developer.blender.org/docs/release_notes/5.0/geometry_nodes/ (snippet) | GPL program | mesh/points->SDF, boolean, offset, fillet, filters | robust join/clean without mesh booleans | Hausdorff to input, volume change | hours-days | voxel resolution; headless use unverified | TRY
6. signed-heat-3d | github.com/nzfeng/signed-heat-3d | MIT | SDF from broken, consistently oriented input | fill holes between outlines | same as 4 | days | needs orientation; 3D curve input not documented | TRY later
7. OReX | github.com/haimsaw/OReX | none shown -> do not use code | neural field from plane contours | benchmark idea | - | - | CUDA, no licence | SKIP
8. CrossSDF / B-HRBF / Bermano 2011 | arxiv 2412.04120; stonybrook pdf | papers, no code found | contour->SDF on arbitrary planes | design reference for own RBF | held-back contours | weeks | reimplementation | SKIP now
9. ITK morphological contour interpolation | github KitwareMedical/ITKMorphologicalContourInterpolation | Apache-2.0 | interslice interpolation | alternative baseline variant | hidden-slice score | hours | parallel slices only [k for limit] | TRY
10. NeSVoR | github.com/daviddmc/NeSVoR | MIT | multi-stack slice-to-volume | joint volume | held-back series | weeks | NVIDIA GPU, fetal brain focus; image invented between slices | SKIP (other topic)
11. blender-mcp / MCP for Blender | github.com/ahujasid/blender-mcp | GPL-3 (>=2.4.0), MIT before | exec, look, scene info | idea: a look(camera,frames) tool | - | hours | socket unauthenticated, telemetry, asset/generative tools | SKIP code, copy idea of `look`
12. Blender Lab official MCP | blender.org/lab/mcp-server (403; third-party guides) | GPL [k, unverified] | exec, screenshot, API doc search | API search against bpy drift | - | hours | unverified | TRY doc-search idea only
13. bpy API lookup / skill library (SceneCraft, 3DCodeBench) | arxiv 2403.01248, 2606.01057 | papers | reuse verified functions; current-API help | fewer 4->5 API errors | unit test per function on phantom | days | executability, not accuracy | ADOPT
14. BlenderAlchemy / BlenderGym generate-verify tree | arxiv 2404.17672, 2504.01786 | papers | several candidate edits, verifier picks | best-of-N with SCRIPT as verifier | existing compare | hours | VLM verifier 0.66 vs human 0.79; optimises the judge if not held back | ADOPT with script verifier only
15. LL3M | github.com/threedle/ll3m | academic/eval licence | critic+verify agents | pattern: verify the fix was applied | diff of geometry | hours | server discontinued | SKIP
16. MeshCoder | arxiv 2508.14879 | licence unverified | point cloud->bpy | none for anatomy | - | weeks | out-of-distribution weak | SKIP
17. 3D-GPT / L3GO / procedural | arxiv 2310.12945, 2402.09052 | papers | params / step checks | step check after every op | gates | hours | invented shapes by design | SKIP (keep step check)
18. Image planes placed in patient mm (built-in [k]) | Blender empties/planes | GPL program | pictures + outlines in 3D, renders cut at any slice | agent sees surface over the image | asymmetric phantom test | hours | renders do not prove fit (CADTests) | ADOPT as view, never as judge
19. Shrinkwrap / Surface Deform / lattice template fit (built-in [k]) | Blender manual (403) | GPL program | wrap reference shape to cage | complete poorly seen parts | mark vertices far from any outline as modelled-by-AI | days | snaps to wrong wall; template prior is invention | TRY with provenance mask
20. Non-rigid ICP | github.com/rafcy/nonrigid_icp | MIT per snippet (TemplateFitting: non-commercial, avoid) | template to points | same as 19 outside Blender | same | days | licence to confirm | TRY
21. Loft add-ons (Loft Curves, QuadLoft, Spline Surface, SplineWeave) | superhivemarket.com | GPL, mostly paid | surfaces from curve sets | loft tubular parts | - | days | branching anatomy; needs ordered profiles; no purchase | SKIP (bridge-edge-loops built in)
22. QuadriFlow (Blender remesh) / Instant Meshes / AutoRemesher | github wjakob/instant-meshes | MIT / BSD-3-style / MIT (secondary) | quad retopology | tidier meshes, not accuracy | Hausdorff before/after | hours | moves surface | SKIP for accuracy
23. Bioxel Nodes | github.com/OmooLab/BioxelNodes | GPL-3 (old 0.x MIT) | DICOM->VDB in Blender | volume section view | - | days | sandbox has no originals; duplicate of our pipeline | SKIP
24. MedBlend / Molecular Nodes / Z-Anatomy / openPlan | various | GPL; GPL-3; CC BY-SA 4.0 (parts NC); n/a | importers / attribute visuals / atlas | idea: per-vertex evidence attribute (from Molecular Nodes style) | - | - | ShareAlike atlas would taint outputs | SKIP code and atlas; ADOPT per-vertex evidence attribute
25. SlicerOpenAnatomy export | discourse.slicer.org/t/.../34819 | Slicer ext | seg->glTF | nothing new | - | - | - | SKIP
26. Visual hull / shape-from-silhouette [k] | - | - | carve from projections | only for X-ray; slices are sections not silhouettes | - | - | overestimates concavities | SKIP for CT/MR
27. SVG import / grease pencil tracing [k] | built-in | GPL | 2D curves in | we already have curves in mm | - | hours | adds nothing | SKIP
28. Tool design guidance | anthropic.com/engineering/writing-tools-for-agents | article | few, meaningful tools, concise returns, eval-driven | design rule | sweep.py | hours | general | ADOPT

---

### Topic 5: tools and verification (running notes, 2026-12-27)
#### Promptable
- nnInteractive: code Apache-2.0; weights CC BY-NC-SA 4.0. github.com/MIC-DKFZ/nnInteractive
- VISTA3D (NV-Segment-CT): code Apache-2.0; weights NVIDIA Open Model License per HF card (NIM docs name other terms). Point prompts, single object. No VRAM published on card.
- MedSAM2: HF tag cc-by-sa-4.0 but "weights ... only for research and education".
- MedSAM: repo Apache-2.0; checkpoint licence not stated on page.
- SAM 2: code+checkpoints Apache-2.0. SAM 3: custom SAM License, commercial ok with restrictions, gated.
- SegVol: no licence tag on HF card. SAM-Med3D: code Apache-2.0, weights unstated. BiomedParse: research use only.
#### TotalSegmentator tasks (README master)
Apache: total,total_mr,body(_mr),vertebrae_mr,hip_implant*,vertebrae_body,vertebrae_pp(_refined), etc.
Licence needed: appendicular_bones(_mr), tissue_types(_mr), thigh_shoulder_muscles(_mr), face, heartchambers_highres; brain_aneurysm CC BY-NC.
#### Specialised
- TotalSpineSeg: code LGPL-3.0; weights licence unstated; vertebrae+discs+cord+canal.
- SPINEPS: code Apache-2.0; weights unstated; MR+CT.
- MRSegmentator: code Apache-2.0; weights unstated; 40 classes MR+CT, hips femurs spine.
- CADS: code Apache-2.0; 'open' weights CC BY-SA 4.0 (commercial ok), 'research' CC BY-NC-SA, 'reference' custom. 167 structures CT.
- MuscleMap: MIT reported (forum), weights licence unverified.
- CTSpine1K nnU-Net weights: CC BY-NC-SA.
#### X-ray
- xvr: MIT code; weights unstated. DiffDRR: MIT. DeepDRR: GPL-3.0.
- FleXray arXiv 2609.26756: 60 structures, licence to check.
- yijingru Vertebra-Landmark-Detection MIT; AASCE2019 no licence.
- PLOS One review journal.pone.0356987: biplanar/single-view accuracies.
#### Verification
- RCA Valindria 2017 arXiv 1702.03407: 81-89% tiering.
- Zenk et al arXiv 2406.03323: pairwise Dice of ensemble best failure detector.
- MICCAI 2025 'Your other left' arXiv 2508.00549: VLMs chance-level on relative position.
- MedOpenClaw/MedFlowBench arXiv 2603.24649: agent discarded good VISTA3D seg, kept wrong manual point.

#### Per item: link | does | gives agent | cost | effort | limits | verdict  (VRAM "n/p" = not published where I looked)
- SAM 2 | github.com/facebookresearch/sam2 | point/box prompts, slice propagation | proposal from box | n/p | days | natural-image training; arXiv 2612.19190: SAM-family >0.90 Dice in <=25% of tumour cases | try
- SAM 3 | github.com/cfrfree/sam3 (mirror seen), SAM License | text/concept prompts | - | n/p | days | gated, custom licence | skip
- nnInteractive | github.com/MIC-DKFZ/nnInteractive | point/box/scribble/lasso 3D | best prompt tool | n/p | days | weights NC; points weakest prompt | research comparison only
- nnInteractive Agent | arxiv.org/abs/2610.31080 | 19 MCP tools, agent prompts, never draws | design template; code Apache-2.0 | ~4 min/image, $1.29-1.46 (Claude Code) | - | 14 images; thin structures fail; Codex 0.84 / Claude 0.81 Dice; flagged-uncertain 0.68-0.72 vs 0.92-0.93 | copy design
- MedSAM2 | huggingface.co/wanglab/MedSAM2 | box on middle slice, propagates | - | n/p | days | research/education only | skip
- MedSAM | github.com/bowang-lab/MedSAM | 2D box | - | n/p | days | weights licence unstated | skip
- SAM-Med2D/3D | github.com/OpenGVLab/SAM-Med2D, github.com/uni-medical/SAM-Med3D | prompts | - | n/p | days | weights unstated | skip
- VISTA3D | huggingface.co/nvidia/NV-Segment-CT | CT auto + point clicks, single object | point refine on CT | n/p | days | CT only; licence texts differ between pages | try after legal read
- SegVol | huggingface.co/BAAI/SegVol | point/box/text CT | - | n/p | days | no licence tag | skip
- BiomedParse | huggingface.co/microsoft/BiomedParse | text | - | n/p | - | research only | skip
- VoxTell | github.com/MIC-DKFZ/VoxTell, huggingface.co/mrokuss/VoxTell | free text 3D | - | ~20 s/image (2610.31080) | - | weights CC BY-NC-SA; wording-sensitive | skip
- SAT, ScribblePrompt | arxiv 2312.17183, 2312.07381 | licences not verified | skip for now
- MONAI Label | github.com/Project-MONAI/MONAILabel | Apache-2.0 server, DeepEdit + SAM2 | - | n/p | weeks | DeepEdit needs trained model | skip (too heavy)
- TotalSegmentator extra tasks | github.com/wasserth/TotalSegmentator | vertebrae_body, vertebrae_pp(_refined), hip_implant: Apache; appendicular_bones, tissue_types, thigh muscles: licence | runtime table is an image | hours | hip_implant marked less robust | adopt open ones
- TotalSpineSeg | github.com/neuropoly/totalspineseg | vertebrae, discs, cord, canal MR | second opinion | n/p | (being added) | LGPL code; weights unstated | adopt, clear weights
- SPINEPS | github.com/Hendrik-code/spineps | 14 spine structures MR, CT | second opinion | batch configurable | (being added) | weights unstated | adopt, clear weights
- MRSegmentator | github.com/hhaentze/MRSegmentator | 40 classes MR+CT, spine, sacrum, hips, femurs, glutei | second opinion for pelvis/hips | "a lot of memory" | days | weights unstated | try
- CADS | github.com/murong-xu/CADS | 167 structures CT | second opinion CT | n/p | days | only 'open' weights (CC BY-SA) commercial | try
- MuscleMap | musclemap.github.io/MuscleMap | muscles MR/CT | - | n/p | days | licence unverified | later
- CTSpine1K nnU-Net | huggingface.co/MIC-DKFZ/nnUNet_ctspine1k | vertebrae CT | - | - | - | CC BY-NC-SA | skip
- FleXray | github.com/VictorButoi/flexray | 60 structures on radiographs, Dice 0.875 mean (paper 2609.26756) | 2D contours | n/p | days | weights CC BY-NC 4.0, research only | research comparison only
- torchxrayvision PSPNet | github.com/mlmed/torchxrayvision | 14 chest structures | - | - | - | chest only; licence not read | skip
- Vertebra-Landmark-Detection | github.com/yijingru/Vertebra-Landmark-Detection | scoliosis corners, MIT | corners on AP film | n/p | days | weights link not verified | try later
- AASCE2019_code | github.com/zzs95/AASCE2019_code | no licence | skip
- xvr | github.com/eigenvivek/xvr (arXiv 2503.16309) | CT-to-Xray registration, MIT code+weights tag | pose with check | training ~5 min, GPU n/p | week | needs same-patient volume; numbers not read | try
- DiffDRR | github.com/eigenvivek/DiffDRR | differentiable DRR, MIT | render-and-compare numbers | 25.2 ms/image RTX 2080 Ti | days | rigid | adopt for similarity scoring
- DeepDRR | github.com/arcadelab/deepdrr | realistic DRR, GPL-3.0 | - | NVIDIA | days | separate process only | skip
- ProST | not researched
- 2D-3D reconstruction | PLOS One review 10.1371/journal.pone.0356987 | single view ~1.1-1.2 mm femur/tibia fluoroscopy; 0.88 mm vs SterEOS but 2.70 mm vs CT | - | - | population prior fills unseen | skip for measured output
- surface-distance | github.com/google-deepmind/surface-distance | Apache; ASD, HD, surface Dice | per-patch numbers | CPU | hours | - | adopt
- RCA | arxiv.org/abs/1702.03407 | quality w/o ground truth, 81-89% tiering | - | - | weeks | needs labelled refs | skip now
- Ensemble disagreement | arxiv.org/abs/2406.03323 | pairwise Dice best failure detector (same-model ensembles) | uncertainty map | N x inference | days | shared errors invisible | adopt
- VLM left/right | arxiv.org/abs/2508.00549 | chance level off standard view | constraint | - | - | - | rule
- MedOpenClaw/MedFlowBench | arxiv.org/abs/2603.24649 | agent failure modes: intent drift, weak spatial grounding, state misbinding, not verifying outputs; 3/10 registration runs completed sequence | constraints | - | - | - | read
- VILA-M3 | arxiv.org/abs/2411.12915 | VLM calls VISTA3D; 2D input | - | - | - | licence not checked | skip
- MedRAX | licence not verified; 2D CXR ReAct agent | skip
