"""Meshes against analytic truth, for every kind of grid."""

import numpy as np
import pytest
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from trasluz import phantoms as ph
from trasluz.core.hashing import HashMismatch
from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import (
    DisplayParameters,
    TriangleMesh,
    build_meshes,
    load_mesh_set,
    mesh_files,
    mesh_stats,
    read_vtp,
    save_mesh_set,
    write_vtp,
)

OBLIQUE = ph.rotation_xyz(20, -15, 30)
GRIDS = {
    "iso_1.0": {"spacing": (1.0, 1.0, 1.0)},
    "iso_0.5": {"spacing": (0.5, 0.5, 0.5)},
    "thick_slices": {"spacing": (0.5, 0.5, 4.4)},
    "oblique": {"spacing": (0.8, 0.8, 1.5), "direction": OBLIQUE},
    "negative_determinant": {"spacing": (0.8, 0.8, 1.5), "reversed_axes": (2,)},
    "oblique_negative": {"spacing": (0.8, 0.8, 1.5), "direction": OBLIQUE, "reversed_axes": (0, 1, 2)},
    "gantry_tilt": {"spacing": (0.8, 0.8, 1.5), "gantry_tilt_deg": 15.0},
}
CENTRE = (-31.0, 12.5, 200.25)
all_grids = pytest.mark.parametrize("grid", GRIDS.values(), ids=GRIDS.keys())


def _half_diagonal(volume: Volume) -> float:
    """Farthest a point of a voxel can be from its centre."""
    signs = np.array(np.meshgrid(*[[-0.5, 0.5]] * 3)).reshape(3, -1).T
    return np.linalg.norm(signs @ volume.affine[:3, :3].T, axis=1).max()


@all_grids
@pytest.mark.parametrize("make", [ph.sphere, ph.cube])
def test_surface_and_volume_against_the_analytic_solid(make, grid):
    p = make(centre=CENTRE, **grid)
    (key, solid), = p.truth.items()
    m = build_meshes(p.labels, p.table).meshes[key]
    # Around each mesh point sit eight voxel centres, some inside the solid and some
    # outside. The true surface passes between them, so it is at most half a voxel
    # diagonal from their middle (reference) and a whole one from anywhere among them
    # (display, whose points never leave that cell).
    half = _half_diagonal(p.labels) + 1e-6
    for mesh, tolerance in ((m.reference, half), (m.display, 2 * half)):
        assert np.abs(solid.signed_distance(mesh.points)).max() <= tolerance
        assert np.linalg.norm(mesh.points.mean(axis=0) - CENTRE) < max(p.labels.spacing) / 2
        assert mesh_stats(mesh).watertight
    voxels = p.mask(key).data.sum() * p.labels.voxel_volume_mm3
    assert mesh_stats(m.reference).signed_volume_mm3 == pytest.approx(voxels, rel=1e-9)
    assert mesh_stats(m.display).signed_volume_mm3 == pytest.approx(voxels, rel=0.02)
    # Counting voxels can add or drop up to one layer per axis (half a voxel on each side).
    size = 2 * solid.radius if key == "sphere" else solid.size[0]
    bound = np.prod(1 + np.array(p.labels.spacing) / size) - 1
    assert voxels == pytest.approx(solid.volume_mm3, rel=bound + 1e-9)


def test_cube_with_faces_between_voxel_centres_is_exact():
    p = ph.cube(30.0, shape=(40, 40, 40))  # even count: centres lie at half millimetres
    mesh = build_meshes(p.labels, p.table).meshes["cube"].reference
    assert mesh_stats(mesh).signed_volume_mm3 == pytest.approx(27000, rel=1e-12)
    assert np.abs(p.truth["cube"].signed_distance(mesh.points)).max() < 1e-9


@all_grids
def test_every_reference_face_points_outwards(grid):
    p = ph.nested_shells(centre=CENTRE, **grid)
    for key, m in build_meshes(p.labels, p.table).meshes.items():
        mesh = m.reference
        mask = p.mask(key)
        centre = mesh.points[mesh.triangles].mean(axis=1)
        normal = mesh.area_vectors()
        # Work in index space, where a step of 0.4 across a face lands in the next voxel.
        index = mask.patient_to_index(centre)
        cov = normal @ mask.affine[:3, :3]
        step = 0.4 * cov / np.linalg.norm(cov, axis=1, keepdims=True)

        def inside(at, data=mask.data):
            return data[tuple(np.rint(at).astype(int).T)]

        assert np.all(inside(index - step)), key
        assert not np.any(inside(index + step)), key


@all_grids
def test_smoothing_does_not_turn_faces_around(grid):
    p = ph.sphere(centre=CENTRE, **grid)
    mesh = build_meshes(p.labels, p.table).meshes["sphere"].display
    area = mesh.area_vectors()
    away = mesh.points[mesh.triangles].mean(axis=1) - CENTRE
    size = np.linalg.norm(area, axis=1)
    cosine = np.einsum("ij,ij->i", area, away) / (size * np.linalg.norm(away, axis=1))
    # On 0.5 x 0.5 x 4.4 mm the edges of the slice steps overhang slightly: 1 % of
    # the area, cosine -0.16 at worst (measured, VTK 9.7.3). A turned face would be near -1.
    limit = -0.25 if max(p.labels.spacing) > 4 else 0.0
    assert cosine.min() > limit
    assert size[cosine < 0].sum() <= 0.02 * size.sum()


