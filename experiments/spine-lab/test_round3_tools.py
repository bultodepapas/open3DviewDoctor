"""Synthetic saturation, frame, UV and guard checks for the imaging tools."""

import numpy as np
import pytest
from round3_fit import limit_field, volume_projector
from round3_planes import corners
from scipy.sparse import eye

from trasluz.core.volume import Volume
from trasluz.mesh.surface import TriangleMesh


def test_strict_preserves_linear_constraint_even_after_clipping():
    v = np.vstack([np.zeros(3), np.eye(3) * 8])
    faces = np.array([[0, 2, 1], [1, 2, 3], [0, 1, 3], [0, 3, 2]])
    project = volume_projector({"a": TriangleMesh(v, faces)}, eye(4, format="csr"))
    u = project(np.array([1.0, -2.0, 0.3, -0.2, 0.4, -0.7, 0.0, 1.0, 1.0, 0.1, 0.3, 0.9])).reshape(
        -1, 3
    )
    local = limit_field(u, 0.25, project, "tangent")
    assert np.linalg.norm(local.ravel() - project(local.ravel())) > 1e-3
    corrected = limit_field(u, 0.25, project, "strict")
    assert np.max(np.linalg.norm(corrected, axis=1)) <= 0.25000000001
    assert np.linalg.norm(corrected) > 0.1
    np.testing.assert_allclose(project(corrected.ravel()), corrected.ravel(), atol=1e-12)
    with pytest.raises(ValueError):
        limit_field(u, 0.25, project, "other")


def test_offset_reversed_axes_and_anisotropic_corner_registration():
    affine = np.array([[0, 0, 4, 33], [0, -0.21, 0, 3], [0.6, 0, 0, -1], [0, 0, 0, 1]])
    image = Volume(np.zeros((40, 30, 7)), affine)
    matrix = np.array([[0, -1.0, 0.0, -39], [1, 0.0, 0.0, 4], [0, 0, 1.0, 7], [0, 0, 0, 1.0]])
    pts = corners(image, matrix, 2)
    expected = [[-0.5, -0.5, 2], [39.5, -0.5, 2], [39.5, 29.5, 2], [-0.5, 29.5, 2]]
    np.testing.assert_allclose(
        image.patient_to_index(pts @ matrix[:3, :3].T + matrix[:3, 3]), expected
    )
