---
name: mr-brain
description: What holds only for an MR of the head. That one outline is the whole model, which series can carry it, and on how few checks it rests. Use it when the chosen series is MR and the brain was labelled without the trunk or the spine, or a person says that it is a brain or head MRI.
license: Apache-2.0
---

# MR of the brain

**Mostly not supported yet.** `part-brain` says what is missing and which sentence to use. `kind-mr` says what the slices leave open. This skill adds what holds only for the two together. For what is shown and shared of a head, the rule about privacy in `part-head-neck` applies; without that skill: no picture, video or model file of a head leaves this machine.

## What the software can label here

`brain`. At the lower edge possibly `vertebrae` and `spinal_cord`, partial. The skull and the skin are not labelled on MR.

## What the images can support

Studies of the brain often hold a 3D series with small voxels, which can reach tier `A`, beside series with thick slices, which give `B`. The rules prefer the first. The tier is about the images: the outline is general at both.

Several series show the same head with different contrasts. The model was made from one of them.

## On how little `consistent` rests

There is one label. So there is no pair and no row to compare, and brightness is not checked on MR. Say so to a clinician.

## Never say

- That one series shows the brain better or shows something that another does not.
- What a contrast is used to look for in the brain.
