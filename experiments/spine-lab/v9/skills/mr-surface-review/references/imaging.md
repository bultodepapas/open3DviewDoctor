# Twelve imaging techniques for reviewing a Blender surface

These are design recommendations derived from the linked studies. The papers cover different populations and modalities. Only the experiment report establishes which checks ran. A visual match to an image edge is a proxy for fit. Anatomical accuracy needs an independent reference.

## I01 · Keep the acquired obliquity

[Autoalignment of intervertebral disks](https://onlinelibrary.wiley.com/doi/pdfdirect/10.1002/jmri.20803#page=2) describes planning transverse sections using both sagittal and coronal orientations. For each Blender cut, use the registered image origin and both in-plane directions. Check all four image corners against their projected positions. A single world-horizontal cutting plane can miss a tilted disc margin.

## I02 · Identify which axial slab crosses a disc

[Axial slice association in multi-protocol lumbar MRI, Figure 1](https://cse.buffalo.edu/cadi/papers/2010/2010_2.pdf#page=1) projects axial scan lines onto a sagittal view. Draw the intersection of the two registered planes, clip it to their shared field and mark the nominal slab limits. Keep the association provisional when two bodies fall inside the slab or the point lies outside the footprint.

## I03 · Follow a curved spinal axis

[Neubert and colleagues, lumbar shape models](https://cds.ismrm.org/protected/11MProceedings/PDFfiles/1122.pdf#page=1) use a curved central trajectory to initialize bodies and discs. Order supported centroids along their local trajectory and inspect sudden reversals before fitting. A curve spanning an unobserved gap can help navigation. Keep that span out of the observed surface and never use its order alone to assign an absolute level.

## I04 · Compare intensity profiles across the proposed edge

[Disc reconstruction from T1-weighted images, Figure 3](https://iacl.ece.jhu.edu/proceedings/isbi2012/pdfs/0001695.pdf#page=3) builds an appearance model from profiles along surface normals. For a simpler untrained check, sample the native image at fixed millimetre offsets on both sides of the section contour, perpendicular to its tangent in physical space. Test a displaced contour as a control. Reject an ambiguous peak if adjacent tissues produce equally plausible edges.

## I05 · Require more than the strongest gradient

[Vertebral body segmentation in MRI, Figure 1](https://profs.etsmtl.ca/ibenayed/BenAyed-MICCAI-12.pdf#page=6) illustrates weak disc interfaces, similar tissue intensities and noise inside vertebral bodies. Compare the contour with neighboring slices and inspect an independently acquired view where available. If the strongest local response would draw the contour inside marrow, keep the earlier location and flag the edge for review.

## I06 · Protect opposing endplate and disc surfaces

[From MRI to FEM, selective interface processing](https://www.frontiersin.org/journals/bioengineering-and-biotechnology/articles/10.3389/fbioe.2024.1485115/full) identifies vertices near adjacent discs for separate treatment. In Blender, keep distinct vertex groups on opposing surfaces. Compare the local gaps and new intersections before and after every candidate deformation. The paper's visually selected thresholds depend on the model and cannot establish contact in another scan.

## I07 · Evaluate muscle fragments by level

[BACPAC multi-tissue segmentation, Figure 4](https://pmc.ncbi.nlm.nih.gov/articles/PMC10403305/) reports variation in quadratus lumborum segmentation performance near the extremes of coverage. Compare each muscle outline and its area separately by acquired axial plane. Flag truncated margins and distinguish a display cap from an observed termination. A good aggregate overlap can conceal a poor terminal slice.

## I08 · Distinguish through-plane support from interpolation

[Paired 2D and 3D disc acquisitions, Figure 1](https://pmc.ncbi.nlm.nih.gov/articles/PMC3822117/) illustrate the extra shape information available from closely spaced sampling. Compare a center section with two parallel sections inside the nominal thickness. Mark unstable boundaries and record gaps between acquired slabs. Extra Blender subdivisions or reformats cannot provide independent observations in a gap.

## I09 · Project a candidate back into the acquired slice

[Adaptive scan strategies, reconstruction equations](https://www.doc.ic.ac.uk/~bkainz/publications/Kainz_ISBI2015.pdf#page=1) model the contribution of a volume to each acquired pixel with a spatial point spread function. An approximation for mesh review is to average occupancy across the slab and compare its transition with native image edges. Document the weighting assumption. This produces a geometric prediction and cannot simulate tissue-specific MRI contrast or recover quantitative tissue properties.

## I10 · Track rejected observations explicitly

[Robust slice-to-volume reconstruction with outlier removal](https://pubmed.ncbi.nlm.nih.gov/22939612/) combines motion correction, intensity matching and rejection of inconsistent samples in fetal MRI. Adapt only the quality-control principle. Exclude rejected registrations before fitting, freeze the comparison support and report excluded lengths per acquisition. A candidate that loses difficult pixels must not gain credit for a cleaner average.

## I11 · Weight boundary agreement by physical extent

[Surface Dice, Figure 3](https://arxiv.org/abs/1809.04430) counts both surfaces within a specified tolerance using physical area. With an independent contour reference, sample both outlines at equal arc-length intervals in millimetres and count the fraction of combined length within a declared tolerance. Keep that 2D analogue separate from 3D area agreement. Comparing two Blender revisions measures change only.

## I12 · State exactly how distance is computed

[The MICCAI comparison of Hausdorff implementations](https://papers.miccai.org/miccai-2024/paper/2469_paper.pdf#page=1) found systematic differences in reported distances and percentiles across tools. State the sampling, units, weighting and aggregation order. For example, measure both directed point-to-surface distances, report each 95th percentile, then take their maximum and retain the worst sampled point separately. Nearest-vertex distance depends on tessellation and can inflate the apparent change.
