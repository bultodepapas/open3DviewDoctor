---
name: kind-ct
description: What holds for every CT, whatever part of the body it shows. How CT images are made, what they can support, which task runs, which checks rest on them and which traps belong to CT. Use it when the series that a model is built from is a CT.
license: Apache-2.0
---

# CT, whatever it shows

A CT is a stack of slices whose brightness has a fixed scale: the same material gives the same number in every scanner. Bone and air stand out sharply. Soft organs lie close together on that scale, and what separates them is often a contrast agent. The skill for the part of the body says what can be labelled there. This one says what follows from the kind of image.

## What the images can support

- Most CT series have small voxels in all three directions. Then tier `A` is possible, and `best_tier` in `list_series` says whether it is. Read it; do not assume it.
- A series with thick slices, or one stored with lossy compression, stays at `B`. The reasons in `list_series` are finished sentences. Quote them.
- **Bones and air-filled organs have the surest borders.** Where two soft organs touch, their shared border is less certain than their free surfaces, and more so without contrast agent. The tier does not express this. Say it in general terms when someone asks how exact a border is.
- **The segmentation model works on a coarser grid of its own.** A surface does not reach the detail of a thin-slice series, thin plates of bone can break up, and two bones that nearly touch may touch in the model. So tier `A` is about the images and no promise of fine detail.

## Which series was used

A study usually holds the same scan several times: thin and thick, sharp and soft, at different moments after contrast agent. The rules choose one stack. The software does not tell a sharp series from a soft one, or one moment after contrast from another, and the tools do not say whether contrast was used. Do not guess it, and do not mention it unless the person does.

## The task

Leave `task` out; `total` runs for CT. It labels the organs of the trunk, the large vessels, single vertebrae and ribs, `skull`, `brain`, the bones of shoulder and hip, the upper arm and thigh bones, and some muscles. The skills for the part and for this pair name what is missing there.

## What the checks rest on

- **Brightness.** Because the scale is fixed, a script can check that a structure labelled as bone is as bright as bone. This check exists for CT only. Its reason is `intensity`.
- **Sides.** With a whole heart in the scan, its shape tells a mirrored scan from one that is not: the one check that exposed mirrored scans in the project's measurements (docs/accuracy-and-verification.md). Without a whole heart, expect `sides_from_scanner_record` or `sides_unconfirmed`.
- **Scale.** Sizes in millimetres come from the file. If the scale is not confirmed, the report says so and holds no sizes.

`consistent` therefore rests on more checks for a CT than for any other kind of image. It still means that the checks found no contradiction. It does not mean that a person looked.

## Traps of the kind

- **Contrast agent.** Vessels and organs change their brightness with it. The same organ can be labelled well at one moment and poorly at another. Do not compare volumes between two series.
- **Metal.** Screws, plates, artificial joints and dental work throw streaks. The software neither detects nor labels metal, surfaces near it are not dependable, and the model may show bone where metal is. The report does not mark it. If the person mentions metal, say this.
- **Breathing and heartbeat** blur edges. The software does not detect that. Do not offer it as the explanation of a rough surface; say that the reason is not known.
- **Children.** Published results of the segmentation model are lower for children (docs/research/01-segmentation-models.md). If a person says that the scan is of a child, say that the limits of the software are less well known there, and that a guardian decides about sharing.
- **The table, clothing and tubes** are in the images. They are not labelled and not part of the model.
- **A planning view** looks like an X-ray. It belongs to the CT and is not used: `list_series` gives it the reason `localizer`.
- **Position.** People lie with the arms up or down, on the back or on the front. The model shows the body as it lay.

## Never say

- The brightness of a structure, or what a brightness means.
- That a structure takes up contrast agent, or does not.
- That the dose, the quality or the technique of the scan was good or bad.
- Anything about what the streaks of metal hide.
