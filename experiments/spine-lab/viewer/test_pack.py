"""An asymmetric tetrahedron exercises coordinates, winding and optional support."""

import base64
import gzip
import json

import numpy as np
import pytest
from pack import model, pack


def tetrahedron():
    return {
        "vertebrae_L2__v": np.array(
            [[2.25, -3, 2], [2.25, -3, 8], [2.25, 1, 2], [4.5, -3, 2]], dtype="<f4"
        ),
        "vertebrae_L2__f": np.array([[0, 1, 2], [0, 2, 3], [0, 3, 1], [1, 3, 2]], dtype="<i4"),
        "vertebrae_L2__s": np.array([0, 1, 1, 2], dtype="u1"),
    }


def test_file_keeps_lps_winding_and_support(tmp_path):
    a, b, output = [tmp_path / name for name in ("a.npz", "b.npz", "viewer.html")]
    values = tetrahedron()
    np.savez(a, **values, extra="excluded metadata")
    np.savez(b, **{k: v for k, v in values.items() if not k.endswith("__s")})
    pack(a, b, output)
    text = output.read_text()
    assert "excluded metadata" not in text and '<script src="' not in text
    assert output.stat().st_mode & 0o077 == 0
    data = json.loads(text.split('id="models">')[1].split("</script>")[0])
    for n, item in enumerate(data):
        part = item["vertebrae_L2"]
        assert part["support"] == (n == 0)
        raw = gzip.decompress(base64.b64decode(part["buffer"]))
        coordinates = np.frombuffer(raw[:48], "u1").reshape(4, 12).T.copy().view("<f4")
        faces = np.frombuffer(raw[48:96], "<i4").cumsum().reshape(-1, 3)
        assert np.array_equal(coordinates.reshape(3, 4).T, values["vertebrae_L2__v"])
        assert np.array_equal(faces, values["vertebrae_L2__f"])
        assert raw[96:] == (values["vertebrae_L2__s"].tobytes() if n == 0 else b"")


@pytest.mark.parametrize("suffix, bad", [("v", np.nan), ("f", -1), ("f", 4), ("s", 3)])
def test_reject_bad_arrays(tmp_path, suffix, bad):
    path = tmp_path / "bad.npz"
    values = tetrahedron()
    values["vertebrae_L2__" + suffix].flat[0] = bad
    np.savez(path, **values)
    with pytest.raises(ValueError):
        model(path)
