"""Anisotropic synthetic acquisitions only. Never depend on a study or network."""

import base64
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

from trasluz.core.hashing import HashMismatch, sha256_file, verify_sidecar, write_sidecar
from trasluz.core.volume import Volume, save_nifti
from trasluz.mesh.surface import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
from discs import near_arc, pack, shadows


def phantom(folder, *, canal=True):
    center = np.array([1234, -987, 1357])
    axes = {
        "source": [1, 2, 0],
        "stir": [1, 2, 0],
        "t1": [1, 2, 0],
        "ax2": [0, 1, 2],
        "ax3": [0, 1, 2],
        "ax4": [0, 1, 2],
        "cross": [0, 2, 1],
    }
    hashes = {}
    series = {"ax1": {"accepted": False}, "fit1": {"accepted": True}, "private": {}}
    dims = np.array([181, 161, 11])
    basis = np.diag([0.5, 0.625, 3.5])
    for key, order in axes.items():
        a = np.eye(4)
        a[:3, :3] = np.eye(3)[:, order] @ basis
        a[:3, 3] = center - a[:3, :3] @ ((dims - 1) / 2)
        if key.startswith("ax"):
            a[2, 3] += {"ax2": -13, "ax3": 13, "ax4": 90}[key]
        x, y, z = np.indices(dims)
        u, v, w = (np.array([x, y, z]) - ((dims - 1) / 2)[:, None, None, None]) * basis.diagonal()[
            :, None, None, None
        ]
        image = (
            10 + 120 * np.exp(-(u**2 / 400 + v**2 / 81 + w**2 / 350)) + 14 * np.cos(v / 4)
        ).clip(0, 255)
        matrix = np.eye(4)
        if key != "source":
            matrix[:3, :3] = Rotation.from_euler("xyz", [2, 7, -4], degrees=True).as_matrix()
            matrix[:3, 3] = [12, -21, 11]
            series[key] = {"accepted": True, "matrix": matrix.tolist()}
        path = folder / (key + ".nii.gz")
        save_nifti(Volume(image.astype("u1"), matrix @ a), path)
        hashes[path.name] = sha256_file(path)
    (folder / "registration.json").write_text(json.dumps({"series": series, "inputs": hashes}))
    for filename, delta in [("previous", -1.3), ("final", 0)]:
        arrays = {"private": "ignored-private-string"}
        for label, offset, radii in [
            ("intervertebral_disc_L2_L3", [0, delta, -13], [17, 13, 4.7]),
            ("intervertebral_disc_L3_L4", [0, delta, 13], [19, 14, 5.2]),
            ("spinal_canal", [0, 20, 0], [6, 5, 45]),
        ]:
            if label == "spinal_canal" and not canal:
                continue
            sphere = np.random.default_rng(23).normal(size=(650, 3))
            sphere /= np.linalg.norm(sphere, axis=1)[:, None]
            points = sphere * radii + center + offset
            arrays[label + "__v"] = points
            faces = ConvexHull(points).simplices
            a, b, c = sphere[faces].transpose(1, 0, 2)
            inward = (np.cross(b - a, c - a) * a).sum(axis=1) < 0
            faces[inward] = faces[inward, ::-1]
            arrays[label + "__f"] = faces
        path = folder / (filename + ".npz")
        np.savez(path, **arrays)
        write_sidecar(path)


def read_payload(path):
    verify_sidecar(path)
    html = path.read_text()
    assert "default-src 'none'" in html and "<script src=" not in html
    assert "ignored-private-string" not in html and str(path.parent) not in html
    assert path.stat().st_mode & 0o077 == 0
    return json.loads(html.split('id="payload">')[1].split("</script>")[0])


def acquisition(folder):
    path = folder / "acquisition.json"
    path.write_text(
        json.dumps({p.name.split(".")[0]: {"thickness_mm": 2.7} for p in folder.glob("*.nii.gz")})
    )
    write_sidecar(path)
    return path


def test_disc_fractional_shadows(tmp_path):
    phantom(tmp_path)
    path = acquisition(tmp_path)
    stacks = read_payload(pack(tmp_path, tmp_path))
    for stack in stacks:
        assert stack["thickness"] == 2.7
        frame = next(f for f in stack["frames"] if f["k"] == 5)
        before, after = next(iter(frame["discs"].values()))
        assert before["shadow"] != after["shadow"]
        x, y, w, h, data = after["shadow"]
        alpha = np.frombuffer(base64.b64decode(data), dtype="u1").reshape(h, w)
        assert alpha.max() == 255 and np.any((alpha > 0) & (alpha < 255))
        assert 0 <= x < x + w <= stack["shape"][0] and 0 <= y < y + h <= stack["shape"][1]
    path.write_text("{}")
    with pytest.raises(HashMismatch):
        pack(tmp_path, tmp_path)


