# Audit: code correctness and security

Date: 2026-12-26. Scope: `src/trasluz/` (`core`, `ingest`, `triage`, `segment`, `verify`, `mesh`, `export`, `explain`, `run.py`, `cli.py`), `studio/templates/still.py` and `tests/`.

**The code moved during the audit.** Most tests ran on a copy taken at 23:34 (UTC-5). The findings marked *live* below were reproduced again on the working tree between 23:50 and 00:01; every code block in this file was run at 00:01. Between the two, `ingest`, `core`, `triage`, `export`, `verify/orientation.py`, `verify/anatomy.py` and the Python files of `explain` did not change. `run.py`, `mesh/`, `verify/roundtrip.py`, parts of `segment/` and `explain/resources/phrases.json` did. Line numbers are those of the live tree at 00:01 on 2026-12-27.

Measured on: Apple M1-class Mac, 8 cores, 8 GB RAM, Python 3.12, numpy 2.5.5, nibabel 5.5.0, pydicom 3.0.2, SimpleITK 2.6.0, VTK 9.7.3. Other programs were running, so times are indications. All data was synthetic. No source file was changed.

**Confirmed** means reproduced. **Suspected** means reasoned from the code only.

## Findings, by severity

No finding is rated Critical. On well-formed input, no error in the coordinate chain was found.

| # | Severity | Status | Finding | Where |
| --- | --- | --- | --- | --- |
| 1 | High | Confirmed, live | A gate 2 or gate 1 warning about the whole study never lowers the state of any structure | `verify/anatomy.py:412-419` |
| 2 | High | Confirmed; partly fixed during the audit | A mirrored scan is shown as "consistent". Fixed for NIfTI; for DICOM only a limit in the report remains | `run.py:360-387` |
| 3 | High | Confirmed, live | A 4D NIfTI with one spatial axis of length 1 is read as a volume: time becomes depth, or the axes get the wrong spacing | `ingest/nifti.py:41`, `core/volume.py:113-117` |
| 4 | High | Confirmed, live | A run that stops leaves the old `model.glb` beside the new "stopped" report; a run that crashes leaves everything | `run.py:92, 149-155, 354` |
| 5 | High | Confirmed, live | Two runs into one folder mix two studies, and both exit 0 | `run.py:92` |
| 6 | High | Confirmed (copy) | The safety wiring in `run.py` is almost untested: removing it breaks no test | `tests/run/test_run.py` |
| 7 | High | Confirmed, live | The explanation checker accepts a summary that swaps the states of two structures | `explain/checker.py:342-359` |
| 8 | Medium | Confirmed, live | A disease word in a supplied structure table reaches the GLB and the report; exit 0 | `run.py:316-348` |
| 9 | Medium | Confirmed, live | `--stack` overrides a triage rejection with no trace in the report | `run.py:148-161` |
| 10 | Medium | Confirmed, live | A 2 kB DICOM file can block a worker through `NumberOfFrames`: seconds measured, hours by extrapolation | `ingest/frames.py:194-195` |
| 11 | Medium | Confirmed, `.nii.gz` live | Decompression is bounded for ZIP only, not for `.nii.gz` or deflated DICOM | `ingest/nifti.py:47`, `ingest/discover.py` |
| 12 | Medium | Confirmed, live | Infinite voxel values pass gate 1, and the second-reader check passes with a difference of infinity | `ingest/pixels.py:85`, `ingest/second_reader.py:185-187` |
| 13 | Medium | Confirmed, live | Tier A ("measured from your scan") is given to a resampled NIfTI | `run.py:390-394` |
| 14 | Medium | Confirmed, live | An unconfirmed scale is not passed on: volumes in cm³ are still stated | `run.py:278-282` |
| 15 | Medium | Confirmed, live | A structure cut by empty padding is not marked partial | `verify/anatomy.py:82-111` |
| 16 | Medium | Confirmed, live | The checker accepts sentences that hint at a finding, a past operation or advice | `explain/checker.py:193-201` |
| 17 | Medium | Confirmed (copy) | Gates 4, 6 and 7 are missing from the report instead of `NOT_RUN` | `run.py:237-249` |
| 18 | Medium | Confirmed (copy) | Gate 2 stops a person whose heart points right, and no human decision can be recorded | `verify/orientation.py`, `run.py:214` |
| 19 | Medium | Confirmed (copy) | The one-person gate refuses one person and accepts two | `ingest/frames.py:168-170`, `ingest/pipeline.py:106-114` |
| 20 | Medium | Confirmed (copy) | Memory grows by about 41 to 56 bytes per voxel | `run.py` |
| 27 | Medium | Confirmed, live | Header text of a supplied label map is copied into the run folder | `run.py:176` |
| 21 | Low | Mostly fixed during the audit | `.gitignore` did not cover the run's own outputs | `.gitignore` |
| 22 | Low | Confirmed, partly live | Several bad inputs end in a traceback, some late | see 22 |
| 23 | Low | Confirmed, live | "Complete" for an empty label map, a blank NIfTI image or a plate one voxel thick | see 23 |
| 24 | Low | Confirmed (copy) | The Blender job accepts any output folder, and stills carry no tier, partial mark or notice | `studio/templates/still.py:49-64` |
| 25 | Low | Confirmed | Outputs are readable by every account (0644) | `run.py` |
| 26 | Low | Confirmed | A comment contradicts decision 21 | `core/structures.py:41` |

