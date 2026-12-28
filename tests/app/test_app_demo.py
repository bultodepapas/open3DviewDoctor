"""The public display never becomes a patient, a job or an upload."""

import base64
import gzip
import hashlib
import json
import struct

import pytest
from app_helpers import Page, stop
from test_app_runs import wide, window  # noqa: F401

from trasluz.app import demo


@pytest.fixture
def bundle(monkeypatch):
    def b64(data):
        return base64.b64encode(data).decode()

    part = {
        "key": "sacrum",
        "xyz": b64(struct.pack("<9f", 0, 0, 10, 0, -10, -10, 0, 10, -10)),
        "faces": b64(struct.pack("<3I", 0, 1, 2)),
    }
    cards = [
        {
            "plane": plane,
            "w": 4,
            "h": 4,
            "pixels": b64(bytes([110] * 16)),
            "origin": [0, 0, 0],
            "axes": [[1, 0, 0], [0, 1, 0]],
            "outline": [],
        }
        for plane in ("sag", "cor", "ax1", "ax2", "ax3")
    ]
    data = {"version": 1, "edition": "GOLD test", "parts": [part], "cards": cards}
    raw = gzip.compress(json.dumps(data).encode())
    monkeypatch.setattr(demo, "BUNDLED", demo.Release(1, 3, 1, hashlib.sha256(raw).hexdigest()))
    monkeypatch.setattr(demo, "download", lambda *_: raw)
    return raw


def test_deleting_is_per_installation_and_survives_releases(start, tmp_path, bundle, monkeypatch):
    page = start()
    assert Page(page.app).ask("GET", "demo")[0] == 401
    assert page.ask("POST", "demo/open", {}, {"X-CSRF-Token": None})[0] == 403
    assert page.ok("GET", "demo")["visible"]
    assert not page.app.demo.cache.exists()
    status, headers, result = page.raw("POST", "/api/demo/open", {})
    assert status == 200 and headers["Content-Encoding"] == "gzip" and result == bundle
    monkeypatch.setattr(demo, "download", lambda *_: pytest.fail("Unexpected network access"))
    assert page.raw("POST", "/api/demo/open", {})[2] == bundle
    assert not page.ok("GET", "studies")["studies"]
    assert not page.ok("DELETE", "demo")["visible"]
    assert not page.app.demo.cache.exists()
    stop(page.app)
    monkeypatch.setattr(demo, "BUNDLED", demo.Release(1, 4, 1, "a" * 64))
    other = start()
    assert not other.ok("GET", "demo")["visible"]
    assert other.ask("POST", "demo/open", {})[0] == 404
    assert start(tmp_path / "another").ok("GET", "demo")["visible"]


def test_corrupt_copy_and_upgrade(start, bundle, monkeypatch):
    page = start()
    cache = page.app.demo.cache
    cache.write_bytes(b"older")
    monkeypatch.setattr(demo, "download", lambda *_: b"unexpected")
    assert page.ask("POST", "demo/open", {})[0] == 503
    assert cache.read_bytes() == b"older"
    monkeypatch.setattr(demo, "download", lambda *_: bundle)
    assert page.raw("POST", "/api/demo/open", {})[2] == bundle
    assert cache.read_bytes() == bundle


def test_desktop_demo(start, window, bundle):  # noqa: F811
    page = start()
    page.ok("PUT", "mode", {"mode": "patient"})
    w = window(page, width=1440)
    w.locator(".demo-card a").click(timeout=10000)
    w.get_by_role("button", name="MRI slices").click(timeout=15000)
    w.get_by_label("MRI view").select_option("cor")
    w.get_by_label("Clip at slice").check()
    w.get_by_role("button", name="Flip").click()
    w.get_by_role("button", name="Layers").click()
    w.get_by_label("Opacity").fill("60")
    w.get_by_role("button", name="Reset view").click()
    assert w.get_by_label("Opacity").input_value() == "100"
    assert not wide(w) and not w.trouble
    w.locator("#top nav a").first.click()
    w.get_by_role("button", name="Delete demo").click()
    w.get_by_role("button", name="Yes, delete it").click()
    w.locator(".demo-card").wait_for(state="detached")
    assert not page.ok("GET", "demo")["visible"]


def test_newer_approved_version_is_cached_and_offline_survives(start, bundle, monkeypatch):
    page = start()
    item = page.app.demo
    assert item.open() == bundle
    newer = gzip.compress(b'{"edition":"GOLD 04"}')
    entry = {"format": 1, "edition": 4, "revision": 1, "sha256": hashlib.sha256(newer).hexdigest()}
    channel = json.dumps(entry).encode()
    monkeypatch.setattr(
        demo, "download", lambda url, *_: channel if url == demo.CHANNEL else b"bad"
    )
    item.checked_until = 0
    assert item.open() == bundle
    assert item.cache.read_bytes() == bundle
    monkeypatch.setattr(demo, "download", lambda url, *_: channel if url == demo.CHANNEL else newer)
    assert item.open() == newer
    assert item.status()["edition"] == "GOLD 04"
    restarted = demo.Demo(page.app.data)

    def offline(*args):
        raise OSError()

    monkeypatch.setattr(demo, "download", offline)
    assert restarted.open() == newer
    with pytest.raises(ValueError):
        demo.Release.parse(json.dumps(entry | {"url": "other"}).encode())
    with pytest.raises(ValueError):
        demo.Release.parse(json.dumps(entry | {"format": 2}).encode())
