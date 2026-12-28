"""Synthetic controls for the frozen-model comparison."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from trasluz.core.coords import lps_mm_to_gltf_m
from trasluz.core.hashing import HashMismatch, verify_sidecar, write_sidecar
from trasluz.core.structures import State, Structure, Tier
from trasluz.export import GlbNode, GlbStructure, write_glb
from trasluz.mesh import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark as bench

SOURCE = "a" * 64
OTHER = "b" * 64
FIRST = "intervertebral_disc_T12_L1"


def _glb(path, names, shift=0.0, **meta):
    items = []
    for i, name in enumerate(names, 1):
        part = Structure(
            key=name,
            label=i,
            clinical_name=name,
            name_en=name,
            name_es=name,
            model="phantom",
        )
        tetra = TriangleMesh(
            np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]) + [shift, 0, 0],
            [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]],
        )
        items.append(GlbStructure(part, tetra, Tier.D, State.CARE))
    write_glb(items, path, asset_extras=meta)
    write_sidecar(path)
    return path


def _scope(root, names):
    path = root / "scope.json"
    path.write_text(json.dumps(names))
    write_sidecar(path)
    return path


def _planes(patches):
    """Separated squares with independent size, height and tessellation."""
    vertices, faces = [], []
    for x, z, side, n in patches:
        for i in range(n):
            for j in range(n):
                k = len(vertices)
                for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    vertices.append([x + (i + a) * side / n, (j + b) * side / n, z])
                faces.extend(((k, k + 1, k + 2), (k, k + 2, k + 3)))
    points = lps_mm_to_gltf_m(np.array(vertices))
    return GlbNode("patch", points, np.array(faces), np.tile([0, 1, 0], (len(points), 1)))


def test_directional_distances_ignore_tessellation_and_pool_area():
    # Four square units agree. One is offset by two. The candidate adds
    # another unit at four above the reference, visible only in reverse.
    a = _planes([(0, 0, 2, 1), (20, 0, 1, 8)])
    b = _planes([(0, 0, 2, 5), (20, 2, 1, 1), (20, 4, 1, 1)])
    row = bench._part(a, b)
    assert row["reference_to_candidate"] == pytest.approx(
        {"mean_mm": 2 / 5, "p95_mm": 2, "within_fraction": 4 / 5}
    )
    assert row["candidate_to_reference"] == pytest.approx(
        {"mean_mm": 6 / 6, "p95_mm": 4, "within_fraction": 4 / 6}
    )
    assert row["assd_mm"] == pytest.approx(8 / 11)
    assert row["hd95_mm"] == pytest.approx(4)
    assert row["within_fraction"] == pytest.approx(8 / 11)
    assert row["partial_warning"]
    reverse = bench._part(b, a)
    for key in ("assd_mm", "hd95_mm", "within_fraction"):
        assert row[key] == reverse[key]


@pytest.mark.parametrize("z,coverage", [(0, 1), (1, 1), (1.00001, 0)])
def test_parallel_remesh_inclusive_tolerance(z, coverage):
    row = bench._part(_planes([(0, 0, 4, 1)]), _planes([(0, z, 4, 4)]))
    assert row["assd_mm"] == pytest.approx(z, abs=1e-12)
    assert row["hd95_mm"] == pytest.approx(z, abs=1e-12)
    assert row["within_fraction"] == coverage


def test_summary_weights_parts_equally_despite_different_areas():
    big = _planes([(0, 0, 8, 1)])
    small = _planes([(0, 0, 1, 1)])
    displaced = _planes([(0, 3, 1, 1)])
    summary = bench._aggregate([bench._part(big, big), bench._part(small, displaced)])
    assert summary["assd_mm"] == pytest.approx(1.5)
    assert summary["hd95_mm"] == pytest.approx(1.5)
    assert summary["within_fraction"] == 0.5


def test_cli_all_aliases_and_exact_common_key(tmp_path):
    keys = list(bench.ALIASES.values()) + ["extra"]
    a = _glb(tmp_path / "a.glb", keys, volume_sha256=SOURCE)
    b = _glb(tmp_path / "b.glb", [*bench.ALIASES, "extra", "body_1"], source=SOURCE)
    scope = _scope(tmp_path, keys)
    out = tmp_path / "report.json"
    argv = [str(a), str(b), str(scope), str(out), "--source", SOURCE, "--candidate-source", SOURCE]
    bench.main(argv)
    verify_sidecar(out)
    result = json.loads(out.read_bytes())
    assert result["matched"] == result["expected"] == 7
    assert result["missing"] == []
    assert result["parts"][FIRST]["candidate_key"] == "disc_1"
    assert result["parts"]["intervertebral_disc_L5_S1"]["candidate_key"] == "disc_6"
    assert result["aggregate"]["assd_mm"] == pytest.approx(0, abs=1e-10)
    assert result["aggregate"]["within_fraction"] == 1
    assert result == bench.compare(a, b, scope, SOURCE, SOURCE)
    with pytest.raises(SystemExit):
        bench.main(argv)
    verify_sidecar(out)


def test_missing_and_unrelated_parts_do_not_score_or_trigger_alignment(tmp_path):
    a = _glb(tmp_path / "a.glb", [FIRST, "vertebrae_L1"])
    b = _glb(tmp_path / "b.glb", ["disc_1", "body_1"], shift=5)
    for keys in (["disc_1", "vertebrae_L1"], ["vertebrae_L1"]):
        result = bench.compare(a, b, _scope(tmp_path, keys), SOURCE, SOURCE)
        assert result["aggregate"] is None
        assert result["missing"] == ["vertebrae_L1"]
        assert result["matched"] == len(keys) - 1
        assert "vertebrae_L1" not in result["parts"]
        if "disc_1" in keys:
            assert result["parts"]["disc_1"]["assd_mm"] > 3.99


@pytest.mark.parametrize("scope", [[], {}, "disc_1", [None], ["absent"], ["disc_1", FIRST]])
def test_invalid_scope(tmp_path, scope):
    ref = _glb(tmp_path / "ref.glb", [FIRST])
    with pytest.raises(ValueError):
        bench.compare(ref, ref, _scope(tmp_path, scope), SOURCE, SOURCE)


def test_require_source_and_unambiguous_inventory(tmp_path):
    a = _glb(tmp_path / "a.glb", [FIRST])
    scope = _scope(tmp_path, [FIRST])
    for x, y in ((SOURCE, OTHER), ("bad", "bad")):
        with pytest.raises(ValueError, match="SHA-256"):
            bench.compare(a, a, scope, x, y)
    b = _glb(tmp_path / "b.glb", ["disc_1"], source_sha256=OTHER)
    with pytest.raises(ValueError, match="source"):
        bench.compare(a, b, scope, SOURCE, SOURCE)
    b = _glb(tmp_path / "b.glb", ["disc_1", FIRST])
    with pytest.raises(ValueError, match="Ambiguous"):
        bench.compare(a, b, scope, SOURCE, SOURCE)


@pytest.mark.parametrize(
    "before,after",
    [
        (b"disc_2", b"disc_1"),
        (b"metres", b"inches"),
        (b'"mode":4', b'"mode":1'),
        (b'"key":"disc_1"', b'"key":"disc_3"'),
    ],
)
def test_resealed_malformed_glb(tmp_path, before, after):
    a = _glb(tmp_path / "a.glb", [FIRST])
    b = _glb(tmp_path / "b.glb", ["disc_1", "disc_2"])
    b.write_bytes(b.read_bytes().replace(before, after))
    write_sidecar(b)
    with pytest.raises(ValueError):
        bench.compare(a, b, _scope(tmp_path, [FIRST]), SOURCE, SOURCE)


@pytest.mark.parametrize("index", [0, 1, 2])
def test_changed_inputs(tmp_path, index):
    paths = [
        _glb(tmp_path / "a.glb", [FIRST]),
        _glb(tmp_path / "b.glb", ["disc_1"]),
        _scope(tmp_path, [FIRST]),
    ]
    paths[index].write_bytes(b"changed")
    with pytest.raises(HashMismatch):
        bench.compare(*paths, SOURCE, SOURCE)


@pytest.mark.parametrize("scope", ["spine", "all"])
def test_whole_assembly_does_not_credit_missing_anatomy(tmp_path, scope):
    from reference import CORE, DISCS, put
    from seal_gold import score

    names = [*CORE, "extra"]
    _glb(tmp_path / "gold.glb", names)
    run = tmp_path / "other"
    run.mkdir()
    path = _glb(run / "anatomia.glb", DISCS)
    reg = put(run / "registration.json", {"stacks": {"source": {"hash": SOURCE}}})
    manifest = {
        "edition": "V14",
        "files": {"anatomia.glb": verify_sidecar(path), "registration.json": reg},
    }
    info = {"source": put(run / "manifest.json", manifest), "volume": SOURCE, "context": ["extra"]}
    report = score(tmp_path, info, run, scope)
    assert report["matched"] == len(DISCS)
    assert report["requested_keys"] == (names if scope == "all" else list(CORE))
    assert report["missing"] == report["requested_keys"][len(DISCS) :]
    assert report["aggregate"] is None
    with pytest.raises(ValueError, match="original V14"):
        score(tmp_path, dict(info, source=OTHER), run, scope)
