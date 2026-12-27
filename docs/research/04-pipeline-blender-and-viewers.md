# Pipeline engineering: ingestion, meshing, Blender, viewers

Scope: how a study gets from an uploaded file to a verified 3D scene in a browser on one home server, and which component should own each step.

Research date: 2026-12-26

Conventions. Version numbers come from PyPI [1], npm [2] or GitHub release pages read on the research date, unless another source is cited. "(unverified)" marks claims not confirmed from a primary source in this session. "Design target" marks numbers that are proposals of this document, not measurements.

## Key findings

- **The voxel label map, not the mesh, should be the canonical result.** Meshes, GLB, USDZ, STL and Blender scenes are derived, disposable products. Volumes and measurements should be computed from the label map.
- **VTK's `vtkSurfaceNets3D` fits multi-organ label maps best.** It extracts all labels in one pass, and neighbouring organs share the same boundary points and cells [3]. On a TotalSegmentator torso (93 labels) it produced 2.87 million triangles in about 0.12 s with 16 threads on an i9 laptop [4].
- **Smoothness and gap-free neighbours conflict.** 3D Slicer's documentation says users must choose between a smooth surface and no gaps or overlap, and that having both is impossible [5]. SurfaceNets reduces the problem but does not remove smoothing error.
- **NiiVue 1.0 changes the viewer decision.** It provides slices, 3D render, label-map region names, and a double-click on the 3D render that moves the crosshair to that surface point [6][7]. This is most of the project's "linked views" feature without custom code. It is still a release candidate (1.0.0-rc.355 on npm).
- **The old NiiVue repository will be archived on 15 January 2027.** Development moved to `niivue/mono` [8]. New work should not start on 0.x.
- **WebGL2 should remain the baseline renderer.** WebGPU is on by default in iOS 26+ and current Android Chrome, but only partly in desktop Safari and Firefox [9]. NiiVue reports WebGPU about 4× slower with anti-aliasing on in Safari and on iOS [10].
- **Blender adds presentation quality, not accuracy.** It is worth keeping for stills, turntables, guided-tour video and ray-traced volume images. It should not be in the path that produces the measured geometry or the default interactive GLB.
- **Subsurface scattering does not survive glTF export.** `KHR_materials_subsurface` is still an initial draft [11], so Blender's organ shading must be approximated or baked for the web.
- **The Blender MCP server runs LLM-written Python without guards**, according to Blender's own page [12]. It suits authoring templates, not unattended production jobs.
- **A 3D head render is identifying data.** Commercial face recognition matched CT face reconstructions to photographs at 78% and MRI at 97–98%; after defacing this fell to 5% and 8% [13].
- **Some convenient components carry licence or privacy conditions.** TotalSegmentator's `face` task needs a separate licence, and the tool sends usage statistics unless disabled [14]. `bpy`, `pymeshlab`, `pymeshfix` and `pylibjpeg-libjpeg` are GPL-family.
- **Evidence for 3D models in patient education is favourable but thin.** Trials are small and often single-centre. None of the trials reviewed here tested a self-service web viewer used without a clinician.

## 1. Input formats and ingestion

### 1.1 What to accept

| Tier | Formats | Treatment |
|---|---|---|
| A: volumetric with geometry | DICOM CT/MR (classic and enhanced), NIfTI-1/2, NRRD, MHA/MHD, MINC, Analyze, PAR/REC | Full 3D pipeline |
| A: existing annotations | DICOM-SEG, RTSTRUCT, seg.nrrd, Encapsulated STL/OBJ | Import as labels or meshes and skip segmentation |
| B: 2D with some geometry | CR/DX X-ray, Secondary Capture | 2D view only; never presented as a measured 3D reconstruction |
| C: no reliable geometry | JPEG, PNG, PDF, video, TIFF stacks without spacing | Display only; ask the user for spacing before any 3D use |
| D: rejected | Vendor raw or k-space data | Explain and ask for a DICOM export |

SimpleITK reads NIfTI, NRRD, MetaImage, MINC, TIFF, JPEG and PNG, plus DICOM through GDCM [15]. NiBabel adds PAR/REC and Analyze [16]. Analyze files are known for ambiguous left/right orientation (unverified here), so the user must confirm it.

Patient CDs need specific handling. A DICOM file-set contains exactly one index file named `DICOMDIR` [17]. The disc usually also carries a bundled viewer and autorun files. The importer should:

1. Accept a folder, ZIP or ISO, with limits on size, file count and compression ratio.
2. Ignore executables and never run anything from the disc.
3. Find DICOM files by content, not by extension, and use `DICOMDIR` only as a hint.

The last point is a security matter. pydicom 3.0.2 fixed CVE-2026-32711, in which a crafted `DICOMDIR` could reference files outside the file-set root [18]. **pydicom ≥ 3.0.2 is a hard requirement.**

### 1.2 Libraries

| Library | Role | Licence | Current version | Note |
|---|---|---|---|---|
| pydicom | Parse, edit, decode | MIT | 3.0.2 (2026-03) | Needs plugins for most compressed data [19] |
| pylibjpeg-openjpeg | JPEG 2000 and HTJ2K | MIT | 2.6.0 (2026-09) | Only listed pydicom plugin that decodes HTJ2K [19] |
| python-gdcm | JPEG, JPEG-LS, JPEG 2000, RLE | Apache-2.0 tag on PyPI | 3.2.6 (2026-05) | No HTJ2K; max 16 bits stored [19] |
| pyjpegls | JPEG-LS | MIT | 1.5.1 (2024-10) | |
| pylibjpeg-libjpeg | JPEG family | **GPLv3** | 2.5.0 (2026-10) | Avoid; GDCM covers this |
| dcm2niix | DICOM → NIfTI | BSD, with MIT and public-domain parts [20] | 1.0.20261029 | JPEG-LS and JPEG 2000 are build options [20] |
| SimpleITK | General I/O, resampling | Apache-2.0 | 2.6.0 (2026-12) | |
| nibabel | Neuroimaging I/O, affines | MIT | 5.5.0 (2026-11) | |
| highdicom | Read/write SEG, SR, parametric maps | MIT | 0.29.1 (2026-12) | Supports the LABELMAP type [21]; 0.29.0 added MONAI conversion [22] |
| dicom2nifti | DICOM → NIfTI | MIT | 2.6.2 (2025-06) | Slower release pace; optional second check |
| rt-utils | RTSTRUCT | MIT | 2.5.0 (2026-11) | |
| MONAI / TorchIO | Model transforms | Apache-2.0 | 1.6.2 / 1.2.1 | Use in inference, not for ingestion |
| DCMTK | Command-line tools, networking | BSD-style (unverified) | 3.7.1 (2026-10) | Useful for validation |
| dcmjs | DICOM in JavaScript | MIT | 1.1.1 (2026-12) | Used by OHIF |

