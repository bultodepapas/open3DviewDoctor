"""Invented numeric controls only. Do not load a private exam in a test."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from trasluz.core.hashing import write_sidecar
from trasluz.mesh import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decide_gold as decide
from browser import review_planes, summary
from interfaces import caps
from panel import CODES, VIEWS, deck
from propose import OPTIONS, bounded
from reference import DISCS, FIT, TEST, put
from seal_gold import candidate


@pytest.mark.parametrize(
    ("votes", "a", "b", "winner"),
    [
        ((None, None, None), 10, 100, "original"),
        (("a", "a", "b"), 8, 99, "a"),
        (("a", "a", None), 7.99, 99, "original"),
        (("a", "b", None), 15, 15, "original"),
        (("a", "b", None), 12, 11, "original"),
        (("a", "b", None), 12.01, 11, "a"),
        (("original", "original", "b"), 20, 30, "original"),
    ],
)
def test_decision(votes, a, b, winner):
    assert decide.choose(votes, {"original": 10, "a": a, "b": b})[0] == winner
    assert decide.choose(votes[::-1], {"original": 10, "a": a, "b": b})[0] == winner


def test_panel_order():
    for name in VIEWS:
        orders = []
        for i in range(len(DISCS)):
            d = deck(name, i)
            assert tuple(d) == tuple(CODES) and set(d.values()) == set(OPTIONS)
            assert deck(name, i) == d
            orders.append(tuple(d.values()))
        assert len(set(orders)) > 1


@pytest.mark.parametrize(("mode", "keys"), [("fit", FIT), ("test", TEST)])
def test_paired_scoring(monkeypatch, mode, keys):
    assert not set(FIT).intersection(TEST)

    def load(out, volumes, selected):
        assert selected == keys
        return {k: (SimpleNamespace(thickness=4, interval_mm=2), None) for k in selected}

    def read(view, mesh, pose, height):
        assert height in ((0,) if mode == "fit" else (-0.5, 0, 0.5))
        return {mesh: SimpleNamespace(net=0.9), 3: SimpleNamespace(net=0.2)}

    monkeypatch.setattr(decide, "load_views", load)
    monkeypatch.setattr(decide, "read_slices", read)
    result = decide.series(
        {"x": dict.fromkeys(DISCS, 0), "y": dict.fromkeys(DISCS, 1)}, None, None, mode
    )
    for k, rows in result.items():
        assert tuple(rows) == (
            DISCS if k in ("source", "t1", "cross", "stir") else (DISCS[int(k[-1])],)
        )
        for r in rows.values():
            assert r["common"] == r["depth_common"] == [3]
            assert r["means"] == {"x": 20, "y": 20}


def test_balanced_summary_and_plane_number():
    row = {
        "means": {"assembly": 10, "gold": 20},
        "common": [1, 2],
        "scores": {"0": {"assembly": {"1": 20, "2": 0}, "gold": {"1": 10, "2": 30}}},
    }
    extra = {
        "means": {"assembly": 10, "gold": 2},
        "common": [5],
        "scores": {"0": {"assembly": {"5": 10}, "gold": {"5": 2}}},
    }
    table = {"stir": dict.fromkeys(DISCS, row), "cross": {DISCS[0]: extra}}
    result = summary(table)
    assert result["pairs"] == 2 * len(DISCS) + 1
    assert result["rows"][0] == {"assembly": 10, "gold": 11}
    assert result["mean"]["gold"] == pytest.approx(20 - 9 / len(DISCS))
    assert review_planes(table) == [{"number": 1, "series": "stir", "change": -10}] * len(DISCS)


def slab(z, height):
    v = np.array(
        [[x, y, z + h] for h in (-height, height) for x, y in ((-3, -3), (3, -3), (3, 3), (-3, 3))],
        float,
    )
    t = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7]]
    for i in range(4):
        j = (i + 1) % 4
        t.extend([[i, j, j + 4], [i, j + 4, i + 4]])
    return TriangleMesh(v, np.array(t, np.int32))


def test_interfaces_and_protected_coordinates():
    mesh = slab(0.0, 1.0)
    other = slab(0.0, 1.25)
    score = caps(mesh, other, [slab(4, 1), slab(-4, 1)])
    for side in score.values():
        assert side["faces"] == 2 and side["fraction_closer"] == 1
        assert side["before_mm"] == pytest.approx(2)
        assert side["after_mm"] == pytest.approx(1.75)
    gap = np.array([0.0, 0.1] + [0.24] * 6)
    moved = bounded(mesh, other.points - mesh.points, gap)
    d = np.linalg.norm(moved.points - mesh.points, axis=1)
    assert d[0] == d[1] == 0 and 0 < d.max() <= 0.125001
    assert np.array_equal(moved.triangles, mesh.triangles)


@pytest.mark.parametrize("stage", [None, ".", "first", "second"])
def test_checked_binding(tmp_path, stage):
    folder = tmp_path / (stage or ".")
    folder.mkdir(exist_ok=True)
    files = {}
    for name in ("model.glb", "scene.blend"):
        (folder / name).write_bytes(b"checked")
        files[name] = write_sidecar(folder / name)
    info = {"checks": {"passed": True}, "blender_reopened": True}
    info.update(
        {"files": files, "stage": stage} if stage else {"inputs": files, "source": "source"}
    )
    digest = put(folder / "checked.json", info)
    if stage:
        put(
            tmp_path / "edition.json",
            {
                "reference": "parent",
                "source": "source",
                "files": {str(Path(stage) / "checked.json"): digest},
            },
        )
        with pytest.raises(ValueError, match="Different source"):
            candidate(folder, "wrong")
    assert candidate(folder, "parent") == (folder / "model.glb", "source")
    (folder / "model.glb").write_bytes(b"substitution")
    write_sidecar(folder / "model.glb")
    with pytest.raises(ValueError, match="changed"):
        candidate(folder, "parent")
