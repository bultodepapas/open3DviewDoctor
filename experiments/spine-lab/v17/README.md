# Spine Lab V17 · Three ways to revise a surface

[Recipe guide](../../../docs/guide/lab.md) · [Research in Spanish](../../../docs/research/20-columna-blender-agentes.md) · [Paired results](summary.csv)

**29 December 2026. Synthetic experiment.** Three separate GPT-6.3 Astra agents worked in parallel. Each designed a bilingual recipe and a deterministic implementation of its proposed technique, then tested it on development seed 17. The lead ran the frozen implementations against the same six new shapes. The scores evaluate the algorithms and their different inputs. They do not evaluate an agent's ability to interpret a new exam or sculpt interactively in Blender.

## What to take forward

**J is the first method to retest when only primary labels are available.** It improved the aggregate hidden score for every shape, even with a damaged starting mask. It also preserved the damage in the locked planes. For exposed notches with clear signal, I addressed that separate problem directly. K made the largest aggregate improvement when given a well-aligned second set of labels, but its global checks missed a severe local error. Keep it experimental.

| Portable review brief | Deterministic lab implementation | Access and stopping rule |
| --- | --- | --- |
| [I · Temporary mask correction](../../../src/trasluz/app/resources/v17i.json) | [Local proposal](i.py) before gap filling | Uses primary masks and synthetic intensities. Compare a foreground core with a local background ring. Allow at most one compact correction per slice. Protect other labels, reject weak contrast and preserve in-plane component counts. |
| [J · Anchored profiles](../../../src/trasluz/app/resources/v17j.json) | [Shape-preserving cubic interpolation](j.py) | Uses only primary labels and the common fill. Fit both endpoints of a single span through at least three consecutive anchors. Limit each endpoint to one grid cell. Veto neighbouring claims and revert a label if its component count changes. |
| [K · Multiplanar agreement](../../../src/trasluz/app/resources/v17k.json) | [Two-scale boundary comparison](k.py) | Adds complementary labels. Check shared lines and six one-cell translation challenges. Protect conflicts, use direct secondary observations between anchors and compare boundary direction at two scales elsewhere. Abstain if component counts change. No registration is fitted. |

The three selectable **app** presets reuse Adaptive reconstruction and carry their own studio settings and optional review instructions. They grant no tools. The **lab** evaluates separate Python implementations on generated arrays. No experiment is loaded by the application. The lab did not use a segmenter, a private study or a GOLD edition. The 3D outputs are tier D illustrations.

## Results

The entries below count incorrectly labelled grid centres **after** surface extraction, smoothing and revoxelisation, summed across six phantoms. Lower is better. Each phantom has 125,840 reserved centres. Wins and ties compare each candidate with its paired baseline, including abstentions. The [CSV](summary.csv) gives totals, edits, failures and win counts. The scenarios reuse the same shapes. They are not 42 independent samples.

| Condition | Common fill | I | J | K | K wins / ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| Intact masks | 9,227 | 9,227 | 8,654 | 7,102 | 3 / 3 |
| Primary mask defects | 9,965 | 9,428 | 9,493 | 7,851 | 3 / 3 |
| Same defects, weak image contrast | 9,965 | 9,965 | 9,493 | 7,851 | 3 / 3 |
| Same defects, second stack translated by one cell | 9,965 | 9,428 | 9,493 | 9,965 | 0 / 6 |
| Same defects, second stack translated by three cells | 9,965 | 9,428 | 9,493 | 9,965 | 0 / 6 |
| Same defects, second stack missing | 9,965 | 9,428 | 9,493 | 9,965 | 0 / 6 |
| Intact primary, locally corrupted second stack | 9,227 | 9,227 | 8,654 | 7,966 | 3 / 3 |

