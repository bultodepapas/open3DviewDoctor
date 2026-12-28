# Run a known shape

[Task index](./index.md) · [App setup](../../README.md#try-it-locally) · [Read the result](./verification.md)

Use the checkout and virtual environment from app setup. This asymmetric phantom has known geometry. Its labels replace the segmentation subprocess. Run from the repository root.

```sh
work=$(mktemp -d)
.venv/bin/trasluz phantom chiral_block "$work/input"
.venv/bin/trasluz run "$work/input/image.nii.gz" "$work/run" \
  --labels "$work/input/labels.nii.gz" \
  --table "$work/input/structures.json"
.venv/bin/trasluz serve "$work/run"
```

Open the printed local URL. Keep the viewer on loopback because it has no login. Stop it with Ctrl+C.

- Check `run.json` for the outcome and `fidelity-report.json` for the structures. Compare orientation against the [phantom](../../src/trasluz/phantoms/). A mirrored shape can have the correct volume.
- To try another [recipe](../recipes.md), add `--recipe recipe.json` to the run command and choose a new output folder. The CLI replaces prior outputs in a reused folder.
- This exercises reconstruction and viewing. Use the [app](./library.md) for uploads, saved runs, chat and [scene export](./blender.md).
