"""Shared test configuration.

Tests marked ``lab`` need the lab container: a GPU, model weights, public
datasets or a local study. They run only when TRASLUZ_LAB=1 is set.
"""

import os

import pytest


def pytest_collection_modifyitems(config, items):
    if os.environ.get("TRASLUZ_LAB") == "1":
        return
    skip = pytest.mark.skip(reason="needs the lab container (set TRASLUZ_LAB=1 there)")
    for item in items:
        if "lab" in item.keywords:
            item.add_marker(skip)
