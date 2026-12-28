"""Replay the selection against its frozen pool, package code and checksum private outputs."""

import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
from choose10 import planned, pool, select_one
from fusion10 import HERE, read, verified, verify_sidecar, write
from report10 import check

from trasluz.core.hashing import sha256_file, write_sidecar

SOURCES = (
    "README.md",
    "lineage.md",
    "run.sh",
    "blender.sh",
    "portrait10.sh",
    "audit10.js",
    "fusion10.py",
    "choose10.py",
    "sections10.py",
    "studio10.py",
    "portrait10.py",
    "web10.py",
    "report10.py",
    "seal10.py",
    "test_v10.py",
    "skills/mr-surface-selection/SKILL.md",
    "skills/mr-surface-selection/prompts.txt",
)


def replay(out):
    docs = check(out)
    parent, meta, candidates = pool(out.parent, out)
    selection = docs["selection"]
    training = selection["training"]
    validation = docs["validation"]["series"]
    if not set(training) == set(validation) == set(planned(out.parent)):
        raise ValueError("Incomplete stacks")
    for phase, records in enumerate((training, validation)):
        for rows in records.values():
            for item in rows.values():
                if not item["slices"] or any(i < 1 or i % 2 == phase for i in item["slices"]):
                    raise ValueError("Slice split has changed")
    baseline = read(parent / "combined.npz")
    saved = read(out / "combined.npz")
    core = read(out / "fusion.npz")
    if set(selection["choices"]) != set(meta["details"]) or set(saved) != set(baseline):
        raise ValueError("Incorrect part set")
    for key, before in baseline.items():
        ref = before
        if key in meta["details"]:
            row = select_one(meta["details"][key], training, key)
            if row != selection["choices"][key]:
                raise ValueError("Selection differs from stored scores")
            ref = candidates[row["source"]][key]
        for mesh in [saved[key], core[key]] if key in core else [saved[key]]:
            if not np.array_equal(ref.points, mesh.points) or not np.array_equal(
                ref.triangles, mesh.triangles
            ):
                raise ValueError("Coordinates or indices changed")
    return docs["pool"]["parent"]


def seal(out):
    path = out / "manifest.json"
    if path.exists() or path.is_symlink():
        raise FileExistsError("Sealed run")
    source = replay(out)
    code = out / "v10-source.zip"
    with ZipFile(code, "x", ZIP_DEFLATED) as archive:
        for name in SOURCES:
            file = HERE / name
            if file.is_symlink() or not file.resolve().is_relative_to(HERE):
                raise ValueError("Unexpected source path")
            archive.write(file, "experiments/spine-lab/v10/" + name)
    write_sidecar(code)
    for z in (code, out / "v10-agent-kit.zip"):
        with ZipFile(z) as archive:
            if archive.testzip() is not None:
                raise ValueError("Archive failed CRC")
    files = {}
    for file in sorted(out.iterdir()):
        if file.is_symlink():
            raise ValueError("Unexpected link")
        if file.is_file() and file.suffix != ".sha256":
            digest = (
                sha256_file(file)
                if file.suffix in (".log", ".png")
                and file.name not in ("portrait.png", "detail.png")
                else verify_sidecar(file)
            )
            files[file.name] = digest
    if (
        not {"report.html", "v10-agent-kit.zip", "v10-source.zip", "anatomia.glb", "viewer.html"}
        <= files.keys()
    ):
        raise ValueError("Incomplete delivery")
    write(path, {"version": 10, "parent": source, "files": files})
    for name, digest in verified(path)["files"].items():
        if sha256_file(out / name) != digest:
            raise ValueError("Output changed")
    print("Verified frozen choices, unchanged context and", len(files), "file checksums")


if __name__ == "__main__":
    seal(Path(sys.argv[1]))
