"""The operator's commands. Not for an agent: they show folders and grant approvals.

python -m trasluz.tools.admin init DIR --data-level L1
python -m trasluz.tools.admin add DIR SOURCE --data-class public
python -m trasluz.tools.admin pending DIR
python -m trasluz.tools.admin approve DIR APPROVAL_ID
python -m trasluz.tools.admin demo DIR
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from trasluz.phantoms import chiral_block
from trasluz.phantoms.generate import Item, Phantom, render
from trasluz.phantoms.grids import make_grid
from trasluz.phantoms.shapes import Box

from .policy import Policy
from .workspace import CONFIG, FileApprovals, StudyEntry, Workspace, WorkspaceConfig


def save_config(root: Path, config: WorkspaceConfig) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / CONFIG).write_text(config.model_dump_json(indent=2) + "\n", encoding="utf-8")


def swapped_trunk() -> Phantom:
    """Boxes named after organs, on the wrong sides of the patient. Gate 2 must stop it.

    +x is the patient's left, +z the head. The liver box lies on the left and the spleen box on
    the right; sizes are round numbers and stand for no real anatomy.
    """
    items = [
        Item("liver", Box((60.0, -10.0, 60.0), (80.0, 60.0, 60.0)), 100.0),
        Item("spleen", Box((-80.0, 30.0, 60.0), (30.0, 40.0, 50.0)), 150.0),
        Item("kidney_left", Box((-50.0, 40.0, -10.0), (30.0, 30.0, 50.0)), 200.0, side="left"),
        Item("kidney_right", Box((50.0, 40.0, -10.0), (30.0, 30.0, 50.0)), 200.0, side="right"),
    ]
    shape = (111, 61, 67)
    return render(
        "swapped_trunk", items, shape, make_grid(shape, (2.0, 2.0, 2.5), centre=(0, 5, 25))
    )


def add_phantom(root: Path, name: str, phantom: Phantom) -> StudyEntry:
    """Only the image goes into the study folder; the labels stand in for a model beside it."""
    made, source = root / "phantoms" / name, root / "studies" / name
    phantom.save(made)
    source.mkdir(parents=True)
    (made / "image.nii.gz").rename(source / "image.nii.gz")
    return StudyEntry(
        source=f"studies/{name}",
        data_class="synthetic",
        labels=f"phantoms/{name}/labels.nii.gz",
        table=f"phantoms/{name}/structures.json",
    )


def demo(root: Path, *, preapproved: bool = True) -> None:
    """Two synthetic studies: one that completes and one that gate 2 stops."""
    if (root / CONFIG).exists():
        raise FileExistsError(f"{root / CONFIG} exists already")
    policy = Policy(
        data_level="L1",
        data_classes=("synthetic",),
        preapproved=("build_model", "explain_request") if preapproved else (),
    )
    entries = [add_phantom(root, "a", chiral_block()), add_phantom(root, "b", swapped_trunk())]
    save_config(root, WorkspaceConfig(policy=policy, studies=entries))


def _init(args: argparse.Namespace) -> None:
    if (args.dir / CONFIG).exists():
        raise FileExistsError(f"{args.dir / CONFIG} exists already")
    save_config(args.dir, WorkspaceConfig(policy=Policy(data_level=args.data_level)))
    print(f"wrote {args.dir / CONFIG}")


def _add(args: argparse.Namespace) -> None:
    if (args.labels is None) != (args.table is None):
        raise ValueError("--labels and --table go together")
    if not args.source.exists():
        raise FileNotFoundError(f"{args.source} does not exist")
    config = Workspace(args.dir).config
    config.studies.append(
        StudyEntry(
            source=str(args.source.resolve()),
            data_class=args.data_class,
            labels=str(args.labels.resolve()) if args.labels else None,
            table=str(args.table.resolve()) if args.table else None,
        )
    )
    save_config(args.dir, config)
    if args.data_class not in config.policy.data_classes:
        print(f"added, but the policy does not offer {args.data_class} studies to an agent")


def _pending(args: argparse.Namespace) -> None:
    for r in FileApprovals(Workspace(args.dir)).pending():
        print(f"{r['approval_id']}  {r['time']}  {r['caller']}  {r['tool']}  {r['subject']}")
        print(f"              {json.dumps(r['arguments'], ensure_ascii=False)}")


def _approve(args: argparse.Namespace) -> None:
    FileApprovals(Workspace(args.dir)).grant(args.approval_id)
    print("approved for one call")


def _demo(args: argparse.Namespace) -> None:
    demo(args.dir, preapproved=not args.ask)
    print(f"wrote two synthetic studies and {args.dir / CONFIG}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m trasluz.tools.admin",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(required=True)

    def command(name: str, func, text: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=text)
        p.add_argument("dir", type=Path)
        p.set_defaults(func=func)
        return p

    p = command("init", _init, "make an empty workspace")
    p.add_argument("--data-level", choices=("L0", "L1"), default="L0")
    p = command("add", _add, "add a study")
    p.add_argument("source", type=Path)
    p.add_argument("--data-class", choices=("synthetic", "public", "personal"), default="personal")
    p.add_argument("--labels", type=Path)
    p.add_argument("--table", type=Path)
    command("pending", _pending, "list calls that wait for approval")
    p = command("approve", _approve, "approve one call")
    p.add_argument("approval_id")
    p = command("demo", _demo, "make a workspace with two synthetic studies")
    p.add_argument("--ask", action="store_true", help="give no standing approval")
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
