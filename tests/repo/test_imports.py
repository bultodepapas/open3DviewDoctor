"""Every package can be the first one that a program imports.

An import cycle fails or not depending on what was imported before, and in a test run something
always was. So each package is imported alone, in an interpreter of its own.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "src"


@pytest.mark.parametrize("package", ["app", "tools", "serve", "agent"])
def test_a_package_can_be_imported_first(package):
    done = subprocess.run(
        [sys.executable, "-c", f"import trasluz.{package}"],
        cwd=SOURCE,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize(
    ("package", "above"),
    [("core", ("app", "agent", "modeler", "serve", "tools")), ("tools", ("app", "agent", "serve"))],
)
def test_a_lower_layer_imports_nothing_from_above(package, above):
    """The viewer's server uses the wording of the tools, so the tools may not use the server,
    not even inside a function."""
    found = []
    for file in sorted((SOURCE / "trasluz" / package).rglob("*.py")):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                up = "trasluz." if node.level == 2 else ""
                names = [f"{up}{node.module or ''}", *(f"{up}{node.module or ''}.{a.name}" for a in node.names)]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                continue
            if any(f"{n}.".startswith(f"trasluz.{a}.") for n in names for a in above):
                found.append(f"{file.name}:{node.lineno}")
    assert not found
