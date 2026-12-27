---
name: part-head-neck
description: The head, the face and the neck as a part of the body, whatever kind of image shows them. How they are built, what the software can label, why thin bone has holes in a model, and why a picture of a head stays on this computer. Use it when the images show a head, a face, a throat or a neck.
license: Apache-2.0
---

# The head and the neck

The software supports this part in outline only, and images of a head need the most care with privacy. Be clear about both at the start. The bones of the neck belong to `part-spine`, the inside of the head to `part-brain`.

## How it is built

- **The skull** is made of many bones. Seams join all of them except the lower jaw, which moves. The upper part is a closed bowl of two hard layers with a softer one between them. The face hangs below it in front.
- **Openings and air spaces.** The bones of the face hold the eye sockets, the nose and four pairs of air-filled spaces. The walls between these are among the thinnest bones of the body. At the base of the skull there are many openings, one large one for the `spinal_cord`.
- **The neck** holds a row of seven vertebrae at the back. In front of them runs the `esophagus`, and in front of that the `trachea` with the voice box at its top. The `thyroid_gland` lies like a butterfly across the front of the `trachea`.
- **Vessels.** On each side one large artery goes up and divides in two high in the neck, with a large vein beside it.

## What the software can label

| | On CT | On MR |
| --- | --- | --- |
| Head | `skull` as one piece, `brain` as one piece | `brain` as one piece |
| Neck | The vertebrae, `spinal_cord`, `thyroid_gland`, `trachea`, `esophagus`, the large vessels at its base | The vertebrae, `spinal_cord`, `esophagus` |

Not supported yet, on any kind of image: the jaw and the teeth as separate parts, the air spaces, the eyes, the ears, the skin and the face, the voice box, the salivary glands, the muscles of the neck, lymph nodes. An image of teeth or a jaw gives little or nothing. Say this before a build if the part is already known.

## Thin parts

The thin bone around the eyes and the nose is thinner than the voxels of most scans. It can show holes or vanish. The project measured on phantoms that a plate thinner than one voxel can disappear (docs/accuracy-and-verification.md). So a hole in thin bone of the model is no statement about the bone.

## Usually cut by the scan

A scan of the head cuts the upper vertebrae of the neck, and the skull when it does not reach its base or its top. A scan of the neck cuts the skull, the brain, the collarbones, the upper ribs, the tops of the lungs and the `aorta`.

## Sides

There is no whole heart here, so nothing in the anatomy can confirm left and right, and a head looks much the same mirrored. Give the warning about the sides before you name one.

## Present first

Head: `skull`, then `brain`. Neck: the vertebrae as a row, `trachea`, `thyroid_gland`, the arteries of both sides.

Views: `left` or `right` and `anterior` for the skull. `brain` lies inside `skull` and shows only with `skull` hidden; say so. For the neck, `left` for the row of vertebrae and `anterior` for `trachea` and `thyroid_gland`.

## Privacy

A head can identify its owner, even without a name. This holds for a CT, an MR and an X-ray. Nothing that shows a head leaves this machine: no picture, no video, no model file. The pipeline does not remove the face from the images yet. You may still order a picture that the person looks at here. If they want to send or publish one that contains `skull` or `brain`, say:
> EN: A picture of a head can identify the person, so it stays on this computer.
>
> ES: Una imagen de la cabeza puede identificar a la persona, así que se queda en este computador.

For a neck, offer the same part without the head. The facts about structures that you receive hold no picture.

## Refuse or stop

Decline to compare the two halves of the head. Decline every question about the inside of the skull, the teeth or the air spaces: no structure of the model holds them.

## Never say

- Bleeding, a fracture, swelling, sinus disease, a tumour, or that none is visible.
- That a hole or a gap in the skull is a defect of the bone.
- That the face or skull is symmetric or asymmetric.
- That the model suits dental, surgical or implant planning.
