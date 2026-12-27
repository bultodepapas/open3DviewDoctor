"""The stage in front of the real mesh stage and gate 5."""

from dataclasses import replace

import numpy as np
import pytest
from prepare_phantoms import SPHERE, Half, thick, tilted_cylinder

from trasluz.core.gates import Outcome
from trasluz.core.structures import Structure, StructureTable
from trasluz.mesh import build_meshes
from trasluz.phantoms import rotation_xyz
from trasluz.prepare import check_measured_slices, interpolate_labels
from trasluz.verify.roundtrip import check_roundtrip


def table(*keys):
    return StructureTable(
        structures=[
            Structure(label=n, key=k, clinical_name=k, name_en=k, name_es=k, model="phantom")
            for n, k in enumerate(keys, start=1)
        ]
    )


@pytest.mark.parametrize("reversed_axes", [(), (2,)])
def test_the_display_mesh_of_a_filled_map_passes_gate_5_and_is_closer_to_the_truth(reversed_axes):
    halves = [Half(SPHERE, (1, 0, 1)), Half(SPHERE, (-1, 0, -1))]
    labels = thick(halves, 4.4, direction=rotation_xyz(8, 5, -12), reversed_axes=reversed_axes)
    filled = interpolate_labels(labels, target_spacing_mm=1)
    assert check_measured_slices(labels, filled).outcome is Outcome.PASS
    before = build_meshes(labels, table("one", "two")).meshes
    after = build_meshes(filled.volume, table("one", "two")).meshes
    for n, key in enumerate(("one", "two"), start=1):
        result = check_roundtrip(after[key].display, filled.volume, n, key)
        assert result.passed, [g.check for g in result.gates if g.stops_pipeline]
        assert after[key].touches_scan_edge == before[key].touches_scan_edge

        def error(mesh, solid=halves[n - 1]):
            return np.abs(solid.signed_distance(mesh.points)).mean()

        assert error(after[key].display) < error(before[key].display)


def test_the_filled_map_is_not_on_the_grid_of_the_scan():
    """So the grid check of the pipeline belongs before this stage, not after it."""
    labels = thick([SPHERE], 4.4)
    assert not interpolate_labels(labels, target_spacing_mm=1).volume.same_grid(labels)


def test_a_changed_outline_or_a_moved_box_is_caught():
    labels = thick([tilted_cylinder(20)], 4.4)
    filled = interpolate_labels(labels, target_spacing_mm=1)
    plane = filled.record.measured_output_slices[6]

    data = filled.volume.data.copy()
    data[60, 60, plane] = 0 if data[60, 60, plane] else 1
    touched = replace(filled, volume=filled.volume.with_data(data))
    gate = check_measured_slices(labels, touched)
    assert gate.stops_pipeline and gate.values["changed_voxels"] == 1

    data = filled.volume.data.copy()
    data[60, 60, plane + 1] = 9  # between slices, but a label the scan does not have
    assert check_measured_slices(
        labels, replace(filled, volume=filled.volume.with_data(data))
    ).stops_pipeline

    affine = filled.volume.affine.copy()
    affine[0, 3] += 0.5
    moved = replace(filled, volume=replace(filled.volume, affine=affine))
    assert check_measured_slices(labels, moved).stops_pipeline


def test_nothing_to_fill_in_passes():
    labels = thick([SPHERE], 1.0)
    filled = interpolate_labels(labels, target_spacing_mm=1)
    assert filled.record.subdivisions == 1
    assert check_measured_slices(labels, filled).outcome is Outcome.PASS
