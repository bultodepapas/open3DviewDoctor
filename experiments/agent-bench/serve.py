"""The bench for an agent that is not reached through an API: it leaves calls as files.

    python serve.py <case folder> <out folder>          # answers call-NNNN.json with answer-NNNN.json
    python serve.py --call <out folder> <tool> '<json>'  # what the agent runs; prints the answer

The sitting ends with the tool ``finish``; the truth is then written to record.json, which the
agent is told not to read.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path


def serve(case: str, out: Path) -> None:
    from agent import judge_truth
    from tools import call
    from truth import load_case

    from trasluz.bench.session import Bench

    out.mkdir(parents=True, exist_ok=True)
    out = out.resolve()
    (out / "sheets").mkdir(exist_ok=True)
    bench, clock, n = Bench(load_case(case), folder=out / "sheets"), time.perf_counter(), 1
    (out / "ready").write_text("")
    while True:
        path = out / f"call-{n:04d}.json"
        if not path.exists():
            time.sleep(0.5)
            if time.perf_counter() - clock > 4 * 3600:
                break
            continue
        time.sleep(0.2)
        said = json.loads(path.read_text())
        result = call(bench, said["tool"], said.get("arguments") or {})
        (out / f"answer-{n:04d}.tmp").write_text(json.dumps(result))
        (out / f"answer-{n:04d}.tmp").rename(out / f"answer-{n:04d}.json")
        n += 1
        if said["tool"] == "finish":
            break
    record = {"case": Path(case).name, "seconds": round(time.perf_counter() - clock), "log": bench.log,
              "kept": bench.kept, "truth": judge_truth(case, bench)}  # fmt: skip
    private = out / "private"
    private.mkdir(exist_ok=True)
    (private / "record.json").write_text(json.dumps(record, indent=1))


def ask(out: Path, tool: str, arguments: str) -> None:
    n = len(list(out.glob("call-*.json"))) + 1
    (out / f"call-{n:04d}.tmp").write_text(json.dumps({"tool": tool, "arguments": json.loads(arguments or "{}")}))
    (out / f"call-{n:04d}.tmp").rename(out / f"call-{n:04d}.json")
    answer = out / f"answer-{n:04d}.json"
    for _ in range(1800):
        if answer.exists():
            print(answer.read_text())
            return
        time.sleep(0.5)
    print(json.dumps({"refused": "no_answer"}))


if __name__ == "__main__":
    if sys.argv[1] == "--call":
        ask(Path(sys.argv[2]), sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else "{}")
    else:
        serve(sys.argv[1], Path(sys.argv[2]))
