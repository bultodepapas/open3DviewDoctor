"""A door to the tools for a language model that plays the agent from a shell.

echo 'model_status {}' | python play.py <work folder> <number of the study> <session>

One call per line: the tool's name and its arguments as JSON; "$space" and "$report" stand for the
ids of this session. Every answer goes through the same registry as in the service. The printed
form is shortened (codes without their sentences); nothing is added to it. ``done`` as the last line
writes ``<session>.json`` for evaluate.py.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from trasluz.tools import Registry, Workspace


def short(node):
    """Sentences away, codes stay; rows of readings on one line."""
    if isinstance(node, dict):
        if set(node) == {"code", "text"}:
            return node["code"]
        if set(node) == {"en", "es"}:
            return node["en"]
        if "number" in node and "value" in node:
            limits = "/".join(str(node.get(k, "-")) for k in ("limit_measured", "limit_shown"))
            return f"{node['number']}={node['value']} ({limits})"
        return {k: short(v) for k, v in node.items() if v not in ([], None)}
    return [short(v) for v in node] if isinstance(node, list) else node


def lines(result) -> list[str]:
    out = []
    for k, v in result.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            out += [f"{k}:"] + [f"  {json.dumps(x, ensure_ascii=False)}" for x in v]
        else:
            out.append(f"{k}: {json.dumps(v, ensure_ascii=False)}")
    return out


def main() -> None:
    work, study, name = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    workspace = Workspace(work / "space")
    agent = Registry(workspace, session=workspace.session(f"{name}-{study}"), caller=name)
    report = agent.call("list_studies")["result"]["studies"][study]["latest"]["report_id"]
    known = agent.session.issued("mw")
    space = list(known)[-1] if known else ""
    for line in sys.stdin:
        tool, _, text = line.strip().partition(" ")
        if not tool:
            continue
        if tool == "done":
            path = work / f"{name}.json"
            done = json.loads(path.read_text()) if path.is_file() else {}
            runs = list(json.loads((work / "runs.json").read_text()))
            done[runs[study]] = {"workspace": agent.session.resolve("mw", space)}
            path.write_text(json.dumps(done, indent=1) + "\n", encoding="utf-8")
            continue
        text = (text or "{}").replace("$space", space).replace("$report", report)
        if '"@' in text:  # a script from a file, so that a shell does not have to quote it
            given = json.loads(text)
            given["code"] = Path(given["code"][1:]).read_text(encoding="utf-8")
            text = json.dumps(given)
        answer = agent.call(tool, json.loads(text))
        print(f"> {tool} {text[:200]}")
        if not answer["ok"]:
            print("  refused:", json.dumps(short(answer["error"]), ensure_ascii=False)[:600])
            continue
        space = answer["result"].get("workspace_id", space)
        print("\n".join(lines(short(answer["result"]))))


if __name__ == "__main__":
    main()
