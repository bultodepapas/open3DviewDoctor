# Spine Lab V21 · One object per step

[Guide](../../../docs/guide/lab.md) · [V20](../v20/README.md) · [Scores](summary.csv) · [Protocol](protocol21.py) · [Runner](compare21.py) · [Export](export21.py)

**29 December 2026. Synthetic lab trial.** Three fresh GPT-6.3 Astra agents worked in parallel. Each designed an independent recipe and deterministic implementation. All agent instructions are in English, including the draft inserted from the Spanish interface. Names are localized. Selecting a recipe in the app retains Adaptive reconstruction. The programs here are separate experiments.

## How to review a disc

In the offline comparison, select T and step 3 to see the first disc join the first bone and its facing cartilage layer. Step 4 adds the other cartilage layer. Discs 2 and 3 enter at steps 7 and 11. Isolate the current piece, compare the mask with the simulated transverse image and move the Z slider. Change method while isolated to keep that piece selected. The camera is shared.

Each method yields exactly one mask and decision record at a time. The [assembler](assemble21.py) requires a supported, previously unused key, unchanged observations and no claim on locked space. It stores a digest of the growing assembly after every step. The demo includes the individual GLBs, a compressed label grid for every step and three separate Blender checkpoints per method at disc completion. Surfaces use shared smoothing of the final assembly. Earlier checkpoints display the corresponding subset of those surfaces. The exporter verifies that every cumulative subset reproduces its original step on the grid.

| Recipe | Sequence and decision rule |
| --- | --- |
| [T · One piece per step](../../../src/trasluz/app/resources/v21t.json) · [code](t.py) | Model a bone, a cartilage layer, a disc, the paired layer and the next bone. Repeat by level. Fit paired section profiles and keep signal corrections away from conflicting observations. Then trace each nerve proxy and each tendon, muscle and organ separately. |
| [U · Thin structures first](../../../src/trasluz/app/resources/v21u.json) · [code](u.py) | Trace the six paths and four tendons one by one. Use short spans of supported elliptical profiles. Skip unsupported gaps. Fit each cartilage sheet, then the discs, bones and remaining volumes. |
| [V · Strongest evidence first](../../../src/trasluz/app/resources/v21v.json) · [code](v.py) | Rank sampled objects by support and overlap of the two fills. Only the earliest pending disc is eligible. Test a piece against its local competitors and inspect the two disc interfaces independently before locking it. |

