# Transfer from model fabrication to Blender review

These studies motivate checks on a digital model. Their populations, acquisition protocols and reported errors cannot be transferred to a different examination.

## T01 · Taper movement near neighboring surfaces

[Distance-aware smoothing](https://www.vismd.de/wp-content/uploads/legacy/moench_2010_iwde.pdf#page=2) modulates the filter weight according to the distance to a neighboring structure. Compute vertex-to-triangle distance before deformation. Use a guard band with a smooth transition, then independently check the resulting triangles. Vertex clearance alone cannot rule out crossings.

## T02 · Separate local and global smoothing

[From medical imaging data to 3D printed anatomical models](https://journals.plos.org/plosone/article?id=10.1371%2Fjournal.pone.0178540) demonstrates different refinement choices for different segmented regions. Compare full-mesh modifier outputs with restricted updates. A smooth global silhouette can hide a lost local boundary.

## T03 · Compare effects rather than preset names

[A comparative analysis of segmentation programs](https://pmc.ncbi.nlm.nih.gov/articles/PMC9229760/) shows why matching named smoothing levels across software is unreliable. Save the raw settings, Blender version and actual motion before the downstream constraints. A nominal strength has no universal physical scale.

## T04 · Keep triangle indices fixed for a fair comparison

[Surface smoothing and decimation of biological specimens](https://pubmed.ncbi.nlm.nih.gov/29446075/) found method-dependent changes to surface detail and measurements. Avoid simultaneous simplification in a deformation trial. Test identical ordered faces and compare movement per original vertex.

## T05 · Localize processing error by stage

[A phantom analysis of error propagation](https://pubmed.ncbi.nlm.nih.gov/39576468/) separates digital editing effects from segmentation and manufacturing errors. Keep separate records for the proposed deformation, the Blender round trip and the exported GLB. A precise round trip cannot validate the initial segmentation.

## T06 · Probe registration sensitivity

[A multimodal co-registration phantom study](https://pubmed.ncbi.nlm.nih.gov/31918373/) distinguishes registration and acquisition errors. Evaluate paired changes across fixed translations while keeping the registration itself unchanged. This tests sensitivity to pose and does not provide an uncertainty distribution for a scan.

## T07 · Distinguish grid calibration from physical distortion

[An MRI distortion phantom](https://pubmed.ncbi.nlm.nih.gov/33657539/) uses a known spatial lattice to evaluate geometric deviations. Check the computational coordinate transform separately from scanner distortion. Without an independent calibration object, leave scanner distortion unquantified.

## T08 · Preserve the original view during expert review

[Medical 3D printing for the radiologist](https://braceworks.ca/wp-content/uploads/2015/11/Medical-3D-printing-for-the-radiologist.pdf#page=10) discusses the importance of expert inspection and image postprocessing. Allow the reader to remove all overlays and inspect the original image. An algorithmic match to a bright edge alone cannot identify the anatomy.
