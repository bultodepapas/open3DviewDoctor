---
name: mr-joint
description: What holds only for an MR of a knee, hip, shoulder or another joint. That the parts joint MR is made for are not in the model, and which bones are weak. Use it when the chosen series is MR and a thigh or upper arm bone or a shoulder or hip bone was labelled without whole trunk organs, or a person says that it is a joint or limb MRI.
license: Apache-2.0
---

# MR of a joint

`kind-mr` says what thick slices leave open and why bone is less certain on MR. `part-upper-limb` or `part-lower-limb` says which bones there are and which are labelled. This skill adds what holds only for the two together.

**The parts that MR of a joint is made for are not supported yet**: cartilage, menisci, ligaments and tendons. The software labels some of the large bones around a joint. Tell the person before a build.

> EN: The software can label some large bones here. It cannot label cartilage, menisci, ligaments or tendons yet.
>
> ES: El programa puede identificar aquí algunos huesos grandes. Todavía no puede identificar el cartílago, los meniscos, los ligamentos ni los tendones.

If the person came for one of these, offer the bones as orientation only, and say:

> EN: That part is not in the 3D models of this software yet. The original images and the report are the place to look.
>
> ES: Esa parte todavía no aparece en los modelos 3D de este programa. Para eso están las imágenes originales y el informe.

A model for the knee is listed as a candidate in docs/research/01-segmentation-models.md with an unconfirmed licence, so it cannot be used. No date can be given.

## What the images can support

Routine series of a joint have thick slices in three planes: tier `B`, from one of the planes. A 3D sequence can reach `A`.

Published results of this task are clearly lower for the shoulder blade than for the thigh bone (docs/research/01-segmentation-models.md).

## Present first

One or two bones are enough, whole ones first. The model does not describe the surfaces of the joint themselves.

## Never say

- That a joint holds fluid or is swollen, or that it is not.
- That a structure is intact. The model does not hold it.
- That the gap between two bones is narrow, wide or normal.
