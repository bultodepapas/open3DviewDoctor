"""Check local report links and produce an integrity index for a private run."""

import json
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from trasluz.core.hashing import sha256_file, sidecar_path, verify_sidecar, write_sidecar


class LocalLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = set()
        self.fragments = set()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key == "id":
                self.ids.add(value)
            if key not in {"src", "href"}:
                continue
            parts = urlsplit(value)
            if parts.scheme == "https" and tag == "a":
                continue
            if (
                parts.netloc
                or parts.scheme
                or Path(parts.path).is_absolute()
                or ".." in Path(parts.path).parts
            ):
                raise ValueError("Unexpected dependency")
            if parts.path:
                self.links.add(parts.path)
            elif parts.fragment:
                self.fragments.add(parts.fragment)


def index(root):
    report = root / "informe.html"
    archive = root / "manifest.json"
    if report.exists():
        parser = LocalLinks()
        parser.feed(report.read_text())
        parser.close()
        if not parser.fragments.issubset(parser.ids):
            raise ValueError("Missing section")
        for name in parser.links - {archive.name}:
            path = root / name
            if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
                raise ValueError(name)
    files = {}
    for path in sorted(root.rglob("*")):
        if (
            path == archive
            or path.suffix == ".sha256"
            or "temp" in path.relative_to(root).parts
            or path.is_dir()
        ):
            continue
        if path.is_symlink():
            raise ValueError("Unexpected symbolic link")
        if sidecar_path(path).exists():
            digest = verify_sidecar(path)
        else:
            digest = sha256_file(path)
            if (
                path.suffix in [".json", ".html", ".png", ".blend", ".npz", ".glb"]
                and path.parent == root
            ):
                write_sidecar(path)
        files[str(path.relative_to(root))] = digest
    doc = {"version": 5, "algorithm": "sha256", "files": files}
    archive.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    write_sidecar(archive)
    print("Verified files", len(files))


if __name__ == "__main__":
    index(Path(sys.argv[1]))
