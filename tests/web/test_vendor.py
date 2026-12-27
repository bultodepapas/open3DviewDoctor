"""The copied libraries are the ones listed, and our own files load nothing from elsewhere."""

from __future__ import annotations

import re
from pathlib import Path

from trasluz.core.hashing import sha256_file

WEB = Path(__file__).resolve().parents[2] / "web"
VENDOR = WEB / "vendor"


def test_every_vendored_script_matches_its_listed_hash():
    text = (VENDOR / "VERSIONS.md").read_text(encoding="utf-8")
    listed = dict(re.findall(r"^\| `([^`]+\.js)` \| `[^`]+` \| `([0-9a-f]{64})`", text, re.MULTILINE))
    present = {p.relative_to(VENDOR).as_posix(): sha256_file(p) for p in VENDOR.rglob("*.js")}
    assert present and listed == present


def test_every_library_has_its_licence_text():
    assert "MIT" in (VENDOR / "three/LICENSE").read_text()
    assert "BSD 2-Clause" in (VENDOR / "niivue/LICENSE").read_text()
    for path in (VENDOR / "niivue/licences").iterdir():
        assert len(path.read_text()) > 500, path.name


def test_our_own_files_name_no_other_address():
    for path in WEB.rglob("*"):
        if path.suffix in {".html", ".js", ".css"} and VENDOR not in path.parents:
            found = set(re.findall(r"(?:https?:)?//[\w.-]+\.\w+[^\s'\"]*", path.read_text()))
            assert found <= {"http://www.w3.org/2000/svg"}, path.name


def test_the_page_has_no_inline_script_or_style():
    page = (WEB / "index.html").read_text()
    assert not re.search(r"<script(?![^>]*\bsrc=)", page)
    assert not re.search(r"<style|\sstyle=|\son\w+=", page)
