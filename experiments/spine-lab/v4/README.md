# Reprojecting Blender surfaces onto MR acquisitions

This extension keeps the production run and prior experiments unchanged. It works from a fixed Blender scene with identity mesh transforms, its matching mesh archive, the registered volumes from the [surface lab](../README.md), a matching [V3 desk with packed planes](../ROUND3.md) and a matching sagittal TotalSegmentator run. Keep all derived outputs private. The HTML viewers embed pixels or geometry, and the Blender desks contain readable examination images.

## Replaying the extension

Use the Apple Silicon lab setup from the parent README. The fixed input folder conventions are documented in [run.sh](run.sh). Use a separate Python 3.13 environment at `data/spine-lab/muscle-env` with `musclemap-mlx==0.5.1` and prefetch [the weights](https://huggingface.co/MedMLX/musclemap-mlx/tree/7b63455fe3aa47c738a6f97cd45e2bc0dcc41bdf) to `data/spine-lab/muscle-weights`. Preserve its LICENSE and NOTICE. The safetensors SHA-256 for this release is `a8f8e3062285904e96e8cf754709a3086f48e426608eff31a8df45b4010c6eff`. The offline launcher separates Blender and MLX and strips the inherited environment. It uses macOS sandbox-exec, not a general-purpose cross-platform container.

```bash
V=experiments/spine-lab/v4
bash "$V/run.sh" stage fresh-run /private/path/to/source-tree
bash "$V/run.sh" select fresh-run /private/tmp/unique-exchange
bash "$V/run.sh" build fresh-run
.venv/bin/python "$V/phantom.py" data/public/spider data/spine-lab/fresh-run
.venv/bin/python -m pytest -o addopts='' -q experiments/spine-lab
```

The source tree must contain enhanced MR frames with per-frame geometry, standard pixel rescale and echo data, plus one distinct matching label map under a completed run. Other formats need separate importers. The code checks decoded pixels, orientation, spacing, origins and one-to-one frame assignment against the staged volumes. Two different records of the same study are not interchangeable. Do not pair a desk and a different examination.

The select command waits for a local model using the [stand-in protocol](../../../src/trasluz/agent/STANDIN.md). A replay can copy the audited `selection.json` for the same experiment to the new directory instead. The control accepts only methods within 0.0025 of the best eligible development difference. A single remaining option means the model can only ratify that choice. Separate folders preserve alternatives. Individual commands are listed in the script for continuation after an interrupted run.

## Where corrections come from

1. Check [image intersections](crossings.md) independently of the mesh. A displacement probe tests sensitivity only. Rejected registrations remain rejected.
2. Extract the actual Blender world coordinates and verify faces and positions against the scored archive. [Project each region](forward.md) along its own voxel rays. Keep the point-spread assumption explicit. Try a zero-thickness plane, Gaussian sensitivity and a uniform slab. At the exact surface-plane intersections, correlate projected and observed in-plane derivative profiles, allowing contrast reversal. Use a centre prior, shallow-ramp rejection and a subpixel quadratic peak. Do not update from weak or boundary peaks.
3. Recompute the predicted profiles on the current mesh before each iteration. The box series uses the strict volume mode of the V3 shared field with per-pass caps 0.24, 0.15 and 0.09 mm. The cumulative budget is 0.48 mm plus numerical tolerance. The gain is weaker at discs and at boundaries of canal or cord. These are heuristics. Keep trials that retain closure and orientation, no overlap on the reference grid and no more than 0.012 absolute drop in previous-mask Dice. The rules limit drift, without implying a clinically justified tolerance.
4. Use sagittal T1 only for development ranking. The final comparisons use the previous area and line checks on fixed poses. Axial T2 and STIR are excluded from the spine adjustment and selection. They have a history of inspection. The muscle workflow uses axial T2 directly and cannot claim validation on it.
5. The three-panel comparison uses the common spine classes only. V3 and V4 use the same brightness table, obtained by the median of V3 interior medians on other planes in that stack. A missing class with no estimate contributes no predicted grey value. Outside the model, black represents unknown tissue. The colour map compares absolute intensity error in a 1.5 mm band around either projected boundary with at least 55% model coverage in both versions, normalised by the stack display window. Turquoise represents 8% of the window and amber 25% or more. The comparison is an internal check. It has no quantitative relaxation maps or Bloch solver.
6. [Muscle candidates](soft.md) come from the shared volume of independent runs of the same model on T1 and T2. [Tissue notes](tissues.md) describe other methods and the limitations of nerve reconstruction. Vessel estimates and separate broad muscle groups come from the existing sagittal masks. The auxiliary layers are inset where less than about 1.2 mm separates them from an earlier object on a sampling grid. A component losing more than a fifth is skipped. Independent groups remain separate. The broad comparison uses voxel centres on the original axial grids, then checks coverage inside the nominal source slabs. It cannot establish that coarse and fine muscle classes have identical definitions.
7. Blender verifies intersections and self-contact between non-adjacent faces, reopens each scene, compares mesh arrays and exercises image visibility. The export reads the GLB back and compares the triangles and LPS coordinates. The fixed V4 scene has no morph or arbitrary Python driver. All overlays and tissue models are estimates. Finite sampling, contacts at adjacent faces, motion, orientation uncertainty and incomplete coverage still matter.

The optional control generates noisy contrast-reversed slices by averaging public [SPIDER](https://doi.org/10.5281/zenodo.10159290) mask voxels. The [dataset authors](https://doi.org/10.1038/s41597-024-03090-w) released these masks under CC BY 4.0. Each mesh is translated in three axes before the correction. This is an artificial recovery experiment rather than a segmentation benchmark.