## Setup for the reproductions

Save this as `setup.py` in an empty folder outside the repository. Put each block below in its own file beside it. Run them with the repository's Python, from that folder. Set `REPO` first.

```python
# file: setup.py
import json, os, re, shutil, sys, tempfile, time
from pathlib import Path
import nibabel as nib, numpy as np
sys.path.insert(0, os.environ["REPO"] + "/tests/ingest")
import synthetic_dicom as sd
from trasluz import phantoms
from trasluz.core.report import FidelityReport
from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume, load_nifti, save_nifti
from trasluz.ingest import ingest_study
from trasluz.run import run_study
from trasluz.triage import triage

W = Path(tempfile.mkdtemp())

def st(n, key, side=None, name=None):
    name = name or key.replace("_", " ")
    return Structure(label=n, key=key, clinical_name=name, name_en=name, name_es=name, side=side, model="x")

def run(image, labels, table, out="out"):
    shutil.rmtree(W / "s", ignore_errors=True); (W / "s").mkdir()
    save_nifti(image, W / "s/i.nii.gz"); save_nifti(labels, W / "l.nii.gz"); table.save(W / "t.json")
    return run_study(W / "s", W / out, labels_path=W / "l.nii.gz", table_path=W / "t.json")

def show(r):
    rep = FidelityReport.load(r.report_path)
    gate2 = {g.check: g.outcome.value for g in rep.study_gates if g.gate == 2}
    print(r.status, r.exit_code, rep.best_possible_tier.value, rep.acquisition.limits, gate2,
          [(s.key, s.state.value, s.touches_scan_edge) for s in rep.structures])

def points(v):
    return v.index_to_patient(np.stack(np.meshgrid(*[np.arange(n) for n in v.shape], indexing="ij"), -1))

def box(n=60):
    d = np.zeros((n,) * 3, np.int16); a, b = int(n * .3), int(n * .7); d[a:b, a:b, a:b] = 1
    return Volume(d, np.eye(4))

def textured(v):
    return v.with_data((v.data * 100 + np.arange(v.shape[2]) % 7).astype(np.int16))

def kidneys(mirrored):
    """Unequal kidneys. Mirrored: the array is flipped, and names follow the image side, as a model does."""
    a = np.diag([2., 2., 2., 1.]); a[:3, 3] = -100
    g = Volume(np.zeros((101,) * 3, np.int16), a); p = points(g)
    ball = lambda c, r: (((p - c) / r) ** 2).sum(-1) <= 1
    d = np.zeros(g.shape, np.int16)
    d[ball((50, 20, 0), (22, 18, 40))] = 1; d[ball((-50, 20, -10), (18, 16, 30))] = 2
    if mirrored: d = np.array([0, 2, 1], np.int16)[d[::-1]]
    return g.with_data(d * 100 + 5 * (p[..., 1] > 0).astype(np.int16)), g.with_data(d)

KIDNEYS = StructureTable(structures=[st(1, "kidney_left", "left"), st(2, "kidney_right", "right")])
BLOCK = StructureTable(structures=[st(1, "block")])
```

## High

### 1. Study-level warnings never reach a structure

