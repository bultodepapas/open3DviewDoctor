---
name: ct-bone-extremity
description: What holds only for a CT of a shoulder, arm, hip or leg. That the software and not the scan is the limit, and what happens where two bones nearly touch. Use it when the chosen series is CT and an upper arm or thigh bone was labelled without the organs of the trunk, or a person says that it is a limb or joint CT.
license: Apache-2.0
---

# CT of a limb or a large joint

`kind-ct` says what a CT can support. `part-upper-limb` or `part-lower-limb` says which bones there are and which are labelled. This skill adds what holds only for the two together.

**CT shows bone very well, and the software covers only a small part of the limbs.** So the limit here is the software and not the scan. Say this early, above all to someone with a CT of a forearm, wrist, hand, kneecap, lower leg, ankle or foot, where the model will hold none of the bones:

> EN: The limit is in the software and not in your scan.
>
> ES: El límite está en el programa y no en su estudio.

The open segmentation tasks hold no classes for the missing bones. A model for them that allows commercial use is named in docs/research/01-segmentation-models.md and is not built in. No date can be given.

## What the images can support

Studies of a joint often have very small voxels, finer than the grid of the segmentation model. The model does not show that detail. Where two bones nearly touch in a joint, they may touch in the model.

## Traps

Screws, plates and artificial joints are common here, and `kind-ct` says what metal does. An artificial joint is not in the model, and the bone around it is not dependable. If the person mentions one, say it before you build or show anything.

## Never say

- That a gap, a step or separate pieces in the model are gaps, steps, cracks or pieces of the bone.
- That the scan is too coarse or the bones are missing from it. The software does not label them.