HTJ2K support in dcm2niix was not documented in the files read. The safe order is to **decode with pydicom to uncompressed DICOM first, then convert**.

### 1.3 Series selection and geometry

A CT or MR study commonly holds several series: localizers, thick and thin reconstructions, reformats, projections, screenshots and dose reports. Known pitfalls:

- **Localizers.** They are often three orthogonal planes, which cannot form one volume. dcm2niix can skip them with `-i y` [23].
- **Uneven slice spacing.** Head CT is often dense near the skull base and sparse near the vertex; dcm2niix writes a resampled `_Eq` output [23]. Slicer warns that it cannot reliably tell intentionally skipped slices from lost files [24].
- **Gantry tilt.** It causes a skew that a NIfTI qform cannot store, so dcm2niix resamples and marks the output `_Tilt` [23].
- **Wrong geometry tag.** Position must come from Image Position (Patient), not Slice Thickness [24].
- **Multi-echo, phase and 4D data.** These must be split, not stacked.
- **Orientation.** DICOM is LPS: x increases to the patient's left, y to the posterior, z to the head [25]. NIfTI tools use RAS. A sign error produces a mirrored patient, which is the most dangerous silent failure in this pipeline.

MONAI Deploy's series selector shows the usual robust pattern: declarative rules over Modality, ImageType, orientation, slice thickness and description, with an option to sort by instance count [26]. Recommended procedure:

1. Group by Series Instance UID. Split further by orientation, echo time, image type, temporal position and frame of reference.
2. Reject localizers, Secondary Capture, projections and very short stacks.
3. Sort by projecting Image Position onto the slice normal. Test spacing uniformity and tilt.
4. Score the rest: ORIGINAL\PRIMARY, thin contiguous slices, coverage, and reconstruction kernel. In a phantom study, soft kernels appeared advantageous for segmentation, while bone kernels were prone to artefacts [27].
5. Show the winner with thumbnails and the reason, and let the user override it.
6. Convert with two independent readers and compare the affines. Disagreement blocks the job.

An LLM may help read free-text series descriptions, but it should not be the deciding component.

### 1.4 Mini-PACS or plain storage?

Orthanc is current at 1.13.1 (2026-11-17) [28]. It was released under GPLv3+, with parts under AGPLv3+ [29]. Official plugins include DICOMweb, OHIF, VolView, Stone, PostgreSQL, neuroimaging and STL [30]. The STL plugin can wrap STL files as DICOM and generate meshes from RTSTRUCT or NIfTI [31].

| | Orthanc | Plain content-addressed store |
|---|---|---|
| Receives from scanners or PACS (C-STORE, STOW) | Yes | No |
| QIDO/WADO for OHIF | Yes, by plugin | Static DICOMweb files or DICOM JSON [32][33] |
| Extra service, database and copy of patient data | Yes | No |
| Needed when users upload a ZIP | No | No |

**Decision:** begin with a plain store. Add Orthanc as an optional gateway when someone needs DICOM networking or OHIF at scale. Keep it a separate process.

## 2. De-identification

DICOM PS3.15 Annex E defines the Basic Application Level Confidentiality Profile plus options such as Clean Pixel Data and Clean Recognizable Visual Features [34]. The standard states that using the profile does not guarantee removal of all identifying information and is only part of a process [35]. The visual-features option explicitly covers 3D renderings of the head [36].

| Tool | What it does | Licence | Maintained | Note |
|---|---|---|---|---|
| dicom-anonymizer | Tag rules from the standard | BSD | 2.1.0 (2026-09) | Defaults follow the 2023e tables [37] |
| deid (pydicom) | Recipe-based tags, known pixel regions | MIT | 0.4.13 (2026-10) | Describes itself as "best effort"; no OCR [38] |
| Orthanc anonymisation | Tags on stored studies | GPLv3+ | Yes | Default tables are 2023b [39] |
| RSNA CTP | Java pipeline, tags and pixels | (unverified) | Last commit seen 2025-10 [40] | Heavy for this project |
| Presidio image redactor | OCR redaction of burned-in text | MIT | 0.0.62 (2026-10) | Labelled beta, not production ready; pixels only [41] |
| TotalSegmentator `face`, `face_mr` | Face region mask | **Separate licence**; free for non-commercial use [14] | Yes | Best CT fit found |
| pydeface | MRI defacing | MIT | 2.1.0 (2026-05) | Depends on FSL [42]; check FSL's own terms |
| quickshear | Plane cut using a brain mask | BSD | 1.2.0 (2023-05) | Simple; needs a brain mask [43] |

In the MIDI-B benchmark, ten teams scored 97.91–99.93% of required actions correct on data with synthetic identifiers [44]. Good tools are close to complete but not complete, so burned-in text needs human review before anything leaves the server.

**The head-render problem.** In a 2019 study, face recognition ranked the correct MRI first for 70 of 84 volunteers [45]. A 2025 study found that defacing head CT with TotalSegmentator reduced re-identification to near chance [46]. This project produces exactly the kind of image that makes the attack possible. Recommended policy:

- Segment on the original data locally. Defacing first would damage facial bone, sinuses and skin.
- Treat any scene containing facial skin as identifiable, whatever its metadata says.
- Hide skin by default for head studies. Block it, and any raw volume that could be re-rendered, from share links and cloud LLM calls.
- Send cloud LLMs structured facts (structure names, volumes, quality flags) by default. Images require explicit opt-in per study.
- Keep originals in an encrypted area separate from derived files.

## 3. Segmentation mask to mesh

### 3.1 Extraction

| Library | What it does | Licence | Current version | Note |
|---|---|---|---|---|
| VTK `vtkSurfaceNets3D` | Multi-label surface with shared boundaries, constrained smoothing | BSD | 9.7.3 (2026-12) | **Chosen** |
| VTK `vtkDiscreteFlyingEdges3D` | Per-label surface | BSD | 9.7.3 | Can leave gaps between regions [3] |
| PyVista | Python layer over VTK | MIT | 0.49.3 (2026-11) | Convenience |
| scikit-image, PyMCubes | Single-surface marching cubes | BSD | 0.26.0 / 0.1.6 | Adequate for one label or for tests |
| zmesh | Multi-label marching cubes | LGPL-3.0+ | 1.15.0 (2026-08) | Alternative for many labels |
| nii2mesh / niimath | NIfTI → mesh in C and WebAssembly | (unverified) | niimath 2026-10 | nii2mesh itself recommends niimath to users [47] |
| OpenVDB | Level-set operations | Apache-2.0 | 14.0.0 (2026-10) | Useful for volumes, not for label interfaces |
| CGAL, libigl | Remeshing, geometry processing | GPL/commercial (unverified); MPL-2.0 | 6.2.1; 2.6.3 | Not needed initially |

