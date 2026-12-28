"""Freeze a local comparison pack, check it or score a new checked Blender run."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from decide_gold import EVIDENCE, decisions_for, frozen
from panel import VIEWS
from propose import OPTIONS
from publish import past
from reference import CORE, DISCS, FIT, TEST, document, original_files, put, sealed

# isort: split
from benchmark import compare

from trasluz.core.hashing import sidecar_path, write_sidecar


def candidate(folder, parent):
    """Read a checked run, requiring its actual GLB and reopened scene in the same directory."""
    if (folder / "release.json").exists():
        info = check(folder)
        if info["source"] != parent:
            raise ValueError("Different reference lineage")
        return folder / "gold.glb", info["volume"]
    if (folder / "manifest.json").exists() and not (folder / "checked.json").exists():
        manifest = document(folder / "manifest.json")
        if manifest["edition"] != "V14" or sealed(folder / "manifest.json") != parent:
            raise ValueError("Require the original V14 parent")
        for name in ("anatomia.glb", "registration.json"):
            if sealed(folder / name) != manifest["files"][name]:
                raise ValueError("Changed parent")
        return folder / "anatomia.glb", document(folder / "registration.json")["stacks"]["source"][
            "hash"
        ]
    path = folder / "checked.json"
    item = document(path)
    if item["blender_reopened"] is not True or item["checks"]["passed"] is not True:
        raise ValueError("Require checked geometry and a reopened Blender scene")
    if "stage" in item:
        stage = item["stage"]
        if stage not in (".", "first", "second") or (stage != "." and folder.name != stage):
            raise ValueError("Invalid stage")
        root = folder if stage == "." else folder.parent
        edition = document(root / "edition.json")
        if edition["reference"] != parent or edition["files"][
            str(Path(stage) / path.name)
        ] != sealed(path):
            raise ValueError("Different source or stage")
        digest = edition["source"]
        inputs = item["files"]
    else:
        inputs = item["inputs"]
        digest = item["source"]
    for name in ("model.glb", "scene.blend"):
        if inputs[name] != sealed(folder / name):
            raise ValueError("Checked artefact changed")
    return folder / "model.glb", digest


def deliverables(out):
    """Bind all evidence and display files, excluding scratch files and operational logs."""
    edition = document(out / "gold.json").get("edition")
    if edition == "GOLD 03":
        from edition3 import files

        return files(out)
    if edition == "GOLD 02":
        from edition2 import files

        return files(out)
    names = original_files(out) | {
        "parent.json",
        "gold.json",
        "gold.npz",
        "gold.blend",
        "gold.png",
        "gold.glb",
        "gold-reopened.json",
        "gold-export.json",
        "interfaces.json",
        "comparison.json",
        "test-check.json",
        "browser-data.json",
        "index.html",
        "README.md",
    }
    for k in OPTIONS[1:]:
        names.update([k + ".npz", k + "-audit.json"])
    for k in VIEWS:
        folder = out / k
        for source, field in (("sheet.json", "files"), ("result.json", "inputs")):
            for n in document(folder / source)[field]:
                if Path(n).name != n:
                    raise ValueError("Invalid panel path")
                names.add(k + "/" + n)
    names.update(EVIDENCE)
    return {n: sealed(out / n) for n in sorted(names)}


def check(out):
    release = document(out / "release.json")
    if release["files"] != deliverables(out):
        raise ValueError("Reference pack changed")
    info = frozen(out)
    if release["source"] != info["volume"] or release["parent"] != info["source"]:
        raise ValueError("Different source")
    return info


def seal(out, base, v15, v16):
    info = frozen(out)
    guide = document(out / "guide.json")
    scene = document(out / "gold-reopened.json")
    export = document(out / "gold-export.json")
    test = document(out / "test-check.json")
    parts = len(guide["parts"])
    displays = {f"{v}-{c}": parts if c else len(CORE) for v in (0, 1) for c in (0, 1)}
    if (
        info["source"] != sealed(base / "manifest.json")
        or info["volume"] != document(out / "registration.json")["stacks"]["source"]["hash"]
        or scene["source"] != info["source"]
        or scene["hash"] != sealed(out / "gold.blend")
        or scene["parts"] != parts
        or scene["visibility"] != {"passed": True, "states": displays}
        or scene["planes"] != len(guide["cards"])
        or any(Path(k).name != k or sealed(out / k) != v for k, v in scene["inputs"].items())
        or export["glb"] != sealed(out / "gold.glb")
        or export["scene"] != scene["hash"]
        or export["gold"] != sealed(out / "gold.json")
        or export["source"] != info["volume"]
        or export["errors_mm"].keys() != guide["parts"].keys()
        or document(out / "interfaces.json")["gold"] != export["gold"]
        or tuple(info["fit"]) != FIT
        or tuple(info["audit"]) != TEST
        or set(test) != set(TEST)
        or decisions_for(out) != document(out / "decisions.json")
        or document(out / "disc-keys.json") != list(DISCS)
    ):
        raise ValueError("Inconsistent frozen package")
    metrics = document(out / "comparison.json")
    candidates = {}
    for code, f, source in past(base, v15, v16):
        row = metrics[code]
        if (
            row["candidate_sha256"] != sealed(f)
            or row["reference_sha256"] != export["glb"]
            or row["keys_sha256"] != sealed(out / "disc-keys.json")
            or row["source_sha256"] != source
            or source != info["volume"]
            or row["missing"]
            or tuple(row["parts"]) != DISCS
            or not row["aggregate"]
        ):
            raise ValueError("Inconsistent comparison")
        candidates[code] = row["candidate_sha256"]
    page = document(out / "browser-data.json")
    if (
        candidates.keys() != metrics.keys()
        or page["metrics"] != metrics
        or len(page["cards"]) != scene["planes"]
        or page["ref"].keys() != guide["parts"].keys()
        or page["others"].keys() != candidates.keys()
        or page["verdicts"] != document(out / "decisions.json")
    ):
        raise ValueError("Viewer inventory differs")
    if not (out / "README.md.sha256").exists():
        write_sidecar(out / "README.md")
    put(
        out / "release.json",
        {
            "source": info["volume"],
            "parent": info["source"],
            "candidates": candidates,
            "files": deliverables(out),
        },
    )


def score(out, info, folder, scope):
    path, digest = candidate(folder, info["source"])
    if scope == "discs":
        return compare(out / "gold.glb", path, out / "disc-keys.json", info["volume"], digest)
    if scope not in ("spine", "all"):
        raise ValueError("Unknown comparison scope")
    keys = list(CORE) + (info["context"] if scope == "all" else [])
    with TemporaryDirectory() as temporary:
        selection = Path(temporary) / "keys.json"
        put(selection, keys)
        result = compare(out / "gold.glb", path, selection, info["volume"], digest)
    result["scope"] = scope
    result["requested_keys"] = keys
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--seal", type=Path, nargs=3, metavar=("BASE", "V15", "V16"))
    action.add_argument("--verify", action="store_true")
    action.add_argument("--compare", type=Path)
    parser.add_argument("--save", type=Path)
    parser.add_argument("--scope", choices=("discs", "spine", "all"))
    args = parser.parse_args()
    if bool(args.save) != bool(args.compare) or (args.scope and not args.compare):
        parser.error("Use --save only with --compare and choose a new report path")
    out = args.out
    if args.seal:
        seal(out, *args.seal)
    info = check(out)
    print("Verified release", sealed(out / "release.json"))
    if args.compare:
        if (
            args.save.suffix != ".json"
            or sidecar_path(args.save).exists()
            or sidecar_path(args.save).is_symlink()
        ):
            raise ValueError("Choose a fresh JSON report path")
        result = score(out, info, args.compare, args.scope or "discs")
        put(args.save, result)
        print(json.dumps({"matched": result["matched"], "aggregate": result["aggregate"]}))


if __name__ == "__main__":
    os.umask(0o077)
    main()
