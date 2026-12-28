"""Run the standalone GOLD 02 template on invented blocks and a generated grey grid."""

import base64
import io
from pathlib import Path

import numpy as np
import pytest

from trasluz.core.hashing import write_sidecar
from trasluz.simulate.shapes import box

from .conftest import pixels

LAB = Path(__file__).resolve().parents[2] / "experiments/spine-lab/gold"


def build_demo(folder, pack):
    from PIL import Image, ImageDraw

    folder.mkdir()
    raw = {}
    image = Image.new("L", (192, 192), 24)
    pen = ImageDraw.Draw(image)
    lines = {}
    for key in pack.TARGETS:
        bone = key in pack.BONES
        disc = key in pack.DISCS
        if bone or disc:
            index = pack.BONES.index(key) if bone else pack.DISCS.index(key) + 0.5
            z, h, w = 72 - 24 * index, 16 if bone else 6, 34 if bone else 29
            mesh = box([0, 0, z], [w, w, h])
            x, y = 96 - w / 2, 96 - z - h / 2
            pen.rectangle((x, y, x + w, y + h), fill=167 if bone else 108)
            lines[key] = [[x, y, x + w, y, x + w, y + h, x, y + h, x, y]]
        else:
            mesh = box([0, 24, 0], [6, 6, 140])
        buf = mesh.points.astype("<f4").tobytes() + mesh.triangles.astype("<u4").tobytes()
        if disc:
            buf += (mesh.points + [0, 0, 0.3]).astype("<f4").tobytes()
        raw[key] = {
            "n": len(mesh.points),
            "f": len(mesh.triangles),
            "buf": pack.compressed(buf),
            "changed": disc,
            "kind": "bone" if bone else "disc" if disc else "other",
            "open": False,
            "clipped": False,
            "layer": "Neural context" if key in pack.NEURAL else "Spine",
        }
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    cards = [
        {
            "i": i,
            "s": i,
            "series": "source",
            "audit": False,
            "pitch": [1, 1],
            "loops": [],
            "matrix": [[0, 0, 1, i - 2], [1, 0, 0, -96], [0, -1, 0, 96], [0, 0, 0, 1]],
            "pic": base64.b64encode(buffer.getvalue()).decode("ascii"),
            "lines": pack.compressed(pack.serial(lines).encode()),
        }
        for i in (1, 2, 3)
    ]
    payload = {
        "discs": pack.DISCS,
        "bones": pack.BONES,
        "levels": pack.LEVELS,
        "core": pack.CORE,
        "targets": pack.TARGETS,
        "neural": pack.NEURAL,
        "marks": [],
        "ref": raw,
        "cards": cards,
        "selection": dict.fromkeys(pack.TARGETS, "prior"),
        "scores": {
            k: {"n": 0, "scores": {"next": 0, "prior": 0}, "worst": None} for k in pack.TARGETS
        },
    }
    path = folder / "browser-data.json"
    path.write_text(pack.serial(payload))
    release = folder / "release.json"
    release.write_text(
        pack.serial({"edition": "GOLD 02", "files": {path.name: write_sidecar(path)}})
    )
    write_sidecar(release)


def test_gold_desktop(chrome, monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(LAB))
    import pack02 as pack

    source, target = tmp_path / "demo 02", tmp_path / "companion"
    build_demo(source, pack)
    with pytest.raises(ValueError, match="Frozen"):
        pack.render(source)
    pack.desktop(source, target)
    assert not (source / "index.html").exists()
    with pytest.raises(FileExistsError):
        pack.desktop(source, target)
    page = chrome.new_page(offline=True)
    errors = []
    page.on("pageerror", lambda err: errors.append(err.message))
    try:
        page.goto((target / "index.html").as_uri())
        page.locator("#progress").wait_for(state="hidden", timeout=15000)
        assert page.locator("a[download]").first.get_attribute("href") == "../demo%2002/gold.glb"
        for w, h in [(1280, 720), (1366, 768), (1440, 900), (1920, 1080)]:
            page.set_viewport_size({"width": w, "height": h})
            page.select_option("#basis", "sagittal")
            assert page.evaluate("""() => {
                const box = id => document.querySelector(id).getBoundingClientRect();
                return document.documentElement.scrollWidth <= innerWidth &&
                  box('main').bottom <= innerHeight &&
                  Math.abs(box('#scene').top - box('#slice').top) < 2 &&
                  box('aside').left >= box('#slice').right;
            }"""), (w, h)
        page.set_viewport_size({"width": 1366, "height": 768})
        page.click("#reset-cut")
        page.click("#plane")
        page.select_option("#basis", "axial")
        assert page.locator("#plane").is_hidden()
        assert page.locator("#plane").get_attribute("aria-pressed") == "false"
        image = pixels(page, "#slice")
        before = pixels(page, "#scene")
        page.click("#flip")
        after = pixels(page, "#scene")
        assert np.count_nonzero(abs(after - before) > 20) > 1000
        page.select_option("#basis", "coronal")
        page.locator("#tilt").fill("35")
        page.locator("#offset").fill("-20")
        assert page.locator("output[for=tilt]").inner_text() == "35°"
        np.testing.assert_array_equal(image, pixels(page, "#slice"))
        page.select_option("#basis", "camera")
        page.click("#side")
        page.click("#capture")
        page.click("#reset-cut")
        page.select_option("#part", ":disc")
        page.locator("#tint").fill("#cf8eed")
        page.locator("#alpha").fill("35")
        page.click("#heat")
        page.locator("#tint:disabled").wait_for()
        page.click("#old")
        page.locator("#tint:enabled").wait_for()
        assert page.locator("#tint").input_value() == "#cf8eed"
        assert page.locator("#alpha").input_value() == "35"
        page.click("#restore")
        assert page.locator("#alpha").input_value() == "100"
        page.click("#wide")
        assert page.locator("#images").is_hidden()
        page.click("#next")
        assert page.locator("#slider").input_value() == "3"
        page.select_option("#basis", "camera")
        assert page.locator("#native").is_hidden()
        page.click("#wide")
        assert page.locator("#images").is_visible()
        assert page.locator("#native").is_visible()
        assert not errors
    finally:
        page.close()
