# Reviewing a low-signal disc boundary

## Read the acquisition

Treat displayed darkness as low signal under the current sequence and display settings. Label zero means that this classifier assigned none of its classes. A gap in a rendered scene means that no displayed surface occupies that interval. These three observations answer different questions. None establishes air, a missing structure, physical contact or tissue density. [Signal variability](https://pmc.ncbi.nlm.nih.gov/articles/PMC7413678/) and [comparison of MRI with CT for intradiscal gas](https://pubmed.ncbi.nlm.nih.gov/37928056/) explain why a threshold alone cannot resolve this.

Check orientation, pixel centres, thickness and separation before comparing planes. Use the original grayscale first. A shadow adjustment can expose differences for inspection. Keep the unmodified values for analysis. Opening a display window cannot recover missing spatial resolution. Multiple tissues may contribute to one voxel, particularly at oblique edges. [Examples of partial volume and overlapping grey levels](https://discovery.ucl.ac.uk/id/eprint/1317776/1/1317776.pdf#page=76).

## Challenge four boundaries independently

1. **Outer circumference.** The collagen-rich outer annulus usually has low signal on routine T2. Include it in the intended anatomical target. The brighter core can contain both hydrated nucleus and inner annulus. A bright-core mask will often omit disc tissue. [Anatomical review](https://link.springer.com/article/10.1007/s13244-017-0584-z) and [inner-annulus study](https://pubmed.ncbi.nlm.nih.gov/35802121/).
2. **Anterior and posterior margins.** Inspect sagittal neighbours and compatible axial sections. Check the course of longitudinal ligaments across levels. The posterior longitudinal ligament can merge visually with the outer annulus. Do not absorb all connected dark pixels, extrapolate through the canal or force the contour to stop at a bony landmark. [Ligament boundary limitations](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964892/) and [manual annulus segmentation example](https://pmc.ncbi.nlm.nih.gov/articles/PMC8128819/).
3. **Superior and inferior attachments.** Review each face separately. Conventional T1 and T2 may show cartilage and cortical endplate as one low-signal band. Record whether the target definition includes cartilaginous endplates. Keep any estimated transition separate from the physical tissue claims. [Endplate contrast comparison](https://pmc.ncbi.nlm.nih.gov/articles/PMC11398228/) and [disc anatomy](https://pmc.ncbi.nlm.nih.gov/articles/PMC9249043/).
4. **Limits of the acquisition.** Check if supporting sections cover each margin. Distinguish the physical slab from the mathematical centre plane. Preserve a visibly uncertain margin when a slice is thick, motion affects the registration, competing tissues have similar signal or the structure leaves the field.

## Test a candidate before changing the mesh

* Intersect the actual triangles with the native central planes. Inspect the original image, the primary contours, any inferred patch and the competing label maps as separate views. Never hide the evidence under an opaque patch.
* Compare at the same pixel centres. Read categorical labels by nearest neighbour, track out-of-field points separately and retain each model's grid, target definitions and acquisition provenance. Distinguish a level-specific prediction from a pooled disc class. Report a numerical comparison only on a named common domain with counts and exclusions.
* Look for the same intensity on opposite sides of the contour. Check the stored image as well as the displayed grey. Equality only challenges a brightness-based rule. Distinct tissues may have the same signal, and nearby pixels are often correlated.
* Compare a proposed boundary across neighbouring slices and a separately acquired orientation. Contrast against small inward and outward offsets. Surface agreement between two algorithms on the same acquisition cannot establish tissue identity. Lower confidence when they diverge. Preserve an unchanged baseline and keep disputed areas selectable for human review.
* Record decisions separately for the annular rim, the disc–bone interfaces and any unlabelled regions. A smaller rendering gap alone cannot justify promotion. Never infer nerve contact from a disc proxy.
