# Design files

The colours, sizes and trust marks of the product, as data. The rules behind them are in [docs/design.md](../docs/design.md).

| File | What it is | Edit it? |
| --- | --- | --- |
| `tokens.json` | **The source of truth** for every value | Yes, here only |
| `tokens.css` | The same values as CSS custom properties, with light and dark themes, reduced motion and the focus ring | No, generated |
| `icons.svg` | One `<symbol>` per icon: tiers, states, partial, source | No, generated |
| `palette.svg` | Contact sheet for a human reviewer: every structure colour on both backgrounds, and the tier and state marks. Its patterns are schematic; the numbers are in `tokens.json` | No, generated |
| `build.py`, `contact_sheet.py` | Write the generated files. Standard library only | Yes |
| `../src/trasluz/design/resources/tokens.json` | Byte-for-byte copy that ships in the Python package | No, generated |

After an edit:

```
.venv/bin/python design/build.py
.venv/bin/python -m pytest tests/design
```

The tests fail if a generated file is out of date, if a structure has no colour, if two colours come too close in normal or simulated colour-deficient vision, or if a text contrast falls below WCAG 2.2 AA.

**Key names are a contract.** Add keys; do not rename or remove them. (`watermark` was removed on 2026-12-27, when nothing used it any more.) Keys that start with `$` are notes. Keys ending in `_px` are CSS pixels.

## Who uses what

| Part of `tokens.json` | Viewer | GLB exporter | Blender template |
| --- | --- | --- | --- |
| `anatomy` | Surfaces, swatches in the list, outlines on the images | Through `colour_for` | Colours come from the GLB |
| `tier`, `pattern` | Surface shader | — | Shader nodes |
| `state` | Chips; dashes when "Fidelity marks" is on | — | Outline pass |
| `partial` | Cut face, chip | Supplies `partial` per node | Cut face |
| `beside` | — | — | How many parts without a measured shape get their word beside the model |
| `scene` | Background, light, finish, soft shade, selection | — | Background, light |
| `slice` | Outlines on the images | — | — |
| `ui`, `icons` | Everything else | — | — |

### Viewer

Link `tokens.css` and use the custom properties; read `tokens.json` for the values that go into WebGL. Names map directly: `ui.colour.light.text_muted` is `--ui-text-muted`, `ui.space.3` is `--space-3`. The theme follows the system unless `data-theme="light"` or `"dark"` is set on `<html>`.

The viewer takes a structure's colour from `anatomy`, and from its GLB material only if the key is not known. A GLB made before a change of the palette therefore shows the new colours in the viewer and the old ones elsewhere.

### GLB exporter

```python
from trasluz.design import colour_for

colour_for("femur_left", "bone")  # (r, g, b), sRGB 0-255
```

`colour_for` is deterministic, gives both members of a pair the same colour, and falls back to the colour of the body system for a key it does not know. glTF base colours are linear, so the exporter converts, as it already does. Tier, state and partial stay in the node's `extras`; they are not baked into the colour.

### Blender template

- Colours: use the imported materials. Set the view transform to Standard, or the colours shift.
- Lengths: a token of *n* CSS pixels is *n* × (short side of the image in pixels) / `scene.reference_short_side_px`. A 1.5 px hatch in a 1800-pixel still is 3 pixels wide.
- Patterns belong in the material and outlines in a render pass. Neither may move a vertex: the geometry lock (gate 6) compares them.
- Any image that contains Tier D says so in the image itself: once in the caption, with the pattern and a count, and in a short word beside the part. Nothing is written across the model.

The template does not implement these marks yet.

## The patterns, exactly

All lengths in CSS pixels; `p` is the position on screen.

- **Hatch.** With `n` the unit vector across the lines (at `angle_deg` + 90°), the distance to the nearest line is `d = |fract(p·n / pitch) − 0.5| × pitch`. The line covers the pixel where `d < width / 2`, with a one-pixel soft edge. A cross hatch is two hatches.
- **Slice lines.** The same in slice numbers instead of pixels: a line lies where the voxel index along the slice axis is a whole number, which is the centre of a slice. If lines would come closer than `min_spacing_px`, draw every 2nd, 4th or 8th.
- **Line colour.** The surface colour with its OKLab lightness changed by `lightness_shift` (range 0 to 1), blended at `opacity`.
- **`chroma_scale`** multiplies the OKLab chroma and keeps the lightness.
- **Cut face.** A surface point is on it when it lies within `tolerance_voxels` of the outer face of the image grid and its normal is within `tolerance_deg` of that face's normal. The outer face is at index −0.5 and at size − 0.5. The test is done in index space, so tilted scans need nothing special.
