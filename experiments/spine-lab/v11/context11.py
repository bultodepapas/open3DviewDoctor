"""Post-freeze coverage probe on the source and additional registered stacks."""

import sys

import numpy as np
from first11 import check, folder, put, read, verified, verify_sidecar, volpath
from witness11 import common_profile, footprints

# isort: split
from support_map import surface_data

from trasluz.core.volume import load_nifti


def run(out):
    _req, source = check(out)
    audit = verified(out / "audit.json")
    if verified(out / "pass2.json")["second"] != verify_sidecar(out / "candidate.npz"):
        raise ValueError("Check the frozen endpoint")
    reg = verified(out / "registration.json")
    before, after = [read(out / (name + ".npz")) for name in ("baseline", "candidate")]
    checks = {}
    for s, r in reg["stacks"].items():
        if s in audit["validation"] or not r["accepted"]:
            continue
        path = volpath(source, s)
        digest = verify_sidecar(path)
        v = load_nifti(path)
        if digest != r.get("hash", digest):
            raise ValueError("Unexpected volume")
        result = {}
        for k, record in audit["parts"].items():
            if not record["moved"]:
                continue
            m = before[k]
            use = np.linalg.norm(m.points - after[k].points, axis=1) > 1e-5
            p, n, q = m.points[use], surface_data(m)[0][use], after[k].points[use]
            measured = [footprints(v, np.array(r["matrix"]), p, n, q, i) for i in (0, 1)]
            a, b = [np.hstack([row[i] for row in measured]) for i in (1, 2)]
            result[k] = {"eligible": sum(len(row[0]) for row in measured), **common_profile(a, b)}
        checks[s] = {
            "role": "source" if s == reg["home"] else "additional",
            "hash": digest,
            "parts": result,
        }
    put(out / "context.json", {"parent": verify_sidecar(out / "audit.json"), "views": checks})
    print(
        out.name,
        {s: sum(p["pairs"] for p in d["parts"].values()) for s, d in checks.items()},
        flush=True,
    )


if __name__ == "__main__":
    for name in sys.argv[1:]:
        run(folder(name))