`structure_state` keeps a study-level result only when `stops_pipeline` is true. A study-level `WARN` is dropped. This covers the two gate 2 warnings that point to a mirrored scan (the sizes of liver and spleen exchanged; the tip of a cut heart pointing right) and every warning of gate 1. The rule "a soft gate lowers the structure's status" is not met.

```python
# file: f01.py
from setup import *
PARTS = [((-60, 20, 20), (24, 22, 36)), ((45, -10, 20), (45, 42, 38)), ((40, 60, -50), (22, 18, 30)), ((-40, 60, -50), (22, 18, 30))]
def labels(p):
    d = np.zeros(p.shape[:-1], np.int16)
    for n, (c, r) in enumerate(PARTS, 1): d[(((p - c) / r) ** 2).sum(-1) <= 1] = n
    return d
at = [np.array([-100., -100., -100. + 2 * k]) for k in range(101)]
y, x = np.meshgrid(np.arange(101) * 2., np.arange(101) * 2., indexing="ij")
px = np.stack([labels(np.stack([x + q[0], y + q[1], np.full_like(x, q[2])], -1)) * 50 + 1000 + np.arange(101) % 3 for q in at]).astype(np.int16)
sd.write_classic(sd.Slices(px, at, sd.AXIAL, (2., 2.), 2.), W / "d", sd.ct())
v = load_nifti(W / "i" / ingest_study(W / "d", W / "i").series[0].stacks[0].volume_file)
save_nifti(v.with_data(labels(points(v))), W / "l.nii.gz")
StructureTable(structures=[st(1, "liver"), st(2, "spleen"), st(3, "kidney_left", "left"), st(4, "kidney_right", "right")]).save(W / "t.json")
show(run_study(W / "d", W / "o", labels_path=W / "l.nii.gz", table_path=W / "t.json"))
```

- **Observed:** `liver_spleen_size` is `warn`, the run is `complete`, and the spleen and both kidneys are `consistent`. The liver asks for care for another reason (its small volume).
- **Impact:** the check that suspects a left/right error fires, and the model still says "consistent".
- **Fix:** apply study-level warnings of gate 2 to every sided structure, and those of gate 1 to every structure. Alternatively list, per check, which structures it covers. Add a test at the level of `run_study`.

### 2. A mirrored scan is shown as consistent

In the 23:34 copy, any gate 2 result other than `NOT_RUN` counted as evidence for left and right. `paired_sides` compares the names with the image, so it also passes on a mirrored scan. Mirrored kidneys came out `complete`, both `consistent`, with no word of doubt.

`run.py` was corrected during the audit. It now asks `mirrored_scan_was_checked`. State on the live tree:

```python
# file: f02.py
from setup import *
for mirrored in (False, True): show(run(*kidneys(mirrored), KIDNEYS))
```

- **Observed, NIfTI:** both kidneys are `check_with_care` and the limit `sides_unconfirmed` is set. This part is fixed.
- **Observed, DICOM** (the output of block 1 shows it): sided structures stay `consistent`, and only the study limit `sides_from_scanner_record` is added.
- **Impact:** a DICOM file whose orientation was altered before it arrived (a faulty converter or anonymiser) is indistinguishable from scanner output. The GLB carries the state, not the limit.
- **Fix:** decide whether this is accepted and record it in `docs/decisions.md`. If it is, put the limit in the GLB extras too. Do not trust the record for series marked `DERIVED`.

### 3. A 4D NIfTI with a singleton axis becomes a false volume

`header.shape` is stripped of every 1, wherever it stands. `load_nifti` squeezes the array and keeps the affine unchanged.

```python
# file: f03.py
from setup import *
for shape in ((64, 64, 1, 40), (64, 1, 48, 40)):
    f = W / ("c%d" % shape[1]); f.mkdir()
    im = nib.Nifti1Image(np.random.default_rng(0).integers(0, 900, shape, dtype=np.int16), np.diag([1, 5, 2, 1.]))
    im.header.set_xyzt_units("mm", "sec"); im.set_sform(im.affine, 1); im.set_qform(im.affine, 1); nib.save(im, f / "cine.nii.gz")
    s = ingest_study(f, W / (f.name + "o")); k = s.series[0].stacks[0]; t = triage(s)
    print(shape, "->", k.usable, k.shape, t.primary, t.best_possible_tier)
    print("voxel", load_nifti(W / (f.name + "o") / k.volume_file).spacing)
```

