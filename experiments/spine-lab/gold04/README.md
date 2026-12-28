# GOLD 04 · Image-linked lumbar comparison

This experiment preserves the [GOLD 03](../gold03/README.md) geometry for comparison and keeps the earlier [illustrative guides](../neural03/README.md) in a separate opt-in browser layer. The current model never joins signal candidates into paths. Use it with the acquired images open. It cannot establish tissue identity, nerve continuity, contact, clearance, or clinical accuracy.

## Open an edition

Open the private `index.html` locally in a browser with WebGL 2 and gzip decompression. Click a point on a registered image to locate it in the 3D frame. Toggle the outlines to inspect the clean image. A full 3D view projects structures from many depths. The lines on the image intersect a single central plane. The acquisition averages a finite thickness. Images outside the accepted registration remain available for context without a spatial link.

Open `gold04.blend` with automatic script execution disabled. Read the packed START HERE text and use Scene Properties → Custom Properties. No add-on is required.

| Control | Interpretation |
| --- | --- |
| MR_card | Zero shows the assembly. A positive index selects a packed image and its camera. Use camera view or F12. |
| Model_view | Zero selects the current surfaces. One selects the parent. Image section overlays require zero. |
| Section_view | Zero shows a clean card. One adds true intersections. Two also shows the prior inferior disc where present. |
| Signal_view and Region | Enable optional unassigned signal and select one 3D patch. On a card the intersecting patch outlines appear together. |
| Neural_view | Isolate the partial cord and central space proxy in the assembly. |
| Mark_view | Add repeated axial T2 intensity marks at one. Include single-plane responses at two. |
| Show_context | Show cropped surrounding surfaces and open sheets in the assembly. |

Slate indicates approximate coverage limits on selected surfaces. Closures, strip edges and gaps may result from masking. Other context can also end abruptly. The assembly legend is rendered. Read START HERE when orbiting in Solid view. A card export alone omits its key. Use the companion caption in the viewer with the same card and layer controls. Turn off marks to disambiguate a nearby space outline. Recompute sections after any mesh edits.

## Rebuild in private storage

Use the [lab runtime](../README.md#runtime-and-inputs). Work from the repository root with a verified GOLD 03 directory `OLD`, its corresponding Neural directory `NEURAL` and the original registered volume folder `VOLUMES`. Keep the source, reviewed pixel locations, evidence, logs, run names and outputs private. Use a new tag for every attempt. Each path below is relative to the repository root.

```sh
umask 077
P=.venv/bin/python
J=experiments/spine-lab/gold04
D=data/spine-lab
mkdir "$D/$FIRST" "$D/$SECOND" "$D/$THIRD"

build_review_scene() {
  "$P" "$J/sections04.py" "$OLD" "$D/$1" &&
    bash "$J/offline.sh" "$1" build
}

"$P" "$J/refine04.py" "$OLD" "$D/$FIRST" "$VOLUMES"
"$P" "$J/signals04.py" "$OLD" "$NEURAL" "$D/$FIRST" "$VOLUMES"
build_review_scene "$FIRST"
```

Inspect the candidate before each next step. Give a **fresh reviewer** a read-only offline packet with the current scene, `gold.npz`, `local.npz`, native images, card transforms, registration, matching volumes and a SHA-256 map. Withhold earlier reports and modelling code. See the [review brief](REVIEW.md).

Create a private JSON file with the exact SHA-256 of the reviewed Blender file as `scene`. For the second step, `patches` holds reviewed L5 interface locations and optional `tip` holds a weakly supported rim point. Each locator is a four-item array of series key, one-based slice, zero-based column and row. A missing tip leaves the proposal unchanged. After a separate review of that scene, create another JSON file with its own digest and an `inferior` locator for the third step. Write checksums with `trasluz.core.hashing.write_sidecar`. Do not force an edit when the required feature is absent.

```sh
"$P" "$J/second04.py" "$OLD" "$D/$FIRST" "$D/$SECOND" "$VOLUMES" "$FEEDBACK_A"
build_review_scene "$SECOND"
# Pause for the next independent review and prepare FEEDBACK_B.
"$P" "$J/arc04.py" "$OLD" "$D/$SECOND" "$D/$THIRD" "$VOLUMES" "$FEEDBACK_B"
build_review_scene "$THIRD"
# Audit the new scene from scratch. Rebuild in a fresh folder if needed.
for action in paths detail exits; do bash "$J/offline.sh" "$THIRD" "$action"; done
OUT="$D/$THIRD"
"$P" "$J/viewer04.py" pack "$OLD" "$OUT" "$NEURAL"
```

Copy each independent report, its coverage CSV and linked files into a flat `audit-NN` directory under `OUT`, starting with 01. Copy that reviewer's input hash map as `input.json`. Include the original English `AUDIT.md`. The CSV must have a row per source card with `series` and `slice` columns. The final review must refer to exactly the scene and meshes being released. Write a private `README.md` with the scope and limits. Optionally provide an offline `review.html` before rendering the viewer.

```sh
"$P" "$J/viewer04.py" render "$OUT"
"$P" "$J/release04.py" seal "$OLD" "$OUT"
"$P" "$J/release04.py" verify "$OLD" "$OUT"
"$P" -m pytest experiments/spine-lab/gold04
```

The [gallery builder](../gallery.py) accepts the label `GOLD 04` with a verified release and matching GOLD 03 reference. Its generic preview shows the surface inventory. Use the full viewer or Blender for limits, native images and signal inspection. Keep gallery production local. A checksum records identity and requires a trusted producer.

## What changes a mesh

- The first proposal samples posterior signal transitions with a local displacement budget. A near-interface lock protects contacts. Compare a prior and three strengths across sagittal contrasts, retaining the prior if the fitting series or the mean check score worsens. Archive secondary muscle components separately.
- The second step checks detached small bone components separately from coincident seams. Apply a shared compact displacement field to paired interfaces and roll back a reviewed tip toward an intermediate proposal. Reject folds or unintended movement of another structure.
- The third step compares five lower-rim candidates, including zero displacement. Test fixed rays in two search windows. Require sagittal T1 and T2 improvement, axial corroboration, and stable adjacent checks. Central STIR disagreement limits the edit to half range. The narrow search vetoes degradation where it yields comparable data. Missing support can force retention.
- The contrast layer uses original slabs without through-gap interpolation, with spatial and local signal gates. Single-plane T2 responses need compact closed loops stable at two smoothing scales. These may be artefacts. Unmarked areas can still contain structures.
- Check mesh validity and pairwise conflicts. Reopen the saved scene and verify world vertices, triangle order, isolated signal, framing and clean visibility. Preserve the candidate arrays, checks and reviewer disagreement.

Profile distances are errors relative to selected image transitions. Reused views, masks, tuning, slab thickness and downstream comparison to the same data preclude interpreting them as external accuracy. Stop once a fresh audit finds no reproducible blocker within scope and the remaining disagreements would require independent annotation or additional imaging.
