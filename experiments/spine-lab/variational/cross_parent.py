"""Prepare synthetic version 14 parents, without scoring a candidate or accessing any study."""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import companion
import compare_twin as parent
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

DEV = tuple(range(7831, 7835))
TEST = tuple(range(8131, 8143))


def inputs(seed):
    yield from earlier(seed, True)
    if seed in DEV + TEST:
        import thin_phantom

        origin = shape(*thin_phantom.label_map(seed))
        truth = boundary(lambda x: thin_phantom.distance(seed, x))
        for key, pairs in thin_phantom.scenarios(seed).items():
            yield thin_phantom, key, truth, origin, pairs


def sources():
    files = ["cross_parent.py"]
    return {**parent.sources(), **{f: sha256_file(HERE / f) for f in files}}


def prepare(args):
    folder, seed = args
    code = sources()
    root = folder / str(seed)
    root.mkdir(mode=0o700)
    files = {}
    for _, case, _, origin, pairs in inputs(seed):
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
    with ProcessPoolExecutor(max_workers=4) as pool:
        for s in pool.map(prepare, [(folder, k) for k in DEV + TEST]):
            print("Prepared", s, flush=True)
