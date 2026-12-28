# GOLD 03 · Whole-disc rim experiment

Start with a sealed [GOLD 02](../gold/GOLD02.md) parent. Read the [illustrated anatomical review](../../../docs/research/17-disc/README.md) first. Everything generated below belongs in ignored, private local storage. Keep embedded scripts disabled. Treat each surface as a display hypothesis. These comparisons cannot identify tissue, water content, nerve contact or a clinical finding.

## What changes

A brighter centre can end inside a whole disc. In the human [axial comparison](../../../docs/research/17-disc/index.html#f1), examine the low-signal band against the gross section. Contrast the [sagittal interface](../../../docs/research/17-disc/index.html#f2) with [Martins et al.](../../../docs/research/17-disc/index.html#f16). The anatomy informs the search direction and protected sectors. No donor geometry is copied.

1. Search outwards in registered T2 planes at two contrast scales. Discount a brighter intervening ridge. Weight by projection and slab position. Taper motion toward vertebral faces and the canal. Screen three amplitudes, limit displacement near adjacent surfaces and roll back local folds. This search cannot correct an overextended original rim. One view can drive a local change.
2. Compare candidate edges in alternating native planes. Separately, integrate slab fractions in a fixed strip extending from 1 mm inside the previous projected boundary to 3.1 mm outside. Estimate local interior and exterior intensity using disjoint inner and distant samples. Only darker-inside sectors with adequate contrast contribute. This appearance test can reward unrelated dark material. It uses image-derived context and differs from the virtual scanner.
3. Require positive gains above 0.1 edge points in both parity groups and positive mean error reductions for both T2 and the pooled T1/STIR group. Require at least two series per family. Choose by mean edge gain among eligible edits. Keep the parent if none qualifies. The thresholds are exploratory. The proposals and selection use the same study. All scores are retrospective.
4. Repeat contact checks and compare common sections at nominal depth and a quarter of the slab thickness in either direction. Inspect the worst slice for each edited structure. Retain uncertain seams and report them. A preserved bone interface does not imply physiological contact.
5. In Blender, Model_view switches between the current and previous surfaces. With Model_view and Neural_view at zero, Disc_view 1 isolates sagittal cutaways in Material Preview from +X. Each cut uses its own mesh centre. The graded texture follows the scanner's geometric central weight. The helpers have no Part property and stay out of the GLB and scanner extraction.

## Build a private comparison

Use the [local environment](../README.md#runtime-and-inputs). From the repository root set OLD to a sealed parent, VOLUMES to its verified NIfTI directory and TAG to a fresh private folder name. Use the same workstation and coordinate conventions throughout. The Blender wrapper requires local offline macOS Blender Python.

```sh
set -eu
umask 077
P=.venv/bin/python
K=experiments/spine-lab/gold
X=experiments/spine-lab/gold03
G="data/spine-lab/${TAG:?choose a new tag}"
"$P" "$X/outlines.py" stage "$OLD" "$G" "$VOLUMES"
"$P" "$X/outlines.py" propose "$G" "$VOLUMES"
"$P" "$X/rim_pairs.py" "$G" "$VOLUMES"
"$P" "$X/assemble.py" assemble "$G"
"$P" "$K/finish02.py" audit "$G" "$VOLUMES"
"$P" "$K/observations.py" "$G" "$VOLUMES" --persistent
"$P" "$X/assemble.py" manifest "$G"
"$P" "$X/section.py" "$G"
for mode in build render neural discs
do
  bash "$K/blender.sh" "$TAG" "$mode"
done
PYTHONPATH="$K" "$P" -c 'from pathlib import Path; import sys; from publish import export; export(Path(sys.argv[1]))' "$G"
"$P" "$K/edition2.py" --compare "$OLD" "$G"
"$P" "$K/pack02.py" pack "$G"
"$P" "$K/pack02.py" render "$G"
```

Open the local comparison, inspect the original frames, verify the toggles and record limitations in a private README.md inside the new folder. Review the original contours and individual decreases before sealing.

```sh
"$P" -c 'from pathlib import Path; import sys; from trasluz.core.hashing import write_sidecar; write_sidecar(Path(sys.argv[1]))' "$G/README.md"
"$P" "$X/assemble.py" release "$OLD" "$G"
```

## Separate geometry from contrast

Follow [Virtual MRI](../mrscan/README.md) in fresh locations for both editions. Set PARENT_SCAN and SCAN to those checked outputs. Set CONTROL_TAG to another unused tag. Keep the same original volumes and acquisition audit. Use a separate output for the fixed-centre control.

```sh
M=experiments/spine-lab/mrscan
C="data/spine-lab/${CONTROL_TAG:?choose a new control tag}"
"$P" "$X/compare_signal.py" "$PARENT_SCAN" "$SCAN" "$VOLUMES" "$G" --fixed-core
"$P" "$X/fixed.py" "$PARENT_SCAN" "$SCAN" "$G" "$C" "$VOLUMES"
"$P" "$M/residuals.py" "$C" "$VOLUMES"
bash "$M/blender.sh" "$CONTROL_TAG" pack
"$P" "$M/review.py" "$C" "$C/index.html"
"$P" "$X/verify_control.py" "$PARENT_SCAN" "$SCAN" "$C"
```

The four columns in control.json are the previous model, the new model at previous amplitudes, the recalibrated new model and a control with previous amplitudes and central contributions. The control preserves the new projected disc total. It caps the previous centre at that total and assigns the remainder to the rim. This operation is on integrated sample weights. It does not define a new 3D nucleus. Disc_view continues to show the independent geometric gradient. Use MR_card with Sim_view for the control.

Compare only even-numbered planes and common valid pixels. Per-level rows additionally require the same dominant disc and at least 65 percent disc contribution in both versions. Report gains and losses in supported samples separately. The saved grids check columns one, three and four. The second column is a numerical control only. Similar error on shared support can conceal differences outside it.

Run `.venv/bin/python -m pytest -q experiments/spine-lab/gold03` for synthetic checks.
