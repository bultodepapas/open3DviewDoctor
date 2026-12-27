"""What the checks of gates 2 and 3 write goes word for word into the report.

The subject of every sentence is the computer's outline or the file, never the body:
a sentence about an organ's place, size or tissue reads as a finding about the person.
"""

import ast
from pathlib import Path

import pytest

import trasluz.verify

#: Words a check message must not use. Each one named an organ or judged the body in the
#: wording these checks had before.
NOT_IN_A_MESSAGE = (
    "heart",
    "liver",
    "spleen",
    "aorta",
    "vena cava",
    "broken",
    "tissue",
    "the body",
    "the patient",
    "small for",
    "large enough",
    "may be missing",
    "opposite",
)


def _sentences(path: Path) -> list[str]:
    """Every string in the module that is not a docstring."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    documented = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, documented)
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings
    ]


@pytest.mark.parametrize("module", ["anatomy.py", "orientation.py"])
def test_no_check_message_speaks_about_the_body(module):
    path = Path(trasluz.verify.__file__).parent / module
    # A message is a sentence: it has a space in it. Keys such as "liver" are not shown as text.
    found = [
        (text, word)
        for text in _sentences(path)
        if " " in text.strip()
        for word in NOT_IN_A_MESSAGE
        if word in text.lower()
    ]
    assert not found, found
