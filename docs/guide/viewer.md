# Explore a model and its images

[Task index](./index.md) · [Synthetic example](./quickstart.md) · [Fidelity](./verification.md) · [Spine visualization audit in Spanish](../research/16-spine-visualization.md)

## GOLD 02 on desktop

Use the [companion builder](../../experiments/spine-lab/gold/GOLD02.md#desktop-companion) for a frozen edition. The standalone viewer opens with the 3D model and reference image side by side. The two panes have independent scales. **Ampliar 3D** gives the model both columns. **Mostrar RM** restores the pair.

| Goal | Controls |
| --- | --- |
| Compare with an image | Keep **Vinculado a la RM**, choose a series and move the image slider. **Alinear con RM** turns the camera. **Ver RM** places the image in 3D. **Recortar** removes one half. Each is independent. |
| Inspect a different angle | Choose **Axial**, **Sagital**, **Coronal** or **Desde la cámara**. Use **Inclinación**, **Giro** and **Posición**. The plane stays fixed during camera motion. **Tomar vista** samples the camera again. **Invertir** exchanges halves. **Restablecer** clears clipping and returns to the linked mode. |
| Inspect a layer | Under **Capas 3D**, choose an individual piece, visible discs, visible bones or everything currently visible. Adjust colour and opacity. **Añadir capas** opens the optional context groups. **Restaurar capas** clears the material overrides. |
| Compare editions | Switch **GOLD 01** on and off. Both versions use the same camera and the same bounds for each focus. Extra context does not move a free plane. **Cambios** temporarily suspends custom colours and opacity to keep its scale readable. |

A free plane cuts geometry only. It hides the image plane and signal marks in 3D. The reference pane keeps the selected original image and its own comparison outlines. Position is a percentage of the projected half extent of the focus box. The two editions share that box. The display controls change neither the underlying geometry nor the scores. GOLD is an experimental comparison.

## Application viewer

On desktop, open a completed exam and choose **Model and images**. **Simple view** opens on the model. **Full view** also opens the source images. Toggle **Structures**, **Source images** or **Details** to arrange the workspace. Select a structure in the list or model to see its details. **Escape** dismisses the last panel. A narrow window makes room by closing the opposite side.

Use **Model** beside the exam title to switch between completed 3D runs, [installed Blender scenes](./blender.md#browse-saved-scenes) and available AI versions. A run shows its number and recorded recipe when available. **Process again** opens a separate confirmation. To find unfinished runs, history and editing, open the exam title. **Review** holds warnings and AI controls. Its label changes while a check is running, if it fails or if corrections are requested. The version selector appears when another model is available. The notice remains visible below the viewer.

See the [desktop audit and synthetic screen comparison](../research/18-visor-escritorio.md).

1. Open **Cut**. Choose the axial, sagittal or coronal grid plane. Move by one image with the arrows or drag the slider. Switching between simple and full views keeps the chosen axis and manual visibility choices.
2. Choose **Cut with image**, **Image only** or **Cut without image**. The status identifies an acquired plane, a reformatted plane or a grid whose acquisition direction is unknown. A known gap or an out-of-coverage point suspends the cut and clears the previous image. Choose a covered point to resume.
3. By default the cut faces the camera. **Lock half** keeps the same half through a rotation. **Flip** also locks it. Selecting a different grid axis releases the lock. **Reset cut** restores the default axis and cut mode at the current point.
4. For **Oblique · model only**, choose the pivot using the linked cursor. The two angles rotate the normal. Offset runs from the pivot to the projected grid limits in either direction. The viewer does not resample an oblique image or fill the opening with an invented surface.
5. Open **Layers**. Choose **By level** when explicit vertebral keys are available. The region supplies the hue, numbered levels alternate shades and other eligible shapes turn neutral. Select a measured structure for a custom colour. Tick the group option before changing its colour to apply it to the same system. **Reset colours** clears overrides for the active version.
6. **Faded context** limits the opacity of already faded pieces. The selected structure has a separate opacity control in its detail panel. Use the list for visibility. The saved PNG carries the active cut description, relevant display states, fidelity notices and the viewer notice.

The application keeps colour edits in memory per version. AI-modelled and illustrative parts retain their dedicated appearance. No setting changes a recipe, label map, evidence tier, GLB or Blender scene.

## Repeat the checks

Run the [browser prerequisites](./testing.md) and then `.venv/bin/python -m pytest -rs tests/web tests/design tests/app/test_app_pages.py`. The [GOLD desktop test](../../tests/web/test_gold_desktop.py) builds a standalone page from blocks and a grey grid. It exercises four desktop sizes, image independence, switching editions and preserving the sealed input. The [viewer tests](../../tests/web/test_viewer.py) and [linked series tests](../../tests/web/test_linked.py) exercise oblique geometry, contrast, coverage, touch input and PNG captions.