- **I** reduced errors on the sampled primary planes from 252 to 72 across the six damaged examples. This is a different endpoint from the 5.39% reduction in reserved errors. It changed none of the clean or weak-contrast examples. Its intensity assumptions are specific to these generated images.
- **J** reduced reserved errors by 6.21% on clean input and 4.74% on damaged input. On damaged seed 101 the first block had four more mismatches despite an overall improvement. The single-span constraint excludes branching profiles.
- **K** reduced reserved errors by 21.21% with defects and an aligned complementary stack. Three proposals were reverted on component count. The method abstained on all missing and globally translated examples. The second stack in the aligned condition is an exact sampling of the synthetic labels, a strong advantage over a noisy or independently segmented acquisition.
- **Local failure.** The stress case shifts an internal tile of the second stack along Z without changing any shared sample line. This creates an abrupt seam. K still made three changes. Its total reserved error fell, yet local errors grew from 168 in the baseline to 860 in K. Two individual part scores regressed. This exploratory count uses reserved centres in X indices 23–26, Y indices 20–34, all Z. The tile score was added after the first run. Replaying the comparison preserved all 168 output digests and original scores.

A future comparison should test a local veto using independent support away from intersection lines. A second experiment could apply I before J, with an unchanged mask sent through the same fill as a control. Neither combination was tuned on these results.

## Protocol and limits

[The generator](protocol17.py) creates two asymmetric rounded blocks and a thin middle layer on a 55 × 55 × 65 unit grid. It simulates sparse primary X planes and complementary Y planes at indices 2, 7, …, 52. Intensities are generated from the clean sampled primary labels with in-plane blur and seeded noise. Local mask defects are added separately. Both sampled plane families are excluded from the reserved score for all arms, including the single-view arms. The proposal functions receive read-only arrays and never receive the dense truth.

[The runner](compare17.py) compares the current project’s standard label interpolation against each proposal. It runs the same interpolation on the unmodified primary mask and on I's edited mask. All branches then use the same joint surface extraction and display settings. This isolates the lab changes from differences in reconstruction routing. It does not benchmark the full Adaptive image pipeline.

All 168 rows (6 shapes × 7 conditions × 4 arms) passed Gate 5 against their respective dense proposals, the phantom component check and a grid-centre overlap check. There were 39 distinct output masks. Identical masks within each seed reuse geometry checks. No scored count changed after meshing. The grid score cannot detect every subvoxel surface displacement, self-intersection or contact error. Part scores count binary disagreements per part, so one substitution may count against two parts. The global score counts it once.

**Demonstration.** The first evaluation seed (101) with primary mask defects was fixed in advance. Four GLBs were read back and checked for vertex positions and triangle indices. The trusted Blender exporter saved and reopened the four corresponding scenes, each with three synthetic reference planes. All arms used the same camera plan and palette for visual comparison. The [offline viewer generator](preview17.py) revoxelises those GLBs, requires the exact evaluated masks and embeds only the synthetic comparison in a standalone HTML file. It displays one example, not the six-shape total.

## Reproduce

Environment for the recorded run was Apple M1, arm64, Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1, VTK 9.7.3 and Blender 5.2.6 LTS. Engine baseline was repository revision `7927527`. The result manifest records experiment file digests, recipe IDs, seeds and versions. The holdout seeds are 101, 202, 303, 404, 505 and 606. Reserve new shapes before using this report to tune a future recipe.

From the repository root after [setup](../../../README.md), use a fresh ignored output directory. The tests and comparison require no network, API key, Blender process or study files.

```sh
lab=experiments/spine-lab/v17
result=out/spine-lab-v17
.venv/bin/python -m pytest "$lab"
.venv/bin/python "$lab/protocol17.py" i
.venv/bin/python "$lab/protocol17.py" j
.venv/bin/python "$lab/protocol17.py" k
.venv/bin/python "$lab/compare17.py" "$result"
.venv/bin/python "$lab/preview17.py" "$result"
diff -u "$lab/summary.csv" "$result/summary.csv"
```

For editable scenes set `TRASLUZ_BPY_PYTHON` to the absolute path of a trusted bpy 5.2 interpreter. Use the newly generated synthetic jobs with the [reviewed template](../../../studio/scene_export.py). Each folder must be fresh. The `checked` file is written after reopening and verification.

```sh
root="$PWD"
for arm in base i j k; do
  (
    cd "$result/$arm" &&
    test ! -e scene.blend &&
    test ! -e checked &&
    "$TRASLUZ_BPY_PYTHON" -I "$root/studio/scene_export.py" &&
    test -f checked
  ) || exit 1
done
```
