# Offline contour review

From the repository root, use the inputs from `align.py` and a separate run folder containing `reference.npz`, `previous.npz` (V2) and `final.npz` (V3). All three archives must belong to the same source study and use the source LPS coordinate frame. The tool verifies the volumes against the registration hashes. It cannot verify which study produced a mesh from the mesh alone.

```sh
.venv/bin/python experiments/spine-lab/review/pack.py BASE OUTDIR
.venv/bin/python -m pytest -q experiments/spine-lab/review
```

Open `OUTDIR/cortes.html` locally. The file embeds private images. Keep it with the private run and out of Git. Its content security policy restricts assets to inline content and embedded image data. It omits source filenames, paths, registration matrices and patient metadata. Any identifying text in the original pixels will remain visible.

The viewer includes the source and accepted coronal, STIR and axial T2 stacks. Each slice with a visible mesh intersection keeps its full image and its one-based position in the original volume. Axes 0 and 1 must be orthogonal in-plane axes. Their spacing determines the display aspect ratio. Pixel values are windowed once per stack at percentiles 0.05 and 99.98 and stored as 8-bit grayscale PNG for display. The contrast slider cannot recover values clipped by that window.

Choose **En paralelo** for a synchronized view of V3 and a second layer or the clean slice. Choose **Superponer** to toggle individual layers. Focus the canvas to use the arrow keys and hold Space for the clean image. The mouse wheel zooms near the cursor. Drag to pan. **Ver corte completo** resets the framing.

**Mayor cambio de V2 a V3** links to up to three slices ranked by their largest per-structure change, among structures visible in both versions. It samples each visible contour at roughly 0.25 mm intervals and estimates distances to segments from the other version using the four closest segment midpoints. The focus point is near the pooled 95th percentile in both directions. A feature that only appears in one model will be visible on the relevant slices but absent from this ranking. This is a navigation aid. It does not estimate anatomical accuracy.
