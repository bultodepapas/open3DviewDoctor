"""Publish a self-contained English guide and prompt builder with no clinical inputs."""

import html
import json
import re
import sys
from pathlib import Path

from context8 import GUIDES, HERE, ROLES, cards, compose

GROUPS = dict(
    zip(GUIDES, ("Signal", "Bone and disc", "Muscle", "Nerves, vessels and organs"), strict=True)
)


def linked(text):
    safe = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", html.escape(text))
    return re.sub(
        r"\[([^]]+)\]\((https://[^)\s]+)\)",
        r'<a href="\2" rel="noreferrer" target="_blank">\1</a>',
        safe,
    )


def build(out):
    catalog = cards()
    markup = []
    for k, (title, body) in catalog.items():
        markup.append(
            f'<article id="{k}"><small>{k} · {GROUPS[k[0]]}</small>'
            f"<h2>{html.escape(title)}</h2><p>{linked(body)}</p>"
            f"<button>Use {k} in prompt</button></article>"
        )
    roles = {r: (HERE / "prompts" / (r + ".txt")).read_text().strip() for r in ROLES}
    notes = {
        k: compose("reader", [k] if k else []).removeprefix(roles["reader"]) for k in ["", *catalog]
    }
    payload = json.dumps({"roles": roles, "notes": notes}, ensure_ascii=False).replace(
        "<", r"\u003c"
    )
    source = (HERE / "template8.html").read_text()
    out.write_text(source.replace("<!--CARDS-->", "\n".join(markup)).replace("/*DATA*/", payload))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
