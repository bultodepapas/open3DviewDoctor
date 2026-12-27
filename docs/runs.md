# Runs and how two of them are compared

One exam can be processed several times: by another version of the program, with other settings, with an agent's work on top. Every run keeps its own folder. This page says what a run records about its own making, and what `trasluz compare` measures between two of them.

## What a run records

`run.json` in the run folder says how the run ended and, under `making`, how it was made (`src/trasluz/core/making.py`). It is written however the run ends: complete, stopped, refused or with an error.

| Field | Holds |
| --- | --- |
| `run_id` | A random name for this run. It stays when the folder is moved |
| `recipe_sha256` | A hash of everything here that shapes the result. Two runs with the same one were made the same way from the same images |
| `started_at` | When the run started. Nothing about when the scan was made |
| `program` | Version, commit (or `unknown`), whether the program's source had uncommitted changes (or unknown), a hash of the source files that shape a result, versions of the libraries |
| `images` | Hashes and grid of the stack the model was built from |
| `stages` | In order: each stage with its settings, what it decided for single structures, and its time |
| `gates` | All seven: which ran, with which checks and limits, and which did not |
| `machine` | Processor, cores, memory, system, and the graphics card if one was used |

- **What the recipe leaves out:** the id, the times, the machine and the commit. The source hash stands for the code, so a commit that changes only documents leaves the recipe as it was, and a change that was never committed shows.
- **What the recipe includes although nobody set it:** decisions made while the run went on, such as the step of the segmentation that had enough memory, or how far a structure was filled between slices. A model on a graphics card can give slightly different labels each time, so a decision that follows from the labels can differ between two runs with the same settings.
- **A label map made elsewhere** is recorded by its hash and by the model names in its structure table. How it was made is not known.
- **Never recorded:** a path, a host or user name, a network address, a date of the study, text from a header.
- **A run without `making`** was made before this was recorded. That is not an error; `Making.of_run(folder)` returns `None`.

## Comparing two runs

```bash
trasluz compare RUN_A RUN_B --out comparison.json
```

It prints a table and writes the whole comparison as JSON (`src/trasluz/compare/records.py`). It writes nothing into the run folders. Exit code 3 means refused, with the reason.

**Same images only.** Two runs are comparable if the volume they were built from has the same hash, or if the files of the series are the same and the grid is too. `--other-study` lifts this. Distances then mean something only if both studies use the same patient coordinates, and the comparison says so.

| Part | What is compared |
| --- | --- |
| How they were made | The two records field by field. If one run has none: the program version and the tools in the fidelity reports |
| Structures | Matched by key. State and tier, volume from the label map, the outcome of each check, the figures of gate 5 |
| Surfaces | Distance between the two display meshes in millimetres, in both directions: mean, 95th percentile, largest |
| Agent's version | What each part counts as in each run; the distance from the measured model of the same run; the distance between the two agents' versions |
| Times | Seconds per stage, with the machine they were measured on |

The distance is measured by the code of gate 5 (`src/trasluz/mesh/distance.py`), sampled in the same way. Both directions are kept, because a piece that only one run has shows in one of them only. The table gives the larger.

### What it does not say

- **Neither run is the truth.** The comparison says by how much two runs differ, never which one is right. Two runs that agree can share the same error.
- **There is no comparison with a reference.** A label map as reference has steps of a voxel, and a surface that follows the steps would seem to fit it best. Tests against phantoms and thin scans are described in [accuracy-and-verification.md](accuracy-and-verification.md).
- **Who the agent was** is known only as far as `made_by` in its record says. Today that is the word "agent".
- **One agent's version per run folder.** A new one replaces the one before, so comparing two agents needs two copies of the run.
- **The coarser levels** for the browser are not compared, only the full display meshes.

### Time

Measured on 2026-12-27 on an Apple M1 (8 cores, 8 GB, VTK 9.7.3, `trasluz` 0.0.1), with an artificial scene of 100 ellipsoids and 1.15 million triangles, the largest 131,000: 5.4 s when every surface differed. Surfaces with the same hash are not measured again; the same scene against itself took 0.01 s.
