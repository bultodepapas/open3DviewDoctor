"""Two runs of one study, or two versions that agents handed in, measured against each other.

``trasluz.compare`` does the measuring, in a process of its own: it reads two models into memory
and takes some seconds.

    python -m trasluz.app.comparing OUT_A OUT_B FILE [--versions A B]

What it found is kept in ``DIR/studies/<id>/comparisons/`` until one of the two sides changes,
as a version does when it is audited. Nothing here says which side is better.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, NamedTuple

import trasluz
from trasluz import __version__
from trasluz.core.making import RUN_NAME
from trasluz.modeler.merge import AGENT_RECORD
from trasluz.modeler.versions import VERSIONS_FOLDER, keep, versions
from trasluz.run import REPORT_NAME
from trasluz.serve.changes import AGENTS, MEASURED, Changes, ChangesRefused, NoChanges

from .files import private_folder, read_json, write_private
from .made import version_folders
from .results import NoResult, Results
from .store import Store, UnknownStudy

FOLDER = "comparisons"
#: The same as ``python -m``, which would load this module twice.
_PROGRAM = "import sys; from trasluz.app.comparing import main; sys.exit(main())"
_LONGEST_S = 300
#: Exit code for two results that cannot be compared, whatever the reason.
_NOT_COMPARABLE = 3
_PICK = re.compile(r"(\d{1,6})(?:\.(\d{1,6})(h)?)?")


class ComparisonRefused(RuntimeError):
    """``code`` names the reason; the page has the words."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class Pick(NamedTuple):
    """One side: a run as it was measured, or a version that an agent handed in for it."""

    run: int
    version: int | None
    #: The version as it was handed in, before the second agent took parts away. To look at only.
    handed_in: bool = False

    @classmethod
    def read(cls, text: str) -> Pick:
        """Written ``2`` or ``2.1``, also in the address of the viewer; there ``2.1h`` too."""
        found = _PICK.fullmatch(text)
        if found is None:
            raise ComparisonRefused("malformed")
        run, version, handed_in = found.groups()
        return cls(int(run), int(version) if version else None, bool(handed_in))

    def __str__(self) -> str:
        version = "" if self.version is None else f".{self.version}{'h' * self.handed_in}"
        return f"{self.run}{version}"


