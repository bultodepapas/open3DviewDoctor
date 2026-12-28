"""Receive a trusted private gallery stream on the owner's application host."""

import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

from trasluz.core.hashing import sha256_file
from trasluz.core.run_folder import volume_of_the_model


def destination(studies, digest):
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Invalid source")
    found = set()
    for pat in ("*/private/runs/*/out", "*/runs/*/private/runs/*/out"):
        for out in studies.glob(pat):
            key = out.relative_to(studies).parts[0]
            if not re.fullmatch("[0-9a-f]{16}", key) or not out.resolve().is_relative_to(
                studies / key
            ):
                continue
            volume = volume_of_the_model(out)
            if volume and sha256_file(volume) == digest:
                found.add(studies / key)
    if len(found) != 1:
        raise ValueError("Expected exactly one matching study")
    return found.pop()


def install(data, stream):
    with (
        tempfile.TemporaryDirectory(dir=data) as tmp,
        tarfile.open(fileobj=stream, mode="r|*") as archive,
    ):
        folder = Path(tmp) / "representations"
        folder.mkdir(mode=0o700)
        for member in archive:
            name = member.name.removeprefix("./")
            if member.isdir():
                continue
            if not member.isreg() or not re.fullmatch(
                r"index\.json|[a-z0-9-]{1,48}/(scene\.blend|preview\.json\.gz)", name
            ):
                raise ValueError("Unexpected member")
            target = folder / name
            target.parent.mkdir(exist_ok=True, mode=0o700)
            with target.open("xb") as handle:
                shutil.copyfileobj(archive.extractfile(member), handle)
        index = folder / "index.json"
        doc = json.loads(index.read_bytes())
        if doc["format"] != 1 or not doc["entries"]:
            raise ValueError("Expected Blender pairs")
        for key, part in doc["entries"].items():
            if not re.fullmatch("[a-z0-9-]{1,48}", key):
                raise ValueError("Invalid key")
            for name in ("scene.blend", "preview.json.gz"):
                if part[name] != sha256_file(folder / key / name):
                    raise ValueError("Changed pair")
        study = destination(data / "studies", doc["source"])
        doc["study"] = study.name
        index.write_text(json.dumps(doc))
        final = study / "representations"
        if final.exists() or final.is_symlink():
            raise FileExistsError("An installed gallery already exists")
        folder.rename(final)
        print("Checked and installed", len(doc["entries"]), "private representations")


if __name__ == "__main__":
    os.umask(0o077)
    install(Path(sys.argv[1]).resolve(strict=True), sys.stdin.buffer)