The control, labelled **P20** here, calls [V20P's local rule](../v20/p.py) using V21's observations, label order and crops. Cartilage borrows the disc weight and tendons borrow the nerve weight. This is an adaptation to the new part list. Numerical scores from V20 used a different generator.

## Test design

- A complete shape has 27 separate geometric proxies. Four rounded bone blocks surround three discs, each with two thin cartilage layers. Six curved nerve paths, four tendons, two muscles and two offset organ solids complete the assembly. The generator retains the largest face-connected component per synthetic solid before sampling. The shapes do not represent the complete anatomy of a spine.
- Development used seeds 17, 101 and 202. Eight other shapes, seeds 2100–2107, were each tested under five conditions. The 40 cases per method reuse shapes. The three methods and the control consumed the same read-only arrays concurrently. They received no seed, scenario, evaluation mask or reference labels outside the sampled planes.
- Labels are sampled every fifth plane along Z and X, with a separate project interpolation along each axis. A dense intensity image comes from the synthetic objects, blur and noise. Foreground brightness order varies by shape. Weak contrast compresses the differences between foreground groups. The artifact offsets a local image region by one X and two Z cells while keeping labels fixed.
- In the partial condition, cartilage 3, nerve 4, tendon 3 and organ 2 are absent from the shape and all observations. Every method omitted these four labels. In the missing-view condition the solids still exist but X labels are withheld. In five shapes, 27 cartilage instances in total had no sampled support. All methods omitted them. These omissions count against dense truth in the scores.
- Only observed pieces enter the [mesh checks](surfaces21.py). They must pass Gate 5, recover their own labels exactly on reprojection and form a single face-connected component, the specified geometry of each reference object. An incomplete model may pass these checks for the pieces it contains. An observed split is a rejection for this test. It does not justify drawing an unsupported bridge.
- A hidden error is a wrong label outside both sampling grids. The same 296,400 points per shape are scored even without X labels. Per-piece errors count additions and omissions. Substituting one label for another counts once overall and once against each affected label.

## Results

Of the 160 proposals, 113 passed. All 47 rejections involved fragmented cartilage and one also included a split nerve proxy. The table compares 24 shape-condition pairs where all four methods passed. Lower hidden counts are better. The [CSV](summary.csv) also includes failures, individual group counts and paired wins.

| Condition | Common cases | P20 | T | U | V |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clean | 5 | 7,241 | 7,426 | 8,663 | 10,801 |
| Weak internal contrast | 5 | 6,396 | 6,587 | 7,189 | 8,464 |
| Signal offset | 4 | 9,281 | 8,492 | 10,333 | 12,125 |
| Missing X labels | 5 | 16,220 | 18,691 | 16,927 | 17,695 |
| Four pieces absent | 5 | 6,297 | 6,505 | 7,660 | 9,623 |
| **Hidden errors** | **24** | **45,435** | **47,701** | **50,772** | **58,708** |
| **Checks passed** | **Out of 40** | **25** | **31** | **33** | **24** |

**T** had the fewest errors among the three new methods. It still had 5.0% more than the adapted control overall. The pre-check scores on all 40 grids give the same ordering, with 79,115 for P20, 82,735 for T, 89,248 for U and 101,698 for V. **U** passed the most checks. Neither criterion on its own identifies a universally better method.

The following comparison isolates the 19 common cases with both sets of labels. It removes the missing-view challenge because some cartilage pieces have no observed contour there. The numbers count the per-piece symmetric differences.

| Group | P20 | T | U | V |
| --- | ---: | ---: | ---: | ---: |
| Bone | 11,326 | 7,010 | 8,503 | 19,532 |
| Disc | 2,891 | 3,452 | 4,080 | 4,967 |
| Cartilage | 11,541 | 6,868 | 7,215 | 12,497 |
| Nerve paths | 1,522 | 2,403 | 3,686 | 3,138 |
| Tendons | 1,254 | 1,739 | 2,234 | 1,830 |
| Muscle | 4,497 | 5,693 | 7,079 | 5,155 |
| Organ | 2,389 | 2,671 | 2,541 | 3,608 |

T reduced bone errors by 38.1% and cartilage errors by 40.5% against P20 on this subset. Disc errors rose by 19.4%. The difference in total hidden errors was small, 29,010 for T and 29,215 for P20. A useful next experiment would keep separate cartilage checkpoints and compare the primary disc proposal against a second fit before committing an interface.

These are illustrative experiments with known sparse labels and a simulated image. They do not test discovery of unlabelled anatomy, clinical accuracy or transfer to patient scans. No GOLD edition or private study was used.

## Reproduction

Runs used Apple M1 arm64, Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1, VTK 9.7.3 and Blender 5.2.6 LTS. Use a fresh output directory from the project root.

```sh
lab=experiments/spine-lab/v21
result=out/repeat-v21
.venv/bin/python -m pytest "$lab"
OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1 .venv/bin/python "$lab/compare21.py" "$result" --workers 3
diff -u "$lab/summary.csv" "$result/summary.csv"
.venv/bin/python "$lab/export21.py" "$result"
```

The first clean example with all 27 supported objects passing in T, U and V was seed 2100. The selection rule ignores error rankings. Open `comparacion.html` in the output directory. Each method has `instructions.en.txt`, an ordered `steps.json`, `stages.npz`, individual files in `pieces/` and matched scene inputs. To prepare editable scenes, set `TRASLUZ_BPY_PYTHON` to the absolute path of a trusted bpy 5.2 interpreter. Use the [reviewed template](../../../studio/scene_export.py) on these synthetic jobs only.

```sh
root="$PWD"
for arm in t u v; do
  for part in . disc_1 disc_2 disc_3; do
    (
      cd "$result/$arm/$part" &&
      test ! -e scene.blend &&
      test ! -e checked &&
      "$TRASLUZ_BPY_PYTHON" -I "$root/studio/scene_export.py" &&
      test -f checked
    ) || exit 1
  done
done
```

The template verifies the reopened mesh buffers and packed image cards. Enable **Image references** to view the simulated sections. The numbered collections follow the actual order of each method.