class Comparisons:
    """One at a time, when a person asks for it."""

    def __init__(self, store: Store, results: Results):
        self._store = store
        self._results = results
        self._one = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._closing = False
        self._changes = Changes()

    def get(self, study_id: str, a: Pick, b: Pick) -> dict[str, Any]:
        if a.handed_in or b.handed_in:
            raise ComparisonRefused("malformed")
        _like_with_like(a, b)
        outs = [self._out(study_id, pick) for pick in (a, b)]
        folder = self._store.folder(study_id) / FOLDER
        path = folder / f"{a}-{b}.json"
        with self._one:
            key = key_of(outs, (a, b))
            kept = read_json(path)
            if kept is None or kept.get("key") != key:
                found = self._measure(private_folder(folder), outs, (a, b))
                kept = {"key": key, "found": found}
                with self._store.lock:
                    self._store.get(study_id, a.run), self._store.get(study_id, b.run)
                    private_folder(folder)  # another run may have been deleted meanwhile
                    write_private(path, json.dumps(kept) + "\n")
        return {"a": _side(a), "b": _side(b), **kept["found"]}

    def places(self, study_id: str, a: Pick, b: Pick | None, key: str) -> dict[str, Any]:
        """Where the two are farthest apart in one structure (trasluz.serve.changes). Without ``b``:
        the measured model of a run and the agent's version that the viewer shows with it."""
        try:
            if b is None:
                return self._changes.of(self._viewer_files(study_id, a), key)
            _like_with_like(a, b)
            sides = [
                (self._viewer_files(study_id, p), MEASURED if p.version is None else AGENTS)
                for p in (a, b)
            ]
            return self._changes.between(*sides, key)
        except NoChanges:
            raise NoResult from None
        except ChangesRefused as refused:
            code = "not_comparable" if refused.code == "not_comparable" else "comparison_failed"
            raise ComparisonRefused(code) from None

    def _viewer_files(self, study_id: str, pick: Pick) -> Any:
        study = self._store.get(study_id, pick.run)
        return self._results.viewer_files(study, pick.version, pick.handed_in)

    def kept(self, study_id: str, a: Pick, b: Pick) -> dict[str, Any] | None:
        """What was measured before, in this order or the other, if it still holds. Measures
        nothing."""
        for pair in ((a, b), (b, a)):
            path = self._store.folder(study_id) / FOLDER / f"{pair[0]}-{pair[1]}.json"
            kept = read_json(path)
            if kept is None:
                continue
            try:
                outs = [self._out(study_id, pick) for pick in pair]
            except (NoResult, UnknownStudy):
                return None
            if kept.get("key") == key_of(outs, pair):
                return {"a": _side(pair[0]), "b": _side(pair[1]), **kept["found"]}
        return None

    def _out(self, study_id: str, pick: Pick) -> Path:
        out = self._results.out(self._store.get(study_id, pick.run))
        if not (out / REPORT_NAME).is_file():
            raise NoResult
        if pick.version is not None and pick.version not in version_folders(out):
            raise NoResult
        return out

    def _measure(self, folder: Path, outs: list[Path], picks: tuple[Pick, Pick]) -> dict[str, Any]:
        made = folder / ".new.json"
        made.unlink(missing_ok=True)
        numbers = [p.version for p in picks]
        # A measured model against a version of the same run: the version holds the distance.
        numbers = [n if n is not None else max(m or 0 for m in numbers) for n in numbers]
        more = ["--versions", *map(str, numbers)] if any(numbers) else []
        source = str(Path(trasluz.__file__).resolve().parents[1])
        paths = [source, *filter(None, [os.environ.get("PYTHONPATH")])]
        self._process = subprocess.Popen(
            [sys.executable, "-c", _PROGRAM, *map(str, outs), str(made), *more],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "PYTHONPATH": os.pathsep.join(paths)},
            cwd=folder,
        )
        try:
            if self._closing:
                self._process.kill()
            code = self._process.wait(_LONGEST_S)
        except subprocess.TimeoutExpired:
            raise ComparisonRefused("comparison_failed") from None
        finally:
            self._process.kill()
            self._process.wait()
            self._process = None
        found = read_json(made)
        made.unlink(missing_ok=True)
        if code or found is None:
            raise ComparisonRefused(
                "not_comparable" if code == _NOT_COMPARABLE else "comparison_failed"
            )
        return found

    def forget(self, study_id: str, run: int) -> None:
        """After a run was deleted: what was measured on it goes too. The others stay."""
        folder = self._store.folder(study_id) / FOLDER
        for path in folder.glob("*.json"):
            if _of_run(path.stem, run):
                path.unlink(missing_ok=True)
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()

    def close(self) -> None:
        self._closing = True
        self._changes.close()
        if process := self._process:
            process.kill()


def _like_with_like(a: Pick, b: Pick) -> None:
    if a == b:
        raise ComparisonRefused("same_twice")
    if (a.version is None) != (b.version is None) and a.run != b.run:
        # A distance between them would mix what two scans of labels differ by with what an
        # agent did.
        raise ComparisonRefused("compare_like_with_like")


def _of_run(name: str, run: int) -> bool:
    """Whether a kept comparison, named ``2-2.1``, is about this run."""
    try:
        return run in (Pick.read(side).run for side in name.split("-"))
    except ComparisonRefused:
        return True


def _side(pick: Pick) -> dict[str, int | None]:
    return {"run": pick.run, "version": pick.version}


def key_of(outs: list[Path], picks: tuple[Pick, Pick]) -> str:
    """Changes when a side does, or the program that compares."""
    said: list[Any] = [__version__]
    for out, pick in zip(outs, picks, strict=True):
        files = [out / REPORT_NAME, out / RUN_NAME]
        if pick.version is not None:
            files.append(version_folders(out)[pick.version] / AGENT_RECORD)
        said += [[str(pick), out.parent.name], *(_time(f) for f in files)]
    return hashlib.sha256(json.dumps(said).encode()).hexdigest()


def _time(path: Path) -> int | None:
    return path.stat().st_mtime_ns if path.is_file() else None


