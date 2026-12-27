---
name: ct-trunk-whole-body
description: How to work on a CT that covers chest and abdomen together, up to the whole body. Use it when the chosen series is CT and both the chest and the abdomen lie inside the scan, or a person says that it is a trunk or whole-body CT.
license: Apache-2.0
---

# CT of the trunk or the whole body

This is the kind of scan the pipeline fits best, and the one with the most structures. The work is to choose, not to list.

## Build

Leave `task` out; `total` runs for CT. A long scan takes longer than a regional one. On `running`, wait and repeat the same call. If the graphics memory is not enough, the pipeline falls back by itself; its last step is a low-resolution preview, which puts every structure in `check_with_care` with the reason `gate_3`. If all structures carry that reason, say that a person should look in the report file.

## What the images can support

Tier `A` with thin slices, else `B`. Long scans are often stored with thicker slices, and a thinner series of the same scan may be in the study. The rules already prefer it. If `list_series` shows only thick stacks, ask whether the person has the complete set of files.

## Reading a long report

`get_report` returns 25 structures per page, and this kind of scan fills several pages. In one measured run on a public CT of this kind the pipeline produced 108 structures (docs/infrastructure.md). Read all pages before you state anything about the whole. Then group:

1. Organs of the chest: the lung lobes, `heart`, `trachea`, `esophagus`.
2. Organs of the abdomen: `liver`, `spleen`, `pancreas`, `stomach`, both kidneys, bowel, `urinary_bladder`.
3. Large vessels: `aorta`, `superior_vena_cava`, `inferior_vena_cava`, `portal_vein_and_splenic_vein`.
4. Bones: vertebrae, ribs, `sternum`, `sacrum`, shoulder and hip bones.
5. Muscles.

Give the counts per state for the whole report, then speak about one group at a time.

## Often partial

At the top: `skull`, `brain`, the neck vessels, the arms. At the bottom: `femur_left`, `femur_right`, the hip muscles. At the sides: `humerus_left` and `humerus_right`, because the arms often leave the field.

## Present first

One region at a time, at most six structures. A good opening: `heart`, `liver`, `spleen`, both kidneys, `aorta`. Ask which region the reader wants next, and do not pick one for a medical reason.

Views: `anterior` with the ribs, `sternum` and `costal_cartilages` hidden for the organs; `posterior` for spine, ribs and shoulder blades; `left` for the length of the spine. Say what is hidden. A turntable suits the skeleton, if a studio job is wanted.

## Traps

- **Sides.** A whole `heart` lets the software check its shape against a mirrored source. If a limit about sides is listed all the same, say it.
- **Vertebrae and ribs** come as rows with numbers. The reason `order` means that a name in the row may be wrong, and a wrong one often shifts its neighbours. Speak about the row, not about one level.
- **Bowel** names are weak: `colon`, `small_bowel` and `duodenum` get confused (docs/research/01-segmentation-models.md).
- **Children.** Published results of the segmentation model are lower for children (docs/research/01-segmentation-models.md). If a person says that the scan is of a child, say that the limits of the software are less well known there, and that a guardian decides about sharing.
- **PET/CT.** Only the CT part is used. The other part is in `unsupported-modalities`.
- **Missing organs** in such a full model are striking. Say "was not labelled", nothing more.

Not supported yet: forearms, hands, lower legs and feet, even when the scan covers them.

## Refuse or stop

If someone asks for a summary of "everything that is wrong" or "everything that is fine", use the text for questions about health in the core rules. A long list of `consistent` structures must never be offered as an answer to that.

## Never say

- That the whole body was checked, screened or cleared.
- A count of consistent structures as a sign of health.
- Metastases, tumours, nodes, fractures, or that none is visible.
- Which region deserves a closer look.
