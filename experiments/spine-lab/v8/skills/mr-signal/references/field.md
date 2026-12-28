# Signal and spatial evidence

Use these checks before interpreting a tissue. Linked figures are external teaching examples.

## S01 · Identify the image

Read the supplied acquisition contrast, sequence family, timing, suppression and derivation flags. An image labeled MR can be a weighted acquisition, a derived map or a reconstruction. A series name or a single timing value is weak evidence. Resolve conflicts before comparing contrast. See [DICOM MR image and frame attributes](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.8.13.3.html).

## S02 · T1 and fatty landmarks

On a conventional T1-weighted lumbar image without fat suppression, subcutaneous fat and fatty marrow often look bright and cerebrospinal fluid (CSF) dark. Locate muscle and the fluid space as local comparisons. A bright streak may simply follow fat between compartments. Inspect the [paired sagittal T1 and T2 images](https://case.edu/med/neurology/NR/MRI_Spine/NormalSagittalMRI.htm).

## S03 · T2 and fluid spaces

CSF often appears bright on conventional T2-weighted spin echo. Fat can also look bright. Locate the canal, sac and disc boundary in relation to the vertebral body before assigning a bright region to fluid. Check continuity and the corresponding T1 image. Inspect the [axial T2 labels](https://case.edu/med/neurology/NR/MRI_Spine/nl%20ls%20anatomy.htm) and [sagittal comparison](https://case.edu/med/neurology/NR/MRI_Spine/NormalSagittalMRI.htm).

## S04 · STIR and fat suppression

Short tau inversion recovery (STIR) uses inversion timing to attenuate fat. Other components with similar T1 can also lose signal. Inspect subcutaneous fat across the field for the expected attenuation before trusting a local comparison. Retain uncertainty when suppression is inconsistent. Avoid assigning tissue identity from suppression alone. See [fat suppression techniques, Figure 1](https://ww.mriquestions.com/uploads/3/4/5/7/34572113/fatsat.pdf#page=1).

## S05 · Window, polarity and color

A window can clip many values to the same display gray. MONOCHROME1 conventionally presents the minimum as white and MONOCHROME2 as black after VOI processing, subject to presentation transforms. Read each overlay legend and its underlying quantity. Switch off labels and inspect grayscale before tracing. Check [DICOM photometric interpretation](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.3.html) and [window and VOI LUT](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.11.2.html).

## S06 · Match planes in physical space

Use image position at the first pixel center, row and column directions, pixel spacing and the accepted transform. DICOM pixel spacing lists row spacing first. Slice thickness and center spacing can differ. Check the point against both the image footprint and nominal slab. A reformat of one acquisition provides another perspective but no independent acquisition evidence. See [DICOM image plane geometry](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.2.html).

## S07 · Mixed tissue at a boundary

One voxel can contain more than one tissue. An oblique interface may become a broad transition through a thick slice. Compare a center section with sections offset within the slab and inspect adjacent slices. Mark unstable edges uncertain. Avoid fitting a thin shell solely to an intermediate gray band. See [Oxford, partial volume effects](https://www.fmrib.ox.ac.uk/datasets/techrep/tr01yz1/tr01yz1.pdf#page=2).

## S08 · Bias, movement and ghosting

Coil sensitivity and field variation can produce gradual shading. Motion can repeat a boundary along the phase encoding direction. Compare remote tissue of the same class, inspect the encoding direction when known and check the original before using a corrected image. Do not duplicate a structure from a displaced echo. See [RSNA artifact examples](https://pmc.ncbi.nlm.nih.gov/articles/PMC4613875/).

## S09 · False stripes at sharp edges

Chemical shift can displace fat signal relative to water in the readout direction. Gibbs ringing can form alternating bands near a high contrast transition. Compare the opposite edge, acquisition directions, nearby slices and another sequence. Avoid turning a single stripe into a ligament or an extra layer. See the [illustrated artifact primer](https://pmc.ncbi.nlm.nih.gov/articles/PMC9081950/) and [ringing examples](https://pmc.ncbi.nlm.nih.gov/articles/PMC8367667/).

## S10 · Check the measured quantity

Conventional MR intensity uses arbitrary units. A within-frame rank changes with the field of view and background. Never convert that rank to density or compare absolute signal across stacks. A verified multi-echo T2 map can support a T2 relaxation time in milliseconds. It cannot supply water percentage or mineral density by itself. Check [intensity normalization](https://pubmed.ncbi.nlm.nih.gov/25379412/), [disc mapping, Figures 3–4](https://pmc.ncbi.nlm.nih.gov/articles/PMC5219962/) and [ACR/RSNA bone densitometry](https://www.radiologyinfo.org/en/info/dexa).
