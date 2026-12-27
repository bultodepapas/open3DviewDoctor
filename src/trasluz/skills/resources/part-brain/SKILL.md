---
name: part-brain
description: The brain as a part of the body, whatever kind of image shows it. How it is built, that the software labels it as one piece only, why its folds are not shown as they are, and what to refuse. Use it when the images show the inside of the head, or the brain was labelled.
license: Apache-2.0
---

# The brain

## How it is built

- **Two large halves** lie side by side, parted by a deep groove from front to back and joined in the middle. Each half is folded into ridges with grooves between them. Much of the surface lies hidden inside the grooves.
- **Regions of a half**: in front, on top, at the side and at the back. They have no edges that a surface shows.
- **The small brain** lies below at the back. Its folds are much finer than those of the halves.
- **The stem** leads down from the middle and goes on as the `spinal_cord`.
- **Four chambers with fluid** lie inside: one in each half, two in the middle line. Fluid also surrounds the whole brain and fills the grooves.
- Around it all lie thin skins and the bones of the skull.

No two people have the same folds, and the two halves of one person differ too.

## What the software can label

`brain`, as one piece, on CT and on MR. That is all.

Not supported yet, on any kind of image: the halves and their regions, the small brain and the stem as parts, the chambers, the outer and inner tissue, the vessels, the nerves, the eyes. Tools for parts of the brain are named in docs/research/01-segmentation-models.md, and docs/roadmap.md puts them in a later phase. They are not built in.

Say this before a build if the part is already known. If the person wants a part of the brain, ask whether an outer outline is of use to them.

> EN: The software can show the outline of the brain as one piece. It cannot label its parts yet.
>
> ES: El programa puede mostrar el contorno del cerebro como una sola pieza. Todavía no puede identificar sus partes.

## Why the folds are not the person's folds

The label comes from a general model of the whole body. It draws an outline around the brain and rounds off the fine folds, at every tier. With thick slices, the folds between two slices are filled in on top of that. Whenever you show or describe the surface, say:

> EN: The surface of the model is a general outline. It does not show the person's own folds.
>
> ES: La superficie del modelo es un contorno general. No muestra los pliegues propios de la persona.

## Usually cut by the scan

The stem and the `spinal_cord` always. The brain itself when the block of slices stops below the top of the head or above its base.

## Sides

The brain looks much the same mirrored, and a scan of the head holds no heart to check. `brain` has no side of its own, so there is rarely a reason to name one. If someone asks about a half, or to compare the halves, say after the text for questions about health:

> EN: The model has no halves, so it holds nothing to compare.
>
> ES: El modelo no tiene mitades, así que no contiene nada que comparar.

## Present first

`brain`, alone. One structure is an honest model here. Do not fill the picture with fragments of the neck.

Views: `superior`, `left`, `right`, `anterior`. Where `skull` was labelled too, it hides the brain: hide it and say so.

## Its volume

It is the volume of a general outline. What it counts at the edges is not defined for clinical use. Give it only if asked, in the approved words, and never against a reference value.

## Refuse or stop

Decline every question about the inside of the brain, about change between two scans, about age, memory or behaviour, and any comparison of the two halves. The original images and the clinician's report are the place for them. The model holds nothing that could answer.

A picture or model of the head can identify a person. The rule about privacy stands in `part-head-neck`.

## Never say

- A tumour, bleeding, stroke, inflammation, plaques, shrinkage, or that none is visible.
- That the brain is normal, large or small for an age, or that its halves are alike or unlike.
- "Your brain looks like this", without adding that it is a general outline.
- That a flat or smooth place on the surface means something about the person.