# -- the process -------------------------------------------------------------------------


def compared(a: Path, b: Path, numbers: tuple[int, int] | None) -> dict[str, Any]:
    """The comparison as the page needs it, with the names and words of the tool layer."""
    from trasluz.compare import compare_runs

    if numbers:
        for out in (a, b):
            if not versions(out):  # from before versions were kept: do what the next one would
                (out / VERSIONS_FOLDER).mkdir(exist_ok=True)
                keep(out, 1)
    found = compare_runs(a, b, agent_versions=numbers)
    names = _names(a, b)
    said = found.model_dump(
        mode="json", include={"same_images", "same_label_map", "how_made", "compared_at"}
    )
    sides = {
        name: side.model_dump(mode="json", include={"states", "seconds", "machine"})
        for name, side in (("a", found.a), ("b", found.b))
    }
    return said | {
        "runs": sides,
        "structures": [_structure(s, names) for s in found.structures],
        "agents": _agents(found.agents, names) if numbers and found.agents else None,
    }


def _names(*outs: Path) -> dict[str, dict[str, str]]:
    from trasluz.core.report import FidelityReport
    from trasluz.explain import build_facts
    from trasluz.explain.facts import structure_ids
    from trasluz.tools import wording
    from trasluz.tools.names import with_approved_names  # as the report page has them

    names: dict[str, dict[str, str]] = {}
    for out in outs:
        report = with_approved_names(FidelityReport.load(out / REPORT_NAME))
        facts, keys = build_facts(report), structure_ids(report)
        names |= {keys[s.id]: wording.structure_name(facts, s) for s in facts.structures}
    return names


def _structure(s: Any, names: dict[str, dict[str, str]]) -> dict[str, Any]:
    from trasluz.tools import wording

    def side(one: Any) -> dict[str, Any] | None:
        return one and {
            "state": wording.state(one.state).model_dump(),
            "tier": wording.tier(one.tier).model_dump(),
            "volume_mm3": one.volume_mm3,
        }

    return {
        "name": names[s.key],
        "a": side(s.a),
        "b": side(s.b),
        "volume_difference_mm3": s.volume_difference_mm3,
        "volume_difference_pct": s.volume_difference_pct,
        "surfaces": _surfaces(s.surfaces),
        "checks_differ": len(s.checks),
    }


def _surfaces(s: Any) -> dict[str, Any] | None:
    return s and {"identical": s.identical, **s.larger.model_dump()}


def _agents(agents: Any, names: dict[str, dict[str, str]]) -> dict[str, Any]:
    sides = {"a": agents.a, "b": agents.b}
    from_measured = {
        name: {(p.key, p.part): _surfaces(p.from_measured) for p in side.parts} if side else {}
        for name, side in sides.items()
    }
    return {
        "parts": [
            {
                "name": names.get(d.key),
                "part": d.part,
                "a": d.a,
                "b": d.b,
                "from_measured": {
                    n: said.get((d.key, d.part)) for n, said in from_measured.items()
                },
                "between": _surfaces(agents.between.get(d.key)) if d.part == "main" else None,
            }
            for d in agents.decisions
        ],
        # Two agents are compared fairly only if they were told the same.
        "same_instructions": _told(agents.a) == _told(agents.b)
        if _told(agents.a) and _told(agents.b)
        else None,
    }


def _told(side: Any) -> set[str]:
    if side is None:
        return set()
    said = {w.instructions_sha256 for w in side.modellers}
    return {t for t in said if t} | {x for w in side.modellers for x in w.skills.values()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="trasluz.app.comparing")
    parser.add_argument("a", type=Path)
    parser.add_argument("b", type=Path)
    parser.add_argument("to", type=Path)
    parser.add_argument("--versions", type=int, nargs=2)
    args = parser.parse_args(argv)
    os.umask(0o077)
    from trasluz.compare import NotComparable

    try:
        found = compared(args.a, args.b, tuple(args.versions) if args.versions else None)
    except NotComparable:
        return _NOT_COMPARABLE
    write_private(args.to, json.dumps(found) + "\n")
    return 0


__all__ = ["ComparisonRefused", "Comparisons", "Pick"]