3D Slicer already offers `vtkSurfaceNets3D` as a conversion method, with windowed-sinc smoothing applied afterwards by default [48]. That gives a mature reference to compare against. VTK 9.7 also adds `vtkSurfaceNetsAtlas`, which extracts single regions or shared patches without re-running the extraction [49].

Two caveats from the VTK documentation: some neighbourhoods remain non-manifold, and the smoothed result can change slightly when a different set of labels is extracted [3]. The label set must therefore be recorded with each mesh.

### 3.2 Smoothing, decimation, repair

- **Smoothing.** Plain Laplacian and Gaussian smoothing shrink objects; Slicer warns of this for its Gaussian option [5]. Use SurfaceNets' constrained smoothing, which limits how far points may move [3]. The windowed-sinc filter is the alternative, and VTK warns against running it with too few iterations [50]. Taubin smoothing is a similar option designed to limit shrinkage (not checked here).
- **Limit in millimetres.** Tie the displacement limit to voxel size. Suggested starting point: half the smallest voxel edge (design target).
- **Decimation.** `meshopt_simplify` accepts a target error and returns the achieved error, which can be converted to object units [51]. Decimate to an error limit, not a triangle count. Store the achieved error in millimetres.
- **Shared boundaries.** Decimating organs separately reopens gaps. Either decimate the joined surface before splitting it, or lock the interface vertices. This needs a hands-on test.
- **Small islands and holes.** Clean them in voxel space before meshing and record what was removed. Silent hole filling can hide real defects such as fractures.
- **Print output.** 3MF requires every triangle edge to be shared by exactly two triangles, and defaults to millimetres [52]. Use `manifold3d` (Apache-2.0, 4.0.0) to check and build solids [53]. Avoid `pymeshfix` in the core because of its copyleft licence [54].

Published error gives useful scale. One phantom study of medical 3D printing calculated total deviations of 0.009 ± 0.227 mm for its best configuration and 0.349 ± 0.800 mm for its worst, including printing [27]. These figures come from a phantom, not from AI-segmented soft tissue.

### 3.3 Verification

Every mesh should pass automatic checks before release:

1. Re-voxelise the mesh. Report Dice, volume difference and 95th-percentile surface distance against the label map.
2. Confirm that the mesh bounding box and centroid agree with the label map in patient coordinates.
3. Draw the mesh contour on the source slices. This is also the picture a clinician needs.
4. Check laterality: structures named "left" must have centroids on the patient's left.

These checks measure meshing error only. They say nothing about whether the segmentation is right.

### 3.4 Coordinates and units

Store meshes in **DICOM LPS, millimetres**. glTF is right-handed, uses metres, has +Y up, the front facing +Z and the left side facing +X [55]. The conversion is therefore a pure rotation and scale: (x, y, z) → (x, z, −y) / 1000. No mirroring is involved, so any negative determinant in the chain is a bug.

In Blender, use LPS divided by 1000 with Z up. The exporter's +Y-up conversion then gives the same glTF result. Keep the original transform and Frame of Reference UID in the metadata.

### 3.5 Size budgets

The torso example above has about 1.4 million points and 2.9 million triangles [4]. With float positions and normals and 32-bit indices, that is roughly 68 MB uncompressed (calculated here). It is too large as a first load on a phone.

| Client | Visible triangles | First GLB download |
|---|---|---|
| Mid-range phone | ≤ 400,000 | ≤ 8 MB |
| Tablet or laptop | ≤ 1,500,000 | ≤ 25 MB |
| Quest 3 headset | Meta suggests 1.3–1.8 million [56] | – |

The phone and laptop rows are design targets to be tested. The structure: one coarse whole-body GLB, then finer GLBs per body system loaded on demand. Each organ stays a separate named node, which also means 100+ draw calls; this is acceptable on phones only if hidden organs are not drawn.

## 4. Blender as the scene builder

### 4.1 Version and execution

Blender 5.2 LTS (2026-07-14) is supported until July 2028; 5.3 is the current stable release [57]. **Stay on 5.2 LTS.** OptiX needs driver 575 or newer [58], which the server's 620.x driver satisfies.

`bpy` is on PyPI for 5.2.6, requires Python 3.13 and is GPL-3.0. Running the `blender` binary as a subprocess is the better choice:

- The `bpy` module cannot use some command-line settings, writes no crash log, and may conflict with other GPU users in the same process [59].
- The binary offers `--background`, `--factory-startup`, `--offline-mode` and `--python-exit-code`, so failures are visible to the job runner [60].
- A subprocess keeps GPL code apart from the application. Blender's manual states that the GPL covers the application, not the artwork made with it [61]. Scripts that import `bpy` should be assumed to need a GPL-compatible licence. This is not legal advice.

The Python API changes between releases. In 5.2, for example, access to Geometry Nodes modifier properties changed [62]. Templates must pin the exact Blender version.

### 4.2 What Blender can do here

| Capability | Status | Use |
|---|---|---|
| Import STL, PLY, OBJ, glTF, USD, OpenVDB | Supported | Use PLY or GLB; STL loses names and shared vertices |
| Volume grids and signed distance fields in Geometry Nodes | Since 5.0 [63] | Non-destructive cutaways. Do not alter organ shape |
| Volume rendering of raw CT in Cycles | 5.0 made an unbiased null-scattering method the default; the older method remains as "Biased" [64] | Cinematic-style stills. Test both for speed |
| Subsurface scattering, translucent organs | Supported | Stills and video only |
| Clipping, exploded views, turntables, text labels | Supported | Scripted templates |
| Baked ambient occlusion | glTF can carry an occlusion map [65] | Improves depth perception on the web |
| glTF export | Draco, `EXT_meshopt_compression` and `KHR_meshopt_compression` (new in 5.2) [66]; custom properties go to `extras` [65] | Optional GLB path |
| USDZ export | By using the `.usdz` extension [67] | Apple AR Quick Look |

**Memory.** A 512 × 512 × 600 volume needs about 315 MB at 16 bits and 629 MB at 32 bits per voxel (calculated, before overhead). Data size alone should not exhaust 8 GB, but the renderer's acceleration structures and other GPU jobs may. The Blender manual says volume objects are still rendered as dense volumes [68], while the 5.0 notes describe NanoVDB use for simulations [64]. Actual use must be measured. If GPU memory fills, Cycles tries system memory at a speed cost [58].

