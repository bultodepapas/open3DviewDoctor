# GOLD 02 · Repeated review of registered lumbar surfaces

Start with a sealed [GOLD 01](README.md) folder. This experiment retains native patient coordinates and triangle indices. It proposes reversible changes to the disc, vertebral, sacral, canal and cord meshes. Other structures must keep every vertex. The two assemblies remain independently inspectable in the same Blender scene. Review outlines stay separate from anatomy.

## Selection and limits

- Use alternating acquired sections within each series. Pass A samples the parity table in `rescan.py`. Pass B reverses it. A local tangent-plane calculation accounts for the angle between the surface and the acquisition. The signal field reads only the chosen native planes. The prior segmentation, earlier adjustments and registration may already reflect all series.
- Limit each local displacement to less than half the clearance to other parts. Test self intersections at both the standard contact tolerance and a finer tolerance. Taper the displacement back to the prior around rejected triangles and reassess the resulting geometry. Veto changes if the assembled inventory fails its contact checks.
- Compare the accepted A surface, the B proposal and their mean against the prior. Require support on both halves, improvement across series and a penalty for unnecessary change. Revisit retained discs with separate peripheral, cap and common-direction proposals. A higher score cannot identify a tissue boundary. Do not enforce complete contact, erase a dark band or assume that it is all one structure.
- Compute final image agreement using common slices and equal series weights within each part. Every part contributes equally to a group result. Re-intersect both meshes a quarter slice thickness either side of centre against the original image. Use the same common slice set for these three sensitivity calculations. **The final selection uses both halves.** The comparison is retrospective. Sensitivity checks estimate dependence on plane position. They cannot establish clinical accuracy.
- Trace low-signal regions on the acquired axial T2 planes inside the projected canal. Require stable detection across filter settings, two consecutive closed isocontours among 20%, 30%, 40% and 50% of local centre-to-ring contrast, and an unambiguous mutual match in an adjacent plane. Record available native T1 contrast separately. The stricter single 50% trial provides a control. Signal cores can merge, disappear or reflect artefacts. Their identity, continuity, sizes and relationship to other tissues remain undetermined.
- Do not join separate marks. Individual nerve reconstruction in the [Liu et al. dataset](https://www.nature.com/articles/s41597-024-03919-4) used dedicated high-resolution acquisitions and manual annotations. No atlas or volunteer geometry is transferred into this illustration.

## Local sequence

Use the project Python, workstation and Blender setup described in the [lab guide](../README.md). Run from the repository root with private `OLD` and `VOLUMES` paths. Set `TAG` to an unused folder name containing only letters, digits, underscores and hyphens. Keep the first trial and the final folder. Each stage writes fresh outputs and checks the preceding digests.

```sh
umask 077
P=.venv/bin/python
K=experiments/spine-lab/gold
OUT="data/spine-lab/${TAG:?choose a fresh edition}"
A="${OUT}-first"
"$P" "$K/rescan.py" stage "$OLD" "$A" "$VOLUMES"
"$P" "$K/rescan.py" propose "$A" "$VOLUMES"
"$P" "$K/recheck.py" train "$A" "$VOLUMES"
"$P" "$K/recheck.py" freeze "$A" "$VOLUMES"
"$P" "$K/recheck.py" audit "$A" "$VOLUMES"
"$P" "$K/observations.py" "$A" "$VOLUMES"
"$P" "$K/rescan.py" stage "$OLD" "$OUT" "$VOLUMES"
"$P" "$K/rescan.py" reverse "$OUT" "$VOLUMES"
"$P" "$K/paired02.py" "$A" "$OUT" "$VOLUMES"
"$P" "$K/margins02.py" "$A" "$OUT" "$VOLUMES"
"$P" "$K/finish02.py" assemble "$A" "$OUT"
"$P" "$K/observations.py" "$OUT" "$VOLUMES" --persistent
"$P" "$K/recheck.py" manifest "$OUT"
"$P" "$K/finish02.py" audit "$OUT" "$VOLUMES"
bash "$K/blender.sh" "$TAG" build
bash "$K/blender.sh" "$TAG" render
bash "$K/blender.sh" "$TAG" neural
"$P" "$K/publish.py" "$OUT"
"$P" "$K/edition2.py" --compare "$OLD" "$OUT"
"$P" "$K/pack02.py" pack "$OUT"
"$P" "$K/pack02.py" render "$OUT"
```

Open the new local HTML and inspect both the original and overlaid images. Each audit row links to its least favourable paired change. The image and 3D panes have separate display scales. The 3D clipping controls do not alter any surface. Compare indexed vertex displacement with the separate symmetric surface distances. A model-wide mean is diluted by unchanged anatomy. Check the individual structures and all partial warnings.

In Blender read **START HERE**. **Model_view** switches the entire edition. **Show_context** adds the surrounding structures. **Neural_view** isolates the cord and canal (1) or the cord and the separate signal marks (2). A nonzero **MR_card** selects the matching review plane. The neural thumbnail combines the translucent canal and the marks in an unsaved render session. The exported GLB includes only anatomical illustration surfaces. Keep all images, exchanges, logs, scenes, exports and reports private.

Write a local `README.md` in the new folder documenting the actual decisions, disagreements and limitations. Add its sidecar and seal the release. Use a fresh JSON path for any future comparison. The original seal and candidate acceptance rules still apply.

```sh
"$P" -c 'import sys; from pathlib import Path; from trasluz.core.hashing import write_sidecar; write_sidecar(Path(sys.argv[1]))' "$OUT/README.md"
"$P" "$K/edition2.py" "$OLD" "$A" "$OUT"
"$P" "$K/seal_gold.py" "$OUT" --verify
"$P" "$K/seal_gold.py" "$OLD" --compare "$OUT" --scope spine --save "$REPORT"
```

Early GOLD 01 review buttons added one to a slice number that was already one-based. To generate a corrected companion page without changing an earlier seal, run `"$P" "$K/browser.py" --correct "$OLD"` once. The companion is called `review-corrected.html`. Keep the two folders as siblings and the first named `gold-01` to use the convenience link in the second viewer. The seal records file checksums. Retain backups separately.

## Desktop companion

Use the current [desktop controls](../../../docs/guide/viewer.md) with an already sealed GOLD 02 release. From the repository root, set `OUT` to that release in ignored local lab storage and choose a **new sibling directory** for the private companion.

```sh
umask 077
.venv/bin/python experiments/spine-lab/gold/pack02.py desktop "$OUT" "${OUT}-desktop"
```

Open the companion's `index.html` locally. The builder checks the release sidecar, edition name and the display payload against its sidecar and release entry. It refuses an existing destination. The new page embeds the private display data and links to the original downloads. Keep it under the same access restrictions. This operation leaves the frozen files untouched and does not recalculate surfaces, registration or scores.
