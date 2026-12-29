# Spine Lab V20 · Four ways to assemble a spine illustration

[Guide](../../../docs/guide/lab.md) · [All scores](summary.csv) · [Observation protocol](protocol20.py) · [Runner](compare20.py) · [3D export](export20.py)

**29 December 2026. Synthetic experiment.** The lead built the staged recipe P while three independent GPT-6.3 Astra agents developed Q, R and S in parallel. Each worked on a separate implementation and bilingual review brief. The runner then applied all four methods concurrently to the same read-only observations. It compared deterministic algorithms with a common control. The scores describe the algorithms on generated shapes. They do not measure agent skill at interpreting exams.

**P was the most consistent of these four methods.** It passed every mesh check and had the lowest pooled hidden error count. S did better on discs and when the second set of labels was unavailable, but failed seven component checks. The arm with thin paths first did not win the thin-path comparison.

## How each method works

| Brief and implementation | Passes and stopping rules |
| --- | --- |
| [P · One family at a time](../../../src/trasluz/app/resources/v20p.json) · [code](p.py) | Start from an empty assembly. Build bones alone, then discs, nerve proxies, muscles and supported organs. Lock each accepted label. Weight the two fills by family. Refine exposed walls using local contrast, discounting signal near contradictory samples. Keep only components grounded in observations. Save a snapshot after every family, even an empty one. |
| [Q · Thin paths first](../../../src/trasluz/app/resources/v20q.json) · [code](q.py) | Transport small contours between consecutive supported centres. Reject ambiguous matches and disconnected spans. Lock those paths, then fit the broader objects with smoothed label support and image evidence. Remove unsupported islands. |
| [R · Rival views](../../../src/trasluz/app/resources/v20r.json) · [code](r.py) | Interpolate the views separately. Where they disagree, compare local prediction errors on the opposite planes, distance to observed sections, neighbour agreement and intensity. Retain the primary fill when the second view is unavailable. |
| [S · Simultaneous competition](../../../src/trasluz/app/resources/v20s.json) · [code](s.py) | Let all locally supported labels and background compete in an uncertain boundary band. Apply a contrast score, update neighbourhood support from one shared snapshot, and revisit isolated winners. |

These are portable review guides in the app. Selecting one keeps Adaptive reconstruction and supplies studio settings and optional instructions. The separate lab code handles the generated arrays only. There is no new automatic identification of organs, nerve tissue or other anatomy.

## Inputs and scoring

The generator uses 11 labelled solids. Three rounded bodies with projecting stubs and two intermediate layers stand in for bones and discs. Two curved tubes, two tapered volumes and two optional offset solids represent the remaining groups. These proxies test shape handling. They carry no anatomical detail beyond the specified geometry. No patient study or GOLD edition was used.

- Development used seeds 17, 101 and 202. The comparison used eight other shapes, 2000–2007, each repeated under five conditions. The 40 cases per arm are correlated.
- Primary Z and complementary X label stacks sample every fifth plane from index 2. The common control fills primary gaps with the project's standard interpolation and copies available secondary observations directly onto their planes. Every method must preserve all supplied planes, including background, and the exact supported label set.
- A dense intensity volume is simulated by blurring the known shapes, varying group brightness order by seed and adding noise. This deliberately provides extra evidence between labelled planes. The test measures reconstruction from sparse labels **plus** this simulated image. It cannot establish performance when only sparse radiology images are available.
- In the weak condition, foreground groups have similar brightness while the background remains distinct. The missing-view condition removes complementary labels. The artifact displaces a subvolume of signal by one X and two Z cells with labels fixed. The last condition removes both organ proxies from the truth, labels and image.
- Each shape has 234,000 hidden points outside both sets of planes. Use this same mask when complementary labels are missing. A wrong label counts once overall. Per-group scores sum the symmetric differences for individual parts, counting both loss and gain when one label replaces another. Group counts need not sum to the overall count.

