"""Draw one public case three ways: slices repeated, filled in, and the real thin scan.

python look.py <spider folder> <out.png>
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import vtkmodules.vtkRenderingOpenGL2  # noqa: F401  (registers the renderer)
from common import crop, load_mask, thicken
from compare import displayed
from vtkmodules.vtkFiltersCore import vtkPolyDataNormals
from vtkmodules.vtkIOImage import vtkPNGWriter
from vtkmodules.vtkRenderingCore import (
    vtkActor,
    vtkPolyDataMapper,
    vtkRenderer,
    vtkRenderWindow,
    vtkWindowToImageFilter,
)

from trasluz.mesh import to_polydata
from trasluz.prepare import interpolate_labels

CASE, KEEP = 162, [3, 4, 5, 203, 204]


def main(root: str, out: str) -> None:
    thin = load_mask(Path(root), CASE, "t2_SPACE")
    thin = crop(thin.with_data(np.where(np.isin(thin.data, KEEP), thin.data, 0).astype(np.uint8)))
    thick = thicken(thin, 5, 2)
    filled = interpolate_labels(thick, target_spacing_mm=1).volume
    window = vtkRenderWindow()
    window.SetOffScreenRendering(1)
    window.SetSize(1500, 1200)
    for column, volume in enumerate((thick, filled, thin)):
        meshes = displayed(volume, KEEP)
        for row, (x, y) in enumerate(((0.75, 0.6), (0.15, 1.0))):
            view = vtkRenderer()
            view.SetViewport(column / 3, 0.5 - row / 2, (column + 1) / 3, 1 - row / 2)
            view.SetBackground(0.1, 0.1, 0.12)
            window.AddRenderer(view)
            for label, mesh in meshes.items():
                normals = vtkPolyDataNormals()
                normals.SetInputData(to_polydata(mesh))
                normals.SplittingOff()
                mapper = vtkPolyDataMapper()
                mapper.SetInputConnection(normals.GetOutputPort())
                actor = vtkActor()
                actor.SetMapper(mapper)
                actor.GetProperty().SetColor(
                    *((0.9, 0.85, 0.7) if label < 100 else (0.4, 0.6, 0.8))
                )
                view.AddActor(actor)
            centre = np.reshape(view.ComputeVisiblePropBounds(), (3, 2)).mean(axis=1)
            camera = view.GetActiveCamera()
            camera.SetFocalPoint(*centre)
            camera.SetPosition(*(centre + 300 * np.array([x, y, 0.25])))
            camera.SetViewUp(0, 0, 1)
            view.ResetCamera()
            camera.Zoom(1.3)
    window.Render()
    grab = vtkWindowToImageFilter()
    grab.SetInput(window)
    grab.ReadFrontBufferOff()
    writer = vtkPNGWriter()
    writer.SetInputConnection(grab.GetOutputPort())
    writer.SetFileName(out)
    writer.Write()


if __name__ == "__main__":
    main(*sys.argv[1:])
