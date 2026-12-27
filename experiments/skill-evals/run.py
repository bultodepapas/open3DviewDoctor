"""Ask a chat-completions endpoint every scenario: python run.py FOLDER [SCENARIO ...]

    SKILL_EVAL_URL     base address up to and without /chat/completions
    SKILL_EVAL_MODEL   name of the model
    SKILL_EVAL_KEY     key; may be absent for a local server

Writes FOLDER/SCENARIO.json (the answer) and FOLDER/run.json (model, time, tokens). The key is sent
in the header and written nowhere. Then: python check.py FOLDER
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from common import conversation, instructions_text, scenarios

TIMEOUT_S = 300


def ask(url: str, model: str, key: str | None, system: str, user: str) -> dict:
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(
        f"{url.rstrip('/')}/chat/completions", json.dumps(body).encode(), headers
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return json.load(response)


def main(arguments: list[str]) -> int:
    url, model = os.environ.get("SKILL_EVAL_URL"), os.environ.get("SKILL_EVAL_MODEL")
    known = scenarios()
    if not arguments or not url or not model or set(arguments[1:]) - known.keys():
        print(__doc__, file=sys.stderr)
        return 2
    folder = Path(arguments[0])
    folder.mkdir(parents=True, exist_ok=True)
    record = {"model": model, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "scenarios": {}}
    failed = 0
    for name in arguments[1:] or known:
        started = time.monotonic()
        try:
            reply = ask(
                url, model, os.environ.get("SKILL_EVAL_KEY"),
                instructions_text(known[name]), conversation(known[name]),
            )  # fmt: skip
            text = reply["choices"][0]["message"]["content"] or ""
        except (OSError, ValueError, KeyError, IndexError) as error:
            # Its message could quote the address; the kind of error is enough.
            status = error.code if isinstance(error, urllib.error.HTTPError) else ""
            print(f"{name}: {type(error).__name__} {status}", file=sys.stderr)
            failed += 1
            continue
        (folder / f"{name}.json").write_text(text, encoding="utf-8")
        record["scenarios"][name] = {
            "seconds": round(time.monotonic() - started, 1),
            "tokens": {k: v for k, v in reply.get("usage", {}).items() if isinstance(v, int)},
            "reported_model": reply.get("model"),
        }
        print(f"{name}: {record['scenarios'][name]['seconds']} s")
    (folder / "run.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
