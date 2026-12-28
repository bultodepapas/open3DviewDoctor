"""Independent phantoms for illustrative paths. No volumes or Blender required."""

import csv
import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from trasluz.mesh.contact import self_crossings
from trasluz.mesh.surface import mesh_stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bundles
from routes import Review, signal_plane, track
from sensitivity import test_offsets as check_offsets


def test_cost_never_wraps():
    cost = np.full((3, 18, 18), np.inf)
    cost[0, 0, 0] = cost[1, -1, -1] = cost[2, 1, 2] = 0
    assert track(cost, [0, 0], [0, 0]) is None
    cost[1, 0, 1] = 0.5
    assert track(cost, [0, 0], [0, 0]).tolist() == [[0, 0], [0, 1], [1, 2]]


def test_low_signal_needs_surround():
    a = np.ones((60, 60))
    assert not np.any(signal_plane(a, np.ones(2)))
    a[29:32, 29:32] = 0
    b = signal_plane(a, np.ones(2))
    assert b[30, 30] > 0 and b[26, 30] < 0


def hits():
    return [
        {
            "series": name,
            "card": i + 1,
            "xyz": [0, 0, i],
            "contrast": 0.09,
            "brighter": 11,
            "oblique": False,
        }
        for i, name in enumerate(["t1", "source"])
    ]


@pytest.mark.parametrize(
    "patch",
    [
        {"contrast": 0.055},
        {"oblique": True},
        {"brighter": 9},
        {"xyz": [0, 0, 2]},
        {"series": "ax4"},
    ],
)
def test_pair_requires_local_contrast_in_both_sequences(patch):
    r = {"hits": hits()}
    assert bundles.paired(r) == [[1, 2]]
    r["hits"][1].update(patch)
    assert bundles.paired(r) == []


def test_geometry_fallback_and_solid_veto():
    geo = {"entry": 2, "aperture": 5, "clear": 2, "hits": []}
    options = {"geometry": geo, "signal": dict(geo, hits=hits()[:1])}
    assert bundles.select(options) == "geometry"
    options["signal"]["hits"] = hits()
    assert bundles.select(options) == "signal"
    options["signal"]["clear"] = 0.1
    assert bundles.select(options) == "geometry"
    geo["aperture"] = 0
    assert bundles.select(options) is None


def test_intersection_with_real_plane_and_offset_control():
    v = Review.__new__(Review)
    data = np.ones((81, 81, 3))
    data[39:42, 39:42, 1] = 0.1
    image = SimpleNamespace(data=data, shape=data.shape, spacing=np.array([0.5, 0.5, 4.0]))
    view = SimpleNamespace(image=image, thickness=3.0, interval_mm=4.0)
    v.views = {s: (view, None) for s in ("source", "t1")}
    v.norm = {s: 1.0 for s in v.views}
    m = np.array(
        [[0.0, 0.0, -4.0, 0.0], [0.5, 0.0, 0.0, 0.0], [0.0, -0.5, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
    )
    v.first = {s: m for s in v.views}
    v.ids = {("t1", 2): 1, ("source", 2): 2}
    p = np.array([[-3.0, 20.0, -20.0], [-6.0, 20.0, -20.0]])
    h = [v.audit(s, p)[0] for s in ("t1", "source")]
    assert h[0]["uv"] == pytest.approx([40, 40])
    assert h[0]["xyz"] == pytest.approx([-4.0, 20.0, -20.0])
    assert not v.indices("source", p)[2][1]
    rows = check_offsets(v, {"path": p}, {"hits": h, "pairs": [[1, 2]]})
    assert len(rows) == 25 and rows[0]["retained"] == [[1, 2]]
    assert not any(r["retained"] for r in rows[-8:])


def line():
    t = np.linspace(0, 1, 50)
    return np.c_[np.sin(t), t * t, 6 * t]


def test_tube_is_oriented_and_closed():
    mesh = bundles.sweep(line(), np.full(50, 0.4))
    stats = mesh_stats(mesh)
    assert stats.watertight and stats.signed_volume_mm3 > 0
    assert not len(self_crossings(mesh, tolerance_mm=1e-6))
    with pytest.raises(ValueError, match="Degenerate"):
        bundles.sweep(np.zeros((3, 3)), np.ones(3))


def test_shared_corridor_is_rejected():
    far = SimpleNamespace(points=np.full((4, 3), 100.0))
    grid = SimpleNamespace(
        meshes=dict.fromkeys([*bundles.BONES, *bundles.DISCS, "spinal_cord"], far)
    )
    paths = {s: (line(), np.full(50, 0.4), None) for s in "AB"}
    with pytest.raises(ValueError, match="resolve"):
        bundles.margins(grid, paths)


def test_figure_inventory():
    atlas = Path(__file__).resolve().parents[3] / "docs/research/19-neural"
    page = (atlas / "index.html").read_text()
    with (atlas / "SOURCES.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    assert sorted(row["file"] for row in rows) == sorted(
        x.name for x in (atlas / "figures").iterdir() if x.suffix == ".jpg"
    )
    for row in rows:
        assert row["license"] in ("CC BY 4.0", "CC BY")
        assert row["article_figure"] in page and row["file"] in page
        assert (
            hashlib.sha256((atlas / "figures" / row["file"]).read_bytes()).hexdigest()
            == row["sha256"]
        )


def test_review_rejects_flips_and_stale_sections():
    from release_neural import check_sites

    sample = hits()
    cards = []
    for j, r in enumerate(sample):
        r.update(uv=[4, 2], slice=1)
        matrix = np.eye(4)
        matrix[:3, 3] = [-4, -2, j]
        cards.append(
            {
                "s": 1,
                "i": r["card"],
                "matrix": matrix.tolist(),
                "series": r["series"],
                "cuts": {"guide": [[0, 1, 1, 1, 1, 0]]},
            }
        )
    row = {"hits": sample, "pairs": [[1, 2]]}
    check_sites("guide", row, cards)
    cards[0]["matrix"][0][0] = -1
    with pytest.raises(ValueError, match="plane"):
        check_sites("guide", row, cards)
    cards[0]["matrix"][0][0] = 1
    cards[1]["cuts"] = {}
    with pytest.raises(ValueError, match="section"):
        check_sites("guide", row, cards)
