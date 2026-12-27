"""Analytic MR projection phantoms. No input files or scanner required."""

import numpy as np
import pytest
from forward import project
from scipy.ndimage import gaussian_filter
from scipy.spatial.transform import Rotation
from scipy.special import ndtr

from trasluz.core.volume import Volume
from trasluz.mesh.surface import TriangleMesh


def block(x=(1.5, 6.5), y=(3.5, 5.5), z=(3.5, 4.5)):
    x0, x1 = x
    y0, y1 = y
    corners = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    vertices = [[u, v, h] for h in z for u, v in corners]
    faces = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7]]
    for i in range(4):
        j = (i + 1) % 4
        faces.extend([[i, j, j + 4], [i, j + 4, i + 4]])
    return TriangleMesh(vertices, faces)


def grid():
    return Volume(np.full((9, 11, 4), np.nan), np.diag([1.0, 1.0, 4.0, 1.0]))


def test_thickness_is_distinct_from_slice_spacing_and_ignores_image_values():
    img = grid()
    expected = np.zeros(img.shape)
    expected[2:7, 4:6, 1] = 0.25
    result = project(block(), img, np.eye(4), 4, sigma_mm=0)
    assert result.dtype == np.float32
    np.testing.assert_allclose(result, expected)
    other = img.with_data(np.arange(img.data.size).reshape(img.shape))
    np.testing.assert_array_equal(project(block(), other, np.eye(4), 4, sigma_mm=0), result)
    # Exclusive acquisition gap from 1 mm to 3 mm.
    missed = block(z=(1.25, 2.75))
    assert not project(missed, img, np.eye(4), 2).any()


def test_gaussian_integral_matches_known_limits_even_for_off_centre_film():
    # 0.09 mm contributes to a 2 mm profile without any ray-depth sampling.
    film = block(z=(4.73, 4.82))
    assert not project(film, grid(), np.eye(4), 0, sigma_mm=0).any()
    assert project(film, grid(), np.eye(4), 2, sigma_mm=0)[3, 4, 1] == pytest.approx(0.09 / 2)
    values = project(film, grid(), np.eye(4), 2, sigma_mm=0, profile="gaussian")
    sigma = 2 / np.sqrt(8 * np.log(2))
    centres = np.arange(4) * 4.0
    expected = ndtr((4.82 - centres) / sigma) - ndtr((4.73 - centres) / sigma)
    np.testing.assert_allclose(values[3, 4, :], expected, atol=1e-8)


@pytest.mark.parametrize("handedness", [-1, 1])
@pytest.mark.parametrize("reverse", [False, True])
def test_oblique_anisotropic_registered_frame(handedness, reverse):
    # Shape is specified in voxel coordinates. Back-transform it to mesh LPS.
    affine = np.eye(4)
    affine[:3, :3] = Rotation.from_rotvec([0.5, -0.2, 0.6]).as_matrix() @ np.diag(
        [0.3, 0.77, 3 * handedness]
    )
    affine[:3, 3] = [31, -25, 7]
    img = Volume(grid().data, affine)
    pose = np.eye(4)
    pose[:3, :3] = Rotation.from_rotvec([-0.2, 0.81, 0.07]).as_matrix()
    pose[:3, 3] = [29, 10, -3]
    box = block(z=(1.75, 2.25))
    vertices = (img.index_to_patient(box.points) - pose[:3, 3]) @ pose[:3, :3]
    mesh = TriangleMesh(vertices, box.triangles[:, ::-1] if reverse else box.triangles)
    expected = np.zeros(img.shape)
    expected[2:7, 4:6, 2] = 0.75  # 0.5 grid units = 1.5 mm intersecting a 2 mm profile.
    np.testing.assert_allclose(project(mesh, img, pose, 2, sigma_mm=0), expected, atol=1e-6)


def test_pixel_midpoints_and_partial_depth_compose():
    mesh = block(x=(1.0, 4.0), y=(3.0, 5.0), z=(3.0, 5.0))
    values = project(mesh, grid(), np.eye(4), 4, sigma_mm=0, oversample=4)
    assert values[1, 3, 1] == pytest.approx(0.125)
    assert values[1, 4, 1] == pytest.approx(0.25)
    assert values[2, 4, 1] == pytest.approx(0.5)
    assert values.sum() * grid().voxel_volume_mm3 == pytest.approx(12.0)


