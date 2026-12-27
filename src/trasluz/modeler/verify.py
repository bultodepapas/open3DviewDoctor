"""Judge a candidate: python -m trasluz.modeler.verify RUN_DIR CANDIDATE_DIR

Prints one JSON verdict: per structure and part what it counts as, why, and the numbers behind it.
Exit code 0: every part may be shown. 1: at least one part was rejected. 2: the candidate or the
run cannot be read. Nothing is changed on disk; ``trasluz.modeler.merge`` writes the result.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from trasluz.core.hashing import HashMismatch
from trasluz.mesh import TriangleMesh

from . import rules
from .measures import (
    bridge_numbers,
    completion_numbers,
    edge_agreement,
    ghost_numbers,
    surface_numbers,
)
from .records import (
    MAIN,
    CandidateManifest,
    HeldOut,
    PartVerdict,
    Role,
    Step,
    Verdict,
    read_mesh,
)
from .rundir import RunFolder

#: How much weaker the image's edge may be at the candidate than at the measured surface before
#: the state asks for care. A choice.
EDGE_LOSS = 0.05


def judge_mesh(
    run: RunFolder,
    key: str,
    part: str,
    role: Role,
    mesh: TriangleMesh,
    *,
    images: bool = True,
    history: Sequence[Step] = (),
    held_out: HeldOut | None = None,
) -> PartVerdict:
    """Measure one mesh and apply the rules. ``history``: the steps that made it."""
    verdict = _judge(run, key, part, role, mesh, images)
    return rules.with_reference(verdict, [s.script for s in history], held_out)


def _judge(
    run: RunFolder, key: str, part: str, role: Role, mesh: TriangleMesh, images: bool
) -> PartVerdict:
    said, evidence = run.said(key), run.evidence(key)
    if (part == MAIN) != (role in ("surface", "estimate")):
        raise ValueError("the part 'main' is the structure itself; a bridge or ghost is another part")
    if role == "bridge":
        numbers = bridge_numbers(mesh, evidence)
        return rules.judge(key, part, role, numbers, tier=said.tier, state=said.state)
    if role in ("ghost", "completion"):
        numbers = (ghost_numbers if role == "ghost" else completion_numbers)(mesh, evidence)
        return rules.judge(key, part, role, numbers, tier=said.tier, state=said.state)
    measured, own = run.measured(key), run.numbers(key)
    same = np.array_equal(mesh.triangles, measured.triangles) and np.allclose(
        mesh.points, measured.points, atol=1e-6
    )
    numbers = dict(own) if same else surface_numbers(
        mesh, evidence, measured, run.model_resolution_mm
    )
    if not same and numbers.get("own_share", 1.0) < 0.5:
        numbers["other_share"] = max(numbers["other_share"], run.on_another(mesh, key))
    if not same:
        numbers |= rules.against(numbers, own)
    cautions = []
    image = run_image(run) if images and not same else None
    if image is not None:
        ours = edge_agreement(measured, image, evidence.pixel_mm)
        theirs = edge_agreement(mesh, image, evidence.pixel_mm)
        if ours is not None and theirs is not None:
            numbers |= {"image_edge": theirs, "image_edge_measured": ours}
            if theirs < ours - EDGE_LOSS:
                cautions.append("weaker_image_edge")
    if same and role == "surface":
        # The pipeline's own surface was judged by the pipeline's gates.
        return PartVerdict(
            key=key,
            part=part,
            role=role,
            decision="measured",
            tier=said.tier,
            state=said.state,
            unchanged=True,
            numbers=numbers,
        )
    return rules.judge(
        key,
        part,
        role,
        numbers,
        tier=said.tier,
        state=said.state,
        measured=own,
        cautions=cautions,
    )


def run_image(run: RunFolder):
    if not hasattr(run, "_image"):
        run._image = run.image()
    return run._image


def verify(run: RunFolder, candidate: str | Path) -> Verdict:
    """Judge every part of a candidate folder. Its content is treated as untrusted data."""
    folder = Path(candidate)
    manifest = CandidateManifest.load(folder)
    if manifest.model_sha256 not in (None, run.model_sha256):
        raise HashMismatch("the candidate was made from another model")
    seen, known, parts = set(), set(run.shown()), []
    for p in manifest.parts:
        if p.key not in known:
            raise ValueError("the candidate names a structure that the model does not show")
        if (p.key, p.part) in seen:
            raise ValueError("the candidate names a part twice")
        seen.add((p.key, p.part))
        mesh = read_mesh(folder / p.file, p.sha256)
        parts.append(
            judge_mesh(run, p.key, p.part, p.role, mesh, history=p.history, held_out=p.held_out)
        )
    return Verdict(
        rules_version=rules.VERSION,
        labels_sha256=run.labels_sha256,
        model_sha256=run.model_sha256,
        parts=parts,
        limits=rules.limits(),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m trasluz.modeler.verify", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("candidate_dir", type=Path)
    args = parser.parse_args(argv)
    try:
        verdict = verify(RunFolder(args.run_dir), args.candidate_dir)
    except (OSError, ValueError, HashMismatch) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(verdict.model_dump_json(indent=2))
    return 1 if any(p.decision == "rejected" for p in verdict.parts) else 0


if __name__ == "__main__":
    raise SystemExit(main())