**Cycles or EEVEE.** Use Cycles with OptiX for final stills and short clips. Use EEVEE for previews and longer turntables. No published timing for a comparable scene on an RTX 3060 Ti was found.

**Bioxel Nodes.** Version 2.0.4 (2026-07-10) supports Blender 5.0 and newer, on Linux too, under GPL-3.0-or-later. Version 2.0.2 moved import into a background command-line worker [69]. It is a good reference for CT shading. It is also a 174 MB add-on with a single listed author and a recent incompatible rewrite, so production templates should load OpenVDB files directly.

### 4.3 The Blender MCP server and LLM control

The official server (v1.0.3, 2026-09-11) consists of a Blender add-on and a separate process linked by a TCP socket [70]. It needs Blender 5.1 or newer [71]. It exposes 26 tools: Python execution (interactive and background), scene and file summaries, documentation search, screenshots, and render-to-path [72].

It has no medical functions and no restricted command set. Blender's page warns that LLM-generated code runs without guards against data removal or transmission [12]. (The page blocked direct reading; the wording was taken from search-engine extracts.)

Recommended split:

- **Production:** versioned templates with a validated JSON job description (structures, colours, camera, cut plane, frame count). The LLM fills in the JSON and never writes Python. The same input then gives the same scene.
- **Authoring:** a developer uses the MCP server with synthetic or public data to design templates, which are reviewed and committed.
- **Isolation in both cases:** unprivileged user, no network, read-only input, one writable output folder, time and memory limits.

### 4.4 Verdict: what Blender adds and costs

| Compared with direct mesh → GLB | Gains | Costs |
|---|---|---|
| Interactive web model | Baked occlusion, nicer materials | Extra conversion that can rename, re-scale or triangulate; slower; harder to verify |
| Stills and video | Large gain: lighting, depth, translucency, labels, camera moves | GPU time that competes with segmentation |
| Raw CT images | Path-traced quality | NiiVue 1.0 now offers progressive path tracing in the browser [73], so the advantage is smaller than a year ago |
| 3D printing | None needed | – |
| Maintenance | Large community, scriptable | Three releases a year, API changes, GPL |

**Blender is a renderer and publishing tool, not a reconstruction engine.** The product should still work, with full measurements and linked views, when Blender is switched off. If Blender does write a GLB, the vertices must be compared with the approved mesh and rejected if they moved.

There is a clinical argument for good rendering. In a crossover study, surgeons answered anatomy questions more correctly and faster with cinematic rendering than with conventional CT [74]. That study did not test patients or Blender.

## 5. Export and interchange formats

| Format | Use | Note |
|---|---|---|
| GLB (glTF 2.0) | Web and Android | Default delivery format |
| USDZ | iPhone, iPad, Vision Pro | Apple still recommends USDZ as its asset format [75] |
| 3MF | 3D printing | Preferred over STL because it has units and manifold rules [52] |
| STL, OBJ, PLY | Legacy exchange | STL has no units or names; state millimetres in the file name |
| VTP | Internal mesh store | Keeps arrays such as boundary labels |
| OpenVDB / NanoVDB | Volumes for Blender | Derived from NIfTI |
| DICOM-SEG | Return to clinical systems | Prefer LABELMAP, which highdicom notes can be smaller; segments cannot overlap [21]. Offer BINARY for older viewers |
| Encapsulated STL/OBJ/MTL | Store models in a PACS | Standard storage classes exist [76][77] |
| FHIR ImagingStudy | Link to health records | Describes the DICOM study and how to retrieve it [78]; defer |

**Compression.** Prefer meshopt over Draco for the default GLB: Blender 5.2, three.js [79] and gltfpack all support it, and output can be compressed again with gzip [80]. By default gltfpack merges meshes and removes nodes, which would destroy organ picking. It must be run with `-kn -km -ke` to keep names, materials and extras [80].

`KHR_draco_mesh_compression`, `KHR_texture_basisu`, `KHR_node_visibility` and `KHR_node_selectability` are ratified [11]. The last two could later describe hidden or clickable organs in a standard way.

**Canonical internal representation:**

1. Original files, unchanged and addressed by hash.
2. Volume as NIfTI, with a JSON sidecar for DICOM geometry and identifiers.
3. Integer label map as NIfTI on the same grid, with a table mapping label → structure code, name, colour, model and confidence.
4. Approved mesh per study as VTP in LPS millimetres.
5. Everything else is a rebuildable export.

## 6. Web and mobile viewers

### 6.1 Options

| Library | Strength | Licence | Current version | Fit |
|---|---|---|---|---|
| NiiVue | Slices, volume, meshes and label maps in one component; phones supported [8] | BSD-2-Clause | 0.69.0; 1.0.0-rc.355 [2] | **Slice and linked view** |
| three.js | Full control of GLB scene, picking, animation | MIT | 0.188.0 (2026-12) | **3D model view** |
| react-three-fiber | React layer for three.js | MIT | 9.8.2; v10 beta is WebGPU-first [81] | Use v9 |
| Babylon.js | Complete engine, meshopt support | Apache-2.0 | 9.40.0 | Valid alternative; no medical advantage |
| `<model-viewer>` | GLB display and AR launch in one tag | Apache-2.0 | 4.4.0 (2026-10) | Share pages and AR button |
| Cornerstone3D | DICOM slices, MPR, segmentation, tools | MIT | 5.29.8; 6.0 beta | Fallback slice engine |
| OHIF | Complete radiology viewer | MIT | 3.14.0 (2026-12) | Optional expert viewer |
| VolView | Drag-and-drop DICOM, cinematic rendering | Apache-2.0 (unverified) | 4.6.0 (2026-12) | Independent check; includes HTJ2K [82] |
| vtk.js | Scientific rendering, base for others | BSD-3-Clause | 38.3.7 | Used indirectly |
| trame | Python apps with local or remote rendering [83] | Apache-2.0 | 4.0.0 | Internal QA tools |
| itk-wasm | ITK processing in the browser | Apache-2.0 | 1.0.0-b.201 | Not needed first |
| Gaussian splats (Spark) | Fast display of pre-rendered appearance | MIT | 2.5.0 (2026-12) | Research only |

The brief mentions Cornerstone3D 2.x/3.x; the current stable line is **5.x**, and OHIF 3.14 uses it [84].

