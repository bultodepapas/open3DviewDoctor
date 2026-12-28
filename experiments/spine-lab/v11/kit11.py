"""Bundle only reusable English instructions for a local agent."""

import sys
from zipfile import ZIP_DEFLATED, ZipFile

from first11 import HERE, folder

from trasluz.core.hashing import write_sidecar


def build(out):
    path = out / "v11-agent-kit.zip"
    entries = {
        "START-HERE.md": HERE / "README.md",
        "history.md": HERE.parent / "v10" / "lineage.md",
    }
    for root in (HERE, *(HERE.parent / f"v{i}" for i in (8, 9, 10))):
        base = root / "skills"
        for doc in sorted(base.rglob("*")):
            if doc.is_symlink() or not doc.resolve().is_relative_to(base):
                raise ValueError("Unexpected path")
            if doc.is_file() and doc.suffix in (".md", ".txt"):
                name = doc.relative_to(base).as_posix()
                if name in entries:
                    raise ValueError("Duplicate entry")
                entries[name] = doc
    if (HERE / "review_prompt.md").read_bytes() != entries[
        "mr-two-pass/review_prompt.md"
    ].read_bytes():
        raise ValueError("Prompt drift")
    with ZipFile(path, "x", ZIP_DEFLATED) as z:
        for name, doc in entries.items():
            z.write(doc, name)
    with ZipFile(path) as z:
        if z.testzip() or any(z.read(name) != doc.read_bytes() for name, doc in entries.items()):
            raise ValueError("Agent bundle verification failed")
    write_sidecar(path)
    prompt = out / "review_prompt.md"
    if not prompt.exists():
        prompt.write_bytes((HERE / "review_prompt.md").read_bytes())
    if prompt.read_bytes() != (HERE / "review_prompt.md").read_bytes():
        raise ValueError("Prompt mismatch")
    write_sidecar(prompt)
    print("Verified text documents", len(entries))


if __name__ == "__main__":
    build(folder(sys.argv[1]))
