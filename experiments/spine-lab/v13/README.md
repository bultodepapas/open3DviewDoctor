# V13 · Disc surface review

This experimental extension consumes a pair of V12 assemblies with a shared reference, complementary muscle groups and matching image cards. It leaves the earlier scenes intact. Keep study adapters, decisions, derivatives and logs inside ignored private storage. The lab never needs a hosted model or an uploaded image.

Read [the MR boundary guide](../v12/skills/mr-field-review/disc-boundaries.md) before proposing a change. Missing coverage and a low pixel value are different observations. A projected air gap between two meshes is also insufficient to classify the tissue between them.

## Propose and recheck

Use triangular surfaces in patient LPS millimetres. Each mask entry is a tuple of a registered label volume, the joint disc label ID and the acquired slice thickness in mm. Each view entry contains a registered intensity volume and its acquired slice thickness in mm. Preserve the original sampling grid in each volume. Its affine maps voxel indices to the shared frame. List the primary acquisition first. Use separate acquisitions, keep rejected registrations out of both lists and reserve additional contrasts for review.

With this directory on the Python path, run the following for each whole-disc mesh. Pass its superior and inferior neighbours in that order. Supply the protected closed surrounding surfaces as barriers. Exclude the target itself, old illustrative interfaces and open sheets.

~~~python
from disc13 import proposals, second_pass, guarded
from profiles13 import options

axial, rim, vote_log = proposals(mesh, (above, below), masks, views)
motions = second_pass(mesh, (axial, rim), views, masks)
regular = guarded(mesh, motions["regular"], barriers)
stable, envelope = options(mesh, axial, regular, views, barriers)
~~~

1. Trace a local axis to each opposing surface. Probe the gap at three fractions and require multiple label votes near the disc. Estimate radial motion independently. Reject unsupported extrapolation through gaps between acquisitions.
2. Smooth the displacement over connected patches. Compare local profiles with the original contour, include zero displacement and limit movement near protected meshes. Inspect the additional local, rim and hybrid fields to isolate failure modes.
3. Cut the proposal at acquired image planes. Score intermediate displacements along the plane using local gradients. The stable candidate favours the primary acquisition and penalizes conflicting observations. The envelope illustrates an inferred attachment using the same topology.
4. Recheck each candidate against the reference on paired contour arcs. Include held-out contrasts, displaced controls, registration perturbations and adjacent sections. Report missing observations and disagreement by acquisition. Inspect for new loops and folds. A smaller mesh separation alone cannot promote a candidate. Retain the original if the evidence is inconclusive. Record the selection with a deterministic private audit.
5. Use the resulting whole-disc arrays for both the Blender shape keys and the image-plane overlays. The envelope stays explicitly illustrative whatever its score. No mode estimates tissue composition, diagnostic status or true attachment.

## Stage and verify locally

Create a private plan with SHA-256 sidecars written by `trasluz.core.hashing.write_sidecar`. The `run` field is a private directory tag under `data/spine-lab`. The `base` field is the V12 broad assembly digest. The `selected` and `envelope` fields are simple NPZ stems in the run directory, with companion `selected_sha256` and `envelope_sha256` fields. Each archive contains exactly the reference disc keys suffixed with `__v` and `__f`, with matching vertex order and identical triangles. The `decisions` object maps every disc key to `keep` for identical coordinates or `stable` for the accepted candidate. Save audit digests and assumptions alongside those decisions. The staging checks concern geometry and provenance. They cannot perform the independent review.

Use fresh output tags. Commands below use illustrative names. The network-disabled Blender launcher expects the local macOS lab runtime used by V12. The web builder uses the same local Three.js installation as V12.

~~~bash
umask 077
P=.venv/bin/python
L=experiments/spine-lab/v13
"$P" "$L/prepare13.py" group-tag detail-tag new-tag data/spine-lab/example-plan.json
bash "$L/lab.sh" new-tag build
for mode in render old fit close side volume
do
    bash "$L/lab.sh" new-tag "$mode"
done
"$P" "$L/export13.py" new-tag
"$P" "$L/web13.py" new-tag cuts pack render
"$P" -m pytest -q -o addopts='' "$L"
~~~

The build reopens the scene and checks discrete disc and muscle combinations. The two GLBs use the broad context. Both are read back and compared in patient coordinates. The standalone viewer embeds the image cards and contours. Its optional report links expect private companion pages at `index.html#junctions` and `../v12-dark/index.html`. Unregistered frames remain available without projected contours.

In Blender, use **Scene Properties → Custom Properties**. Set `Disc_view` to 0 for the reference without patches, 1 for the reviewed selection and 2 for the illustrative union. Use `Muscle_detail` for alternate muscle contexts. The packed **START HERE** text lists the registered cards available through `MR_card` and describes the intensity display in `MR_volume`. Leave Python scripts disabled. In the browser, use the same numeric keys and compare against the reference outline at a fixed image plane.
