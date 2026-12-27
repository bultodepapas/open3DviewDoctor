---
name: part-spine
description: The spine as a part of the body, whatever kind of image shows it. How it is built, how its levels are named and why a name is an estimate, what a scan usually cuts, which parts are thin, and what to present first. Use it when the images show the neck, the chest or the lower back part of the spine.
license: Apache-2.0
---

# The spine

## How it is built

- **A row of bones with discs between them.** In most people there are seven vertebrae in the neck (C1 to C7), twelve in the chest (T1 to T12), each of those with a pair of ribs, and five in the lower back (L1 to L5). Below them lies the `sacrum`, which is several vertebrae grown into one bone, and below that the tailbone.
- **A vertebra has two parts.** In front is the body: a short, thick block with a flat plate on top and one below. Behind it is the arch, a ring of thin bone around the canal. From the arch stand the processes: one to the back, one to each side, and two pairs that meet the neighbours in small joints.
- **A disc** lies between the plates of two bodies. It is named after both, for example L4-L5. The first two vertebrae of the neck have no disc between them and are shaped unlike all others.
- **The canal** runs through the arches. It holds the `spinal_cord`, the fluid around it and the nerve roots. The cord ends in the upper part of the lower back; below that the canal holds nerve roots only.
- **Seen from the side the row is curved**: forward in the neck, backward in the chest, forward in the lower back. Seen from the front it is close to straight. The model shows the row as the person lay in the scanner.
- **The sizes change along the row.** The bodies grow from the neck down. That a lower body is larger than an upper one in the model says nothing by itself.

## What the software can label

On CT each vertebra, on MR also the discs and the canal. The skills `ct-spine` and `mr-spine` give the keys. Not supported yet, on any kind of image: single nerve roots, the ligaments, and the small joints or other parts of a single vertebra as structures of their own. Beside a build, say:

> EN: The software cannot label single nerve roots, ligaments or the small joints of the spine yet.
>
> ES: El programa todavía no puede identificar por separado las raíces nerviosas, los ligamentos ni las articulaciones pequeñas de la columna.

## Levels are counted, not read

The software names a vertebra by counting from an end that it recognises: the top of the neck or the `sacrum`. A regional scan often shows neither. Some people have one vertebra more or less than most, or one whose shape lies between two regions. So the whole row of names can be off by one. The check behind the reason `order` looks for skipped, doubled or swapped names; it cannot notice a row that is shifted as a whole.

- Say "labelled as" with every level. The name of each vertebra carries the words "estimated level". Do not drop them.
- If a person brings a level from their report, you may show the structure with that name, with the sentence below. If the two differ, do not decide which is right. The report has priority.
- Never count along the model yourself, and never correct a name.

> EN: The software named the levels itself, by counting. Check them against the images or the report before relying on the name of a single level.
>
> ES: El programa nombró los niveles por su cuenta, contando. Compruébelos con las imágenes o el informe antes de fiarse del nombre de un solo nivel.

## What is thick and what is thin

| Part | In a model |
| --- | --- |
| Bodies, and the plates between body and disc | Large and compact. The most reliable surfaces |
| Discs | Bounded above and below by the plates. Their rim is the least certain part of them |
| Arches and processes | Thin. They break up, merge with a neighbour or go missing when the slices are thick |
| The small joints | They lie inside the labels of the vertebrae. Neighbours may touch there in the model where the images show a gap |
| Canal and cord | Long tubes, hidden by the bones in most views |
| Ribs, where the chest part is shown | Thin and curved. A scan that is not wide cuts them |

A process that is missing or in pieces says something about the images and the labels. It says nothing about the bone. Do not describe the space between two bones.

## Usually cut by the scan

The highest and the lowest vertebra, the cord, the canal, the long muscles of the back and the large vessels in front of the spine go on above and below. A block of few sagittal slices also cuts the sides. Say it once for all of them, not as a list of warnings.

## Present first

The vertebrae and the discs, then the canal and the cord, then the `sacrum`. Muscles and vessels only when asked. Leave out the organs at the side of the field.

Views: `left` or `right` for the row and its curves, `posterior` for the arches and processes. The canal is hidden by the bones and the cord by the canal: hide the outer ones for a second view and say so. `render_context` with the vertebrae or the discs in `focus` keeps the rest as faint orientation.

## Sides

A spine scan seldom holds a whole heart, so left and right are seldom confirmed. People who have a spine exam care about the side. Give the warning about the sides before you name one, every time.

## Refuse or stop

Decline heights of discs, widths of the canal, angles of the curves, and any comparison of one level with another or with what is usual. The report holds none of these, whoever asks, and no tool measures one.

## Never say

- A hernia, a bulge, a narrowing, a pinched nerve, a slip, a fracture, wear, inflammation, scoliosis, a curve that is too large or too small, or that none of these is there.
- That a vertebra, a disc or the canal is normal, flat, thin, worn or out of line, or lower or more tilted than its neighbours.
- A level name of your own, a correction of the software's count, or a name without saying that it is estimated.
- That a gap or contact between two bones means something, or that levels are certain enough for an injection, an operation or a plan.
- Anything that links the model to pain, numbness, weakness or a treatment.
