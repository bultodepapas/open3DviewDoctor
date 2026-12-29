# Spine Lab V18 · Checking alignment between sampled planes

[Review guide](../../../docs/guide/lab.md) · [V17 methods](../v17/README.md) · [First trial](summary.csv) · [Follow-up](selective.csv) · [Research in Spanish](../../../docs/research/20-columna-blender-agentes.md)

**29 December 2026. Synthetic experiment.** A second view can agree at every intersection and still displace the thin layer in between. A useful check should catch this error while preserving reliable observations elsewhere. We tested two rules on separate groups of eight new shapes. Each group reuses its shapes in eight conditions.

**Take M forward for further testing.** On the six eligible shapes per condition in the follow-up, M preserved the clean result of I → J → K and reduced the hidden error count in all three warp conditions. It missed isolated defects in deliberately constructed profiles. Keep IJ available as a fallback. This is an illustration experiment with labelled synthetic blocks. No patient images, GOLD reference, clinical validation, learned segmentation or automatic Blender sculpting are involved.

## Recipe and stopping rules

The [V18L portable brief](../../../src/trasluz/app/resources/v18l.json) gives the app bilingual review instructions and studio settings. The app still runs Adaptive reconstruction. [L and the selective variant M](hybrid18.py) run separately in this lab. Only L is listed in the app.

1. Start from V17's common gap fill. I may make one small correction per primary slice on an exposed high-contrast boundary. Freeze the resulting primary planes. J interpolates compatible profiles. Save **IJ** before using the complementary acquisition.
2. K compares the two sets of labels on shared lines, tests small translations, then uses complementary observations and two scales of boundary direction. Save **IJK** with K's existing safeguards. Missing, incompatible or globally displaced observations can lead directly back to IJ.
3. **L** compares directed changes of label along Z at each secondary column to the two bracketing primary profiles. Ignore repeated pairs. Require two or more shared transitions to assess a column. Flag a changed sequence between identical sequences, missing shared transitions, a discrepancy over one grid cell from linear interpolation or two shifts of at least one cell in the same direction.
4. **M** changes just that local test. Flag a gap only when the same two or more directed transitions move at least one cell in the same direction on two adjacent columns within that gap and on the same sampled row. This sacrifices sensitivity to missing boundaries and individual outliers.
5. For either rule, protect the gap and nine rows on each side. Replace the suspect secondary inputs with IJ for the retry calculation, then force IJ again inside the protected area. Keep IJ everywhere if the retry abstains or the final assembly changes a component count. Neither method estimates a deformable registration.

A narrow shift affecting one column, or just one interface across two columns, escapes M. A curved profile and a displaced flat profile can produce identical observations and trigger both rules. [Counterexample tests](test_hybrid18.py) preserve these limitations.

## Design

The [challenge generator](stress18.py) supplies 11 planes along X, 11 along Y when available, and synthetic primary intensities. Both views sample every fifth cell. Methods receive only their permitted observations and previous reconstruction. The scorer alone uses the dense truth and region masks. The base is the project's gap fill, a single step of the app pipeline.

- Hidden error counts compare labels on the 125,840 grid points per shape outside **both** sets of input planes, even when the second view is absent. A lower count is better. Mesh counts use the display surface projected back onto the grid.
- Clean, damaged primary, low contrast, missing secondary and a one-cell global shift are controls. The last three also use primary damage. The abrupt challenge shifts an interior patch by three cells. The two smooth challenges use rounded, tapered shifts with varied location, sign, amplitude and width. Mixed adds primary damage.
- The abrupt local score uses X 23–26 and Y 20–34. Smooth scores cover the footprint plus six cells along X and ten along Y. The regions are fixed independently of predictions. Their sizes differ. Compare within a row.
- All arms faced the same checks for surface round trips, overlaps and component counts. Failed meshes stay in the raw records and out of mesh totals. Each condition rejected exactly the same seeds for every arm. Every accepted mesh reproduced its own labels on this grid. That check alone says nothing about accuracy against truth.

## First trial · seeds 1800–1807

L was developed on older V17 seeds. The seven arms were base, I, J, K, IJ, IJK and L. Out of 448 proposals, 301 passed. The [full table](summary.csv) includes all arms, denominators and paired counts.

| Condition | Accepted per arm | Hidden IJK → L | Local IJK → L | Local change |
| --- | ---: | ---: | ---: | ---: |
| Clean | 6 | 4,389 → 4,949 | — | — |
| Damaged primary | 5 | 3,745 → 4,251 | — | — |
| Low contrast | 5 | 4,289 → 4,796 | — | — |
| Missing or globally shifted, each | 5 | 7,079 → 7,079 | — | — |
| Abrupt shift | 6 | 6,722 → 6,290 | 1,087 → 141 | −87.0% |
| Smooth shift | 6 | 4,795 → 5,027 | 2,031 → 1,706 | −16.0% |
| Mixed | 5 | 4,108 → 4,313 | 1,827 → 1,533 | −16.1% |

