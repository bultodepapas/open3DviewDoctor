"""Copy the minimum needed from a completed, fused MR run, never modify that run."""

import argparse
import json
import re
import shutil
from pathlib import Path

from trasluz.core.hashing import sha256_file
from trasluz.ingest.records import StudyRecord
from trasluz.segment.spine import CLASSES


def stage(source, destination):
    source = source.resolve()
    destination = destination.resolve()
    if destination.is_relative_to(source):
        raise ValueError("Choose a new destination outside the source run")
    if not destination.is_relative_to(Path("data/spine-lab").resolve()):
        raise ValueError("Stage under the ignored data/spine-lab directory")
    idx = json.loads((source / "run.json").read_text())["stack_id"]
    record = StudyRecord.load(source / "ingest/study.json")
    series, primary = record.stack(idx)
    if not (series.modality == "MR" and primary.usable and primary.orientation == "sagittal"):
        raise ValueError("This experiment takes a sagittal MR spine run")
    copies = {}

    def offer(src, dst, digest=None):
        if not src.resolve().is_relative_to(source) or not src.is_file():
            raise ValueError("Missing or untrusted run artifact")
        if digest and sha256_file(src) != digest:
            raise ValueError("Run artifact hash mismatch")
        copies[dst] = src

    def volume(stack, name):
        if not stack.volume_file or not stack.volume_sha256:
            raise ValueError("Expected a named volume with checksum")
        offer(source / "ingest" / stack.volume_file, name + ".nii.gz", stack.volume_sha256)

    volume(primary, "source")
    offer(source / "segment/spine-1mm.nii.gz", "native.nii.gz")
    for s, stack in record.stacks():
        if (
            s.study_index != series.study_index
            or s.modality != "MR"
            or not stack.usable
            or not re.fullmatch(r"s\d+-\d+", stack.stack_id)
            or s.localizer
            or stack == primary
        ):
            continue
        plane = stack.orientation
        if plane == "coronal":
            label = source / "fuse" / stack.stack_id / "spine-1mm.nii.gz"
            if label.is_file() and "other.nii.gz" not in copies:
                offer(label, "other.nii.gz")
                volume(stack, "cross")
        if plane == "sagittal" and s.sequence in ("T1", "STIR"):
            name = s.sequence.lower()
            if name + ".nii.gz" not in copies:
                volume(stack, name)
        if plane == "axial" and s.sequence in ("T1", "T2"):
            prefix = "fit" if s.sequence == "T1" else "ax"
            volume(stack, prefix + str(1 + sum(k.startswith(prefix) for k in copies)))
    for required in ("other.nii.gz", "t1.nii.gz"):
        if required not in copies:
            raise ValueError("Need a coronal companion segmentation and sagittal T1 for selection")
    manifest = source / "mesh/meshes.json"
    offer(manifest, "mesh/meshes.json")
    known = set(CLASSES.values()) | {"intervertebral_disc_L6_S1"}
    for item in json.loads(manifest.read_text())["meshes"]:
        key = item["structure"]["key"]
        if key in known:
            offer(
                source / "mesh" / item["display_file"],
                "mesh/display/" + key + ".vtp",
                item["display_sha256"],
            )
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    for relative, path in copies.items():
        target = destination / relative
        target.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
        shutil.copyfile(path, target)
    print("Staged verified volumes and spine surfaces. No source files changed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    stage(args.source, args.destination)
