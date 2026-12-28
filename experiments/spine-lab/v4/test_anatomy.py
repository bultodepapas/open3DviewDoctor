"""Synthetic anatomy packaging. Keep disjoint axial meshes and omit archive metadata."""

import base64
import gzip
import json

import numpy as np
import pytest
from anatomy import model, pack

from trasluz.core.hashing import HashMismatch, verify_sidecar, write_sidecar


def tetra(key, height):
    return {
        key + "__v": np.array(
            [[0, -2, height], [1, -1, height], [2, 3, height], [0, -1, height + 1]], dtype="<f4"
        ),
        key + "__f": np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]], dtype="<i4"),
    }


def test_package_keeps_fragments_separate_and_exact(tmp_path):
    bone = tetra("vertebrae_L3", 4)
    np.savez(tmp_path / "previous.npz", **bone)
    values = {
        **bone,
        **tetra("ax1_5121", -12),
        **tetra("ax2_5121", 15),
        **tetra("ax2_5122", 2),
        **tetra("aorta", 30),
        **tetra("inferior_vena_cava", 31),
    }
    np.savez(tmp_path / "combined.npz", **values, description="unused-private-field")
    pack(tmp_path)
    out = tmp_path / "anatomia.html"
    verify_sidecar(out)
    assert out.stat().st_mode & 0o077 == 0
    html = out.read_text()
    assert "unused-private-field" not in html and "<script src=" not in html
    previous, new = json.loads(html.split('id="models">')[1].split("</script>")[0])
    assert list(previous) == ["vertebrae_L3"]
    assert len(new) == 5
    assert new["aorta"]["tissue"] == "artery"
    assert new["inferior_vena_cava"]["tissue"] == "vein"
    assert new["muscle_5121"]["label"] == "Psoas mayor izquierdo"
    assert new["muscle_5122"]["label"] == "Psoas mayor derecho"
    assert len(new["muscle_5121"]["pieces"]) == 2
    for i, piece in enumerate(new["muscle_5121"]["pieces"], 1):
        raw = gzip.decompress(base64.b64decode(piece["buffer"]))
        vertices = np.frombuffer(raw[:48], "u1").reshape(4, 12).T.copy().view("<f4").reshape(3, 4).T
        faces = np.frombuffer(raw[48:], "<i4").cumsum().reshape(-1, 3)
        np.testing.assert_array_equal(vertices, values[f"ax{i}_5121__v"])
        np.testing.assert_array_equal(faces, values[f"ax{i}_5121__f"])


def test_reject_bad_arrays_and_sidecars(tmp_path):
    path = tmp_path / "case.npz"
    for key in ("ax1_5142", "unexpected_key"):
        np.savez(path, **tetra(key, 0))
        with pytest.raises(ValueError, match="Unrecognised"):
            model(path)
    values = tetra("spinal_canal", 3)
    values["spinal_canal__f"][0, 0] = -1
    np.savez(path, **values)
    with pytest.raises(ValueError, match="triangle indices"):
        model(path)
    write_sidecar(path)
    np.savez(path, **tetra("sacrum", 2))
    with pytest.raises(HashMismatch):
        model(path)