def test_disc_off_center_axial_slab(tmp_path):
    phantom(tmp_path)
    path = acquisition(tmp_path)
    records = json.loads(path.read_text())
    for row in records.values():
        row["thickness_mm"] = 9
    path.write_text(json.dumps(records))
    write_sidecar(path)
    stacks = {s["name"]: s for s in read_payload(pack(tmp_path, tmp_path))}
    axial = stacks["ax2"]
    assert axial["levels"]["L2–L3"]["start"] == 5
    assert axial["levels"]["L2–L3"]["central"]
    assert not axial["levels"]["L3–L4"]["central"]
    assert axial["levels"]["L3–L4"]["start"] == 10
    sections = {f["k"]: f["discs"] for f in axial["frames"]}
    for k, level in [(3, "L2–L3"), (7, "L2–L3"), (10, "L3–L4")]:
        assert all(set(layer) == {"shadow"} for layer in sections[k][level])
    for k in (4, 5, 6):
        assert all("line" in layer for layer in sections[k]["L2–L3"])
    for frame in stacks["source"]["frames"]:
        assert all("line" in p for pair in frame["discs"].values() for p in pair if p)


def test_disc_shadow_cutoff_before_byte_rounding(monkeypatch):
    image = Volume(np.zeros((2, 2, 1)), np.diag([0.5, 1, 2, 1]))
    mesh = TriangleMesh(np.array([[0, 0, 0.2], [1, 0, 0.2], [0, 1, 0.2]]), np.array([[0, 1, 2]]))
    coverage = np.full(image.shape, 0.5)
    monkeypatch.setattr("discs.project", lambda *args, **kwargs: coverage)
    assert 0 in shadows(mesh, image, np.eye(4), 2, {}, axial=True)
    coverage[0, 0, 0] -= 0.0001
    assert not shadows(mesh, image, np.eye(4), 2, {}, axial=True)


def test_discs_accepted_planes_and_frozen_coordinates(tmp_path):
    phantom(tmp_path)
    # A separate pose experiment must have no influence on either model.
    (tmp_path / "pose.json").write_text('{"ax2":{"accepted":false}}')
    stacks = {s["name"]: s for s in read_payload(pack(tmp_path, tmp_path))}
    assert list(stacks) == ["source", "stir", "t1", "ax2", "ax3", "cross"]
    assert set(stacks["ax2"]["levels"]) == {"L2–L3"}
    assert set(stacks["ax3"]["levels"]) == {"L3–L4"}
    assert len(stacks["source"]["levels"]) == 2
    assert stacks["source"]["grid"][0][3] == 0
    for key in ["source", "stir", "ax2"]:
        stack = stacks[key]
        info = stack["levels"]["L2–L3"]
        assert info["start"] == 5
        assert info["center"] == pytest.approx(
            [88.7, 59.2] if key != "ax2" else [90, 78.96], abs=0.6
        )
        prior, final = next(f for f in stack["frames"] if f["k"] == 5)["discs"]["L2–L3"]
        assert prior["line"] != final["line"]
        assert len(base64.b64decode(final["arc"])) % 16 == 0
        np.testing.assert_allclose(
            np.array(stack["index"]) @ np.array(stack["grid"]), np.eye(4), atol=1e-8
        )
    # Source pixel centres projected through the registered grids agree at the common point.
    source = np.array(stacks["source"]["grid"]) @ [90, 59.2, 5, 1]
    projected = np.array(stacks["ax2"]["index"]) @ source
    assert projected == pytest.approx([90, 80, 5, 1], abs=0.001)


def test_discs_missing_canal_and_orientation(tmp_path):
    phantom(tmp_path, canal=False)
    path = tmp_path / "registration.json"
    reg = json.loads(path.read_text())
    reg["series"] = {"ax1": {"accepted": False}}
    path.write_text(json.dumps(reg))
    stacks = read_payload(pack(tmp_path, tmp_path))
    assert len(stacks) == 1
    assert all(
        "arc" not in layer
        for f in stacks[0]["frames"]
        for pair in f["discs"].values()
        for layer in pair
        if layer
    )


def test_disc_arc_length_not_triangle_count():
    # These edges are 20 mm and 5 mm long. Only the first segment is near the canal.
    lines = np.array([[[0, 0], [10, 0]], [[0, 10], [0, 20]]], float)
    canal = np.array([[[0, 1], [1, 1]]], float)
    spacing = np.array([2, 0.5])
    highlighted = near_arc(lines, canal, spacing)
    assert np.all(highlighted[:, :, 1] == 0)
    length = np.linalg.norm((highlighted[:, 1] - highlighted[:, 0]) * spacing, axis=1).sum()
    assert 5 <= length <= 5.35


def test_disc_integrity(tmp_path):
    phantom(tmp_path)
    path = tmp_path / "registration.json"
    audit = tmp_path / "pose.json"
    audit.write_text(json.dumps({"registration_sha256": {"base": sha256_file(path)}}))
    write_sidecar(audit)
    reg = json.loads(path.read_text())
    reg["series"]["ax2"]["matrix"][0][0] *= -1
    path.write_text(json.dumps(reg))
    with pytest.raises(ValueError, match="Registration changed"):
        pack(tmp_path, tmp_path)
    audit.write_text(json.dumps({"registration_sha256": {"base": sha256_file(path)}}))
    write_sidecar(audit)
    with pytest.raises(ValueError, match="rigid"):
        pack(tmp_path, tmp_path)
    (tmp_path / "source.nii.gz").write_bytes(b"modified")
    with pytest.raises(ValueError, match="Changed image"):
        pack(tmp_path, tmp_path)
    (tmp_path / "previous.npz").write_bytes(b"changed mesh")
    with pytest.raises(HashMismatch):
        pack(tmp_path, tmp_path)
