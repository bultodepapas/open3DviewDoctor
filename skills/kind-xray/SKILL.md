---
name: kind-xray
description: What holds for every radiograph (X-ray, DICOM kinds CR and DX), whatever part of the body it shows. Use it when a study holds X-ray images, or a person asks for a 3D model from an X-ray. The answer is no 3D model, with the reason.
license: Apache-2.0
---

# X-ray images, whatever they show

**No 3D model is made from an X-ray, from one or from several.** This is a decision of the project (docs/decisions.md, decision 12) and not a missing feature. What is planned instead is a drawing of the anatomy on the flat image. **It is not supported yet**: no tool makes it. Do not promise it.

## Why

An X-ray adds up everything along each ray into one flat picture. Many different shapes give the same picture. The depth is not in the image, so it would have to come from other people's bodies. Such a model would show an average body best and the person's own shape worst.

> EN: An X-ray is a flat image. It does not hold the depth that a 3D model needs, so no 3D model is made from it.
>
> ES: Una radiografía es una imagen plana. No contiene la profundidad que necesita un modelo 3D, así que no se crea uno a partir de ella.

## What the tools do

- `list_series` shows the series with the `modality` `CR` or `DX`, the role `rejected` and the reason `not_ct_or_mr`. The `text` of `modality` is the name to use.
- `chosen_stack_id` is absent when the study holds nothing else. The sentence above then takes the place of the `reasons` and `next_step`: nobody can mend the files, because nothing is wrong with them.
- `build_model` returns `refused`. You need not call it to know this. Never try it with a `task` to get around the reason.
- There is no report, so there is nothing to describe, render or explain.

If the study also holds a CT or MR series, continue with that and its own skills. Say once:

> EN: The X-ray images were not used for the 3D model.
>
> ES: Las radiografías no se usaron para el modelo 3D.

## With the skill for a part of the body

For an X-ray of an arm you also get the skill for the arm. What it says about the build of the part is background for you. Its sections on labels, cuts, views and models do not apply, because nothing is labelled on an X-ray. Its refusals and its section on what never to say do apply.

You may name the part if `parts` holds it: "the X-ray images of the arm". You may not say what the picture shows of it, which bones are in it or which side it is.

## What to say and offer

When a person asks for a 3D model of an X-ray, answer with these, in this order, and stop. If they mentioned something from the questions below, add that answer after the first one:

1. The sentence above.
2. The first sentence below. This software's own view for the images is not finished.
3. The second sentence below. Do not suggest that they should get a CT or an MRI.

> EN: You can still look at the original images in any image viewer.
>
> ES: Usted puede ver las imágenes originales en cualquier visor de imágenes.

> EN: If you already have a CT or an MRI, the software can try to use it.
>
> ES: Si usted ya tiene una TC o una RM, el programa puede intentar usarla.

## Questions that come up

- **"I have two views, front and side."** The project treats this as research for one bone at a time. Not available. Say:

> EN: Two flat images do not give the depth either, because the person moved between them and the scale is not known.
>
> ES: Dos imágenes planas tampoco dan la profundidad, porque la persona se movió entre una y otra y no se conoce la escala.

- **"Another program made a 3D model from my X-ray."** Do not judge the other program. Say that this one does not, and why.
- **"Then show me a general model."** An illustration would be tier `D`, "Illustration, not your anatomy", and must never look like the person's own. No tool makes one yet.
- **"Just tell me what you see."** You receive no image, whatever part it shows. Use the text for questions about health in the core rules.

## Traps

- Images of a CT planning view look like an X-ray. They belong to the CT study and carry the reason `localizer`.
- An X-ray film photographed with a phone is not a DICOM file. See `kind-other`.
- Side letters on an X-ray are part of the picture. You cannot read them. Do not state a side.

## Never say

- Anything about a fracture, the lungs, the heart, a joint or the teeth on the image, including that nothing is visible.
- That a 3D model would show the problem better, or that a CT or MRI is needed for a diagnosis.
- "Not possible yet" about the 3D model. It is not made by decision. "Not yet" is true only for the flat drawing.
