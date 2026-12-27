"""Reference shapes and what each point of a surface rests on, on solids that are known."""

from __future__ import annotations

import json
import struct

import numpy as np
import pytest
from modeler import meshes, operations, reference
from modeler_helpers import bumped, grown, moved, with_ball

from trasluz.mesh import TriangleMesh, mesh_stats
from trasluz.modeler import references, rules
from trasluz.modeler.classes import BETWEEN, INFERRED, SEEN, classify
from trasluz.modeler.edges import edge_shift
from trasluz.modeler.merge import AGENT_GLB, AgentModel, merge
from trasluz.modeler.records import HeldOut
from trasluz.modeler.workspace import Modelling, StepRefused

SIZE = np.array([13.0, 10.0, 24.0])
#: Slices every 6 mm.
GRID = (60, 60, 14), (1.0, 1.0, 6.0)


def body(p, size=SIZE):
    """An egg with a flat side, so that it has a front and an end: no solid of revolution."""
    q = p / size
    return ((q**2).sum(axis=-1) < 1) & (p[..., 1] > -0.6 * size[1])


def surface(inside, step=1.0, half=32):
    at = np.arange(-half, half + step, step)
    grid = np.stack(np.meshgrid(at, at, at, indexing="ij"), axis=-1)
    field = operations.blur(np.where(inside(grid), 1.0, -1.0), 0.7, (0, 1, 2))
    points, triangles = meshes.surface_of(field)
    return points * step - half, meshes.outward(points, triangles)


@pytest.fixture(scope="module")
def shape():
    points, triangles = surface(body)
    centre = points.mean(axis=0)
    # One way to differ: longer or shorter from end to end.
    mode = np.zeros((1, *points.shape))
    mode[0, :, 2] = 0.1 * (points - centre)[:, 2]
    return reference.Shape(points - centre, triangles, mode)


def piece_with(inside, shape, scan_ends=None):
    from test_modeler_operations import piece_of

    piece = piece_of(inside, *GRID)
    piece.shape = shape
    if scan_ends:
        piece.scan_ends = scan_ends
    return piece


def away(points, inside, size=SIZE):
    """Distance of points to the egg's round part, to first order."""
    q = np.sqrt(((points / size) ** 2).sum(axis=1))
    return np.abs(q - 1) * q / np.maximum(np.linalg.norm(points / size**2, axis=1), 1e-9)


def test_the_fitted_shape_fills_the_gaps_and_keeps_the_slices(shape):
    size = SIZE * [1.05, 1.0, 1.1]
    piece = piece_with(lambda p: body(p, size), shape)
    points, triangles = operations.fit_reference(piece, 1, 0.5, 0.4, 1.0, 0.5, 0.8, 0.0)
    assert mesh_stats(TriangleMesh(points, triangles)).watertight
    at = piece.to_index(points)[:, 2]
    round_part = points[:, 1] > -0.5 * size[1]
    on = (np.abs(at - np.rint(at)) < 0.1) & round_part
    assert np.percentile(away(points[on], None, size), 95) < 1.0  # a pixel
    plain, _ = operations.rebuild(
        piece, **operations.check_parameters("rebuild", {"step_mm": 0.8})
    )
    plain = plain[plain[:, 1] > -0.5 * size[1]]
    ours = away(points[round_part], None, size).mean()
    assert ours <= away(plain, None, size).mean() + 0.02


def test_a_lump_on_a_slice_stays_whatever_the_reference_says(shape):
    """Two slices show a lump of 6 mm that no reference has."""

    def with_lump(p):
        return body(p) | (np.linalg.norm(p - [13, 0, 3], axis=-1) < 6)

    piece = piece_with(with_lump, shape)
    points, _ = operations.fit_reference(piece, 1, 0.5, 1.0, 1.0, 0.0, 0.8, 0.0)
    k = np.rint(piece.to_index(np.array([[13.0, 0, 3]]))[0, 2])
    at = piece.to_index(points)[:, 2]
    furthest = points[np.abs(at - k) < 0.15][:, 0].max()
    shown = np.argwhere(piece.mask[:, :, int(k)])[:, 0].max()
    assert furthest == pytest.approx(piece.to_mm(np.array([shown + 0.5, 0, 0]))[0], abs=0.6)


def test_a_shape_that_does_not_fit_is_refused(shape):
    def ring(p):
        r = np.linalg.norm(p[..., :2], axis=-1)
        return (r < 25) & (r > 18) & (np.abs(p[..., 2]) < 20)

    with pytest.raises(operations.Refused, match="does not fit"):
        operations.fit_reference(piece_with(ring, shape), 1, 0.5, 0.4, 1.0, 0.5, 0.8, 0.0)
    with pytest.raises(operations.Refused, match="no reference"):
        operations.complete(piece_with(ring, None), "last", 30.0, 1)