- **Observed:** both files are usable and chosen as primary. 40 time points of one slice become 40 slices. In the second file, the spacing of the removed axis is given to another axis.
- **Impact:** a 3D model of something that is not a body, or one with wrong proportions, passes every gate.
- **Fix:** accept only 3D files, or files whose axes after the third are all 1. Remove only those trailing axes, never one of the first three. Apply the same rule in `load_nifti`.

### 4. A stopped run leaves the previous model

`run_study` writes into an existing folder and clears nothing. A refused run leaves the previous report, model and explanations in place.

```python
# file: f04.py
from setup import *
image, labels = kidneys(False)
a = run(image, labels, KIDNEYS, "same"); b = run(image, labels.with_data(labels.data[::-1].copy()), KIDNEYS, "same")
print(a.status, b.status, b.glb_path, "old model still there:", (W / "same/model.glb").exists())
```

- **Observed:** `complete stopped None old model still there: True`. The old GLB and its hash file agree with each other. Its `fidelity_report_sha256` does not match the new report. The new viewer page compares the two and shows a warning, but it still draws the model.
- **Also observed:** `run.json`, added during the audit, records `stopped` or `refused` correctly. It is written only when `run_study` returns. After an exception (block 27) the old file still says `complete`.
- **Impact:** a viewer that opens the folder shows a model that the pipeline has just refused, possibly of another study.
- **Fix:** write to a new temporary folder and rename it when the run ends, or refuse a folder that is not empty. Readers must compare `fidelity_report_sha256` with the report before showing a model.

### 5. Two runs into one folder mix two studies

There is no lock. The second run starts when the first has finished ingest:

```python
# file: f05.py
from setup import *
import subprocess
for n, size in ((0, 190), (1, 50)):
    v = Volume(np.zeros((size,) * 3, np.int16), np.eye(4)); v = v.with_data((((points(v) / size - .5) ** 2).sum(-1) <= .16).astype(np.int16))
    (W / f"s{n}").mkdir(); save_nifti(textured(v), W / f"s{n}/i.nii.gz"); save_nifti(v, W / f"l{n}.nii.gz")
BLOCK.save(W / "t.json")
def start(n):
    return subprocess.Popen([sys.executable, "-m", "trasluz.cli", "run", str(W / f"s{n}"), str(W / "o"), "--labels", str(W / f"l{n}.nii.gz"), "--table", str(W / "t.json")], stdout=subprocess.DEVNULL)
a = start(0)
while not (W / "o/ingest/study.json").exists(): time.sleep(.05)
b = start(1)  # the first run has finished ingest and is still building
print("exit codes", a.wait(), b.wait())
print("report:", FidelityReport.load(W / "o/fidelity-report.json").acquisition.shape)
print("ingest:", json.loads((W / "o/ingest/study.json").read_text())["series"][0]["stacks"][0]["shape"])
```

- **Observed:** both exit 0. The report and GLB describe the first study (190³ voxels), the `ingest` folder holds the second (50³).
- **Impact:** source images of one study stand beside the model of another. The first run must be the longer one. With fixed delays, 1.5 to 3.5 seconds mixed the studies and 5 seconds did not.
- **Fix:** the temporary folder of finding 4, plus an exclusive lock.

### 6. The safety wiring of the pipeline is almost untested

