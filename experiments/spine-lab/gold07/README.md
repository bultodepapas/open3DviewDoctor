# GOLD 07 · Checks for local mesh edits

Follow the [cumulative reference workflow](../gold/README.md#continue-the-reference) and [verify the parent](../gold06/README.md) before preparing a candidate. These two checks run independently of the tool that proposed the edit. Neither approves an edition. Keep the inputs, results and working files private.

## Compare geometry

Use `check07.check_edit(before, after, permitted, bound)` on two closed, consistently oriented triangle meshes in the same physical frame. Supply a Boolean permission mask in the original vertex order and a displacement limit in millimetres. A successful no-op is possible. Inspect the changed count. The function checks the endpoints, not the path between them or contact with neighbouring objects.

For an inherited split mesh, `check_preserved_edit` also allows multiple shells. Faces incident to coincident vertices and previously recorded fine-tolerance crossing pairs must stay fixed. Both endpoints must pass the standard crossing test. Freeze any additional shells or seams in the input mask. Check the complete assembly and any mutually exclusive views separately.

## Compare the acquired planes

Call `planes07.review_planes(before, after, volume, thickness=...)` for each registered volume with acquisition planes along its third index axis. Pass the physical slice thickness when available. Compare changed row and column crossings at the centres of actual slices. Read the status before using the scores. A series needs at least two eligible planes, sufficient coverage and some edge signal. Each eligible plane has equal weight. The two shifted controls deliberately sample adjacent transitions.

Save the by-plane rows including losses and abstentions. Nearby crossings are correlated. A stronger gradient may follow the wrong edge. Reuse of a series for choosing a variant prevents interpreting the score as independent validation. Repeat on the coordinates read back from Blender, retain the original face ordering in every map and check the displayed contours against the matching native planes.

Run synthetic tests from the repository root.

```sh
.venv/bin/python -m pytest -q -W error experiments/spine-lab/gold07
```