def test_neighbours_share_the_same_surface_after_smoothing():
    p = ph.nested_shells()
    meshes = build_meshes(p.labels, p.table).meshes
    for kind in ("reference", "display"):
        core = getattr(meshes["core"], kind).points
        shell = {tuple(q) for q in getattr(meshes["shell_1"], kind).points}
        assert all(tuple(q) in shell for q in core)


@all_grids
@pytest.mark.parametrize("bound", [None, 0.2])
def test_display_displacement_stays_within_its_bound(grid, bound):
    p = ph.chiral_block(**grid)
    s = build_meshes(p.labels, p.table, DisplayParameters(max_displacement_mm=bound))
    assert s.display_bound_mm == (bound or max(p.labels.spacing) / 2)
    for m in s.meshes.values():
        assert 0 < m.display_displacement_mm().max() <= s.display_bound_mm + 1e-9
        moved = p.labels.patient_to_index(m.display.points) - p.labels.patient_to_index(
            m.reference.points
        )
        assert np.abs(moved).max() <= 0.5 + 1e-9


def _table(*labels) -> StructureTable:
    base = ph.sphere(3).table.structures[0]
    return StructureTable(
        structures=[base.model_copy(update={"label": n, "key": f"s{n}"}) for n in labels]
    )


def test_noise_still_gives_closed_manifolds():
    # Random labels hold every way in which voxels can touch at an edge or corner.
    data = np.random.default_rng(0).integers(0, 3, (24, 25, 26)).astype(np.int16)
    volume = Volume(data=data, affine=ph.make_grid(data.shape, (1, 1, 2), reversed_axes=(1,)))
    for m in build_meshes(volume, _table(1, 2)).meshes.values():
        stats = mesh_stats(m.reference)
        assert stats.watertight and mesh_stats(m.display).watertight
        voxels = np.sum(data == m.structure.label) * volume.voxel_volume_mm3
        assert stats.signed_volume_mm3 == pytest.approx(voxels)


@pytest.mark.parametrize("second", [(1, 1, 0), (1, 1, 1)], ids=["edge", "corner"])
def test_voxels_touching_at_an_edge_or_corner_stay_separate(second):
    data = np.zeros((4, 4, 4), dtype=np.uint8)
    data[1, 1, 1] = data[tuple(np.add((1, 1, 1), second))] = 1
    m = build_meshes(Volume(data=data, affine=np.eye(4)), _table(1)).meshes["s1"]
    stats = mesh_stats(m.reference)
    assert stats.watertight
    assert (stats.n_points, stats.n_triangles) == (16, 24)  # two separate cubes
    assert stats.signed_volume_mm3 == pytest.approx(2)


def test_structure_cut_by_the_scan_edge_is_closed_and_flagged():
    p = ph.sphere(10, shape=(12, 40, 40))
    m = build_meshes(p.labels, p.table).meshes["sphere"]
    assert m.touches_scan_edge
    assert mesh_stats(m.reference).watertight
    whole = ph.sphere(10)
    assert not build_meshes(whole.labels, whole.table).meshes["sphere"].touches_scan_edge


def test_label_map_problems_are_reported():
    p = ph.sphere(5)
    with pytest.raises(ValueError, match="structure table"):
        build_meshes(p.labels.with_data(p.labels.data * 7), p.table)
    with pytest.raises(ValueError, match="integers"):
        build_meshes(p.labels.with_data(p.labels.data.astype(float)), p.table)
    s = build_meshes(p.labels, _table(1, 9))
    assert s.empty_structures == ["s9"] and list(s.meshes) == ["s1"]
    assert not build_meshes(p.labels.with_data(p.labels.data * 0), p.table).meshes


def test_large_sparse_labels_do_not_change_the_mesh():
    p = ph.sphere(6)
    a = build_meshes(p.labels, p.table).meshes["sphere"].reference
    big = p.labels.with_data(p.labels.data.astype(np.int32) * 100_000)
    b = build_meshes(big, _table(100_000)).meshes["s100000"].reference
    assert np.array_equal(a.points, b.points) and np.array_equal(a.triangles, b.triangles)


def test_two_runs_give_identical_meshes():
    p = ph.nested_shells()
    first, second = (build_meshes(p.labels, p.table).meshes for _ in range(2))
    for key in first:
        for kind in ("reference", "display"):
            a, b = getattr(first[key], kind), getattr(second[key], kind)
            assert np.array_equal(a.points, b.points)
            assert np.array_equal(a.triangles, b.triangles)


