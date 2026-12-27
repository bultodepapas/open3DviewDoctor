"""Two or more runs of one study from the same camera, whole and close.

    python shots.py <out.png> <run folder> <run folder> ... [--keys vertebrae_L3 ...] [--from x y z]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import vtkmodules.vtkRenderingOpenGL2  # noqa: F401  (registers the renderer)
from vtkmodules.vtkFiltersCore import vtkPolyDataNormals
from vtkmodules.vtkIOImage import vtkPNGWriter
from vtkmodules.vtkRenderingCore import (
    vtkActor,
    vtkLight,
    vtkPolyDataMapper,
    vtkRenderer,
    vtkRenderWindow,
    vtkWindowToImageFilter,
)

from trasluz.mesh import to_polydata
from trasluz.mesh.store import read_vtp

BONE, SOFT = (0.90, 0.85, 0.72), (0.45, 0.62, 0.80)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("out")
    p.add_argument("runs", type=Path, nargs="+")
    p.add_argument("--keys", nargs="*")
    p.add_argument("--from", dest="side", type=float, nargs=3, default=(0.8, 0.8, 0.2))
    p.add_argument("--close", type=float, default=3.0)
    a = p.parse_args()
    window = vtkRenderWindow()
    window.SetOffScreenRendering(1)
    window.SetMultiSamples(8)
    window.SetSize(900 * len(a.runs), 1800)
    sets = [{f.stem: read_vtp(f) for f in sorted((r / "mesh/display").glob("*.vtp"))} for r in a.runs]
    keys = [k for k in (a.keys or sets[0]) if all(k in s for s in sets)]
    points = np.concatenate([sets[0][k].points for k in keys])
    lo, hi = points.min(0), points.max(0)
    centre, size = (lo + hi) / 2, float(np.linalg.norm(hi - lo))
    side = np.array(a.side) / np.linalg.norm(a.side)
    for column, meshes in enumerate(sets):
        for row, zoom in enumerate((1.0, a.close)):
            view = vtkRenderer()
            view.SetViewport(column / len(sets), 0.5 - row / 2, (column + 1) / len(sets), 1 - row / 2)
            view.SetBackground(0.10, 0.10, 0.12)
            window.AddRenderer(view)
            for key in keys:
                normals = vtkPolyDataNormals()
                normals.SetInputData(to_polydata(meshes[key]))
                normals.SplittingOff()
                mapper = vtkPolyDataMapper()
                mapper.SetInputConnection(normals.GetOutputPort())
                mapper.ScalarVisibilityOff()
                actor = vtkActor()
                actor.SetMapper(mapper)
                actor.GetProperty().SetColor(*(BONE if "vertebra" in key or "sacrum" in key else SOFT))
                view.AddActor(actor)
            camera = view.GetActiveCamera()
            camera.SetFocalPoint(*centre)
            camera.SetPosition(*(centre + 4 * size * side))
            camera.SetViewUp(0, 0, 1)
            camera.ParallelProjectionOn()
            camera.SetParallelScale(size / 2 / zoom)
            light = vtkLight()  # low and from the side, so that steps show
            light.SetLightTypeToCameraLight()
            light.SetPosition(-1, 0.8, 0.7)
            light.SetIntensity(0.95)
            view.AddLight(light)
            view.ResetCameraClippingRange()
    window.Render()
    grab = vtkWindowToImageFilter()
    grab.SetInput(window)
    grab.ReadFrontBufferOff()
    writer = vtkPNGWriter()
    writer.SetInputConnection(grab.GetOutputPort())
    writer.SetFileName(a.out)
    writer.Write()
    print("structures:", *keys)


if __name__ == "__main__":
    main()
