# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks a studio job before Blender starts, and again inside the template.

    python studio/validate_job.py job.json            # fields, types and ranges
    python studio/validate_job.py job.json --files    # also the files the job names

Exit code 0: the job may run. 1: it may not; every problem is printed.

Standard library only, no bpy, so the pipeline, a tool server or a person can run it on a
machine without Blender. A job carries choices (which structures, which view, how large).
It never carries geometry, colours, text, code or measurements: those come from the files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

VIEWS = ("anterior", "posterior", "left", "right", "superior", "inferior")
SIDE_VIEWS = ("anterior", "posterior", "left", "right")
OBLIQUE_VIEWS = ("anterior_left", "anterior_right", "posterior_left", "posterior_right")
#: The names under look.preset in design/tokens.json (a test keeps the two equal).
LOOKS = ("atlas", "crystal", "lantern", "through", "cutaway", "apart", "levels", "layers", "clay")
#: The look around chosen structures, and the one with an image of the scan on its cut.
FOCUS_LOOK, CUT_LOOK = "lantern", "cutaway"
#: words: tier and state are said in the picture. drawn: also lines, dashes and hatching.
MARKS = ("words", "drawn")
#: Draws the model several times side by side, so it cannot come close to one structure.
WIDE_LOOK = "layers"
LANGUAGES = ("en", "es")
THEMES = ("light", "dark")
MAX_JOB_BYTES = 64 * 1024
MAX_FOCUS = 24
MAX_AROUND = 400

_KEY = re.compile(r"[A-Za-z0-9_]{1,80}")
_SHA256 = re.compile(r"[0-9a-f]{64}")


