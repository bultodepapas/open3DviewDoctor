---
name: mr-brain
description: How to work on an MR of the head. Use it when the chosen series is MR and the brain was labelled without the trunk or the spine, or a person says that it is a brain or head MRI.
license: Apache-2.0
---

# MR of the brain

**Mostly not supported yet.** The software can label the brain as one piece and nothing inside it. Say this before a build if the person has told you that it is a head scan, and let them decide whether an outer outline is of use to them.

> EN: The software can show the outline of the brain as one piece. It cannot label its parts yet.
>
> ES: El programa puede mostrar el contorno del cerebro como una sola pieza. Todavía no puede identificar sus partes.

## Build

Leave `task` out; `total_mr` runs for MR. Diffusion series and other special series rank low or are left out by the rules. That is intended.

## What the images can support

A 3D series with small voxels can reach tier `A`. Series with thick slices give `B`: folds of the surface between two slices are then filled in and not measured. The label comes from a general model of the body, not from one made for the brain, so the fine folds are smoothed at any tier. Do not present the surface pattern as the person's own folds.

## What the software can label here

`brain`. At the lower edge possibly `vertebrae` and `spinal_cord`, partial.

Not supported yet: the lobes, the cerebellum and the brainstem as parts, the fluid spaces, grey and white matter, the vessels, the nerves, the eyes, the skull and the skin. Tools for brain parts are named in docs/research/01-segmentation-models.md and docs/roadmap.md puts them in a later phase. They are not built in.

## Often partial

`brain`, when the block stops below the top of the head or above its base. `spinal_cord` and `vertebrae` always.

## Present first

`brain`, alone. One structure is an honest model here. Do not fill the picture with fragments of the neck.

Views: `superior`, `left`, `right`, `anterior`.

## Privacy

Head images can identify a person, even without a name. The pipeline does not remove the face from the images yet. No picture, image or model of a head leaves this machine. The structure facts that you receive hold no picture.

> EN: A picture of a head can identify the person, so it stays on this computer.
>
> ES: Una imagen de la cabeza puede identificar a la persona, así que se queda en este computador.

## Traps

- **Sides.** The brain looks much the same mirrored, and there is no heart to check. Expect `sides_from_scanner_record` or `sides_unconfirmed`. `brain` has no side of its own, so there is rarely a reason to name one.
- **Few checks.** With one label there is no pair and no row to compare, and brightness is not checked on MR. `consistent` rests on little here. Say so to a clinician.
- **Volume.** It is the volume of a general outline, and what it counts at the edges is not defined for clinical use. Give it only if asked, in the approved words, and never against a reference value.
- **Several contrasts** show the same head differently. The model was made from one of them.

## Refuse or stop

Decline every question about the inside of the brain, about change between two scans, about age, memory or behaviour, and any comparison of the two halves. Offer the images and the clinician's report as the place for them.

## Never say

- A tumour, bleeding, stroke, inflammation, plaques, shrinkage, or that none is visible.
- That the brain is normal, large or small for an age.
- "Your brain looks like this", without adding that it is a general outline.
