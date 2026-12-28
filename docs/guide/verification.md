# Read a result

[Task index](./index.md) · [Input routing](./inputs.md) · [Run comparison](../runs.md)

1. Read [`run.json`](../../src/trasluz/run.py) first. `refused` means the input or requested setup could not be used. `stopped` means a check blocked export. For `error`, inspect `reason` before retrying. For `complete`, inspect the actual `report` and `model` fields. The app has separate [job states](../app.md#states).
2. Read [`fidelity-report.json`](../../src/trasluz/core/report.py). Check `study_gates`, `not_assessed`, then each structure's `key`, `tier`, `state`, `reasons` and `gates`. A skipped check supplies no evidence. An omitted structure tells you nothing about its presence in the person.
3. Keep [tier and state](../../src/trasluz/core/structures.py) separate. Tier tracks evidence from scan measurements (A), gap filling (B), estimates (C) or illustration (D). State reports consistency, caution or exclusion. [Hard failures](../../src/trasluz/core/gates.py) cannot be cleared by a recipe, visual inspection or a chat reply.

## Debug alignment

The [volume affine](../../src/trasluz/core/volume.py) maps voxel indices to patient LPS millimetres. Positive axes point left, posterior and superior. Use [coordinate helpers](../../src/trasluz/core/coords.py) at file boundaries. NIfTI RAS reverses X and Y. glTF metres use `(x, z, -y) / 1000`.

Run the [asymmetric phantom](./quickstart.md) through export. [Round-trip agreement](../../src/trasluz/verify/roundtrip.py) tests the displayed surface against the labels. The labels themselves can still be wrong. Compare with source slices and independent truth before claiming improved accuracy.
