---
name: model-head-neck
description: How an agent models a head or a neck on copies of the measured model. Why holes in thin bone stay open, which operations destroy a thin plate, and how to treat the vessels, the airway and the gland of the neck. Use it when you work on the skull or on structures of the neck.
license: Apache-2.0
---

# Modelling a head or a neck

`blender-modeller` and `model-eyes` hold the rules of the work. This skill adds what is particular here: a bowl of thin bone, and a bundle of tubes. For the vertebrae, call `get_skills` with `region` `spine` if the person asked for them; for `brain`, with `region` `brain`.

Nothing was measured on heads with these tools. Rely on the hold-out test and on your looks.

## The skull

Two surfaces run close together, one outside and one inside, and there are real openings. That decides everything:

- **A hole stays a hole.** You cannot tell an opening that belongs there from a place where thin bone was lost between voxels. Neither can the scripts. Do not close any. In particular `remesh` closes small holes without asking, and removes walls thinner than its `size_mm`.
- **Smoothing works on both faces.** Where the bone is thin, they can meet. The reasons `crosses_itself` and `removed` then appear. Use `smooth` with a `limit_px` of 0.25 or less, or none at all.
- **The bowl on top** is the easy part. With thick slices it shows terraces: test `rebuild` with `hold_out`, then `fair`.
- **The top closes between the last slices.** With axial slices the crown lies nearly flat in a slice, so its height is the least certain place of the whole skull. Do not round it further with a longer `reach` because it looks better.
- **The face** is made of the thinnest walls. Leave it as it was measured.
- `bridge` is not for the skull. Pieces of it are parted by thin bone that the voxels did not hold.

Do not add teeth, a jaw, a nose or skin. The label holds none of them, and a face would also be a likeness of a person.

## The neck

| Structure | Kind | What to do |
| --- | --- | --- |
| `common_carotid_artery_left`, `common_carotid_artery_right`, `subclavian_artery_left`, `subclavian_artery_right` | Thin tubes, often in pieces | `fair` with small limits. A `bridge` only for a gap of a slice or two, and only on request |
| `trachea` | A wide tube, unbranched above the chest | `rebuild` if it wins the test, then `fair` |
| `esophagus` | A flat, soft tube with weak borders | Leave it. In tests on public scans no way of filling came closer than the pipeline's own |
| `thyroid_gland` | Two lobes with a thin strip between them | If it is in two pieces, leave the two pieces |

The vessels of both sides get the same steps. Two vessels that run side by side must not touch after your work unless they did before: look at one `slice` through the middle of the neck.

`ghost` can carry a vessel or the `trachea` on past the first or last slice, if the person asked for it.

## What to tell the person

Say which kinds you changed and what the gain was, in the words of `gains`. Say that openings in the bone of the model were left as they are, because nobody can tell from the labels which of them belong there.

## Never say

- That an opening was repaired, closed or healed, or that bone is missing in the person.
- That a vessel is open, narrow or blocked, because of a gap or a bridge in the model.
- That the model shows how the person looks.
