"""The display surface drawn between the voxel centres, where the outline is known."""

import numpy as np
import pytest

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import DisplayParameters, build_meshes, signed_volume_mm3
from trasluz.verify.roundtrip import check_roundtrips

CENTRE = np.array([15.2, 14.7, 15.4])


def table(*labels) -> StructureTable:
    names = {"clinical_name": "x", "name_en": "x", "name_es": "x", "model": "x"}
    return StructureTable(structures=[Structure(label=n, key=f"s{n}", **names) for n in labels])


def field(shape, spacing) -> np.ndarray:
    ijk = np.stack(np.meshgrid(*map(np.arange, shape), indexing="ij"), -1)
    return ijk * spacing - CENTRE


def ball(radius=10.0, spacing=(1.0, 1.0, 1.0)):
    """Labels, and the exact distance of every voxel centre to the sphere."""
    shape = tuple(int(31 / s) for s in spacing)
    signed = radius - np.linalg.norm(field(shape, np.array(spacing)), axis=-1)
    affine = np.diag([*spacing, 1.0])
    return (
        Volume((signed > 0).astype(np.uint8), affine),
        Volume(np.abs(signed).astype(np.float32), affine),
    )


def off(mesh, radius=10.0):
    return np.abs(np.linalg.norm(mesh.points - CENTRE, axis=1) - radius)


@pytest.mark.parametrize("spacing", [(1.0, 1.0, 1.0), (0.5, 0.5, 1.0)])
def test_the_surface_lies_on_the_outline_and_not_on_voxel_faces(spacing):
    labels, near = ball(spacing=spacing)
    plain = build_meshes(labels, table(1)).meshes["s1"].display
    drawn = build_meshes(labels, table(1), outline=near).meshes["s1"].display
    assert off(drawn).mean() < 0.06 * max(spacing)
    assert off(drawn).max() <= 0.5 * max(spacing)  # the rule: half a voxel from the outline
    assert off(drawn).mean() < 0.6 * off(plain).mean()


def test_no_step_of_a_voxel_is_left_standing():
    """Normals of neighbouring triangles: a pinned corner would turn them sharply."""
    labels, near = ball()
    mesh = build_meshes(labels, table(1), outline=near).meshes["s1"].display
    middle = mesh.points[mesh.triangles].mean(1) - CENTRE
    vector = mesh.area_vectors()
    size = np.linalg.norm(vector, axis=1) * np.linalg.norm(middle, axis=1)
    keep = size > 1e-3
    turned = np.degrees(np.arccos(np.clip((vector * middle).sum(1)[keep] / size[keep], -1, 1)))
    assert np.percentile(turned, 99) < 12


def test_gate_5_passes_and_the_bound_is_kept():
    labels, near = ball(spacing=(0.5, 0.5, 1.0))
    built = build_meshes(labels, table(1), outline=near)
    item = built.meshes["s1"]
    assert check_roundtrips({"s1": (item.display, 1)}, labels)["s1"].passed
    assert built.display_bound_mm == pytest.approx(1.0)
    moved = np.linalg.norm(item.display.points - item.reference.points, axis=1)
    assert moved.max() <= built.display_bound_mm + 1e-6


def test_a_thin_plate_keeps_two_sides():
    """Two voxels thick: the rule for walls still holds there."""
    data = np.zeros((30, 30, 30), np.uint8)
    data[4:26, 4:26, 14:16] = 1
    labels = Volume(data, np.eye(4))
    near = labels.with_data(np.full(data.shape, 0.5, np.float32))
    mesh = build_meshes(labels, table(1), outline=near).meshes["s1"].display
    inner = mesh.points[np.all((mesh.points[:, :2] > 8) & (mesh.points[:, :2] < 21), axis=1)]
    upper, lower = inner[inner[:, 2] > 14.5, 2], inner[inner[:, 2] < 14.5, 2]
    assert upper.min() - lower.max() > 2 / 3 - 1e-6
    assert signed_volume_mm3(mesh) == pytest.approx(data.sum(), rel=0.05)


def test_an_outline_on_another_grid_is_refused():
    labels, _ = ball()
    _, other = ball(spacing=(0.5, 0.5, 1.0))
    with pytest.raises(ValueError, match="another grid"):
        build_meshes(labels, table(1), DisplayParameters(), outline=other)
