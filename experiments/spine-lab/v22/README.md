# Spine Lab V22 · A separate pass for each disc

[Guide](../../../docs/guide/lab.md) · [V21T](../v21/README.md) · [Scores](summary.csv) · [Protocol](protocol22.py) · [Stress tests](stress22.py) · [Comparison](compare22.py) · [Replay](replay22.py) · [Export](export22.py)

**29 December 2026 · Synthetic research only.** Can a second pass improve the discs while leaving the rest of V21T's label map unchanged? Three fresh GPT-6.3 Astra agents independently designed the review methods in parallel. Agent instructions are in English even when the app displays a Spanish title. Selecting a guide in the app keeps the standard Adaptive reconstruction. The deterministic research programs below run separately.

## The three review methods

Each method starts with the **same completed [V21T assembly](../v21/t.py)**. It receives the observed section labels, the sampling mask, two interpolations when available, a simulated intensity image, the list of sampled pieces and the current assembly. It receives no hidden reference labels, case ID or scenario name. The agents knew the phantom design during development. No method reads the generator or fits to the test seeds.

| Recipe and implementation | How it decides | Reason to leave a boundary alone |
| --- | --- | --- |
| [W · Disc rim and faces](../../../src/trasluz/app/resources/v22w.json) · [code](w.py) | Estimate two face heights from continuous sampled profiles. Constrain them by the transverse outline. Use local contact votes to bring a face towards its cartilage neighbour. | The views disagree, profile support runs out, reliable contrast contradicts the edit, or the change would disconnect the disc. |
| [X · Local contrast at disc edges](../../../src/trasluz/app/resources/v22x.json) · [code](x.py) | Fit class intensities and blur on sampled labels. Use the difference between the image and the simulated assembly to challenge exposed edges. | A shift, a noisy fit or local conflict makes the predicted edge unreliable. |
| [Y · Disc contour votes](../../../src/trasluz/app/resources/v22y.json) · [code](y.py) | Split crossing sections into alternating sets. Check each set against the other, then use seven nearest patches per set to vote from appearance and position relative to the sampled contour. | The sets disagree, examples are missing, patches are too dissimilar or validation fails. |

The [review loop](protocol22.py) offers just one supported disc per call, in order. A proposed mask may change only that disc and empty space outside observed planes. A changed disc must stay face-connected. Each step records additions, removals, the specialist's decision and a digest of the cumulative labels. A missing disc gets no call. No method fabricates a missing crossing view.

## Test design

- Development used synthetic seeds 17, 101 and 202. Methods were frozen before evaluation on seeds 2200–2207. Eight conditions reuse each of the eight shapes, giving 64 matched cases per method. These are repeated synthetic challenges, not independent examinations.
- The [V21 phantom](../v21/protocol21.py) normally contains four rounded bone proxies, three discs, six cartilage layers, six nerve paths, four tendons, two muscles and two organ proxies. It supplies labels every fifth plane along Z and X, plus a dense simulated image with blur and noise. It is a simplified geometry benchmark.
- The five original conditions are clean input, low foreground contrast, a local image shift with stationary labels, missing X sections, and removal of one cartilage layer, nerve, tendon and organ. Three new conditions carve a scallop into one rim, remove one entire disc while keeping its caps, or translate the complete phantom two cells along Z relative to the sampling lattice. For these three, both the section labels and the image are generated after editing the phantom.
- A disc error is a voxel added or missed relative to synthetic truth on the 296,400 points outside both sampling lattices. The same evaluation mask is used without the crossing view. We sum those counts for the three disc labels. A wrong label anywhere counts once in the whole-assembly score. Neither score is a clinical measure.
- All four methods use the [V21 surface checks](../v21/surfaces21.py). For each supported component, Gate 5 must pass, the displayed mesh must project back to its exact mask, and that mask must be a single face-connected solid. Identical label arrays within a case reuse the same deterministic check. Scores on all grids include rejections. The surface comparison requires all four to pass on the same case. Passing tests the objects present in the output and does not guarantee completeness.

## Results

**Y gave the smallest combined disc error.** In the 47 jointly accepted cases, 8,258 disagreements fell to 4,018 (51.3% fewer). Across the entire assembly the count fell from 92,240 to 88,013 (4.6% fewer). Revising a disc at a location belonging to another label can change the disc error without correcting the whole-assembly label.

| Method | Disc 1 | Disc 2 | Disc 3 | Combined | Added in error | Missed | Better / tied / worse vs T |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| V21T | 2,721 | 2,970 | 2,567 | 8,258 | 1,337 | 6,921 | Reference |
| V22W | 1,468 | 1,557 | 1,299 | 4,324 | 1,415 | 2,909 | 114 / 21 / 0 |
| V22X | 2,030 | 2,422 | 2,047 | 6,499 | 1,247 | 5,252 | 102 / 33 / 0 |
| V22Y | 1,252 | 1,539 | 1,227 | 4,018 | 1,075 | 2,943 | 114 / 21 / 0 |