The [surface checks](surfaces20.py) use standard display meshes, Gate 5, overlap checks on the grid, exact label recovery after projecting each mesh back to the grid and six-connected component counts against synthetic truth. The last check depends on knowing the synthetic answer. It cannot certify a real reconstruction.

## Results

Out of 200 outputs including the control, 190 passed. The **31 common cases** passed for every arm. The following totals compare the same shapes within each row. Lower counts are better. The denominator varies by condition.

| Condition | Common cases | Control | P | Q | R | S |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Clean | 6 | 16,746 | 5,160 | 16,677 | 7,993 | **5,032** |
| Low internal contrast | 8 | 21,929 | **5,166** | 23,579 | 10,352 | 7,114 |
| No complementary labels | 6 | 16,595 | 7,108 | 13,472 | 16,595 | **5,438** |
| Local signal offset | 4 | 11,053 | **6,006** | 14,387 | 7,092 | 8,445 |
| No organs | 7 | 16,545 | 5,902 | 15,318 | 7,741 | **5,732** |
| **Total** | **31** | **82,868** | **29,342** | **83,433** | **49,773** | **31,761** |

P had 64.6% fewer hidden errors than the control and 7.6% fewer than S in the common set. P beat S in 18 of 31 cases. The control and P also passed all 40 paired checks. P had fewer errors than the control in all 40, with 40,543 versus 106,435 across their grids. Comparing all 40 **pre-check** grids gives Q 107,997, R 66,220 and S 44,660. These counts include rejected proposals.

| Method | Passed out of 40 | Bones | Discs | Nerve proxies | Muscles | Organs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Control | 40 | 42,531 | 14,928 | 5,879 | 19,001 | 9,626 |
| P | 40 | **13,742** | 8,095 | **2,419** | **6,157** | **2,103** |
| Q | 38 | 35,438 | 13,092 | 4,339 | 27,917 | 11,407 |
| R | 39 | 20,744 | 6,644 | 4,712 | 14,027 | 6,878 |
| S | 33 | 14,184 | **5,710** | 4,440 | 9,222 | 2,633 |

Per-group counts above use the same 31 common cases. All rejections involved component counts. Q split an organ proxy twice and R failed on a bone under the signal offset. S failed on tubes in five cases, a disc in one and a bone in one. Four of S's seven failures occurred under the offset. No method inserted an organ label in the eight cases without organs. The generator tests absence given absent labels. It does not test detection in an unlabelled scan.

## Reproduce and inspect

Runs used Apple M1 arm64, Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1, VTK 9.7.3 and Blender 5.2.6 LTS. From the project root choose a new output folder.

```sh
lab=experiments/spine-lab/v20
result=out/repeat-v20
.venv/bin/python -m pytest "$lab"
OMP_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1 .venv/bin/python "$lab/compare20.py" "$result" --workers 3
diff -u "$lab/summary.csv" "$result/summary.csv"
.venv/bin/python "$lab/export20.py" "$result"
```

The first clean case with four passing variants was seed 2001. Selection did not use the error rankings. Open `comparacion.html` locally. The viewer uses the verified final meshes, preserving the camera while switching methods. The stage controls filter those meshes in the same order for all methods. Only P actually constructs the five groups in that order. Its separate files `p01` through `p04` and `p` contain remeshed snapshots of each pass. The exporter checks that later passes never alter an earlier label. Surface smoothing near newly added neighbours can still change the displayed vertices.

To make editable scenes use an absolute path to a trusted bpy 5.2 interpreter in `TRASLUZ_BPY_PYTHON` with these newly generated synthetic jobs and the [reviewed exporter](../../../studio/scene_export.py). Camera and material settings are matched for all demonstrations. Each file uses named collections and contains three image cards in the hidden **Image references** collection.

```sh
root="$PWD"
for code in p01 p02 p03 p04 p q r s; do
  (
    cd "$result/$code" &&
    test ! -e scene.blend &&
    test ! -e checked &&
    "$TRASLUZ_BPY_PYTHON" -I "$root/studio/scene_export.py" &&
    test -f checked
  ) || exit 1
done
```