**WebGPU.** three.js offers `WebGPURenderer` with automatic WebGL2 fallback [85]. NiiVue defaults to WebGL2 and makes WebGPU optional [10]. A WebGL2 baseline avoids maintaining two material systems.

**AR and headsets.** At WWDC26 Apple extended the HTML `<model>` element from visionOS to iOS, iPadOS and macOS [75]. `<model-viewer>` can launch WebXR, Android Scene Viewer or iOS Quick Look, and can create a USDZ on the fly [86]. AR is a cheap extra for patients but should wait until the core viewer works. AR at true scale also needs the metre conversion to be correct.

**Splats.** Layered Gaussian splatting has been shown for path-traced CT, with interactive rates and selectable layers [87]. The authors describe the result as an efficient but static representation. It has no surface to measure and should not replace meshes.

**Pixel streaming.** Unreal's system streams video from an application running on a server [88]. Each viewer would hold GPU resources that segmentation needs. Rejected for one 8 GB card.

### 6.2 Linked views with the least custom work

The core feature is: click a structure in 3D and see it outlined on the source slices, and the reverse.

| Combination | Ready-made | Custom work |
|---|---|---|
| **NiiVue 1.0 alone** | Double-click on the render moves the crosshair to the surface [6]; label maps report the region name [7]; label outlines; clip planes; cinematic mode [73] | Structure list, styling |
| **NiiVue + three.js** | The above for slices | Two-way crosshair bridge using `setCrosshairPos(mm)` and `locationChange` [73][89], both in millimetres |
| Cornerstone3D + three.js | Segmentation as label map, contour or surface [90]; mature DICOM tools | Viewport setup, loaders, bridge, UI |
| OHIF | Full UI; `jumpToSegmentCenter` and segment highlighting [91]; surfaces listed for 3D views [92] | DICOMweb or DICOM JSON data; an extension for 3D picking (none was found documented); too complex for patients |

**Choice: NiiVue 1.x for slices plus three.js for the GLB scene.** The bridge is small because both sides use patient millimetres; it converts RAS ↔ LPS and scales to glTF metres. The clicked organ is known from the GLB node's `extras`, which three.js copies to `userData` [79].

The first prototype should use NiiVue alone. It can read GLB only through a separate loader that converts to MZ3 [93], so it will not show Blender-quality materials. That is acceptable for testing accuracy.

**Risk.** NiiVue 1.0 has no stable release yet. Pin one exact version and keep the bridge behind a small interface, so Cornerstone3D 5.x can replace it. Cornerstone also publishes a NIfTI volume loader at the same version.

### 6.3 Phone performance

- Serve a preview volume of at most 256³ voxels at 8 bits (about 17 MB before compression). Load full-resolution data only on request. A full 512 × 512 × 600 16-bit volume is about 315 MB.
- Load the mesh view first and the slices second.
- Avoid many overlapping transparent organs. Use one highlighted organ with others hidden, or shown as faint outlines.
- Cap the pixel ratio and render only when something changes.
- Test on a real mid-range Android phone. OHIF 3.13 needed a Cornerstone update specifically for mobile volume rendering [94], which shows this area is still fragile.

## 7. Presentation for two audiences

### 7.1 Evidence

| Study | Design | Result |
|---|---|---|
| Khan 2025 [95] | Cluster randomised, one centre, 51 patients, modular printed colorectal model | Shared decision score 89.5 vs 80.5 (P = .01); larger anxiety reduction (P = .04) |
| Grab 2023 [96] | 99 cardiac surgery patients; paper vs printed vs VR | Anxiety fell significantly with VR (5.00 → 4.32); knowledge rose in all groups; both 3D methods rated above paper |
| CHD models 2025 [97] | 57 parents of children with heart defects, randomised; paper vs paper plus printed model | Anxiety fell in both groups (−0.9 vs −1.1) and understanding rose about equally (to 92.3% vs 89.4%) |
| Wehrkamp 2025 [98] | Systematic review, 16 studies, 1,067 patients, headsets | Generally positive; most consistent for VR; heterogeneous studies |

Several cautions apply. In the heart-defect trial, paper education did about as well as the model on understanding. The models were used as part of clinical education, not alone at home. Khan's "modular" model does not appear to be patient-specific, so a generic model may give much of the benefit. In one VR liver case report, knowledge and anxiety scores rose together [99].

Independent viewing has its own effects. In a multisite survey, most respondents preferred to receive results through the portal. Increased worry was reported by 16.5% of those with abnormal results against 5.0% with normal results [100].

### 7.2 Language

AHRQ's toolkit advises plain, non-medical words, defining necessary terms, and simple pictures and models that show only important concepts without overly detailed anatomy [101]. A 117-organ model opened with everything visible does the opposite.

Rules for patient text:

- Describe location and function. Do not state or imply a diagnosis.
- Show "not assessed" clearly. An organ that was not segmented must not look absent.
- Do not colour an organ red or call it "abnormal" because of a volume threshold.
- Tell the user that the model is computer-generated and can contain errors.
- End with questions to ask a clinician, in line with the teach-back approach [101].
- Use reviewed template text per structure. An LLM may adapt reading level and language, but may not add findings.

### 7.3 Two modes

| | Clinician mode | Patient mode |
|---|---|---|
| Opening view | Slices and 3D side by side | One 3D body region, few organs |
| Navigation | Structure tree, MPR, window/level | Guided tour with 4–6 steps, search by common name |
| Numbers | Volume, HU statistics, distance; method and uncertainty | Hidden by default; everyday comparisons if shown |
| Slices | Outlines, opacity control, "show source" | "Where this came from" button with one outlined slice |
| Quality | Per-structure confidence, meshing error, warnings | One plain sentence about reliability |
| Comparison | Prior study | Reference anatomy, labelled as a generic example and not as "normal" |
| Export | DICOM-SEG, 3MF, CSV, provenance | Picture, short video, printable summary |

A mode is a presentation choice, not a permission. A patient should be able to open the clinician view of their own data.

### 7.4 Colour, accessibility, terminology

- **Base colours.** 3D Slicer's generic anatomy table gives a familiar scheme, with bone in cream, arteries in red and veins in blue [102]. TotalSegmentator's mapping file provides an RGB colour and SNOMED CT code per class [103].
- **Colour-blind safety.** Red artery and green gallbladder or bile duct are a poor pair. WCAG requires that colour is not the only way to convey information [104], so add labels, outlines and isolate-on-select.
- **Control.** Every drag action needs a single-pointer alternative [105]: rotate buttons, preset views and next/previous step. The structure list must work with keyboard and screen reader.
- **Codes.** Store SNOMED CT codes, because DICOM-SEG and the TotalSegmentator mapping use them. SNOMED International makes no charge in member countries; other countries need a licence and may be charged or exempted [106]. RadLex requires accepting its own licence [107]. FMA and TA2 can be optional cross-references; their terms were not checked.
- **Names.** Keep a project-owned table: code, clinical name, patient-friendly name, short description, translations.