def test_a_completion_lies_past_the_scan_and_begins_at_the_cut(shape):
    piece = piece_with(body, shape)
    last = 8  # the slice at z = 9 mm; the solid goes on to 24 mm
    piece.mask[:, :, last + 1 :] = False
    piece.outline[:, :, last + 1 :] = -1e4
    piece.scan_ends = (0, last)
    points, triangles = operations.complete(piece, "last", 40.0, 1)
    assert mesh_stats(TriangleMesh(points, triangles)).watertight
    face = piece.to_mm(np.array([0, 0, last + 0.5]))[2]
    assert points[:, 2].min() >= face and points[:, 2].max() == pytest.approx(24, abs=2.5)
    with pytest.raises(operations.Refused, match="does not reach"):
        operations.complete(piece, "first", 40.0, 1)


# -- what a point rests on ------------------------------------------------------------


def test_the_classes_of_the_pipelines_own_surface(run):
    e, mesh = run.evidence("block"), run.measured("block")
    found = classify(mesh.points, [e])
    z = e.mask.patient_to_index(mesh.points)[:, 2]
    on = np.abs(z - np.rint(z)) * e.mask.spacing[2] < 0.5
    side = (z > e.slices[0] + 0.6) & (z < e.slices[-1] - 0.6)
    assert (found.of[on & side] == SEEN).all()
    assert (found.of[~on & side & (np.abs(z - np.rint(z)) > 0.3)] == BETWEEN).all()
    assert (found.of == INFERRED).mean() < 0.02 and not found.against.any()