49 hand mutations were applied one at a time to the 23:34 copy. One is equivalent and is not counted. See [Mutation results](#mutation-results). The stages are well tested; the code that joins them is not. In `run.py`, these changes break no test: ignoring a gate 2 stop, leaving gate 5 out of the state, dropping the warnings of the fast preview, losing the partial mark, switching off the grid check, switching off the hash check, and raising the Tier A limit from 1.25 to 3.0 mm.

- **Reproduction:** in a copy of the repository, replace `[*study.study_gates, *stack.gates, *orientation]` with `[*study.study_gates, *stack.gates]` in `run.py`, then run `pytest tests`.
- **Impact:** an edit can disconnect a hard gate without anyone noticing. `run.py` was being edited during this audit.
- **Fix:** one test at the level of `run_study` for each item above.

### 7. The checker accepts swapped states in a summary

The state rules apply to the segment of each structure. In the summary, `{{name:…}}` and the counts may be combined freely.

- **Reproduction:** with the fixtures of `tests/explain/conftest.py`, replace the summary in both languages. English text: `This model has {{n:count_all}}. In it, {{n:count_not_reliable}}: {{name:s1}}, and {{n:count_consistent}}: {{name:s4}}. Then {{n:count_check_with_care}}. {{review}}.` Then call `check`. In the fixture `s1` is consistent and `s4` is not reliable.
- **Observed:** accepted. The filled text reads: *1 marked "Not reliable, not shown": left thigh bone, and 1 marked "Consistent with the images": left kidney.* Both statements are false.
- **Impact:** a language model can state the opposite of the report. The required human approval is the only barrier left. The template text is not affected.
- **Fix:** forbid `name:` placeholders in the summary, or add a placeholder that lists the names for each state, filled by code.

## Medium

### 8. A disease word in a structure table reaches the outputs

```python
# file: f08.py
from setup import *
p = phantoms.chiral_block()
r = run(p.image, p.labels, StructureTable(structures=[st(1, "block", name="lung tumor"), *p.table.structures[1:]]))
print(r.status, r.exit_code, "in GLB:", b"lung tumor" in r.glb_path.read_bytes(), (r.out_dir / "explanation-error.txt").read_text())
```

- **Observed:** `complete 0`, the word is in the GLB, and the only trace is `explanation-error.txt`. In the copy, a key `kidney_left` with side `right` was also exported without complaint.
- **Impact:** this breaks project rule 4. It needs a table from outside the built-in list.
- **Fix:** check names, and key against side, when the table is loaded. Refuse before gate 2.

### 9. `--stack` overrides triage without a trace

```python
# file: f09.py
from setup import *
for extra in ({"SeriesDescription": "SCOUT"}, {"ImageType": ["ORIGINAL", "PRIMARY", "MIP"]}):
    for d in ("d", "i", "o"): shutil.rmtree(W / d, ignore_errors=True)
    sd.write_classic(sd.regular(n=30, rows=40, cols=40, spacing=(1., 1.), step=1., thickness=1.), W / "d", sd.ct(**extra))
    s = ingest_study(W / "d", W / "i"); v = load_nifti(W / "i" / s.series[0].stacks[0].volume_file)
    d = np.zeros(v.shape, np.int16); d[10:25, 10:25, 8:20] = 1; save_nifti(v.with_data(d), W / "l.nii.gz"); BLOCK.save(W / "t.json")
    r = run_study(W / "d", W / "o", stack_id="s01-1", labels_path=W / "l.nii.gz", table_path=W / "t.json")
    print("triage chose", triage(s).primary, "|", r.reason); show(r)
```

- **Observed:** triage chooses nothing, the run is `complete`, Tier B, the structure is `consistent`. The reason shown to the user is still "No series in this study can be turned into a 3D model."
- **Impact:** a projection image, which has no true depth, becomes a "consistent" model.
- **Fix:** refuse projections and localizers even with `--stack`. For other rejections, write the override and triage's reason into the report and lower the state.

### 10. `NumberOfFrames` is trusted before any limit

```python
# file: f10.py
from setup import *
import pydicom
sd.write_enhanced([sd.regular(n=3, rows=8, cols=8)], W / "d/a", sd.ct())
x = pydicom.dcmread(W / "d/a"); x.NumberOfFrames = 20000; x.save_as(W / "d/a")
t = time.time(); ingest_study(W / "d", W / "o"); print((W / "d/a").stat().st_size, "bytes", round(time.time() - t, 1), "s")
```

- **Observed:** with 200,000 frames, 6.6 s and 292 MB peak on the copy, and 24.5 s on the live tree while other work was running. Time grows linearly. The field allows about 2 × 10⁹.
- **Impact:** one small upload blocks a worker.
- **Fix:** compare the number with the length of the per-frame sequence and of the pixel data, and with a fixed maximum, before the loop.

### 11. Decompression is bounded for ZIP only

- **Reproduction:** write a `.nii.gz` with a valid header for 700 × 700 × 500 `int16`, one non-zero voxel and zeros for the rest. Call `ingest_study`.
- **Observed, live:** a file of 476,351 bytes expands to 490 MB, is accepted as usable, and the process peaks at 1,120 MB. On the copy, 699,901 bytes gave a peak of 2,114 MB, and a DICOM file with the deflated transfer syntax of 307,598 bytes gave 783 MB.
- **Impact:** the limit of 1.5 × 10⁹ voxels permits several gigabytes from a small file.
- **Fix:** apply the ratio rule of the ZIP path to these formats, lower the voxel limit to what the machine can process, and run ingest under a memory limit.

### 12. Infinite values pass gate 1

```python
# file: f12.py
from setup import *
sd.write_classic(sd.regular(n=12), W / "d", sd.ct(RescaleSlope="1e300"))
k = ingest_study(W / "d", W / "o").series[0].stacks[0]
print(k.usable, [(g.check, g.outcome.value, g.values.get("largest_difference")) for g in k.gates if "pixels" in g.check])
```

- **Observed:** usable, `second_reader_pixels` passes with `largest_difference` = `inf`. The tolerance is computed from the largest value of the volume under test, so it is infinite too. For a volume with one value of 3 × 10⁹ it is about 3,000.
- **Impact:** the check that should expose a decoding error is loosest when values are most wrong. The NIfTI path does test for finite values.
- **Fix:** refuse non-finite values in `load_volume`, and compute the tolerance per voxel, or from the rescale values with a fixed ceiling.

### 13. Tier A for resampled NIfTI data

```python
# file: f13.py
from setup import *
v = box(); image = textured(v)
show(run(image.with_data(np.repeat(image.data[:, :, ::5], 5, axis=2)), v, BLOCK))
```

- **Observed:** Tier A, although every slice is repeated five times and `dicom_facts_available` is `NOT_RUN`.
- **Impact:** Tier A tells the user that the surface was measured at that resolution. A NIfTI file cannot show this.
- **Fix:** cap NIfTI input at Tier B unless the acquired spacing is confirmed. Refuse or cap identical neighbouring slices.

### 14. An unconfirmed scale is not passed on

- **Reproduction:** save an image whose NIfTI header gives microns as its unit, then run it.
- **Observed:** gate 1 warns and caps the tier at B. The structure stays `consistent`, `limits` does not mention scale, and the clinician text still states a volume (for the test block, "13,8 cm³").
- **Impact:** a volume is stated although the scale is unknown. The documents say measuring is disabled in this case.
- **Fix:** carry the scale flag from triage into the report as a limit, and leave out volumes when it is false. Finding 1 has the same cause.

### 15. Cuts at padding are not seen

```python
# file: f15.py
from setup import *
v = box(); d = v.data.copy(); d[15:45, 15:45, 30:45] = 1; d[:, :, 45:] = 0
i = (np.arange(60)[:, None, None] % 7 + 100 + 50 * d).astype(np.int16); i[:, :, 45:] = 0
show(run(v.with_data(i), v.with_data(d), BLOCK))
```

- **Observed:** `consistent`, not partial. The structure ends exactly where the image turns into empty slices.
- **Impact:** decision 21 fails for resampled volumes, tilted fields of view and circular CT fields. A cut organ is presented as whole.
- **Fix:** treat the border of constant padding as the edge of the scan. Use the DICOM padding value where present.

### 16. Allowed words can form forbidden sentences

The vocabulary check looks at one word at a time. With the project's own fixtures, these were appended to a correct segment and accepted:

- "It may be the reason you came for this scan." / "Puede ser el motivo de su estudio."
- "There is an area in it that has been noted." / "Hay una zona en ella que puede ser lo que usted tiene."
- "What you have may come from here." / "La zona está tomada."
- "A part of it was taken." / "Una parte fue tomada." / "Part of it had to go."
- "Take this report with you and go for the scans."

**Impact:** they hint at a finding, an operation or advice (project rule 4). Human approval is the remaining barrier. **Fix:** remove `reason`, `motivo`, `noted`, `taken`, `tomada`, `came`, `go`, and "have/tiene" with "you/usted" from the vocabulary; add these sentences as tests. Allowing only whole reviewed sentences would close the class.

### 17. Missing gates look like passed gates

The report holds results for gates 1, 2, 3 and 5 only. Gates 4, 6 and 7 do not appear, although "consistent" is defined as "all checks passed". For a modality other than CT, `ct_intensity` is absent too. **Fix:** write a `NOT_RUN` entry with a reason for each, and test that all seven are listed.

### 18. No way to record a human decision at gate 2

A complete heart whose tip points right stops the run. That can be a mirrored file, or a real anatomical variant. The stop is right, but there is no parameter to record that a named person checked the source. **Impact:** such a person can never get a model, and the likely workaround is to edit the label map. **Fix:** a signed override, stored in the report, with every sided structure marked for care.

### 19. The one-person gate errs both ways

Identity is a hash of ID, birth date and issuer. The same ID with the birth date missing in one series is refused as two people. Two people who differ only by name, or a second person without an ID, pass. **Fix:** compare the fields separately. A missing field is "unknown" and gives a warning. Include the name in the comparison without storing it.

### 20. Memory

Peak memory of a complete run on the 23:34 copy, one synthetic structure: 745 MB at 10.5 million voxels, 1,117 MB at 21.0 million, 1,799 MB at 41.0 million. The mesh code has changed since, so measure again. **Suspected:** extrapolated linearly, 512 × 512 × 2,000 voxels would need about 21 GB. **Fix:** refuse early when the estimate exceeds the memory available, and process each structure in its own box.

### 27. Header text of a supplied label map is copied

This code was added to `run.py` during the audit. A label map ending in `.gz` is copied byte for byte into `segment/labels.nii.gz`. The ingest stage removes free text from NIfTI headers; this path does not.

```python
# file: f27.py
from setup import *
import gzip
v = box(); r = run(textured(v), v, BLOCK, "same")
n = nib.load(W / "l.nii.gz"); n.header["descrip"] = b"CANARY^NAME"; nib.save(nib.Nifti1Image(np.asanyarray(n.dataobj), n.affine, n.header), W / "named.nii.gz")
r = run_study(W / "s", W / "o", labels_path=W / "named.nii.gz", table_path=W / "t.json")
print("header text in run folder:", [f.name for f in (W / "o").rglob("*.nii.gz") if b"CANARY" in gzip.decompress(f.read_bytes())])
bad = v.data.copy(); bad[0, 0, 0] = 9; save_nifti(v.with_data(bad), W / "l.nii.gz")
try: run_study(W / "s", W / "same", labels_path=W / "l.nii.gz", table_path=W / "t.json")
except ValueError as e: print("raised:", e, "| run.json still says:", json.loads((W / "same/run.json").read_text())["status"])
```

- **Observed:** the canary text of the header is in `labels.nii.gz` in the run folder. The second line of output shows the stale `complete` of finding 4.
- **Impact:** some tools write a name or a file path into `descrip` or `db_name`. It would reach a folder that the project treats as free of identifiers.
- **Fix:** always write the copy with `save_nifti`. Write a `running` status at the start of a run and a `failed` status after an exception.

## Low

**21. `.gitignore`.** In the 23:34 copy, `.vtp` meshes, reports, study records, explanations and ZIP archives were not ignored. They are now. Still not matched outside the ignored folders: a `study.json` that is not in an `ingest` folder, and DICOM files without an extension. No name pattern can catch the latter, so a pre-commit check of file content is needed.

**22. Tracebacks instead of a refusal.** A label missing from the table raises `ValueError`. So does a negative label (it was `OverflowError` on the copy). `--stack nope` raises `KeyError`. On the copy: NIfTI with 64-bit integers (`ValueError`) or RGB voxels (`TypeError`), a floating-point label map (`ValueError`), and a corrupt ZIP stream (`zlib.error`, not in the list at `ingest/discover.py:220`). Two keys that differ only in case overwrite each other on macOS, and the hash check reports it later. Fix: validate the label map and the table before gate 2, and convert these errors to `refused`.

**23. "Complete" without content.** An empty label map gives `complete`, exit 0, no structures and no model. An all-zero NIfTI image gives `complete` with a `consistent` structure. A plate of 20 × 20 × 1 voxels is `consistent`, Tier A, with a volume, although the documents say that volumes at about two voxels are not measurements. Fix: a separate status for "nothing to show", the blank-image check for NIfTI, and a minimum thickness for "consistent".

**24. Blender template.** Tested without Blender, by calling `read_job` with a stub. `out_dir` accepts `/etc` and paths with `..`, and `samples: true` is accepted. The GLB is not checked against its hash file or its report. By reading: stills and `render.json` carry no tier, partial mark or notice, although the documents say these travel with every export.

**25. Permissions.** Reports, meshes and explanations are written 0644 in folders 0755. Fix: 0600 and 0700.

**26. Stale comment.** `core/structures.py:41` says that a cut structure is not shown. Decision 21 says it is shown as partial.

## Suspected, not reproduced

- Blender may follow external file references inside a GLB given to `still.py`.
- A GLB over 4 GB would fail in the header packing.
- A JPEG 2000 stream may declare a larger image than the DICOM header, so the header limit may not bound the decoder.

## Mutation results

Of 48 mutations that change behaviour, 30 were caught by the tests of their own stage. The other 18 survived those and the whole suite of the 23:34 copy (tests that need dcm2niix or lab data were skipped):

| File | Change that no test noticed |
| --- | --- |
| `run.py` | Gate 2 stop ignored |
| `run.py` | Gate 5 left out of the state |
| `run.py` | Warnings of the fast preview dropped |
| `run.py` | Partial mark never passed to the GLB |
| `run.py` | `touches_scan_edge` always false in the report |
| `run.py` | Grid check between labels and image switched off |
| `run.py` | Hash check of the volume switched off |
| `run.py` | Tier A limit 1.25 to 3.0 mm |
| `export/glb.py` | `partial` always false |
| `export/glb.py` | Normals point inwards |
| `verify/roundtrip.py` | Distance measured from mesh to labels only, not back |
| `verify/roundtrip.py` | 95th percentile limit 1.0 to 1.9 voxels |
| `verify/orientation.py` | Margin for paired organs 5 to 20 mm |
| `verify/orientation.py` | Margin for single organs 10 to 40 mm |
| `verify/orientation.py` | Liver to spleen ratio 2.0 to 1.1 |
| `verify/anatomy.py` | Gap ratio between vertebra levels 1.6 to 1.95 |
| `ingest/tolerances.py` | Missing slice ratio 1.5 to 1.95 |
| `ingest/tolerances.py` | Slice position tolerance 0.2 to 0.6 mm |

`tests/export/test_glb.py`, `tests/verify/test_roundtrip.py` and `tests/run/test_run.py` changed after the copy, so check these lines again before writing new tests. All mutations of coordinates, slice order, winding and state rules were caught. For each limit, add one test just inside it and one just outside.

## Tests: what was read

More than 40 tests were read, across all stages. Most compare with analytic solids or with an independent method and would catch a real error. Weak spots:

- `tests/run/test_run.py` had five tests in the copy and has seven now; by name, neither new one covers an item of finding 6.
- `test_no_identifier_reaches_any_output` covers `study.json` and the NIfTI header, but not private tags, the outputs of `run_study`, or the console.
- The anatomy tests replace the installed reference ranges, so the installed values are not tested.
- One assertion in the `test_open_inverted…` test of `tests/verify/test_roundtrip.py` has a redundant `or`.
- The dcm2niix and lab tests skip silently on this Mac. A skip is not a pass; print the reasons in the test summary.

## Checked and found sound

- **Coordinates.** 33 of 33 cases: 24 axis-aligned orientations, 3 oblique, reversed instance numbers, 3 patient positions, shuffled multi-frame files, and NIfTI of both handedness. Image mismatch was 0; the marker error from DICOM to the GLB was at most 0.29 mm.
- **Labels mirrored against the image**, with paired organs: stopped. Conflicting `sform` and `qform`: refused.
- **Privacy.** Canary text in 840 tags, private tags, file names and folder names, in classic and enhanced DICOM, reached no output file, file name or console line. The ingest stage drops NIfTI header text. Exception: finding 27.
- **Archives and paths.** Traversal, absolute paths, backslashes, links and nested archives are refused. Structure keys such as `../../evil` are refused.
- **Malformed DICOM.** Short pixel data stops the study, an oversized matrix is refused, and 5,000 nested sequences do not crash it.
- **Code execution.** No `eval`, `pickle`, unsafe YAML, `shell=True` or `os.system` in `src/` or `studio/`. Child processes get argument lists.
- **Checker, characters.** Zero-width, soft-hyphen, Cyrillic, right-to-left, foreign-digit, split-word and accented forms of forbidden words were rejected.
- **Gate 5** measures both directions, weighted by area. States in GLB: a `not_reliable` structure is left out and listed.

## Not checked

- `still.py` in Blender, and dcm2niix as second reader: neither is installed on this Mac.
- Real segmentation output, and any real study.
- The new packages `design`, `serve`, `tools` and `web/`, and the new mesh files (`decimate`, `distance`, `polydata`, `threads`), which were being written.
- Known vulnerabilities in the installed dependencies, and random fuzzing of the DICOM and image decoders.
