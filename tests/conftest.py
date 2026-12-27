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


@pytest.fixture(scope="session")
def chrome():
    """Headless Chrome for the tests of the pages. One for the whole run: Playwright allows no
    second one beside it."""
    playwright = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
    pytest.importorskip("PIL", reason="Pillow is not installed")
    with playwright.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", args=["--ignore-gpu-blocklist"])
        except playwright.Error as error:
            pytest.skip(f"Google Chrome did not start: {error}")
        yield browser
        browser.close()
