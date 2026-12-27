"""No file that git would accept may contain the name of a private study folder.

The names are read from the git-ignored ``data/own-exams`` folder of this machine, so the test
knows them without the repository holding them. A failure prints the file and line number only,
never the matching text.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / "data" / "own-exams"
GENERIC = {"tests", "derived", "dicom", "nifti", "reports"}
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _private_names() -> set[str]:
    names: set[str] = set()
    for folder in (*PRIVATE.glob("*"), *PRIVATE.glob("*/*")):
        if not folder.is_dir() or folder.name.lower() in GENERIC or len(folder.name) < 5:
            continue
        names.add(folder.name.lower())
        names.update(DATE.findall(folder.name))
    return names


def _files_git_would_accept() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout
    return [ROOT / name for name in out.decode().split("\0") if name]


def test_no_tracked_file_names_a_private_study():
    names = _private_names()
    if not names:
        pytest.skip("no private study folder on this machine")
    hits = []
    for path in _files_git_would_accept():
        if not path.is_file() or path.stat().st_size > 5_000_000:
            continue
        text = path.read_bytes().decode("utf-8", errors="ignore").lower()
        if not any(name in text for name in names):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if any(name in line for name in names):
                hits.append(f"{path.relative_to(ROOT)}:{number}")
    assert not hits, f"private study names in: {', '.join(hits)}"
