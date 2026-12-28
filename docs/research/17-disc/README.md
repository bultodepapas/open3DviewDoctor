# 17. Which dark pixels belong to a lumbar disc?

28 December 2026 · [Offline illustrated atlas in Spanish](index.html) · [Original image records](SOURCES.tsv) · [Research index](../README.md)

**A whole lumbar disc includes its outer annulus, which can look almost black on T2-weighted MRI.** A segmentation that keeps only a bright centre can omit genuine disc tissue. At a vertebral interface, several tissues can produce one dark band. Keep the definition of the target separate from the visibility of its edge.

The atlas contains original human specimen, histology and surgical images. The surgical series opens on demand. The examples belong to published studies. None provides a template to copy onto a new spine.

## Start with two complementary views

![Axial T1, T2 and gross anatomy of a lumbar disc](figures/9249043-8.jpg)

**Outer circumference.** In panel B, follow the darker region labelled AF around the brighter area marked NP. Compare the lamellar arrangement in C. Some inner annulus contributes to central signal. An intensity boundary inside the disc can therefore be mistaken for the whole-disc contour. [Theodorou et al., Part 1, figure 8, CC BY](https://pmc.ncbi.nlm.nih.gov/articles/PMC9249043/#FIG8).

![Sagittal sequences and physical section of the disc and vertebral junction](figures/9249043-9.jpg)

**Upper and lower faces.** The dark line indicated in B combines structures that are easier to distinguish in the different contrast of C and the physical section D. Enlarging a mesh until it contains the entire band can absorb bone. [Theodorou et al., Part 1, figure 9, CC BY](https://pmc.ncbi.nlm.nih.gov/articles/PMC9249043/#FIG9).

## Compare the outer margin and the internal transition

[Martins et al., figure 1](index.html#f16) shows a dissected functional unit with a physical sagittal cut and imaging examples. Check the envelope against the axial section above. A dark outer band can extend beyond a brighter central region. At the upper and lower interfaces, keep a separate uncertainty region. [Polarised microscopy in figure 4](index.html#f17) distinguishes samples from three regions. Its colours depend on preparation and optics. They cannot calibrate an MR intensity or locate an internal surface in a different subject.

The [GOLD 03 experiment](../../../experiments/spine-lab/gold03/README.md) uses those distinctions to test a local peripheral adjustment, to compare a fixed exterior strip and to display an illustrative continuous transition on actual mesh sections.

## How to read the rest of the evidence

| Question | Evidence and modelling consequence |
| --- | --- |
| What is the target? | [StatPearls on intervertebral discs](https://www.ncbi.nlm.nih.gov/books/NBK470583/) describes nucleus, annulus and cartilaginous endplates. The [multisociety nomenclature](https://discassociation.org/wp-content/uploads/2018/01/PIIS1529943014004094.pdf#page=4) defines the disc space relative to vertebral landmarks. Declare how the segmentation handles cartilage before comparing masks. |
| Is the centre a separate solid? | The interface is a transition. [Tissue composition and quantitative imaging](https://pmc.ncbi.nlm.nih.gov/articles/PMC5219962/) and [an adult specimen in two MR contrasts](https://pmc.ncbi.nlm.nih.gov/articles/PMC9262421/#FIG4) explain why a bright, sharply bounded centre is a weak universal prior. |
| Can there be a dark line inside a disc? | [MR, gross anatomy and histology in two separate pairs](https://pmc.ncbi.nlm.nih.gov/articles/PMC9262421/#FIG6) and an [MRI, morphology and composition study](https://pmc.ncbi.nlm.nih.gov/articles/PMC2484981/) provide checks against splitting an object at an internal dark line. |
| What lies behind the annulus? | [Posterior attachment histology](https://pmc.ncbi.nlm.nih.gov/articles/PMC9249043/#FIG3) shows the adjacent posterior longitudinal ligament. The [MR and surgical comparison](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964892/) explains the difficulty of locating this boundary. Check multiple levels and leave ambiguous parts unresolved. |
| How does disc tissue meet the vertebra? | [Human specimen histology and electron microscopy](https://pmc.ncbi.nlm.nih.gov/articles/PMC5720932/#jor23627-fig-0007) show distinct interfaces. [Peripheral anchoring fibres](https://pmc.ncbi.nlm.nih.gov/articles/PMC9262421/#FIG3) help explain why a uniform extruded spacer is inadequate. Microscopic separations in prepared tissue do not set a visible clearance in a mesh. |
| Can conventional MR resolve this junction? | [Selective removal of tissue layers and ultrashort echo imaging](https://pmc.ncbi.nlm.nih.gov/articles/PMC3558871/) and [orientation sensitivity](https://pmc.ncbi.nlm.nih.gov/articles/PMC4314292/) show how strongly visibility depends on the acquisition. A colour adjustment cannot supply an unacquired echo. |
| Can a grey value measure hydration? | [The quantitative MRI review](https://pmc.ncbi.nlm.nih.gov/articles/PMC8946895/) and [pulse sequence and noise study](https://pmc.ncbi.nlm.nih.gov/articles/PMC7524248/) explain the limits of relative intensities. Treat a simulator's T2 as an input. Never assign water percentage from darkness, height or synthetic similarity. |
| Are the planes independent? | [Axial and sagittal mapping](https://pmc.ncbi.nlm.nih.gov/articles/PMC7496420/) illustrates complementary acquisitions. A reformatted copy of one stack adds no independent samples. Respect the [DICOM image plane geometry](https://dicom.nema.org/medical/Dicom/2024c/output/chtml/part03/sect_C.7.6.2.html). |
| What can surgery establish? | [Endoscopic photographs from Li et al., figure 3](https://pmc.ncbi.nlm.nih.gov/articles/PMC9852759/#F3) provide close views of the operative field. The small field, viewing angle and changes made during the procedure preclude tracing a complete untreated disc from those photographs. |
| Where can I study more physical sections? | The [AJNR cadaver comparison](https://www.ajnr.org/content/ajnr/9/2/367.full.pdf#page=5) pairs cryosections with MR. The book [The Lumbar Spine](https://www.us.elsevierhealth.com/the-lumbar-spine-9780729543132.html) and its [publisher's sample chapter](https://www.elsevierhealth.com.au/media/wysiwyg/catalog/preface/The_Lumbar_Spine_9780729543132_Taylor_samplechapter_web-min.pdf#page=13) provide anatomical context. [OpenStax, The Vertebral Column](https://openstax.org/books/anatomy-and-physiology/pages/7-3-the-vertebral-column) is an introductory orientation reference. These works are linked only. |

## Audit the modelling assumptions

1. Read the original sequence and window. Inspect the circumference, each attachment face and the posterior ligament separately. Do not convert an unassigned voxel to an air label.
2. In [the virtual MRI comparison](../../../experiments/spine-lab/mrscan/README.md), separate the actual intersection of the mesh and the integrated slice. A green area in the material view represents a model weight. It cannot identify histology. The [weighting code](../../../experiments/spine-lab/mrscan/slabs.py) estimates the centre from geometry. The [signal mixer](../../../experiments/spine-lab/mrscan/scanner.py) assigns the remaining whole-disc contribution to the rim. The material model cannot recover anything already omitted by the source mesh.
3. Challenge the existing boundary with adjacent acquired planes and an independently registered orientation. The [edge proposal](../../../experiments/spine-lab/v13/disc13.py) favours dark-to-light transitions along outward normals. This may help at one edge and select the wrong structure at another. Repeat the cut at small changes of depth and record disagreements even when the global score improves.
4. Retain a baseline. If testing a broader rim, compare competing **local** outlines with the same contrast, sampling, region and pose. Keep a common region extending outside both proposals. Otherwise a smaller model can avoid a penalty by excluding hard pixels. Report lost coverage separately. Recheck collisions with adjacent structures. A low residual on model-supported pixels cannot validate the outline.
5. For independent evaluation inspect the definitions in the [SPIDER public benchmark](https://pmc.ncbi.nlm.nih.gov/articles/PMC10908819/). Reconcile actual labelling rules before treating a mask as a comparator. Follow the [lab boundary checklist](../../../experiments/spine-lab/v12/skills/mr-field-review/disc-boundaries.md).

## Figure rights and provenance

These 15 unmodified JPEGs from public PMC records and two unmodified PNGs from PLOS ONE retain the authors' licences. The file prefix is the PMCID without its letters, followed by the figure number. [SOURCES.tsv](SOURCES.tsv) records each original URL, figure anchor, licence and SHA-256. Third-party images retain their own licences. The Spanish notes are separate from the figures.

- **9249043**, figures 2, 3, 4, 7, 8 and 9, and **9262421**, figures 3, 4, 6, 9 and 11. © 2022 Daphne J. Theodorou, Stavroula J. Theodorou, Ioannis D. Gelalis and Yousuke Kakitsubata. [Part 1](https://doi.org/10.7759/cureus.25558) and [Part 2](https://doi.org/10.7759/cureus.25733), Cureus. CC BY as specified in each article, version unspecified. [Publisher policy](https://health_public.cureus.com/author_guide/policies-and-procedures/copyright-and-licensing).
- **5720932**, figures 1, 2 and 7. © 2017 Britta Berg-Johansen, Aaron J. Fields, Ellen C. Liebenberg, Alfred Li and Jeffrey C. Lotz. [Journal of Orthopaedic Research](https://doi.org/10.1002/jor.23627), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- **9852759**, figure 3. © 2023 Ran Li, Hongyou Zhou, Hao Han, Dongming Fu, Zihao Zhan and Bin Meng. [Frontiers in Surgery](https://doi.org/10.3389/fsurg.2022.1072444), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- **6144914**, figures 1 and 4. © 2018 Delio Eulalio Martins, Valquiria Pereira de Medeiros, Marcelo Wajchenberg, Edgar Julian Paredes-Gamero, Marcelo Lima, Rejane Daniele Reginato, Helena Bonciani Nader, Eduardo Barros Puertas, Flavio Faloppa, Lachlan J. Smith. [PLOS ONE](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0203932), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