def test_hollow_surface_contributes_two_distinct_intervals_per_ray():
    outer, inner = block(z=(2.0, 6.0)), block(x=(2.5, 5.5), y=(4.0, 5.0), z=(3.0, 5.0))
    mesh = TriangleMesh(
        np.vstack([outer.points, inner.points]),
        np.vstack([outer.triangles, inner.triangles[:, ::-1] + len(outer.points)]),
    )
    values = project(mesh, grid(), np.eye(4), 4, sigma_mm=0, oversample=2)
    assert values[2, 4, 1] == pytest.approx(1.0)
    assert values[3, 4, 1] == pytest.approx(0.75)
    assert values[3, 5, 1] == pytest.approx(0.75)


def test_slanted_boundary_creates_linear_partial_volume():
    box = block(z=(2.0, 4.0))
    points = box.points.copy()
    points[4:, 2] += 0.25 * (points[4:, 0] - 4)
    result = project(TriangleMesh(points, box.triangles), grid(), np.eye(4), 4, sigma_mm=0)
    np.testing.assert_allclose(result[2:7, 4, 1], 0.5 + np.arange(-2, 3) / 16, atol=1e-6)


def test_blur_is_in_physical_units_only_in_plane_and_samples_beyond_crop():
    image = Volume(grid().data, np.diag([0.5, 1.0, 4.0, 1.0]))
    values = project(block(x=(-1.25, 0.75)), image, np.eye(4), 2, sigma_mm=0.6)
    padded = np.zeros((25, 27))
    padded[6:10, 12:14] = 0.5
    expected = gaussian_filter(padded, (1.2, 0.6), mode="constant")[8:17, 8:19]
    np.testing.assert_allclose(values[:, :, 1], expected, atol=1e-7)
    assert not values[:, :, [0, 2, 3]].any()


def test_misses_out_of_field_and_rejects_open_geometry():
    assert not project(block(x=(70.0, 90.0)), grid(), np.eye(4), 2).any()
    box = block()
    with pytest.raises(ValueError, match="closed"):
        project(TriangleMesh(box.points, box.triangles[:-1]), grid(), np.eye(4), 2)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"thickness_mm": -1},
        {"thickness_mm": np.nan},
        {"thickness_mm": 0, "profile": "gaussian"},
        {"profile": "unknown"},
        {"oversample": 0},
        {"oversample": True},
        {"oversample": 1.1},
        {"sigma_mm": -1},
        {"matrix": np.diag([-1.0, 1, 1, 1])},
        {"matrix": np.diag([2.0, 1, 1, 1])},
    ],
)
def test_rejects_bad_models(kwargs):
    with pytest.raises(ValueError):
        project(block(), grid(), **({"matrix": np.eye(4), "thickness_mm": 1} | kwargs))


def test_ideal_plane_has_consistent_ownership_of_coplanar_facets():
    result = project(block(z=(4.0, 8.0)), grid(), np.eye(4), 0, sigma_mm=0)
    expected = np.zeros(grid().shape)
    expected[2:7, 4:6, 1] = 1.0
    np.testing.assert_array_equal(result, expected)


def test_vtk_mesh_volume_recovered_by_contiguous_slabs():
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkFiltersSources import vtkSphereSource

    from trasluz.mesh.surface import signed_volume_mm3

    source = vtkSphereSource()
    source.SetCenter(11.7, 12.4, 10.2)
    source.SetRadius(7.5)
    source.SetThetaResolution(48)
    source.SetPhiResolution(32)
    source.Update()
    poly = source.GetOutput()
    mesh = TriangleMesh(
        vtk_to_numpy(poly.GetPoints().GetData()),
        vtk_to_numpy(poly.GetPolys().GetConnectivityArray()).reshape(-1, 3),
    )
    image = Volume(np.zeros((90, 80, 8)), np.diag([0.3, 0.35, 3.0, 1.0]))
    fractions = project(mesh, image, np.eye(4), 3.0, sigma_mm=0.0, oversample=2)
    # With no gaps the box stack partitions the full solid. XY integration is approximate.
    estimate = fractions.sum(dtype=float) * image.voxel_volume_mm3
    assert estimate == pytest.approx(signed_volume_mm3(mesh), rel=0.001)
