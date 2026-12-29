# Spine Lab V19 · One disputed interface

[Review guide](../../../docs/guide/lab.md) · [V18 controls](../v18/README.md) · [Paired scores](summary.csv) · [Signal offset test](sensitivity.csv)

**29 December 2026. Synthetic experiment.** A single internal edge can move without triggering V18M's check for two moving interfaces. The same mask can describe an annotation mistake or a genuine change of shape. We tested whether the complementary image can help tell those situations apart.

**Use both positions during review.** Check that the image aligns with its own mask before comparing intensities. The image helped preserve genuine detail with strong contrast. Without contrast the two worlds have identical observations. Reverting to the primary surface can hide a real feature even when it is marked uncertain.

The [V19O bilingual recipe](../../../src/trasluz/app/resources/v19o.json) adds a review draft and studio settings to the app. Adaptive reconstruction stays unchanged. The [experimental algorithms](interface19.py) run separately. The lab uses simulated blocks with three labels. It makes no claims about patients, GOLD, clinical accuracy or a model's ability to read an exam.

## Two variants

- **IJ, L and M** reuse the [V18 checkpoints](../v18/hybrid18.py). IJ keeps a primary-only copy. L checks local displacement broadly. M requires two edges moving together in adjacent columns.
- **N** starts from M. On the secondary planes, skip M's protected intervals and look for exactly one uniquely matched internal edge more than one grid cell from the linear prediction between primary anchors. Require IJ's edge within one cell of that prediction. Only the disputed band may change. Use IJ there for a fresh K and M pass.
- **O** checks the same candidates against the complementary intensity. Estimate class medians and robust noise from agreeing interiors on shared lines in the same section. Require six samples per class and separation over five times the larger scaled median absolute deviation. Express the mean intensity in the disputed band relative to the two medians, with IJ at zero and the complementary label at one. Support IJ in [−0.5, 0.35) and the complementary label in (0.65, 1.5]. Other values, missing data or insufficient separation leave the band unresolved. These are synthetic grid settings.

Upstream rejection prevents either variant from opening a new dispute. Each retained secondary sample keeps its original label. Rejected and unresolved samples use IJ as a computational placeholder before repeating the existing connectivity and alignment checks. The audit records the original candidates, disputed bands and decisions. The unresolved flag identifies sampled columns only. Interpolation can also affect neighbouring cells. No candidate receives the seed, scenario, dense truth or intervention mask.

## Paired design

The [generator](stress19.py) uses 16 fresh seeds, 1904–1919. Each appears in nine conditions with five methods. Development used earlier synthetic shapes. Primary X planes and complementary Y planes are sampled every five cells. The two internal interfaces, displacement sign and two positions along each axis vary across seeds.

- A single-column error changes two sampled labels. A larger error moves one edge by two cells across four adjacent columns on two secondary planes. Both leave the plane intersections unchanged.
- The **real** twin has the same observed masks. Its dense reference continues that changed edge through the intervening rows. The two strong twins differ only in complementary intensity among the inputs. Each acquired plane has in-plane blur and paired noise. This simulated intensity is derived from the reference on observed planes, so the test is deliberately favourable to the signal method.
- The **weak** twins remove internal contrast completely. Their inputs are identical and their references differ at 32 hidden points per shape. The runner checks identical outputs and decisions. The four geometry methods also give the same labels across all four twins.
- Clean input, a local shift of several interfaces with the signal, a global translation and a missing view are controls.

The [runner](compare19.py) checks display meshes against their own labels, overlap and component counts against synthetic truth. It caches by both proposal and truth. Of 720 proposals, 675 passed. All 45 rejections concerned seed 1910. Its first reference label has one large component and two isolated cells under six-neighbour connectivity. The common fill has only one component. All passing meshes reproduced their own grid labels exactly. The check against known truth is specific to this experiment.

## What changed

Local errors count incorrect labels after projecting each mesh back onto the grid. Each row covers the same 15 passing shapes, with 46,800 local points **outside both sets of sampled planes**. Direct errors count the exact sampled cells of the intervention and are separate. Smaller counts are better. Conditions reuse the same shapes.