class JobError(ValueError):
    """The job may not run. ``problems`` lists every reason."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


# -- one check per kind of field; each returns None or what is wrong ---------------------


def _integer(low, high, *, even=False):
    def check(value):
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            return f"must be a whole number from {low} to {high}"
        return "must be even" if even and value % 2 else None

    return check


def _choice(*allowed):
    return lambda value: (
        None
        if isinstance(value, str) and value in allowed
        else f"must be one of {', '.join(allowed)}"
    )


def _path(suffix=""):
    def check(value):
        if not isinstance(value, str) or not value.startswith("/") or not value.endswith(suffix):
            return f"must be an absolute path{f' ending in {suffix}' if suffix else ''}"
        if any(ord(c) < 32 for c in value) or ".." in value.split("/"):
            return "must not hold '..' or control characters"
        return None

    return check


def _pattern(regex, what):
    return lambda value: (
        None if isinstance(value, str) and regex.fullmatch(value) else f"must be {what}"
    )


def _list(item, low, high):
    def check(value):
        if not isinstance(value, list) or not low <= len(value) <= high:
            return f"must be a list of {low} to {high} entries"
        for entry in value:
            problem = item(entry)
            if problem:
                return f"each entry {problem}"
        return "must not repeat an entry" if len(set(value)) != len(value) else None

    return check


_keys = _pattern(_KEY, "a structure key (letters, digits, underscore)")

#: field -> (check, default). ``...`` marks a field that must be given.
_STILL_1 = {
    "model": (_path(".glb"), ...),
    "out_dir": (_path(), ...),
    "views": (_list(_choice(*VIEWS), 1, 6), ["anterior"]),
    "width": (_integer(64, 4096), 1600),
    "height": (_integer(64, 4096), 1600),
    "samples": (_integer(1, 1024), 64),
    "hide": (_list(lambda v: None if isinstance(v, str) else "must be text", 0, 1000), []),
}
_COMMON_2 = {
    "model": (_path(".glb"), ...),
    "model_sha256": (_pattern(_SHA256, "64 lower-case hexadecimal digits"), ...),
    "labels": (_path(".nii.gz"), None),
    "out_dir": (_path(), ...),
    "hide": (_list(_keys, 0, 1000), []),
    "width": (_integer(256, 2048, even=True), 1200),
    "height": (_integer(256, 2048, even=True), 1200),
    "samples": (_integer(1, 512), 64),
    "seed": (_integer(0, 2**31 - 1), 0),
    "language": (_choice(*LANGUAGES), "en"),
    "theme": (_choice(*THEMES), "light"),
}
_MODEL = ("model", "model_sha256", "labels")
#: What the images do not confirm, in a file of its own (tier D): drawn with the model, in its marks.
_MORE = {
    "more": (_path(".glb"), None),
    "more_sha256": (_pattern(_SHA256, "64 lower-case hexadecimal digits"), None),
}
SPECS = {
    ("still", 1): _STILL_1,
    ("turntable", 2): {
        **_COMMON_2,
        "start": (_choice(*SIDE_VIEWS), "anterior"),
        "frames": (_integer(4, 360), 72),
        "fps": (_integer(1, 60), None),
    },
    ("context", 2): {
        **_COMMON_2,
        "views": (_list(_choice(*VIEWS), 1, 6), ["anterior"]),
        "focus": (_list(_keys, 1, MAX_FOCUS), ...),
    },
    ("look", 2): {
        **_COMMON_2,
        "look": (_choice(*LOOKS), ...),
        "views": (_list(_choice(*VIEWS, *OBLIQUE_VIEWS), 1, 6), ["anterior_left"]),
        "focus": (_list(_keys, 0, MAX_FOCUS), []),
        "marks": (_choice(*MARKS), "words"),
        "image": (_path(".nii.gz"), None),
        "theme": (_choice(*THEMES), None),
        **_MORE,
        "close": (_list(_keys, 0, MAX_FOCUS), []),
        "around": (_list(_keys, 0, MAX_AROUND), []),
    },
    ("compare", 2): {
        **_COMMON_2,
        "width": (_integer(256, 2048, even=True), 1800),
        "samples": (_integer(1, 512), 32),
        **_MORE,
        **{f"other_{k}": v for k, v in {**_MORE, **{n: _COMMON_2[n] for n in _MODEL}}.items()},
        **{k: (_integer(1, 999_999), None) for k in ("run", "agent_version")},
        **{k: (_integer(1, 999_999), None) for k in ("other_run", "other_agent_version")},
        "titled": (_choice("by_run", "before_and_now"), "by_run"),
        "views": (_list(_choice(*VIEWS, *OBLIQUE_VIEWS), 1, 6), ["left"]),
        "close": (_list(_keys, 0, MAX_FOCUS), []),
    },
}


def check(job) -> dict:
    """The job with its defaults filled in. Raises :class:`JobError` with every problem."""
    if not isinstance(job, dict):
        raise JobError(["the job must be a JSON object"])
    template, version = job.get("template"), job.get("version")
    known = isinstance(template, str) and isinstance(version, int) and not isinstance(version, bool)
    spec = SPECS.get((template, version)) if known else None
    if spec is None:
        names = ", ".join(f"{name} {number}" for name, number in SPECS)
        raise JobError([f"template and version must be one of: {names}"])
    problems = [
        f"unknown field: {name!r}"
        for name in sorted(set(job) - set(spec) - {"template", "version"})
    ]
    full = {"template": template, "version": version}
    for name, (is_wrong, default) in spec.items():
        if name not in job:
            if default is ...:
                problems.append(f"{name}: is required")
            else:
                full[name] = list(default) if isinstance(default, list) else default
            continue
        problem = is_wrong(job[name])
        if problem:
            problems.append(f"{name}: {problem}")
        full[name] = job[name]
    for field in ("focus", "close") if not problems else ():
        both = sorted(set(full.get(field, [])) & set(full["hide"]))
        if both:
            problems.append(f"{field} and hide both name: {', '.join(both)}")
    for field in ("focus", "close", "hide") if not problems and "around" in full else ():
        if both := sorted(set(full["around"]) & set(full[field])):
            problems.append(f"around and {field} both name: {', '.join(both)}")
    for field in ("more", "other_more"):
        if (full.get(field) is None) != (full.get(f"{field}_sha256") is None):
            problems.append(f"{field}: needs {field}_sha256, and the other way round")
    if not problems and template == "look":
        if (full["look"] == FOCUS_LOOK) != bool(full["focus"]):
            problems.append(f"focus: the look '{FOCUS_LOOK}' needs it and no other takes it")
        if full["image"] and full["look"] != CUT_LOOK:
            problems.append(f"image: only the look '{CUT_LOOK}' shows one")
        if full["close"] and full["look"] == WIDE_LOOK:
            problems.append(f"close: the look '{WIDE_LOOK}' does not take it")
    if problems:
        raise JobError(problems)
    return full


def check_files(job: dict) -> None:
    """The files of a checked job: they exist, the model is the one the job was written for."""
    problems = []
    for field in ("model", "more", "other_model", "other_more"):
        if not job.get(field):
            continue
        if not Path(job[field]).is_file():
            problems.append(f"{field}: there is no such file")
        elif f"{field}_sha256" in job and sha256(job[field]) != job[f"{field}_sha256"]:
            problems.append(f"{field}: the file is not the one the job names (SHA-256 differs)")
    for field in ("labels", "other_labels", "image"):
        if job.get(field) and not Path(job[field]).is_file():
            problems.append(f"{field}: there is no such file")
    out = Path(job["out_dir"])
    if job["version"] >= 2 and out.exists() and (not out.is_dir() or any(out.iterdir())):
        problems.append("out_dir: must be new or empty, so that two jobs never mix")
    if problems:
        raise JobError(problems)


def sha256(path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _no_repeats(pairs):
    names = [name for name, _ in pairs]
    if len(set(names)) != len(names):
        raise JobError(["a field is given twice"])
    return dict(pairs)


def _no_constant(name):
    raise JobError([f"{name} is not a JSON number"])


def load(path) -> dict:
    """Read and check a job file."""
    try:
        with open(path, "rb") as file:
            raw = file.read(MAX_JOB_BYTES + 1)
        if len(raw) > MAX_JOB_BYTES:
            raise JobError([f"the job is larger than {MAX_JOB_BYTES} bytes"])
        job = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_no_repeats, parse_constant=_no_constant
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise JobError([f"the job cannot be read: {type(error).__name__}"]) from error
    return check(job)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Check a studio job.")
    parser.add_argument("job")
    parser.add_argument("--files", action="store_true", help="also check the files it names")
    args = parser.parse_args(argv)
    try:
        job = load(args.job)
        if args.files:
            check_files(job)
    except JobError as error:
        for problem in error.problems:
            print(problem, file=sys.stderr)
        return 1
    print(f"{job['template']} {job['version']}: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