def test_what_no_slice_shows_is_inferred(run):
    e, mesh = run.evidence("block"), run.measured("block")
    aside = classify(moved(mesh, (6, 0, 0)).points, [e])
    assert (aside.of == INFERRED).mean() > 0.2 and aside.against.any()
    lump = with_ball(mesh, mesh.points.max(axis=0) + 12, 4)
    assert (classify(lump.points[len(mesh.points) :], [e]).of == INFERRED).all()
    # Between two slices, 3 pixels out: neither slice shows it, neither can speak against it.
    k = int(e.slices[len(e.slices) // 2])
    index = np.argwhere(e.mask.data[:, :, k])
    spot = np.append(index[index[:, 0].argmax()][:2] + [3.5, 0], k + 0.5)
    found = classify(e.mask.index_to_patient(spot[None]), [e])
    assert found.of[0] == INFERRED and not found.against[0]


def test_a_second_series_supports_and_objects(run):
    from trasluz.core.volume import Volume
    from trasluz.modeler.evidence import Evidence

    e, mesh = run.evidence("block"), run.measured("block")
    # The same voxels, as if a second series had its slices across the first axis.
    label = run.structure("block").label
    fine = Volume(run.labels.data, run.labels.affine)
    other = Evidence.of(fine, label, 0)
    both = classify(mesh.points, [e, other])
    alone = classify(mesh.points, [e])
    assert (both.of == SEEN).mean() > (alone.of == SEEN).mean()
    out = classify(grown(mesh, 3).points, [e, other])
    assert out.against.any() and (out.of[out.against] == INFERRED).all()


def test_the_edge_of_the_image_is_found_beside_the_outline(run):
    """The label map is one pixel too small everywhere; the image knows better."""
    from scipy import ndimage

    from trasluz.modeler.evidence import Evidence

    label = run.structure("block").label
    inside = run.labels.data == label
    small = np.stack(
        [ndimage.binary_erosion(inside[:, :, k]) for k in range(inside.shape[2])], axis=2
    )
    from trasluz.core.volume import Volume

    e = Evidence.of(Volume(small.astype(np.uint8), run.labels.affine), 1, 2)
    picture = Volume(100.0 * inside, run.labels.affine)
    shift = edge_shift(e, picture, 2)
    k = int(e.slices[3])
    rim = np.abs(e.outline[:, :, k]) <= 0.6
    assert np.median(shift[:, :, k][rim]) == pytest.approx(1.0, abs=0.25)
    flat = Volume(np.full(inside.shape, 7.0), run.labels.affine)
    assert edge_shift(e, flat, 2) is None


# -- the rule, and the files ----------------------------------------------------------


def verdict_of(run, mesh=None):
    from trasluz.modeler.verify import judge_mesh

    found = judge_mesh(run, "ball_left", "main", "surface", mesh or run.measured("ball_left"))
    assert found.decision == "measured"
    return found


def test_a_reference_counts_only_after_a_hold_out_test_that_it_passed(run):
    v, way = verdict_of(run), ["fit_reference", "smooth"]
    assert rules.with_reference(v, ["rebuild"], None) == v
    untested = rules.with_reference(v, way, None)
    assert (untested.decision, untested.reasons) == ("modelled", ["reference_not_tested"])
    assert untested.modelled_by_ai and untested.tier == "C"
    worse = rules.with_reference(v, way, HeldOut(error_mm=0.5, pipeline_error_mm=0.4))
    assert (worse.decision, worse.reasons) == ("modelled", ["reference_predicts_worse"])
    assert rules.with_reference(v, way, HeldOut(error_mm=0.5)).decision == "modelled"
    assert rules.with_reference(v, way, HeldOut(error_mm=0.4, pipeline_error_mm=0.4)) == v
    rejected = v.model_copy(update={"decision": "rejected"})
    assert rules.with_reference(rejected, way, None) == rejected


@pytest.fixture
def with_shape(tmp_path, monkeypatch):
    """A reference for the phantom's balls: a ball of 10 mm."""
    points, triangles = surface(lambda p: np.linalg.norm(p, axis=-1) < 10, half=14)
    folder = tmp_path / "shapes"
    folder.mkdir()
    np.savez(folder / "ball.npz", mean=points, triangles=triangles, modes=np.zeros((0, *points.shape)))
    said = {"name": "ball", "source": "made up", "licence": "none needed", "people": 1, "shapes": 1}
    (folder / "ball.json").write_text(json.dumps(said))
    monkeypatch.setenv(references.FOLDER, str(folder))
    monkeypatch.setattr(references, "KINDS", ((references.re.compile("ball_.*|tube"), "ball"),))
    return folder


FIT = {"name": "fit_reference", "parameters": {"modes": 0}}


def test_a_fitted_surface_and_its_record(run, with_shape, tmp_path):
    ids = {"s1": "ball_left", "s2": "block"}
    m = Modelling.create(tmp_path / "w", run, ids, made_by="test", opened_by="test")
    first, kept = m.apply("s1", [FIT])
    assert (first.decision, kept) == ("modelled", False)
    assert first.reasons == ["reference_not_tested"]
    made, pipeline = m.hold_out("s1", [FIT])
    again, kept = m.apply("s1", [FIT], keep_modelled=True)
    assert kept and again.decision == (
        "measured" if made.error_mm <= pipeline.error_mm else "modelled"
    )
    n = again.numbers
    assert n["seen_pct"] + n["between_pct"] + n["inferred_pct"] == pytest.approx(100)
    with pytest.raises(StepRefused, match="no reference shape"):
        m.apply("s2", [FIT])

    merge(run, m.candidate(), tmp_path / "out")
    record = AgentModel.load(tmp_path / "out")
    part = next(s for s in record.structures if s.key == "ball_left").parts[0]
    assert part.reference["licence"] == "none needed"
    assert part.held_out.error_mm == pytest.approx(made.error_mm)
    raw = (tmp_path / "out" / AGENT_GLB).read_bytes()
    size = struct.unpack_from("<I", raw, 12)[0]
    doc, data = json.loads(raw[20 : 20 + size]), raw[28 + size :]
    for mesh in doc["meshes"]:
        given = mesh["primitives"][0]["attributes"]
        a, b = doc["accessors"][given["_EVIDENCE"]], doc["accessors"][given["POSITION"]]
        assert a["count"] == b["count"]
        start = doc["bufferViews"][a["bufferView"]]["byteOffset"]
        values = np.frombuffer(data, "<f4", a["count"], start)
        assert set(np.unique(values)) <= {0.0, 1.0, 2.0} and (values == 0).any()
    assert len(raw) == struct.unpack_from("<I", raw, 8)[0]


def test_a_completion_is_an_illustration_and_no_script_can_make_one(run, with_shape, tmp_path):
    m = Modelling.create(
        tmp_path / "w", run, {"s1": "tube", "s2": "ball_left"}, made_by="t", opened_by="t"
    )
    step = [{"name": "complete", "parameters": {"modes": 0}}]
    with pytest.raises(StepRefused, match="needs_own_part"):
        m.apply("s1", step)
    with pytest.raises(StepRefused, match="does not (fit|reach)"):
        m.apply("s2", step, part="more")
    from trasluz.modeler.workspace import _made

    made = {"made": [{"structure": "s1", "part": "more", "role": "completion"}]}
    with pytest.raises(StepRefused, match="only_from_reference"):
        _made(made, ["s1"])


def test_a_lump_that_a_reference_adds_is_not_measured(run):
    """The red team's case: a shape of the reference that no slice shows."""
    from trasluz.modeler.verify import judge_mesh

    mesh, e = run.measured("block"), run.evidence("block")
    k = int(e.slices[len(e.slices) // 2])
    index = np.argwhere(e.mask.data[:, :, k])
    spot = e.mask.index_to_patient(np.append(index[index[:, 0].argmax()][:2], k + 0.5))
    v = judge_mesh(
        run, "block", "main", "surface", bumped(mesh, spot, 4.0, 1.5),
        history=[], held_out=HeldOut(error_mm=0.1, pipeline_error_mm=0.2),
    )  # fmt: skip
    assert v.decision != "measured"
