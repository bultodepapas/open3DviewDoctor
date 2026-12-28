# V14 · Canonical display package

This lab command combines a completed pipeline run with a registered [V13 review](../v13/README.md). It reads the same native volume, structure table, voxel labels and patient-coordinate mesh manifests as the application. It uses the pipeline's display focus, section judge, registration stress tests, mesh contact checks, voxelisation and GLB writer. The offline viewer and the sandboxed Blender scene share a single set of versioned arrays.

[Decision 2](../../../docs/decisions.md#2-the-voxel-label-map-is-the-canonical-result) still governs the result. The canonical voxel labels and their table stay byte-identical. The default **display** combines the pipeline surfaces with an independently switchable context. Its optional layers and local mesh repairs have no measurement authority. This command writes a separate lab package. Never place its GLB or manifest inside the source run as a substitute for a pipeline export or fidelity report.

## Run

Use the editable Python environment, the V12/V13 macOS offline Blender runtime and the lab's local viewer dependencies. Start from the repository root. The following arguments are placeholders. The completed main run needs its original, unquantized GLB, segmentation provenance, structure table, reference and display VTP files with their manifest, and the run record. Use a matching V13 tag and the directory of derived NIfTI volumes named by registered stack keys, with digests. The output tag and its baseline tag must be unused.

~~~bash
umask 077
.venv/bin/python experiments/spine-lab/v14/build14.py \
  /path/to/complete/run review-tag fresh-tag /path/to/registered/volumes
.venv/bin/python experiments/spine-lab/v14/verify14.py fresh-tag
~~~

Open `data/spine-lab/fresh-tag/index.html` locally. The viewer requires WebGL 2. The scene includes packed images, so keep the whole directory private. No hosted model or uploads are involved.

| Control | Effect |
| --- | --- |
| Blender **Model_view** or browser **0** | Default pipeline-based display |
| **1** | Complete experimental review |
| **2** | Experimental assembly with illustrated disc attachment zones |
| **Show_context** | Toggle the additional surface-only layers |
| **MR_card**, **MR_volume** | Select a registered image or an intensity stack in Blender |
| **J**, **C** | Compare against original pipeline outlines or toggle contours in the viewer |

The optional views replace the entire assembly. A disc from another assembly may intersect the canal or bone on this one. A common name alone does not justify mixing their vertices. The exported GLB contains only the default view. The earlier review remains available separately for its additional muscle controls.

## How an assembly is accepted

1. `canonical.py` checks primary image identity, affine, accepted companion identities, label and table hashes, frame, VTP signatures, triangle indices and GLB coordinates. It preserves the run's original gate record, including skipped gates. Only complementary families can enter the context. No inherited score attaches to them.
2. `contacts14.py` checks all simultaneously visible inventories using the main mesh library. Partial sheets have no interior. The strict record stays available. A negative signed distance can have an incorrect sign near a sharp corner. Only isolated depth-only alarms without crossings or containment qualify for a second check. It repeats the original probes and requires exterior winding and three unambiguous even ray counts at every flagged point. A disagreement remains a failure.
3. If the only remaining failures are self-crossings on the primary surfaces, `repair14.py` tries small local smoothing steps around the affected faces. It locks vertices shared between different source structures and preserves the face array. It rechecks the complete mesh at two tolerances and every changed pair. A repaired surface gets an illustrative tag. Revoxelising any repair must leave the original display's sampled voxel membership unchanged. This is a preservation check against the previous display. The label map itself is never rebuilt from meshes.
4. `studio14.py` reopens the sandboxed scene, checks each visibility combination, and compares world-space geometry, packed images and transforms. `export14.py` validates the GLB via the inverse coordinate transform and checks metadata. `web14.py` projects the exact endpoints at the registered acquisition planes and excludes rejected registrations. It can switch meshes of different topology.
5. `recheck14.py` compares the exported repaired GLB to the frozen pipeline display. `compare14.py` uses paired native sections, slice-level uncertainty and pose/depth perturbations where indicated. Strong edge contrast cannot identify tissue. An unresolved result confers no additional confidence. See [the main review](../../../docs/research/15-spine-lab-review.md).
6. `verify14.py` checks file bindings, round trips, mesh buffers, coverage and voxel preservation. The final manifest freezes the local deliverables. Preserve failed assemblies for inspection and use new tags for further attempts.

The comparison UI is intended for private research. It cannot establish tissue state, true physical contact, or diagnostic accuracy. The command handles a whole-disc spine model with compatible level keys and the companion context families from this lab. It does not apply to single radiographs or unrelated acquisitions.

## Synthetic checks

~~~bash
.venv/bin/python -m pytest -q experiments/spine-lab
.venv/bin/ruff check experiments/spine-lab/v13 experiments/spine-lab/v14
~~~
