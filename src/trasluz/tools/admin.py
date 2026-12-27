"""The operator's commands. Not for an agent: they show folders and grant approvals.

python -m trasluz.tools.admin init DIR --data-level L1
python -m trasluz.tools.admin add DIR SOURCE --data-class public
python -m trasluz.tools.admin studies DIR
python -m trasluz.tools.admin alias DIR SOURCE ALIAS
python -m trasluz.tools.admin pending DIR
python -m trasluz.tools.admin show DIR APPROVAL_ID
python -m trasluz.tools.admin approve DIR APPROVAL_ID
python -m trasluz.tools.admin jobs DIR
python -m trasluz.tools.admin demo DIR
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path

from trasluz.phantoms import chiral_block
from trasluz.phantoms.generate import Item, Phantom, render
from trasluz.phantoms.grids import make_grid
from trasluz.phantoms.shapes import Box

from .pictures import RENDER_RECORD, VALIDATOR
from .policy import Policy
from .workspace import (
    CONFIG,
    FileApprovals,
    StudyEntry,
    TextApprovals,
    Workspace,
    WorkspaceConfig,
)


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


DEMO_APPROVED = (
    "build_model",
    "explain_request",
    "render_view",
    "render_context",
    "render_look",
    "render_turntable",
)


def demo(root: Path, *, preapproved: bool = True) -> None:
    """Two synthetic studies: one that completes and one that gate 2 stops."""
    if (root / CONFIG).exists():
        raise FileExistsError(f"{root / CONFIG} exists already")
    policy = Policy(
        data_level="L1",
        data_classes=("synthetic",),
        preapproved=DEMO_APPROVED if preapproved else (),
    )
    entries = [add_phantom(root, "a", chiral_block()), add_phantom(root, "b", swapped_trunk())]
    for entry, alias in zip(entries, ("demo-a", "demo-b"), strict=True):
        entry.alias = alias
    save_config(root, WorkspaceConfig(policy=policy, studies=entries))


ALIAS_NOTE = "The agent and its provider see this alias. Use no name, date or place."


def check_alias(alias: str, source: Path) -> None:
    """Refuse an alias taken from the study's folder or file name, which often names a person."""
    named = set(re.findall(r"[a-z]{3,}", source.name.casefold()))
    if shared := sorted(named & set(re.findall(r"[a-z]{3,}", alias))):
        raise ValueError(f"the alias repeats the study's file name ({', '.join(shared)})")


def _init(args: argparse.Namespace) -> None:
    if (args.dir / CONFIG).exists():
        raise FileExistsError(f"{args.dir / CONFIG} exists already")
    save_config(args.dir, WorkspaceConfig(policy=Policy(data_level=args.data_level)))
    print(f"wrote {args.dir / CONFIG}")


def _written(root: Path, path: Path) -> str:
    """Relative inside the workspace, so that the workspace can be moved as a whole."""
    root, path = root.resolve(), path.resolve()
    return str(path.relative_to(root) if path.is_relative_to(root) else path)


def _add(args: argparse.Namespace) -> None:
    if (args.labels is None) != (args.table is None):
        raise ValueError("--labels and --table go together")
    if not args.source.exists():
        raise FileNotFoundError(f"{args.source} does not exist")
    config = Workspace(args.dir).config
    if args.alias:
        check_alias(args.alias, args.source)
        print(ALIAS_NOTE)
    config.studies.append(
        StudyEntry(
            source=_written(args.dir, args.source),
            data_class=args.data_class,
            labels=_written(args.dir, args.labels) if args.labels else None,
            table=_written(args.dir, args.table) if args.table else None,
            alias=args.alias,
        )
    )
    save_config(args.dir, config)
    if args.data_class not in config.policy.data_classes:
        print(f"added, but the policy does not offer {args.data_class} studies to an agent")


