---
name: model-chest
description: How an agent models a chest on copies of the measured model. Ribs as thin slanted tubes in pieces, lobes that must be filled alike, a heart to leave alone, and vessels that branch. Use it when you work on the shapes of ribs, breastbone, lungs, heart or the large vessels of the chest.
license: Apache-2.0
---

# Modelling a chest

`blender-modeller` and `model-eyes` hold the rules of the work. This skill adds what is particular to a chest: many thin bones, a few large soft shapes, and very different answers for the two.

## Sort first

| Kind | Structures | What usually helps |
| --- | --- | --- |
| Ribs | `rib_left_1` and its row, both sides | Little. See below |
| Flat bones | `sternum`, `scapula_left`, `scapula_right` | `fair` with small limits |
| Rib cartilage | `costal_cartilages` | Nothing. It is a group of separate pieces |
| Lungs | The lobes, or `lung_left` and `lung_right` | `rebuild`, all alike |
| Heart | `heart`, `atrial_appendage_left` | Terraces only |
| Vessels and airway | `aorta`, `superior_vena_cava`, `pulmonary_vein`, `trachea` | `fair`; a `bridge` on request |

On a CT with small voxels nothing lies open between the slices. Then clean up and leave the shapes alone.

## Ribs

- **Do not trust the hidden slices alone.** In a test on public CT of the trunk with a known shape, the hidden slices favoured a longer reach for most ribs, and the outer part of their error got larger with it. Do not give ribs a longer `reach` than its default, whatever `hold_out` says.
- **They lose volume with thick slices.** A thin rod that lies in the plane of the slices loses most. `restore_volume` gives the number back and not the shape. Use it only where `volume` is the reason for a refusal.
- **A rib in pieces.** A rib is one bone, so its pieces do belong together, unlike those of a group. A `bridge` can join two of them if the gap is a slice or two. It is always `modelled`, so do it only if the person asked for whole ribs. If the gap is longer, or a piece holds only a few voxels, leave it open.
- `tube` can draw a whole rib again. It takes away the flat cross-section of a rib and gives a round one. Prefer `bridge`.
- **The ends.** At the spine and at the cartilage the label stops short. That is known of the segmentation model. Do not lengthen a rib to its vertebra. A gap there stays.
- Treat the ribs of both sides alike, and no rib alone. A single rib with its own settings stands out and needs a reason from the readings.

## Lungs

The lobes touch along thin, slanted clefts. If two neighbours are filled in different ways, a gap or an overlap opens between them. So choose one way for all lobes of both lungs, tested on two of them, or leave them all. After it, look at one `slice` that crosses a cleft.

The lower edge of the lungs is thin and lies over a dome. It is cut into terraces by thick slices, and that is where `rebuild` then `fair` helps most.

## Heart and vessels

- The heart moved during the scan. Its surface is a blend, and no filling makes it sharper. Remove terraces with `fair` and stop.
- The `aorta` bends over in an arch and gives off branches. `tube` is for unbranched structures: do not use it on an `aorta` that shows its arch.
- Vessels that end inside the chest end where the label ends. That is no gap to bridge.
- Never connect two structures with different names, such as the `heart` and the `aorta`. A `bridge` joins pieces of one structure.

## Shoulder blades

Their flat part is thinner than many voxels. `remesh` removes walls thinner than its `size_mm`, and strong smoothing lets the two faces meet. Holes stay open.

## What to tell the person

Say which kinds you changed and what the gain was, in the words of `gains`. Name every joined rib as `modelled`. Say that gaps in ribs that you left open belong to the labels.

## Never say

- That a rib is broken, healed, whole or missing in the person, because of a gap or a bridge in the model.
- That a vessel is wide, narrow or open.
- That the lungs or the heart look normal in your version, or a volume taken from it.
