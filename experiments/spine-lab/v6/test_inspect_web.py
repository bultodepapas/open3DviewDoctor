"""Synthetic controls for the offline geometry and evidence transport."""

import base64
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from trasluz.core.hashing import HashMismatch, verify_sidecar, write_sidecar

sys.path.insert(0, str(Path(__file__).resolve().parent))
from inspect_web import inputs, pack


def toy(folder):
    pts = np.array([[0, 0, 4], [0, 0, -4], [5, 0, 0], [0, 5, 0], [-5, 0, 0], [0, -5, 0]], "f")
    tri = np.array(
        [[0, 2, 3], [0, 3, 4], [0, 4, 5], [0, 5, 2], [1, 3, 2], [1, 4, 3], [1, 5, 4], [1, 2, 5]],
        "i",
    )
    codes = np.array([0, 1, 2, 3, 2, 1], dtype=np.uint8)
    mm = np.linspace(0, 0.2, len(pts), dtype="f")
    shift = np.where(codes == 2, -0.125, 0).astype("f")
    models = {}
    support = {}
    distances = {}
    for i, key in enumerate(["vertebrae_L2", "intervertebral_disc_L2_L3", "vertebrae_L3"]):
        models[key + "__v"] = pts + [0, 0, 9 * (1 - i)]
        models[key + "__f"] = tri
        support[key] = codes
        support[key + "__shift"] = shift
        distances[key] = mm
    models["private_metadata"] = np.array(["DO_NOT_INCLUDE_ME"])
    for name, values in [("v5", models), ("support", support), ("distances", distances)]:
        path = folder / (name + ".npz")
        np.savez_compressed(path, **values)
        write_sidecar(path)
    return pts, tri, mm, shift, codes


def test_unpack(tmp_path):
    pts, tri, mm, shift, codes = toy(tmp_path)
    file = pack(tmp_path)
    verify_sidecar(file)
    html = file.read_text()
    assert "DO_NOT_INCLUDE_ME" not in html
    records = json.loads(
        html.split('<script id="models" type="application/json">')[1].split("</script>")[0]
    )
    assert len(records) == 3
    record = next(p for p in records if p["key"].startswith("intervertebral"))
    raw = gzip.decompress(base64.b64decode(record["buffer"]))
    np.testing.assert_array_equal(np.frombuffer(raw, "<f4", len(pts) * 3).reshape(-1, 3), pts)
    delta = np.frombuffer(raw, "<i4", tri.size, pts.nbytes)
    np.testing.assert_array_equal(delta.cumsum().reshape(-1, 3), tri)
    offset = pts.nbytes + tri.nbytes
    for values in (mm, shift, codes):
        np.testing.assert_array_equal(np.frombuffer(raw, values.dtype, len(values), offset), values)
        offset += values.nbytes
    assert offset == len(raw)


def test_stale_evidence(tmp_path):
    toy(tmp_path)
    path = tmp_path / "support.json"
    path.write_text(
        json.dumps(
            {"model_sha256": "old", "support_sha256": verify_sidecar(tmp_path / "support.npz")}
        )
    )
    write_sidecar(path)
    with pytest.raises(ValueError, match="different model"):
        inputs(tmp_path)
    path.write_bytes(b"changed")
    with pytest.raises(HashMismatch):
        inputs(tmp_path)


@pytest.mark.parametrize(
    "name,values",
    [
        ("distances", [0, -1, 0, 0, 0, 0]),
        ("support", [0, 0, 0, 4, 0, 1]),
        ("support", [1]),
        ("distances", [np.nan] * 6),
    ],
)
def test_invalid_field(tmp_path, name, values):
    toy(tmp_path)
    file = tmp_path / (name + ".npz")
    with np.load(file, allow_pickle=False) as items:
        data = dict(items)
    data["vertebrae_L2"] = np.array(values, dtype="f" if name == "distances" else "B")
    np.savez_compressed(file, **data)
    write_sidecar(file)
    with pytest.raises(ValueError, match="Invalid vertex evidence"):
        inputs(tmp_path)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    toy(folder)
    pack(folder)