| Condition | IJ local | L local | M local | N local | O local | Direct M → O |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One bad column | 405 | 405 | 351 | 336 | 336 | 20 → 1 of 30 |
| Bad patch | 405 | 405 | 568 | 341 | 341 | 176 → 3 of 240 |
| Genuine feature | 855 | 855 | 652 | 791 | 651 | 64 → 66 of 240 |
| No contrast, bad patch | 405 | 405 | 568 | 341 | 341 | 176 → 3 of 240 |
| No contrast, genuine feature | 855 | 855 | 652 | 791 | 791 | 64 → 237 of 240 |

On the bad patch, O reduced local errors by **40.0%** relative to M, with 11 wins and four ties. Across the entire hidden grid the reduction was **1.5%** (14,832 to 14,604). N produced the same improvement. The advantage of the signal appeared on the genuine feature, where O had 140 fewer local errors than N. Compared with M it had one fewer hidden local error and two **more** direct errors. On a single column the local reduction was 4.3%, with five wins and ten ties. Errors outside the region increased by three points. All four controls matched M for both N and O.

For the strong twins, four of 15 passing shapes fell back upstream before evaluating the new rule. O reviewed 88 columns in the other 11 shapes. It supported IJ in 85 and deferred on three for the bad patch. It supported the complementary view in 87 and deferred on one for the genuine feature. The two weak twins deferred on all 88. Their contrasting scores reflect different truths under the same fallback. The remaining cells at the four upstream fallbacks also count in the table.

The [CSV](summary.csv) includes grid totals on all 16 shapes before mesh checks. For the bad patch M → O was 598 → 353 locally. For the genuine feature the corresponding counts were 694 → 693. The rejected reference remains excluded from mesh totals.

## Post-hoc check of image alignment

After the main comparison, we [replayed the intensity votes](sensitivity19.py) using exactly the same disputed columns. Only the secondary signal moved along Z. This checks sensitivity to image-to-mask alignment and does not rerun geometry or change the main scores.

| Genuine feature | Supports primary | Supports secondary | Unresolved |
| --- | ---: | ---: | ---: |
| Aligned | 0 | 87 | 1 |
| −1 cell | 2 | 34 | 52 |
| +1 cell | 7 | 44 | 37 |
| −2 cells | 23 | 8 | 57 |
| +2 cells | 16 | 28 | 44 |

Even a one-cell offset can change most decisions. An unresolved region should remain available for comparison. A future trial should check alignment between the signal and its own labels before using either position.

## Reproduce

Runs used Apple M1 arm64, Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1, VTK 9.7.3 and Blender 5.2.6 LTS. From the project root use a fresh folder.

```sh
lab=experiments/spine-lab/v19
result=out/repeat-v19
.venv/bin/python -m pytest experiments/spine-lab/v17 experiments/spine-lab/v18 "$lab"
.venv/bin/python "$lab/compare19.py" "$result"
.venv/bin/python "$lab/sensitivity19.py" "$result"
diff -u "$lab/summary.csv" "$result/summary.csv"
diff -u "$lab/sensitivity.csv" "$result/sensitivity.csv"
.venv/bin/python "$lab/preview19.py" "$result"
.venv/bin/python "$lab/cards19.py" "$result"
```

The first complete set of passing examples with a flagged edge was seed 1904. Selection did not use the relative scores. Open `comparacion.html` locally to switch between the four twins. The [viewer builder](preview19.py) rechecks GLB hashes, projected labels and counts. The [card builder](cards19.py) prepares the two primary sections that bracket the example and one complementary section through it. It leaves the GLBs unchanged.

Use the [reviewed exporter](../../../studio/scene_export.py) on these synthetic jobs with an absolute path to a trusted bpy 5.2 interpreter in `TRASLUZ_BPY_PYTHON`. The template reopens and checks each scene. Enable the hidden **Image references** collection in Blender to inspect the packed sections.

```sh
root="$PWD"
for scenario in patch real weak_false weak_real; do
  for arm in ij m n o; do
    (
      cd "$result/$scenario/$arm" &&
      test ! -e scene.blend &&
      test ! -e checked &&
      "$TRASLUZ_BPY_PYTHON" -I "$root/studio/scene_export.py" &&
      test -f checked
    ) || exit 1
  done
done
```
