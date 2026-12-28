"""Synthetic volumes only. No study or trained segmentation is needed."""

import base64
import io
import json
import re

import numpy as np
import pytest
from PIL import Image

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import Volume, save_nifti
from trasluz.mesh.surface import TriangleMesh

from .pack import clip, discrepancy, pack, sections, stack


def phantom(folder):
    # Two boxes of distinct height in a non-square image with non-square pixels.
    a = np.diag([0.75, 1.0, 3.0, 1.0])
    image = np.zeros((160, 180, 7), dtype=np.uint16)
    image[50:110, 50:85, 1:6] = 120
    image[54:106, 87:95, 2:5] = 200
    image[57:103, 89:93, 2:5] = 150
    image[14, 150, :] = 200
    volume = Volume(image, a)
    accepted = {"accepted": True, "matrix": np.eye(4).tolist()}
    series = {
        "cross": accepted,
        "stir": accepted,
        "ax1": {"accepted": False},
        "ax2": accepted,
        "fit1": accepted,
        "private-id": accepted,
    }
    hashes = {}
    for key in ["source", "cross", "ax2", "stir"]:
        path = folder / (key + ".nii.gz")
        save_nifti(volume, path)
        hashes[path.name] = sha256_file(path)
    (folder / "registration.json").write_text(json.dumps({"series": series, "inputs": hashes}))
    for name, offset in zip(["reference", "previous", "final"], [-7, 3, 0], strict=True):
        arrays = {}
        for key, corners in [
            ("vertebrae_L2", ([50, 50, 1], [110, 85, 6])),
            ("intervertebral_disc_L2_L3", ([54, 87, 2], [106, 95, 5])),
        ]:
            low, high = np.array(corners) - 0.5
            v = np.array(
                [
                    [i, j, k]
                    for k in (low[2], high[2])
                    for j in (low[1], high[1])
                    for i in (low[0], high[0])
                ]
            )
            v[:, 0] += offset
            arrays[key + "__v"] = volume.index_to_patient(v)
            arrays[key + "__f"] = np.array(
                [
                    [0, 1, 2],
                    [1, 2, 3],
                    [0, 1, 4],
                    [1, 4, 5],
                    [2, 3, 6],
                    [3, 6, 7],
                    [4, 6, 7],
                    [4, 5, 7],
                    [1, 5, 7],
                    [1, 3, 7],
                    [0, 2, 6],
                    [0, 4, 6],
                ]
            )
        np.savez(folder / (name + ".npz"), **arrays)


def test_planes_in_oblique_image():
    a = np.array([[0, -1.0, 0, 20], [0.5, 0, 0, 6], [0, 0, 2, -3], [0, 0, 0, 1]])
    image = Volume(np.zeros((15, 20, 3)), a)
    matrix = np.eye(4)
    matrix[:3, 3] = [2, -3, 4]
    pts = image.index_to_patient([[0, 0, 0], [4, 0, 2], [0, 6, 2]]) - matrix[:3, 3]
    mesh = TriangleMesh(pts, np.array([[0, 1, 2]]))
    cuts = dict(sections(mesh, image, matrix))
    assert list(cuts) == [1]
    np.testing.assert_allclose(cuts[1], [[[2.0, 0.0], [0.0, 3.0]]])
    matrix[0, 0] = -1
    with pytest.raises(ValueError, match="rigid"):
        stack(image, matrix, [{}] * 3, "invalid")


def test_only_visible_segments():
    lines = np.array([[[-10, 0], [0, -10]], [[1, 2], [1, 2]], [[-2, 4], [6, 4]], [[2, 8], [2, -1]]])
    np.testing.assert_allclose(clip(lines, (5, 6)), [[[-0.5, 4], [4.5, 4]], [[2, 5.5], [2, -0.5]]])


def test_distances_use_mm_and_do_not_reward_retriangulation():
    a = np.array([[[1, 1], [1, 15]]])
    b = np.array([[[1, 15], [1, 5]], [[1, 5], [1, 1]]])
    assert discrepancy(a, b, [0.5, 2])[0] == pytest.approx(0)
    assert discrepancy(a, b + [2, 0], [0.5, 2])[0] == pytest.approx(1)


def test_offline_package(tmp_path):
    phantom(tmp_path)
    pack(tmp_path, tmp_path)
    html = (tmp_path / "cortes.html").read_text()
    assert "private-id" not in html and str(tmp_path) not in html
    assert "default-src 'none'" in html
    assert "/*APP*/" not in html
    payload = json.loads(re.search(r'id="payload">(.*?)</script>', html)[1])
    assert [s["title"] for s in payload] == [
        "Sagital T2",
        "Coronal T2",
        "Sagital STIR",
        "Axial T2 · grupo 2",
    ]
    s = payload[0]
    assert s["aspect"] == pytest.approx(1 / 0.75)
    assert s["sides"] == ["R", "L", "A", "P"]
    assert [scan["index"] for scan in s["scans"]] == [2, 3, 4, 5, 6]
    scan = s["scans"][2]
    img = Image.open(io.BytesIO(base64.b64decode(scan["png"])))
    assert img.size == (160, 180)
    assert img.getpixel((14, 150)) == 255
    assert img.getpixel((150, 14)) == 0
    assert scan["delta"]["vertebrae_L2"][0] == pytest.approx(2.25)

    def bounds(n):
        lines = np.frombuffer(base64.b64decode(scan["paths"][n]["vertebrae_L2"]), dtype="<f4")
        return lines[::2].min()

    assert [bounds(n) for n in range(3)] == [42.5, 52.5, 49.5]
    (tmp_path / "source.nii.gz").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="changed"):
        pack(tmp_path, tmp_path)
