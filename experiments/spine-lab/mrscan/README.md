# Virtual MRI for GOLD 02 and GOLD 03

Replay a sealed [Blender reference](../gold/GOLD02.md) on the native MR planes. Keep all inputs and outputs in private local storage. The HTML contains original images. The Blender derivative includes the prior private scene. This experiment leaves the reference, default recipe and application unchanged.

Read [signal formation, research and limitations](PHYSICS.md) before interpreting a comparison. A dark simulated disc is a display result. No diagnosis, water content, quantitative T2, validated segmentation or anatomical measurement follows.

## Reproduce a comparison

Use the [local lab environment](../README.md#runtime-and-inputs) from the repository root. This protocol accepts a sealed GOLD 02 or [GOLD 03](../gold03/README.md) scene and its registered stack schema. Use the latter guide for the optional fixed-centre control. Set `GOLD` to its sealed folder, `VOLUMES` to the original sidecar-checked NIfTI folder, `ACQUISITION` to the audited V4 acquisition JSON and `BASE` and `AXIAL` to the V4 registration directories. Use only a trusted local reference. Choose an unused alphanumeric `TAG` for each run.

```sh
umask 077
P=.venv/bin/python
M=experiments/spine-lab/mrscan
OUT="data/spine-lab/${TAG:?choose a fresh tag}"
"$P" "$M/prepare_scan.py" "$GOLD" "$VOLUMES" "$ACQUISITION" "$BASE" "$AXIAL" "$OUT"
bash "$M/blender.sh" "$TAG" extract
"$P" "$M/slabs.py" "$GOLD" "$OUT"
"$P" "$M/scanner.py" "$OUT" "$VOLUMES"
"$P" "$M/residuals.py" "$OUT" "$VOLUMES"
bash "$M/blender.sh" "$TAG" pack
"$P" "$M/review.py" "$OUT" "$OUT/index.html"
```

1. The preparation stage verifies the release, original hashes, timing audit, frame counts, geometry and registration. Use the V4 audit created for these inputs. Earlier audit files do not carry a full source identity.
2. The offline macOS wrapper opens a copy with embedded scripts disabled. Read evaluated world vertices in LPS millimetres. Reject differences from the sealed triangles and world positions beyond the Blender round-trip tolerance. Only the GOLD 02 assembly contributes signal.
3. The geometry cache contains the slab-integrated material fields. The main scanner generates the three intensity models. The audit independently checks every saved original, support mask and simulated frame against native volumes. It recomputes the overall even-plane mean absolute error from the exported arrays.
4. The packer reopens the Blender derivative and verifies unchanged world geometry, colour switches, mutual exclusion of images, UV coordinates, packed simulated image hashes and pixel centres. On a failed run retain the logs and use a fresh folder.

## Vary the experiment without opening source images

After the slab stage, `pulse.py` only uses the material cache and checked metadata. Select a registered stack. Optional `--tr`, `--te`, `--ti` and `--center LEVEL=MS` use milliseconds. Zero TI disables inversion. Keep the acquisition timing fixed for a matched comparison. The example below uses invented inputs to illustrate contrast sensitivity. It changes only one central T2 parameter. Seeds and Fourier apertures are identical.

```sh
"$P" "$M/pulse.py" "$OUT" "$OUT/short" source --center L5_S1=50 --noise .023 --bandwidth .78 --seed 31
"$P" "$M/pulse.py" "$OUT" "$OUT/long" source --center L5_S1=145 --noise .023 --bandwidth .78 --seed 31
"$P" "$M/review.py" "$OUT" "$OUT/experiment.html" --pulses "$OUT/short" "$OUT/long"
```

## Inspect

- Open the standalone HTML locally. Choose a stack, a disc and a slice. The left pane contains the windowed acquisition. The centre displays simulated magnitude. The right pane codes clipped model minus original in blue for negative and orange for positive values. Hatching marks unsupported areas. **Ensayo T2** replaces the two right panes with the optional pulse pair. The lower series table opens the highest-error even slice per series over all supported pixels.
- In `scanner.blend`, read **START HERE**. Select **MR_card** in Solid shading with Texture colour. Switch **Sim_view** between the original packed card and the synthetic one. The previous card window can differ. Use the HTML for matched windows. **Disc_signal** toggles a uniform grey per GOLD 02 disc based on the illustrative sagittal centre amplitude. Keep scripts disabled. Cards and material values are snapshots.
- In `grids/`, paired synthetic and support NIfTIs retain the original series affine. In `residuals/`, signed differences share that grid. Apply the support mask before analysis. Optional pulse NIfTIs use the registered GOLD frame. Each frame has the same pixel indices as the corresponding source plane. Do not mix the two patient frames without the registration.
- Inspect `geometry.json`, `results.json`, `residuals.json` and `reopened.json` for exclusions, display amplitudes, paired errors, plane numbers and Blender checks. The RGB files with suffixes `-sim` and `-mask` are encoded channels for the viewer. Use `-local.png` for a grayscale preview. Black outside the model is padding.

Run `.venv/bin/python -m pytest -q experiments/spine-lab/mrscan` for local phantom tests. No Blender installation, network or private images are required for them.

## Audit the dark rim separately

Use the [anatomy atlas](../../../docs/research/17-disc/README.md) for interpretation. Run the following on an existing simulation. Use a new private directory. Neither stage changes the reference, weights or previous viewer.

```sh
mkdir -m 700 "$REVIEW"
"$P" "$M/rim_review.py" build "$OUT" "$REVIEW/planes.json"
"$P" "$M/rim_review.py" render "$REVIEW/planes.json" "$REVIEW/index.html"
```

The standalone page uses a windowed source frame, whole-disc and neighbouring bone triangle intersections, and the two simulated disc contributions. Select a level, then a stack. Only frames with nonzero displayable model weight at that level are offered. The plane switch moves the geometric intersection by one quarter of the physical slice thickness either way. Source pixels and integrated weights stay fixed. Pixel centres map to the middle of canvas pixels. The third panel displays the difference between whole and central weight in green and the central contribution in purple. Both are geometric priors. Examine the untouched panel for contrast beyond the model. Neither a missing contribution nor a gap between lines identifies a tissue or authorises a contour change.
