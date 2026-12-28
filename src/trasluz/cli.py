"""Command line. Exit codes: 0 complete, 2 stopped by a hard gate, 3 refused, 1 error."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
from pathlib import Path


def _run(args: argparse.Namespace) -> int:
    from .core.recipe import STANDARD, Recipe
    from .run import run_study

    # A stop request ends the run the way Ctrl+C does: the stages then end their child
    # processes and remove their temporary copies of the images.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))

    reconstruction = STANDARD
    if args.recipe:
        try:
            reconstruction = Recipe.model_validate_json(
                Path(args.recipe).read_bytes()
            ).reconstruction
        except (OSError, ValueError):
            print("Cannot read a valid trasluz.recipe/1 file.", file=sys.stderr)
            return 1
    result = run_study(
        args.source,
        args.out,
        task=args.task,
        reconstruction=reconstruction,
        labels_path=args.labels,
        table_path=args.table,
        stack_id=args.stack,
        second_reader=not args.no_second_reader,
        allow_preview=not args.no_preview,
    )
    print(
        json.dumps(
            {
                "status": result.status,
                "reason": result.reason,
                "stack": result.stack_id,
                "structures_by_state": result.states,
                "report": str(result.report_path) if result.report_path else None,
                "model": str(result.glb_path) if result.glb_path else None,
                "seconds": result.seconds,
                "run_id": result.making.run_id,
                "recipe_sha256": result.making.recipe_sha256,
            },
            indent=2,
        )
    )
    return result.exit_code


def _compare(args: argparse.Namespace) -> int:
    from .compare import NotComparable, as_table, compare_runs

    if args.run_b is None and args.agent_versions is None:
        print("refused: give a second run, or --agent-versions N M", file=sys.stderr)
        return 3
    try:
        found = compare_runs(
            args.run_a,
            args.run_b or args.run_a,
            other_study=args.other_study,
            agent_versions=args.agent_versions and tuple(args.agent_versions),
        )
    except NotComparable as reason:
        print(f"refused: {reason}", file=sys.stderr)
        return 3
    if args.out:
        found.save(args.out)
    print(as_table(found))
    return 0


def _ingest(args: argparse.Namespace) -> int:
    from .ingest import IngestError, ingest_study
    from .triage import TriageRecord, triage

    try:
        study = ingest_study(args.source, args.out, second_reader=not args.no_second_reader)
    except IngestError as error:
        # A refusal with a reason, not a crash. Its text holds no header value and no file name.
        Path(args.out).mkdir(parents=True, exist_ok=True)
        TriageRecord(reason=str(error)).save(Path(args.out) / "triage.json")
        print(f"refused: {error}")
        return 3
    choice = triage(study)
    (Path(args.out) / "triage.json").write_text(
        choice.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    for series in study.series:
        for stack in series.stacks:
            print(
                f"{stack.stack_id:8} {series.modality:3} {series.sequence or '-':6} {stack.orientation or '-':9} "
                f"{stack.n_slices:4} slices  {'usable' if stack.usable else 'NOT usable'}"
            )
    print(
        f"primary: {choice.primary}  best tier: {choice.best_possible_tier.value if choice.best_possible_tier else '-'}"
    )
    print(choice.reason)
    return 0 if choice.primary else 3


def _phantom(args: argparse.Namespace) -> int:
    from . import phantoms

    maker = getattr(phantoms, args.name, None)
    if maker is None or args.name.startswith("_"):
        print(f"unknown phantom {args.name!r}", file=sys.stderr)
        return 1
    maker(spacing=tuple(args.spacing)).save(args.out)
    print(f"wrote {args.out}/image.nii.gz, labels.nii.gz, structures.json, truth.json")
    return 0


def _explain_prepare(args: argparse.Namespace) -> int:
    from .explain import prepare_exchange

    path = prepare_exchange(
        args.report, args.exchange, languages=("en", "es"), audience=args.audience
    )
    print(f"request written to {path}. Whoever plays the provider reads INSTRUCTIONS.md there.")
    return 0


def _explain_finish(args: argparse.Namespace) -> int:
    from .explain import finish_exchange

    result = finish_exchange(args.report, args.exchange)
    result.save(Path(args.exchange) / "explanation.json")
    print(f"writer: {result.provider} ({result.model}); fallback to templates: {result.fallback}")
    for violation in result.violations:
        print(f"  rejected: {violation}")
    return 0


def _serve(args: argparse.Namespace) -> int:
    from trasluz.serve import serve

    serve(args.run_dir, host=args.host, port=args.port)
    return 0


def _app(args: argparse.Namespace) -> int:
    from getpass import getpass

    from trasluz.app import run_app, set_password

    try:
        if args.set_password:
            set_password(args.data, getpass("new password (10 characters or more): "))
            return 0
        run_app(
            args.data,
            host=args.host,
            port=args.port,
            allowed_hosts=args.allow_host,
            behind_https=args.behind_https,
        )
    except (OSError, RuntimeError, ValueError) as error:
        print(f"the application did not start: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


def _chatgpt_signin(args: argparse.Namespace) -> int:
    from trasluz.agent.chatgpt_signin import run

    return run(args.send_to, args.out, args.new_account)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="trasluz",
        description="3D models from an imaging study, each structure with its measured fidelity. Research and educational use; not a medical device.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="study to verified model and fidelity report")
    run.add_argument("source", help="folder, ZIP or NIfTI file")
    run.add_argument("out", help="output folder")
    run.add_argument("--recipe", help="portable JSON modelling recipe, reconstruction passes only")
    run.add_argument("--task", help="segmentation task (default: by modality)")
    run.add_argument("--labels", help="a label map made elsewhere, on the grid of the chosen stack")
    run.add_argument("--table", help="the structure table of --labels")
    run.add_argument("--stack", help="build from this stack instead of the triage choice")
    run.add_argument("--no-second-reader", action="store_true")
    run.add_argument(
        "--no-preview", action="store_true", help="never fall back to the low-resolution model"
    )
    run.set_defaults(func=_run)

    compare = sub.add_parser(
        "compare", help="two runs of the same images: how they were made and what differs"
    )
    compare.add_argument("run_a", type=Path, help="a folder that `run` wrote")
    compare.add_argument(
        "run_b", type=Path, nargs="?", help="another one; without it, two versions of the first"
    )
    compare.add_argument(
        "--agent-versions",
        type=int,
        nargs=2,
        metavar=("N", "M"),
        help="take the agent's version N of the first and M of the second, see agent-versions/",
    )
    compare.add_argument("--out", type=Path, help="write the whole comparison to this JSON file")
    compare.add_argument(
        "--other-study", action="store_true", help="compare even if the images are not the same"
    )
    compare.set_defaults(func=_compare)

    ingest = sub.add_parser("ingest", help="read a study, check its geometry, list its stacks")
    ingest.add_argument("source")
    ingest.add_argument("out")
    ingest.add_argument("--no-second-reader", action="store_true")
    ingest.set_defaults(func=_ingest)

    phantom = sub.add_parser("phantom", help="write a test phantom with known geometry")
    phantom.add_argument(
        "name", help="sphere, cube, thin_plates, tubes, nested_shells or chiral_block"
    )
    phantom.add_argument("out")
    phantom.add_argument("--spacing", type=float, nargs=3, default=(1.0, 1.0, 1.0), metavar="MM")
    phantom.set_defaults(func=_phantom)

    prepare = sub.add_parser("explain-prepare", help="write a request for a text provider")
    prepare.add_argument("report")
    prepare.add_argument("exchange")
    prepare.add_argument("--audience", choices=("patient", "clinician"), default="patient")
    prepare.set_defaults(func=_explain_prepare)

    finish = sub.add_parser(
        "explain-finish", help="check a provider's answer and keep it or fall back"
    )
    finish.add_argument("report")
    finish.add_argument("exchange")
    finish.set_defaults(func=_explain_finish)

    view = sub.add_parser("serve", help="open the viewer on a finished run folder, on this machine")
    view.add_argument("run_dir", type=Path, help="the folder that `run` wrote")
    view.add_argument("--host", default="127.0.0.1", help="address to listen on; there is no login")
    view.add_argument("--port", type=int, default=8000, help="0 picks a free port")
    view.set_defaults(func=_serve)

    app = sub.add_parser("app", help="the whole product as one web page: upload, model, chat")
    app.add_argument("--data", type=Path, required=True, help="where studies and settings are kept")
    app.add_argument("--host", default="127.0.0.1", help="address to listen on")
    app.add_argument("--port", type=int, default=8080, help="0 picks a free port")
    app.add_argument(
        "--allow-host", action="append", default=[], metavar="NAME", help="a name it is reached by"
    )
    app.add_argument(
        "--behind-https", action="store_true", help="a reverse proxy adds TLS: secure cookies only"
    )
    app.add_argument("--set-password", action="store_true", help="choose a new password and end")
    app.set_defaults(func=_app)

    signin = sub.add_parser(
        "chatgpt-signin",
        help="let the application use your ChatGPT plan; run this on the computer with your browser",
    )
    signin.add_argument(
        "--send-to",
        metavar="URL",
        help="hand the sign-in to the application at this address; asks for its password",
    )
    signin.add_argument(
        "--out",
        type=Path,
        help="where to write it without --send-to (default: ~/.config/trasluz/chatgpt-account.json)",
    )
    signin.add_argument(
        "--new-account", action="store_true", help="another ChatGPT account than last time"
    )
    signin.set_defaults(func=_chatgpt_signin)

    args = parser.parse_args(argv)
    # What a run writes is health data: readable by the person who ran it, nobody else.
    os.umask(0o077)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