These are 135 supported disc instances across repeated conditions. Six jointly accepted cases deliberately lacked one disc. The 21 ties for W and Y came from the seven accepted cases without crossing labels. No missing disc was created in any of the eight such trials. With X sections withheld, 38 cartilage instances across the eight trials had no sampled support and were omitted by the parent. All methods kept these omissions.

| Condition | Common cases / 8 | T | W | X | Y |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clean | 6 | 932 | 394 | 624 | **341** |
| Weak foreground contrast | 6 | 939 | 411 | 605 | **383** |
| Local image shift | 6 | 1,332 | **510** | 1,227 | 536 |
| No crossing labels | 7 | 1,573 | 1,573 | 1,573 | 1,573 |
| Four parts removed | 7 | 1,289 | 507 | 945 | **402** |
| Irregular rim | 6 | 972 | 393 | 642 | **351** |
| One disc removed | 6 | 662 | 271 | 435 | **225** |
| Stack off the sampling centres | 3 | 559 | 265 | 448 | **207** |

- W corrected 4,757 disc errors and introduced 823. Y corrected 4,536 and introduced 296. Comparing those two directly, Y had fewer disagreements on 68 discs, W on 42, with 25 ties. W performed better in aggregate under local image displacement. Among only the six deliberately scalloped discs, W had 122 errors and Y had 126. The irregular-rim row above includes all three discs.
- X introduced the fewest new errors, 137, and corrected 1,896. It kept two discs unchanged in each accepted local-shift case. On the full grids it made the second disc worse in four conditions of seed 2207, which failed surface checks throughout.
- **188 of 256 proposals passed.** All four methods failed the same 17 cases. Sixteen involved split cartilage and one a split nerve proxy. The locked V21T assembly already contained those splits. On all 64 grids, including those rejections, the respective disc totals were 12,096, 6,492, 9,776 and 5,847 for T, W, X and Y. The [CSV](summary.csv) keeps both denominators.
- The next experiment should target supported cartilage continuity before disc review. The current methods cannot repair any split outside the target disc. A missing view and an unsupported bridge should remain explicit uncertainties.

## Independent replay

All 552 isolated calls reproduced the sequential decision records and cumulative label digests across all 256 assemblies. This checks whether earlier disc edits influenced later reviews in these shapes. It does not establish order independence for arbitrary inputs.

## Open the example

The example is the first fully supported clean case passing every method, seed 2200. Selection ignored the scores. In this one example W has the lowest disc count (112 vs 122 for Y, 143 for X and 188 for T). This illustrates why choosing by a single screenshot would favour a different method.

Open `comparacion.html` locally. Select a disc, then switch methods without changing the camera or section. The initial axial plane is the one with most errors in the original disc. Gold means agreement, cyan marks omissions and pink marks excess. The counters cover all hidden planes. The overlay uses the known synthetic reference only for evaluation.

Each arm includes one editable Blender assembly of 27 pieces and three five-piece scenes, one per disc with its two cartilage layers and adjacent bone blocks. Each unit also has an isolated `solo.glb`. The exporter checks the packed geometry and reprojects the complete GLB to the label grid. The labels outside the discs are identical. Shared surface smoothing changes the exported geometry of all four bone and six cartilage neighbours in this example. See `redrawn_neighbours.json`. No claim of vertex-level locking or sub-voxel accuracy follows from the grid check.

## Reproduce

The recorded run used Apple M1 (arm64), Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1, VTK 9.7.3 and Blender 5.2.6 LTS. Use a fresh output directory from the repository root. The manifest records source digests and recipe IDs. The replay reruns each disc against the untouched V21T base and compares notes, cumulative hashes and scores with the sequential run.

```sh
lab=experiments/spine-lab/v22
result=out/repeat-v22
.venv/bin/python -m pytest "$lab"
OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1 .venv/bin/python "$lab/compare22.py" "$result" --workers 3
diff -u "$lab/summary.csv" "$result/summary.csv"
OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1 .venv/bin/python "$lab/replay22.py" "$result"
.venv/bin/python "$lab/export22.py" "$result"
```

Set `TRASLUZ_BPY_PYTHON` to an absolute path to a trusted bpy 5.2 interpreter. Run the [reviewed Blender template](../../../studio/scene_export.py) only on the generated synthetic jobs. It reopens each scene, checking geometry, image cards and camera setup. Enable **Image references** for the simulated sections.

```sh
root="$PWD"
for arm in t w x y; do
  for part in . disc_1 disc_2 disc_3; do
    (
      cd "$result/$arm/$part" &&
      test ! -e scene.blend &&
      test ! -e checked &&
      HOME="$PWD" TMPDIR="$PWD" "$TRASLUZ_BPY_PYTHON" -I "$root/studio/scene_export.py" &&
      test -f checked
    ) || exit 1
  done
done
```

The exercise used no patient images and no GOLD edition. It tests recovery between synthetic labelled sections. It does not validate extraction from unlabelled radiology images or clinical use.