## 8. Backend building blocks

### 8.1 Queue

| Option | Extra services | Licence | Assessment |
|---|---|---|---|
| **Procrastinate 3.12.0** | PostgreSQL only | MIT | Locks, retries, periodic tasks [108]; heartbeat detection of stalled jobs [109]. The project is seeking maintainers [108] |
| PgQueuer 2.5.0 | PostgreSQL only | MIT | Close alternative |
| Celery 5.7.0 | Broker | BSD-3-Clause | Proven, more parts |
| RQ 3.1.0, Dramatiq 2.2.1, arq 0.28.0 | Redis or other broker | BSD / LGPL / MIT | Simple; state is split from the database |
| Prefect 3.9.9 | Server | Apache-2.0 | Good UI, more than needed |
| Temporal (SDK 1.38.0) | Temporal service | MIT (SDK) | Strong recovery, too heavy for one server |

A single database for studies, jobs and audit records is easier to back up and reason about.

### 8.2 Pipeline and GPU sharing

Split the work into small idempotent steps: ingest → de-identify → select series → convert → segment → clean → mesh → verify → export → render. Each step reads and writes files named by content hash. If the output for the same input, tool and parameters exists, the step is skipped. That gives resumability without a workflow engine.

For the GPU:

- Use one `gpu` queue with concurrency 1. Segmentation has priority over rendering.
- Run each GPU task as a subprocess so memory is released on exit.
- Check free memory before starting. The queue cannot control other containers, so a crowded GPU must cause a delay and retry, not a failure.
- On out-of-memory errors, retry with a declared lower-quality setting. TotalSegmentator's `--fast` uses 3 mm instead of 1.5 mm models, and `--roi_subset` limits classes [14]. The result must be labelled as lower resolution.

### 8.3 API, storage, provenance

- **API:** FastAPI 0.168.5 (MIT), with server-sent events for progress.
- **Storage:** a local filesystem with hashed paths, plus PostgreSQL for metadata. S3-compatible storage adds nothing on one machine.
- **Provenance record per artefact:** input hashes, tool and version, model name and weight hash, parameters, environment lock hash, GPU and driver, start and end time, output hash, and check results.
- **LLM calls:** log provider, model, prompt version, exact payload sent, and response. This is needed to show what patient data left the server.
- **Audit log:** append-only table of views, exports, shares and deletions.
- **Reproducibility:** pin versions and hashes. GPU inference can vary slightly between runs, so compare against tolerances and not bit equality.
- **Telemetry:** set TotalSegmentator's `send_usage_stats` to `false` [14].

### 8.4 Containers

Proxmox states that nesting application containers inside a QEMU VM remains a recommended practice when maximum isolation or live migration is required; its own OCI container support is a technology preview [110]. A VM with GPU passthrough would take the only GPU away from the other containers, so it does not fit here.

Docker with NVIDIA support inside an unprivileged LXC has a history of failures; users reported breakage after moving to Proxmox VE 9 [111]. NVIDIA Container Toolkit 1.20.3 fixed a start failure for containers in user namespaces using CDI [112], which may help but was not tested.

**Choice:** run services natively in the existing Debian LXC with systemd and locked Python environments. Publish a Docker Compose setup for other users who install on an ordinary Linux host.

## Recommended stack

| Layer | Choice | Why | Fallback |
|---|---|---|---|
| DICOM parsing | pydicom ≥ 3.0.2 + pylibjpeg-openjpeg + python-gdcm | Covers the common compressed syntaxes, including HTJ2K, without the GPL plugin | DCMTK |
| Conversion | dcm2niix, cross-checked with SimpleITK | Handles tilt and uneven spacing; the second reader catches geometry errors | highdicom volumes |
| De-identification | dicom-anonymizer + Presidio + human review | Standard tag tables plus OCR | Orthanc + deid recipes |
| Defacing | TotalSegmentator `face` / `face_mr` | Tested on head CT renderings | quickshear (MRI) |
| Study store | Hashed files + PostgreSQL | Fewest services | Orthanc 1.13.x |
| Canonical result | NIfTI label map + JSON | Verifiable against source voxels | DICOM-SEG LABELMAP |
| Meshing | VTK `vtkSurfaceNets3D` | Shared organ boundaries in one pass | Flying Edges + windowed sinc |
| Decimation, GLB | meshoptimizer / gltfpack with names kept | Reports its error; good web compression | fast-simplification + glTF Transform |
| Print check | manifold3d → 3MF | Explicit solids and units | trimesh + STL |
| Rendering | Blender 5.2 LTS as a subprocess with fixed templates | Best stills and video; supported to 2028 | VTK/PyVista offscreen |
| Slice view | NiiVue 1.0 (exact version pinned) | Linked crosshair and labels built in | Cornerstone3D 5.x |
| 3D view | three.js via react-three-fiber v9, WebGL2 | Full control of the patient experience | Babylon.js |
| AR and sharing | `<model-viewer>` + USDZ | One tag for Android and Apple | `<model>` on Apple |
| Expert viewer | OHIF 3.14 (later, optional) | Complete radiology tools | VolView |
| API and jobs | FastAPI + Procrastinate | One database, clear locks | PgQueuer, then Celery |
| Deployment | Native services in LXC | Works with the shared GPU | Docker Compose on a plain host |

## Open questions / things to verify hands-on

1. **NiiVue 1.0 on phones:** memory, frame rate and picking accuracy with a real 100-label map on a mid-range Android phone and an older iPhone. When will 1.0 be stable?
2. **Decimation with shared boundaries:** which order keeps gaps below one voxel?
3. **Smoothing limits:** effect on thin structures such as ribs, vessels and the orbital floor.
4. **Blender volume memory:** actual VRAM for a 512 × 512 × 600 CT, dense or sparse, and the speed of "Biased" against the new default.
5. **Render timing:** Cycles and EEVEE for a 1080p still and a 10-second turntable on the RTX 3060 Ti.
6. **Segmentation in 8 GB:** peak VRAM of the full 1.5 mm TotalSegmentator model. Its published table uses an RTX 3090 and is an image that was not read.
7. **dcm2niix wheel:** which compressed syntaxes does the PyPI build support?
8. **GLB round trip:** do names, `extras` and vertex positions survive Blender export and gltfpack unchanged?
9. **DICOM-SEG LABELMAP:** which clinical viewers, beyond current OHIF, open it?
10. **Defacing licence:** is this project's intended use covered by TotalSegmentator's non-commercial licence, and can other users of the open-source project rely on it?
11. **Skull identifiability:** no evidence was gathered on whether a bone-only head model identifies a person.
12. **Patient value:** no direct evidence was found for unsupervised use at home. A small usability study with clinician oversight should precede wider use.
13. **Licences not confirmed here:** DCMTK, CGAL, VolView, nii2mesh/niimath, CTP, FSL, mri_reface, FMA and TA2.