def _studies(args: argparse.Namespace) -> None:
    workspace = Workspace(args.dir)
    for e in workspace.config.studies:
        offered = e in workspace.studies().values()
        place = f"Study {list(workspace.studies().values()).index(e) + 1}" if offered else "hidden"
        print(f"{place:10} {e.data_class:10} {e.alias or '-':20} {e.source}")


def _alias(args: argparse.Namespace) -> None:
    workspace = Workspace(args.dir)
    wanted = {str(args.source.resolve()), str(workspace.path(str(args.source)))}
    entry = next(
        (e for e in workspace.config.studies if str(workspace.path(e.source)) in wanted), None
    )
    if entry is None:
        raise ValueError("this workspace has no study with that source; see 'studies'")
    check_alias(args.alias, workspace.path(entry.source))
    changed = StudyEntry.model_validate({**entry.model_dump(), "alias": args.alias})
    workspace.config.studies[workspace.config.studies.index(entry)] = changed
    save_config(args.dir, workspace.config)
    print(ALIAS_NOTE)


def _pending(args: argparse.Namespace) -> None:
    workspace = Workspace(args.dir)
    for r in FileApprovals(workspace).pending():
        print(f"{r['approval_id']}  {r['time']}  {r['caller']}  {r['tool']}  {r['subject']}")
        print(f"              {json.dumps(r['arguments'], ensure_ascii=False)}")
        if r.get("earlier_stop"):
            print(f"              LOOKS PAST AN EARLIER STOP: {r['earlier_stop']}")
    for r in TextApprovals(workspace).waiting():
        t = r["text"]
        print(
            f"{r['approval_id']}  {r['time']}  text for a {t['audience']}, {t['language']}, "
            f"by {t['source']}: read it with 'show'"
        )


def _show(args: argparse.Namespace) -> None:
    """The whole text, as it would be shown."""
    found = [
        r
        for r in TextApprovals(Workspace(args.dir)).records()
        if r["approval_id"] == args.approval_id
    ]
    if not found:
        raise ValueError("there is no text with this approval id")
    text = found[0]["text"]
    shared = text["shared"]
    parts = [text["summary"], text["limits"], *(x["text"] for x in text["structures"])]
    parts += [shared[k] for k in ("not_assessed", "notice", "kind_note", "ai_label") if k in shared]
    print("\n".join(parts))


def _approve(args: argparse.Namespace) -> None:
    workspace = Workspace(args.dir)
    texts = TextApprovals(workspace)
    if any(r["approval_id"] == args.approval_id for r in texts.waiting()):
        texts.grant(args.approval_id)
        print("approved this text")
        return
    FileApprovals(workspace).grant(args.approval_id)
    print("approved for one call")


def _jobs(args: argparse.Namespace) -> None:
    """The orders for pictures that the renderer has not finished, as commands to run."""
    for path in sorted((Workspace(args.dir).private / "runs").glob("*/jobs/*/job.json")):
        if (path.parent / "renders" / RENDER_RECORD).is_file():
            continue
        template = json.loads(path.read_text(encoding="utf-8"))["template"]
        script = VALIDATOR.parent / "templates" / f"{template}.py"
        print(
            "blender -b --offline-mode --factory-startup --disable-autoexec "
            f"--python-exit-code 1 -P {shlex.quote(str(script))} -- {shlex.quote(str(path))}"
        )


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
    p.add_argument("--alias", help="a neutral name for the agent to use")
    command("studies", _studies, "list the studies with their folders and aliases")
    p = command("alias", _alias, "give a study a neutral name")
    p.add_argument("source", type=Path)
    p.add_argument("alias")
    command("pending", _pending, "list calls and texts that wait for approval")
    p = command("show", _show, "print a text that waits for approval")
    p.add_argument("approval_id")
    p = command("approve", _approve, "approve one call or one text")
    p.add_argument("approval_id")
    command("jobs", _jobs, "print the command for each order that is not rendered")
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