def _volume_errors(make, prefix, sizes):
    """Percent error of the voxel volume per size (in voxels), over 50 grid positions."""
    errors = {s: [] for s in sizes}
    for ox in np.arange(0, 1, 0.1) + 0.013:
        for oy in np.arange(0, 1, 0.2) + 0.013:
            p = make(sizes, grid_shift=(ox, oy, 0.013), subsamples=1)
            for s in sizes:
                key = f"{prefix}_{s:g}mm"
                errors[s].append(100 * (p.mask(key).data.sum() / p.truth[key].volume_mm3 - 1))
    return {s: np.array(e) for s, e in errors.items()}


def test_plates_thinner_than_one_voxel_can_vanish():
    # A plate always holds a voxel centre once it is as thick as the voxel spacing.
    e = _volume_errors(ph.thin_plates, "plate", [0.5, 0.9, 1.0, 1.5, 4.0])
    assert e[0.5].min() == e[0.9].min() == -100
    assert all(e[s].min() > -100 for s in (1.0, 1.5, 4.0))
    # A thickness is counted in whole layers: 1.5 voxels becomes 1 or 2.
    assert (e[1.5].min(), e[1.5].max()) == pytest.approx((-100 / 3, 100 / 3))


def test_tubes_thinner_than_root_two_voxels_can_vanish():
    # A line along a grid axis is at most sqrt(2) / 2 voxels from the nearest voxel centre.
    for diameter, found in ((1.40, False), (1.43, True)):
        p = ph.tubes([diameter], grid_shift=(0.5, 0.5, 0.0))  # the worst position
        assert bool(p.labels.data.any()) is found
    e = _volume_errors(ph.tubes, "tube", [1.0, 1.5, 2.0, 4.0, 6.0])
    assert e[1.0].min() == -100
    assert all(e[s].min() > -100 for s in (1.5, 2.0, 4.0, 6.0))
    # At two voxels the tube is always there, but its size is not to be trusted.
    worst = {s: np.abs(v).max() for s, v in e.items()}
    assert worst[2.0] > 20 and worst[6.0] < worst[2.0] / 2


def test_a_tube_one_voxel_wide_breaks_into_pieces_when_oblique():
    pieces = {}
    for d in (1.0, 2.0):
        p = ph.tubes([d], axis=(0, 1, 1), grid_shift=(0.3, 0.2, 0.1), subsamples=1)
        mesh = build_meshes(p.labels, p.table).meshes[f"tube_{d:g}mm"].reference
        t = mesh.triangles
        links = coo_matrix(
            (np.ones(t.size), (t.ravel(), np.roll(t, -1, axis=1).ravel())), (t.max() + 1,) * 2
        )
        pieces[d] = connected_components(links, directed=False)[0]
        assert mesh_stats(mesh).watertight
    assert pieces[1.0] > 1 and pieces[2.0] == 1


def test_vtp_round_trip_is_exact(tmp_path):
    p = ph.chiral_block(centre=CENTRE, direction=OBLIQUE)
    mesh = build_meshes(p.labels, p.table).meshes["block"].display
    write_vtp(mesh, tmp_path / "m.vtp")
    back = read_vtp(tmp_path / "m.vtp")
    assert np.array_equal(back.points, mesh.points)
    assert np.array_equal(back.triangles, mesh.triangles)


def test_mesh_stage_reads_and_writes_files(tmp_path):
    p = ph.chiral_block(spacing=(1, 1, 2), reversed_axes=(1,))
    p.save(tmp_path)
    out = tmp_path / "meshes"
    manifest = mesh_files(tmp_path / "labels.nii.gz", tmp_path / "structures.json", out)
    assert {e.structure.key for e in manifest.meshes} == set(p.truth)
    loaded = load_mesh_set(out)
    direct = build_meshes(p.labels, p.table)
    for key, m in direct.meshes.items():
        assert np.allclose(loaded.meshes[key].reference.points, m.reference.points, atol=1e-3)
    for e in manifest.meshes:
        assert e.reference.watertight and e.display.watertight
        assert e.display_displacement_max_mm <= manifest.display_bound_mm + 1e-9
    victim = out / manifest.meshes[0].display_file
    victim.write_bytes(victim.read_bytes() + b" ")
    with pytest.raises(HashMismatch):
        load_mesh_set(out)


def test_unsafe_key_is_refused(tmp_path):
    p = ph.sphere(3)
    table = StructureTable(
        structures=[p.table.structures[0].model_copy(update={"key": "../escape"})]
    )
    with pytest.raises(ValueError, match="file name"):
        save_mesh_set(build_meshes(p.labels, table), tmp_path)


def test_stats_see_holes_and_inversion():
    p = ph.sphere(5)
    mesh = build_meshes(p.labels, p.table).meshes["sphere"].reference
    stats = mesh_stats(mesh)
    hole = mesh_stats(TriangleMesh(mesh.points, mesh.triangles[1:]))
    assert not hole.watertight and hole.open_edges == 3
    inverted = mesh_stats(TriangleMesh(mesh.points, mesh.triangles[:, ::-1]))
    assert inverted.signed_volume_mm3 == pytest.approx(-stats.signed_volume_mm3)
    one_flipped = mesh.triangles.copy()
    one_flipped[0] = one_flipped[0, ::-1]
    assert not mesh_stats(TriangleMesh(mesh.points, one_flipped)).watertight
