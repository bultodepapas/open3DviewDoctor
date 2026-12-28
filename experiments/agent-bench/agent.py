"""A language model at the bench, through a chat-completions API. The truth is scored afterwards.

    DEEPSEEK_API_KEY=... python agent.py <case folder> <out folder> --model deepseek-v4-pro --prompt free
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.request
from pathlib import Path

import prompts
from tools import TOOLS, call
from truth import error, load_case, truth_surfaces

from trasluz.bench.session import MEASURED, Bench


def ask(url: str, key: str, body: dict, timeout: float = 600) -> dict:
    request = urllib.request.Request(
        url, json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as answer:
                return json.loads(answer.read())
        except OSError as e:  # the network, or the service: try again
            if attempt == 3:
                raise
            print("again after", type(e).__name__, flush=True)
            time.sleep(10 * (attempt + 1))
    raise RuntimeError


def judge_truth(folder: str, bench: Bench) -> dict:
    truth = truth_surfaces(folder, bench.case.home.image)
    out, result = {}, bench.result()
    for key, variants in bench.variants.items():
        first = variants[MEASURED].mesh
        out[key] = {
            "kept": bench.kept.get(key, MEASURED),
            # The kept shape may be the recipe built again with every slice: not the variant's own.
            "kept_shape": error(result[key], truth[key], first),
            "variants": {name: error(v.mesh, truth[key], first) for name, v in variants.items()},
        }
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("case")
    p.add_argument("out")
    p.add_argument("--model", default="deepseek-v4-pro")
    p.add_argument("--url", default="https://api.deepseek.com/chat/completions")
    p.add_argument("--key-env", default="DEEPSEEK_API_KEY")
    p.add_argument("--prompt", choices=("guided", "free"), default="free")
    p.add_argument("--turns", type=int, default=40)
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    bench = Bench(load_case(a.case), folder=out)
    tools = [{"type": "function", "function": t} for t in TOOLS]
    messages = [
        {"role": "system", "content": getattr(prompts, a.prompt.upper())},
        {"role": "user", "content": "The study is open on the bench. Improve the model where the images show that you can."},
    ]
    talk, used, clock = [], {}, time.perf_counter()
    for _ in range(a.turns):
        body = {"model": a.model, "messages": messages, "tools": tools, "max_tokens": 8000}
        answer = ask(a.url, os.environ[a.key_env], body)
        for k, v in (answer.get("usage") or {}).items():
            if isinstance(v, int):
                used[k] = used.get(k, 0) + v
        message = answer["choices"][0]["message"]
        keep = {k: message[k] for k in ("role", "content", "tool_calls", "reasoning_content") if message.get(k)}
        messages.append(keep | {"role": "assistant"})
        talk.append({"says": message.get("content"), "thinks": (message.get("reasoning_content") or "")[:3000]})
        if message.get("content"):
            print("MODEL:", message["content"][:400], flush=True)
        calls = message.get("tool_calls") or []
        if not calls:
            break
        done = False
        for c in calls:
            try:
                arguments = json.loads(c["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                arguments = None
            result = {"refused": "arguments_not_json"} if arguments is None else call(bench, c["function"]["name"], arguments)
            print("TOOL:", c["function"]["name"], json.dumps(arguments)[:300], "->", json.dumps(result)[:200], flush=True)
            talk.append({"tool": c["function"]["name"], "arguments": arguments, "result": result})
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(result)})
            done |= c["function"]["name"] == "finish"
        if done:
            break
    record = {
        "model": a.model, "prompt": a.prompt, "case": Path(a.case).name, "seconds": round(time.perf_counter() - clock),
        "usage": used, "log": bench.log, "kept": bench.kept, "truth": judge_truth(a.case, bench),
    }  # fmt: skip
    (out / "record.json").write_text(json.dumps(record, indent=1))
    (out / "talk.json").write_text(json.dumps(talk, indent=1))
    for key, t in record["truth"].items():
        best = min(t["variants"], key=lambda n: t["variants"][n]["mean_mm"])
        print(f"RESULT {key}: kept {t['kept']} {t['kept_shape']['mean_mm']:.3f} mm; measured "
              f"{t['variants'][MEASURED]['mean_mm']:.3f}; best made {best} {t['variants'][best]['mean_mm']:.3f}", flush=True)


if __name__ == "__main__":
    main()
