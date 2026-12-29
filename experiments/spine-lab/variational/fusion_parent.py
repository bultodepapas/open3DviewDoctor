"""Prepare synthetic version 15 parents, without scoring a candidate or accessing any study."""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import companion
import compare_cross as parent
import cross
import cross_parent
import margins
import numpy as np
import twin
from benchmark_shell import acquisitions, shape
from companion_trial import scenes as earlier
from compare_gray import HERE
from margin_trial import baseline
from mixed_noise import adaptive
from reverse_check import boundary

from trasluz.core.hashing import sha256_file
from trasluz.mesh import TriangleMesh

DEV = cross_parent.DEV
TEST = tuple(range(9161, 9173))


def inputs(seed):
    yield from earlier(seed, True)
    if seed in DEV + TEST:
        import thin_phantom

        origin = shape(*thin_phantom.label_map(seed))
        truth = boundary(lambda x: thin_phantom.distance(seed, x))
        for key, pairs in thin_phantom.scenarios(seed).items():
            yield thin_phantom, key, truth, origin, pairs


def sources():
    files = ["fusion_parent.py"]
    return {**parent.sources(), **{f: sha256_file(HERE / f) for f in files}}


def fresh(origin, pairs):
    refs, views, fixed, _, _ = baseline(origin, pairs)
    fits, dual = margins.sample(refs, views, fixed)
    step = margins.edit(refs, fits, "shrink", fixed, dual).step
    twelve = TriangleMesh(refs[-1].points + step, origin.triangles)
    refs = (*refs, twelve)
    raw, dual, extra = companion.sample(refs, views, fixed)
    edit = companion.edit(refs, raw, dual, extra, "smooth", fixed)
    margins.verify(refs, edit, edit.step)
    endpoint = TriangleMesh(twelve.points + edit.step, origin.triangles)
    refs = (*refs, endpoint)
    raw, dual, extra = companion.sample(refs, views, fixed)
    test = twin.inspect_sites(refs, views, fixed, raw, dual, extra)
    update = twin.edit(refs, raw, dual, extra, test, "detail", fixed)
    margins.verify(refs, update, update.step)
    refs = (*refs, TriangleMesh(endpoint.points + update.step, origin.triangles))
    raw, dual, extra = companion.sample(refs, views, fixed)
    test = twin.inspect_sites(refs, views, fixed, raw, dual, extra)
    return refs, views, fixed, raw, dual, extra, test


def complete(refs, views, fixed, raw, dual, extra, test):
    prior = twin.edit(refs, raw, dual, extra, test, "detail", fixed)
    info = cross.context(prior, *cross.sample(refs, views, prior, fixed))
    update = cross.edit(refs, prior, info, "relay")
    margins.verify(refs, update, update.step)
    end = TriangleMesh(refs[-1].points + update.step, refs[0].triangles)
    refs = (*refs, end)
    raw, dual, extra = companion.sample(refs, views, fixed)
    test = twin.inspect_sites(refs, views, fixed, raw, dual, extra)
    return refs, views, fixed, raw, dual, extra, test


def records(folder, seed, existing):
    if existing is not None and seed in DEV:
        for _, case, _, *args in cross_parent.load(existing, seed):
            yield case, complete(*args)
    else:
        for _, case, _, origin, pairs in inputs(seed):
            yield case, complete(*fresh(origin, pairs))


def prepare(args):
    folder, seed, existing = args
    code = sources()
    root = folder / str(seed)
    root.mkdir(mode=0o700)
    files = {}
    for case, (refs, _, fixed, raw, dual, extra, test) in records(folder, seed, existing):
        origin = refs[0]
        path = root / (case + ".npz")
        with path.open("xb") as stream:
            np.savez_compressed(
                stream,
                rest=np.stack([m.points for m in refs[1:]]),
                initial=origin.points,
                tri=origin.triangles,
                fixed=fixed,
                raw=raw,
                dual=dual,
                extra=extra,
                test=test,
            )
        files[case] = sha256_file(path)
    if sources() != code:
        raise ValueError("Upstream changed")
    (root / "parent.json").write_text(
        json.dumps({"files": files, "source": code, "seed": seed}, sort_keys=True)
    )
    return seed


def load(folder, seed):
    root = folder / str(seed)
    meta = json.loads((root / "parent.json").read_bytes())
    if meta["source"] != sources() or meta["seed"] != seed:
        raise ValueError("Unmatched synthetic parent")
    for module, case, truth, origin, pairs in inputs(seed):
        path = root / (case + ".npz")
        if sha256_file(path) != meta["files"][case]:
            raise ValueError("Changed synthetic parent")
        with np.load(path, allow_pickle=False) as f:
            if not np.array_equal(f["initial"], origin.points) or not np.array_equal(
                f["tri"], origin.triangles
            ):
                raise ValueError("Changed synthetic geometry")
            refs = (origin, *(TriangleMesh(p, origin.triangles) for p in f["rest"]))
            views = [adaptive(v) for v in acquisitions(pairs)]
            yield (
                module,
                case,
                truth,
                refs,
                views,
                f["fixed"],
                f["raw"],
                f["dual"],
                f["extra"],
                f["test"],
            )


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(mode=0o700)
    existing = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    with ProcessPoolExecutor(max_workers=4) as pool:
        for s in pool.map(prepare, [(folder, k, existing) for k in DEV + TEST]):
            print("Prepared", s, flush=True)
