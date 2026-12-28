"""Use the same two independent section engines and occupancy controls as V9."""

import sys
from pathlib import Path

from fusion10 import verified, verify_sidecar, write
from sections9 import audit as check_grid
from sections9 import project as compute_cuts


def project(data, out):
    names = ("v9.pack", "v9_cuts.npz")
    if any(
        (out / (s + suffix)).exists()
        for n in names
        for s in (n, n.replace("v9", "v10"))
        for suffix in ("", ".sha256")
    ):
        raise FileExistsError("Use a fresh section directory")
    compute_cuts(data, out)
    info = verified(out / "sections.json")
    for src, key in zip(names, ("pack", "cuts"), strict=True):
        if verify_sidecar(out / src) != info[key]:
            raise ValueError("Unverified V10 sections")
        for ext in ("", ".sha256"):
            (out / (src + ext)).rename(out / (src.replace("v9", "v10") + ext))


def audit(data, out):
    check_grid(data, out)
    path = out / "audit.json"
    record = verified(path)
    record["grid"]["v10"] = record["grid"].pop("v9")
    write(path, record)


if __name__ == "__main__":
    {"project": project, "audit": audit}[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
