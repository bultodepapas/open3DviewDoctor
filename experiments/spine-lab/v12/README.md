# V12 · Layered MRI study

A parallel lab workflow for reviewing the full imaged field alongside a spine reconstruction. Start with the [English agent skill](skills/mr-field-review/SKILL.md). The reference is the frozen V11 first pass. V12 does not silently promote an earlier candidate. The application, study import, previous versions and their artefacts remain independent.

## Inputs and sequence

Run from the repository root using the editable project environment. Use new private tags under the ignored data tree. Do not put images, results or identifiers into version control. The scripts consume already registered lab data and local mesh proposals. They do not run a segmentation network or infer geometry from a lone X-ray.

1. Supply a [V11](../v11/README.md) output with sealed baseline, request, guide, cards, PNGs and registration. A private plan lists accepted regular stacks for volume display in order, plus optional rejected stacks to recover for image-only review. For example, `{"volumes":["source","cross"],"extra":[]}`. An extra entry has `group`, `folder`, `orientation` and `seq`. Its local folder must hold a rejected series record, input digest and original NIfTI from the corresponding registration run. Never use another study as context.
2. Run prepare. Make a private subdirectory per reviewed proposal group in the new run. Each contains `additions.npz` with `<key>__v` LPS millimetre coordinates and `<key>__f` zero-based triangles, `parts.json` keyed by surface, `metrics.json` and SHA-256 sidecars. Use unique keys, a display label, kind, clipped flag, sRGB color triple and a concise evidence_scope for new work. Include provenance, thresholds, exclusions, failed candidates and holdout checks locally. Inspect the evidence before assembly.
3. Run assemble with the vetted group names. Skin proxies and superficial band boundaries may be open. Closed parts require positive signed volume. The optional contacts group uses kind `interface` and includes an interfaces dictionary with source_disc and source_bone keys for each patch in its metrics file. Never use adjacency implied by names alone.
4. Run the private Blender checks. The macOS launcher uses the existing local bpy environment and a network-denying sandbox. The build reopens the file, checks packed images and transforms, tests the display controls, compares coordinates and faces, and checks triangle crossings. Full containment and tissue identity need separate checks. Reject an unsuccessful report before export. The last two image renders are optional.

~~~bash
umask 077
P=.venv/bin/python
L=experiments/spine-lab/v12
"$P" "$L/stage12.py" prepare previous-tag new-tag data/spine-lab/private-plan.json
# Install and review proposal groups locally before continuing.
"$P" "$L/stage12.py" assemble previous-tag new-tag contacts superficial viscera
bash "$L/lab.sh" new-tag check
bash "$L/lab.sh" new-tag build
bash "$L/lab.sh" new-tag render
bash "$L/lab.sh" new-tag volume
"$P" "$L/export12.py" new-tag
"$P" "$L/web12.py" new-tag cuts pack render
"$P" -m pytest -q -o addopts='' "$L"
~~~

## Inspect the outputs

The saved Blender file contains START HERE in the Text Editor. Use Scene Properties → Custom Properties → MR_card for an indexed accepted plane and MR_volume for an intensity stack. Zero hides a control. Show card textures in Solid shading with Texture colour. For the volume, hide competing anatomy, use Rendered shading and a dark background. Each tiled atlas retains the windowed pixels at native centres and a thickness mask leaves inter-slice gaps clear. The volume is an illustrative signal composite. Use individual slices for boundary review. Unlinked images stay in the Image Editor. The GLB is geometry only and keeps partial open sheets double-sided.

Open viewer.html offline with WebGL 2. Choose a preset, select or isolate a part, toggle MRI plane and Cut 3D, and compare source views with C. Use Disc close-up and J to remove inferred patches. A study-specific private index.html can host the review notes and comparison plates. Keep private even when the viewer contains no names. A plane intersection establishes where to look, without validating the predicted anatomy.

## Method references

* [An imaging review of the disc and its vertebral attachments](https://pmc.ncbi.nlm.nih.gov/articles/PMC9249043/) describes the central and peripheral junctions.
* [Ultrashort echo time imaging of the junction](https://pmc.ncbi.nlm.nih.gov/articles/PMC11398228/) explains why conventional sequences may not resolve the separate endplates.
* [Extraspinal structures on lumbar MRI](https://pmc.ncbi.nlm.nih.gov/articles/PMC4499552/) motivates a field inventory in addition to the target anatomy.
* [MR enterography](https://www.radiologyinfo.org/en/info/mrenterography) describes dedicated bowel preparation and motion control. A lumbar acquisition may support only local regions.
