"""Compose bounded English review prompts from the same field notes used in the viewers."""

import argparse
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
GUIDES = {
    "S": "mr-signal",
    "B": "mr-bone-disc",
    "M": "mr-muscle-map",
    "N": "mr-neurovascular",
}
ROLES = ("reader", "mapper", "operator", "auditor")


def skill(prefix):
    return HERE / "skills" / GUIDES[prefix]


def cards():
    result = {}
    for prefix in GUIDES:
        text = (skill(prefix) / "references/field.md").read_text()
        for item in re.split("^## ", text, flags=re.MULTILINE)[1:]:
            heading, body = item.rstrip().split("\n", 1)
            key, title = heading.split(" · ")
            if key in result or key != f"{prefix}{len(result) % 10 + 1:02}":
                raise ValueError(heading)
            result[key] = (title, body.strip())
        if prefix + "10" not in result:
            raise ValueError("Incomplete field guide")
    return result


def compose(role, select=()):
    if role not in ROLES:
        raise ValueError("Unknown role")
    catalog = cards()
    requested = set(select)
    if requested - catalog.keys() - GUIDES.keys():
        raise ValueError("Specify a guide prefix or a field ID")
    shared = {"S01", "S05", "S06", "S07", "S10"}
    keys = [k for k in catalog if not requested or k in shared | requested or k[0] in requested]
    chunks = [(HERE / "prompts" / (role + ".txt")).read_text().strip()]
    for prefix in dict.fromkeys(k[0] for k in keys):
        chunks.append((skill(prefix) / "SKILL.md").read_text().split("---", 2)[2].strip())
        for k in keys:
            if k.startswith(prefix):
                title, body = catalog[k]
                chunks.append(f"{k} · {title}\n" + re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", body))
    return "\n\n".join(chunks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("keys", nargs="*", help="Guide prefixes or individual IDs. Default is all.")
    args = parser.parse_args()
    print(compose(args.role, args.keys))