## Sources

1. PyPI JSON API, per-package metadata (e.g. pydicom, vtk, bpy, monai). https://pypi.org/pypi/pydicom/json
2. npm registry, per-package metadata (e.g. three, @niivue/niivue, @cornerstonejs/core). https://registry.npmjs.org/three
3. VTK: vtkSurfaceNets3D. https://vtk.org/doc/nightly/html/classvtkSurfaceNets3D.html
4. Schroeder et al., A High-Performance SurfaceNets Discrete Isocontouring Algorithm (2024). https://arxiv.org/abs/2401.14906
5. 3D Slicer: Segment Editor. https://slicer.readthedocs.io/en/latest/user_guide/modules/segmenteditor.html
6. NiiVue: mouse, touch and events. https://niivue.com/docs/guide/interaction/
7. NiiVue: atlases and labels. https://niivue.com/docs/guide/atlases/
8. NiiVue README (repository move and archive date). https://github.com/niivue/niivue
9. caniuse data: WebGPU. https://github.com/Fyrd/caniuse/blob/main/features-json/webgpu.json
10. NiiVue: getting started. https://niivue.com/docs/guide/
11. glTF extension registry. https://github.com/KhronosGroup/glTF/blob/main/extensions/README.md
12. Blender Lab: MCP server page (read through search extracts only). https://www.blender.org/lab/mcp-server/
13. Schwarz et al., NeuroImage 2022. https://pubmed.ncbi.nlm.nih.gov/35660089/
14. TotalSegmentator README. https://github.com/wasserth/TotalSegmentator
15. SimpleITK: reading and writing. https://simpleitk.readthedocs.io/en/master/IO.html
16. NiBabel documentation. https://nipy.org/nibabel/
17. DICOM PS3.10, section 8 (DICOMDIR). https://dicom.nema.org/medical/dicom/current/output/chtml/part10/chapter_8.html
18. pydicom release notes (3.0.2, CVE-2026-32711). https://pydicom.github.io/pydicom/stable/release_notes/index.html
19. pydicom: plugins for pixel data compression. https://pydicom.github.io/pydicom/stable/guides/plugin_table.html
20. dcm2niix README. https://github.com/rordenlab/dcm2niix/blob/master/README.md
21. highdicom: segmentation guide. https://highdicom.readthedocs.io/en/latest/seg.html
22. highdicom releases. https://github.com/ImagingDataCommons/highdicom/releases
23. dcm2niix file naming notes. https://github.com/rordenlab/dcm2niix/blob/master/FILENAMING.md
24. 3D Slicer: DICOM module. https://slicer.readthedocs.io/en/latest/user_guide/modules/dicom.html
25. DICOM PS3.3 C.7.6.2 Image Plane Module. https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.2.html
26. MONAI Deploy: DICOM series selector operator. https://github.com/Project-MONAI/monai-deploy-app-sdk/blob/main/monai/deploy/operators/dicom_series_selector_operator.py
27. Juergensen et al., geometric deviations of medical 3D printing (2024). https://pubmed.ncbi.nlm.nih.gov/39576468/
28. Orthanc NEWS file. https://orthanc.uclouvain.be/hg/orthanc/file/default/NEWS
29. Orthanc Book: licensing. https://orthanc.uclouvain.be/book/faq/licensing.html
30. Orthanc Book: plugins. https://orthanc.uclouvain.be/book/plugins.html
31. Orthanc Book: STL plugin. https://orthanc.uclouvain.be/book/plugins/stl.html
32. OHIF: static DICOMweb files. https://docs.ohif.org/configuration/dataSources/static-files
33. OHIF: DICOM JSON data source. https://docs.ohif.org/configuration/dataSources/dicom-json
34. DICOM PS3.15 E.3 options. https://dicom.nema.org/medical/dicom/current/output/chtml/part15/sect_E.3.html
35. DICOM PS3.15 Annex E. https://dicom.nema.org/medical/dicom/current/output/chtml/part15/chapter_E.html
36. DICOM PS3.15 E.3.2 Clean Recognizable Visual Features. https://dicom.nema.org/medical/dicom/current/output/chtml/part15/sect_E.3.2.html
37. dicom-anonymizer README. https://github.com/KitwareMedical/dicom-anonymizer
38. pydicom deid README. https://github.com/pydicom/deid
39. Orthanc Book: anonymization. https://orthanc.uclouvain.be/book/users/anonymization.html
40. RSNA CTP repository. https://github.com/johnperry/CTP
41. Microsoft Presidio image redactor documentation. https://github.com/microsoft/presidio/blob/main/docs/image-redactor/index.md
42. pydeface README. https://github.com/poldracklab/pydeface
43. quickshear README. https://github.com/nipy/quickshear
44. MIDI-B challenge report. https://arxiv.org/abs/2507.23608
45. Schwarz et al., NEJM 2019. https://pmc.ncbi.nlm.nih.gov/articles/PMC7091256/
46. Analyzing the TotalSegmentator for facial feature removal in head CT (Radiography 2025). https://pubmed.ncbi.nlm.nih.gov/39754865/
47. nii2mesh README. https://github.com/neurolabusc/nii2mesh
48. 3D Slicer source: labelmap to closed surface rule. https://github.com/Slicer/Slicer/blob/main/Libs/vtkSegmentationCore/vtkBinaryLabelmapToClosedSurfaceConversionRule.cxx
49. VTK: vtkSurfaceNetsAtlas. https://vtk.org/doc/nightly/html/classvtkSurfaceNetsAtlas.html
50. VTK: vtkWindowedSincPolyDataFilter. https://vtk.org/doc/nightly/html/classvtkWindowedSincPolyDataFilter.html
51. meshoptimizer README. https://github.com/zeux/meshoptimizer
52. 3MF Core Specification. https://github.com/3MFConsortium/spec_core/blob/master/3MF%20Core%20Specification.md
53. Manifold README. https://github.com/elalish/manifold
54. pymeshfix README. https://github.com/pyvista/pymeshfix
55. glTF 2.0 specification. https://github.com/KhronosGroup/glTF/blob/main/specification/2.0/Specification.adoc
56. Meta: performance and triangle ranges for Quest. https://developers.meta.com/horizon/documentation/unity/unity-perf
57. Blender release notes index. https://developer.blender.org/docs/release_notes/
58. Blender 5.2 manual: GPU rendering. https://docs.blender.org/manual/en/5.2/render/cycles/gpu_rendering.html
59. Blender as a Python module. https://docs.blender.org/api/5.2/info_advanced_blender_as_bpy.html
60. Blender 5.2 manual: command line. https://docs.blender.org/manual/en/5.2/advanced/command_line/arguments.html
61. Blender 5.2 manual: licence. https://docs.blender.org/manual/en/5.2/getting_started/about/license.html
62. Blender 5.2: Python API. https://developer.blender.org/docs/release_notes/5.2/python_api/
63. Blender 5.0: Geometry Nodes. https://developer.blender.org/docs/release_notes/5.0/geometry_nodes/
64. Blender 5.0: Cycles. https://developer.blender.org/docs/release_notes/5.0/cycles/
65. Blender 5.2 manual: glTF. https://docs.blender.org/manual/en/5.2/addons/import_export/scene_gltf2.html
66. Blender 5.2: Pipeline and I/O. https://developer.blender.org/docs/release_notes/5.2/pipeline_io/
67. Blender 5.2 manual: USD. https://docs.blender.org/manual/en/5.2/files/import_export/usd.html
68. Blender 5.2 manual: volumes. https://docs.blender.org/manual/en/5.2/modeling/volumes/introduction.html
69. Bioxel Nodes version history. https://extensions.blender.org/add-ons/bioxelnodes/versions/
70. Blender MCP README and releases. https://projects.blender.org/lab/blender_mcp
71. Blender MCP add-on manifest. https://projects.blender.org/lab/blender_mcp/src/branch/main/addon/blender_mcp_addon/blender_manifest.toml
72. Blender MCP tool list. https://projects.blender.org/lab/blender_mcp/src/branch/main/readme_tools.rst
73. NiiVue: feature parity table. https://github.com/niivue/mono/blob/main/packages/niivue/FEATURE_PARITY.md
74. Cinematic rendering and surgical anatomy, JAMA Surgery 2019. https://pubmed.ncbi.nlm.nih.gov/31141115/
75. Apple WWDC26 session 215: HTML model element. https://developer.apple.com/videos/play/wwdc2026/215
76. DICOM PS3.4 B.5 Standard SOP Classes. https://dicom.nema.org/medical/dicom/current/output/chtml/part04/sect_B.5.html
77. DICOM PS3.3 A.85 Encapsulated 3D Manufacturing Model IODs. https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_A.85.html
78. FHIR R5 ImagingStudy. https://hl7.org/fhir/R5/imagingstudy.html
79. three.js GLTFLoader source. https://github.com/mrdoob/three.js/blob/dev/examples/jsm/loaders/GLTFLoader.js
80. gltfpack README. https://github.com/zeux/meshoptimizer/blob/master/gltf/README.md
81. react-three-fiber releases. https://github.com/pmndrs/react-three-fiber/releases
82. VolView 4.6.0 release. https://github.com/Kitware/VolView/releases/tag/v4.6.0
83. trame README. https://github.com/Kitware/trame
84. OHIF 3.14 release notes. https://ohif.org/release-notes/3p14
85. three.js manual: WebGPURenderer. https://threejs.org/manual/pages/webgpurenderer.html
86. model-viewer documentation. https://modelviewer.dev/docs/
87. Multi-Layer Gaussian Splatting for Immersive Anatomy Visualization (2025). https://pubmed.ncbi.nlm.nih.gov/40063492/
88. Unreal Engine: Pixel Streaming. https://dev.epicgames.com/documentation/en-us/unreal-engine/pixel-streaming-in-unreal-engine
89. NiiVue: events reference. https://niivue.com/docs/reference/events/
90. Cornerstone3D: segmentation state. https://www.cornerstonejs.org/docs/concepts/cornerstone-tools/segmentation/state
91. OHIF: SegmentationService. https://docs.ohif.org/platform/services/data/segmentationservice
92. OHIF 3.12 release notes. https://ohif.org/release-notes/3p12
93. NiiVue: supported formats. https://niivue.com/docs/guide/formats/
94. OHIF 3.13 release notes. https://ohif.org/release-notes/3p13
95. Khan et al., JAMA Network Open 2025. https://pubmed.ncbi.nlm.nih.gov/40459895/
96. Grab et al., Frontiers in Cardiovascular Medicine 2023. https://pubmed.ncbi.nlm.nih.gov/36937915/
97. Grefen et al., Pediatric Research 2025. https://pubmed.ncbi.nlm.nih.gov/40097827/
98. Wehrkamp et al., Journal of Medical Systems 2025. https://pubmed.ncbi.nlm.nih.gov/40555846/
99. VR liver education pilot case report, 2022. https://pubmed.ncbi.nlm.nih.gov/35473767/
100. Immediate access to test results survey, JAMA Network Open 2023. https://pubmed.ncbi.nlm.nih.gov/36939703/
101. AHRQ Health Literacy Toolkit, Tool 4: communicate clearly. https://www.ahrq.gov/health-literacy/improve/precautions/tool4.html
102. 3D Slicer: GenericAnatomyColors table. https://github.com/Slicer/Slicer/blob/main/Base/Logic/Resources/ColorFiles/GenericAnatomyColors.txt
103. TotalSegmentator SNOMED CT mapping. https://github.com/wasserth/TotalSegmentator/blob/master/totalsegmentator/resources/totalsegmentator_snomed_mapping.csv
104. WCAG 2.2: use of color. https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html
105. WCAG 2.2: dragging movements. https://www.w3.org/WAI/WCAG22/Understanding/dragging-movements.html
106. SNOMED International: get SNOMED CT. https://www.snomed.org/get-snomed
107. RadLex download and licence. http://radlex.org/
108. Procrastinate README. https://github.com/procrastinate-org/procrastinate
109. Procrastinate: retry stalled jobs. https://procrastinate.readthedocs.io/en/stable/howto/production/retry_stalled_jobs.html
110. Proxmox VE: container chapter. https://pve.proxmox.com/pve-docs/chapter-pct.html
111. Proxmox forum: PVE 9 and NVIDIA Container Toolkit. https://forum.proxmox.com/threads/pve-9-nvidia-container-toolkit-broken.169364/
112. NVIDIA Container Toolkit release notes. https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/release-notes.html
