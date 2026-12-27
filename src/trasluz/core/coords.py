"""The one rule for coordinates and units.

Internally everything is in DICOM patient coordinates, "LPS", in millimetres:
+x towards the patient's left, +y towards the back, +z towards the head.

NIfTI files use "RAS" (+x right, +y front, +z head), so reading or writing one
negates x and y. That is a 180-degree rotation about z, not a mirror.

glTF is right-handed, in metres, with +Y up. The conversion is a rotation and a
scale, (x, y, z) -> (x, z, -y) / 1000. Its determinant is positive. A negative
determinant anywhere in the chain is a bug.
"""

from __future__ import annotations

import numpy as np

#: 4x4 matrix that turns LPS coordinates into RAS and back (it is its own inverse).
LPS_RAS: np.ndarray = np.diag([-1.0, -1.0, 1.0, 1.0])

#: 3x3 rotation taking patient LPS axes to glTF axes (no scale).
LPS_TO_GLTF_ROTATION: np.ndarray = np.array(
    [
        [1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0],
        [0.0, -1.0, 0.0],
    ]
)

MM_PER_M = 1000.0


def lps_mm_to_gltf_m(points: np.ndarray) -> np.ndarray:
    """Convert points of shape (..., 3) from patient LPS millimetres to glTF metres."""
    pts = np.asarray(points, dtype=np.float64)
    return pts @ LPS_TO_GLTF_ROTATION.T / MM_PER_M


def gltf_m_to_lps_mm(points: np.ndarray) -> np.ndarray:
    """Inverse of :func:`lps_mm_to_gltf_m`."""
    pts = np.asarray(points, dtype=np.float64)
    return pts @ LPS_TO_GLTF_ROTATION * MM_PER_M


def lps_direction_to_gltf(vectors: np.ndarray) -> np.ndarray:
    """Rotate direction vectors (normals) from LPS to glTF axes, without scaling."""
    v = np.asarray(vectors, dtype=np.float64)
    return v @ LPS_TO_GLTF_ROTATION.T


def is_mirror(matrix: np.ndarray) -> bool:
    """True if a 3x3 or 4x4 linear map reverses handedness."""
    m = np.asarray(matrix, dtype=np.float64)
    return bool(np.linalg.det(m[:3, :3]) < 0)


#: Unit vectors of the anatomical directions in LPS.
PATIENT_LEFT = np.array([1.0, 0.0, 0.0])
PATIENT_POSTERIOR = np.array([0.0, 1.0, 0.0])
PATIENT_SUPERIOR = np.array([0.0, 0.0, 1.0])