L protected the abrupt patch but cost 12.8% more hidden errors on clean inputs. Its smooth and mixed gains were local. The whole hidden grid got worse by 4.8% and 5.0%. We then defined M and used eight different shapes for the next comparison.

## Follow-up · seeds 1816–1823

We repeated all seven arms and added M. Of 512 proposals, 384 passed. Six shapes passed per arm per condition. The final column counts shapes with fewer, equal or more hidden errors under M than IJK. [All results](selective.csv) include the separate V17 methods.

| Condition | Hidden IJK | Hidden L | Hidden M | Local IJK → L → M | M wins / ties / losses |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clean | 5,000 | 6,078 | 5,000 | — | 0 / 6 / 0 |
| Damaged primary | 5,253 | 6,328 | 5,253 | — | 0 / 6 / 0 |
| Low contrast | 6,573 | 6,936 | 6,576 | — | 0 / 5 / 1 |
| Missing or globally shifted, each | 8,591 | 8,591 | 8,591 | — | 0 / 6 / 0 |
| Abrupt shift | 6,733 | 6,856 | 6,132 | 702 → 115 → 115 | 3 / 3 / 0 |
| Smooth shift | 5,337 | 6,112 | 5,028 | 2,300 → 2,372 → 1,993 | 5 / 1 / 0 |
| Mixed | 6,088 | 6,936 | 5,853 | 2,403 → 2,550 → 2,171 | 4 / 2 / 0 |

M reduced local errors relative to IJK by 83.6%, 13.3% and 9.7% in the three warp conditions. The corresponding changes across the hidden grid were −8.9%, −5.8% and −3.9%. L's local gains on smooth and mixed shifts **reversed** in the second group. Much of M's advantage over L came from two shapes, 1818 and 1819. The sample is small and all shapes share one generator.

### Rejections and sensitivity

The check compares six-connected components with synthetic truth, a check unavailable on new unlabelled data. Seeds 1803, 1805 and 1821 each have an isolated single cell in the middle reference label. Seed 1822 has a separate four-cell component in the first label. The base fill loses those components. Seed 1801 gains a separate five-cell middle component under primary damage. These explain all 37 rejected shape-condition pairs across both groups. No gate was relaxed.

Including **all eight pre-mesh grids** per group yields the following local counts. This sensitivity check includes rejected proposals and leaves their rejection in force.

| Trial | Abrupt | Smooth | Mixed |
| --- | ---: | ---: | ---: |
| First, IJK → L | 1,351 → 200 | 2,514 → 2,158 | 2,699 → 2,374 |
| Follow-up, IJK → M | 967 → 162 | 2,868 → 2,543 | 3,063 → 2,813 |

## Reproduce

Runs used Apple M1 arm64, Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1, VTK 9.7.3 and Blender 5.2.6 LTS for the editable scenes. From the repository root use fresh folders. Each run records versions, source hashes, decisions, rejections and scores. The offline viewer re-reads each GLB and checks its labels and counts against the scored row.

```sh
lab=experiments/spine-lab/v18
first=out/repeat-v18
second=out/repeat-v18-selective
extra=out/repeat-v18-example1819
.venv/bin/python -m pytest experiments/spine-lab/v17 "$lab"
.venv/bin/python "$lab/compare18.py" "$first"
.venv/bin/python "$lab/compare18.py" --followup "$second"
diff -u "$lab/summary.csv" "$first/summary.csv"
diff -u "$lab/selective.csv" "$second/summary.csv"
.venv/bin/python "$lab/preview18.py" "$first"
.venv/bin/python "$lab/preview18.py" "$second"
.venv/bin/python "$lab/example18.py" "$second" "$extra"
```

Open each folder's `comparacion.html`. The first complete sets under the abrupt challenge are 1800 and 1816. In 1816 K already abstained. The extra example, **1819**, was chosen after scoring to illustrate L reverting entirely to IJ while M preserved changes elsewhere. Compare X 24 inside the patch and X 39 outside it. The separate totals always count the same hidden regions as the slider moves.

To build editable scenes use only the freshly generated synthetic jobs, the [reviewed exporter](../../../studio/scene_export.py) and an absolute path to a trusted bpy 5.2 interpreter in `TRASLUZ_BPY_PYTHON`. The exporter reopens each scene before writing `checked`.

```sh
root="$PWD"
for result in "$first" "$second" "$extra"; do
  for arm in base k ijk l m; do
    if [ "$result" = "$first" ] && [ "$arm" = m ]; then continue; fi
    (
      cd "$result/$arm" &&
      test ! -e scene.blend &&
      test ! -e checked &&
      "$TRASLUZ_BPY_PYTHON" -I "$root/studio/scene_export.py" &&
      test -f checked
    ) || exit 1
  done
done
```
