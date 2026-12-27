---
name: ct-trunk-whole-body
description: What holds only for a CT that covers chest and abdomen together, up to the whole body. How to read a report of many pages, how to choose what to show, and what a long scan does to the build. Use it when the chosen series is CT and both the chest and the abdomen lie inside the scan, or a person says that it is a trunk or whole-body CT.
license: Apache-2.0
---

# CT of the trunk or the whole body

`kind-ct`, `part-chest` and `part-abdomen-pelvis` hold here together. This is the kind of scan the pipeline fits best, and the one with the most structures. The work is to choose, not to list.

## Build

A long scan takes longer than a regional one. On `running`, wait and repeat the same call. If the graphics memory is not enough, the pipeline falls back by itself; its last step is a low-resolution preview. Then `preview_model` is among the `warnings`, and every structure is in `check_with_care`. Say the warning first.

Long scans are often stored with thicker slices, and a thinner series of the same scan may be in the study. The rules already prefer it. If `list_series` shows only thick stacks, ask whether the person has the complete set of files.

## Reading a long report

`get_report` returns 25 structures per page, and this kind of scan fills several pages. In one measured run on a public CT of this kind the pipeline produced 108 structures (docs/infrastructure.md). Read all pages before you state anything about the whole. Then group:

1. Organs of the chest: the lung lobes, `heart`, `trachea`, `esophagus`.
2. Organs of the abdomen: `liver`, `spleen`, `pancreas`, `stomach`, both kidneys, bowel, `urinary_bladder`.
3. Large vessels: `aorta`, `superior_vena_cava`, `inferior_vena_cava`, `portal_vein_and_splenic_vein`.
4. Bones: vertebrae, ribs, `sternum`, `sacrum`, shoulder and hip bones.
5. Muscles.

Give the counts per state for the whole report, then speak about one group at a time.

## Often partial

Here the organs are whole and the ends are cut. At the top: `skull`, `brain`, the neck vessels, the arms. At the bottom: `femur_left`, `femur_right`, the hip muscles. At the sides: `humerus_left` and `humerus_right`, because the arms often leave the field.

Forearms, hands, lower legs and feet are never labelled, even when the scan covers them.

## Present first

One region at a time, at most six structures. A good opening: `heart`, `liver`, `spleen`, both kidneys, `aorta`. Ask which region the reader wants next, and do not pick one for a medical reason.

Views: `anterior` with the ribs, `sternum` and `costal_cartilages` hidden for the organs; `posterior` for spine, ribs and shoulder blades; `left` for the length of the spine. Say what is hidden. `render_turntable` suits the skeleton.

## Traps

- **A question about one part**, such as the spine or a hip, that `identified` does not list: call `get_skills` again with that `region`, because the person named it. The skill for that part comes with it.
- **Missing organs** in such a full model are striking. Say "was not labelled", nothing more.

## Refuse or stop

If someone asks for a summary of "everything that is wrong" or "everything that is fine", use the text for questions about health in the core rules. A long list of `consistent` structures must never be offered as an answer to that.

## Never say

- That the whole body was checked, screened or cleared.
- A count of consistent structures as a sign of health.
- Metastases, tumours, nodes, fractures, or that none is visible.
- Which region deserves a closer look.
