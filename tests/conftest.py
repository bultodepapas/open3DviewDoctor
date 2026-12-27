"""Shared test configuration.

Tests marked ``lab`` need the lab container: a GPU, model weights, public
datasets or a local study. They run only when TRASLUZ_LAB=1 is set.
"""

import os
import threading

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


@pytest.fixture
def openai(monkeypatch):
    """OpenAI as this machine plays it (fake_openai.py). The program is pointed at it."""
    from fake_openai import FakeOpenAI

    from trasluz.agent import chatgpt_account, config

    with FakeOpenAI() as fake:
        monkeypatch.setattr(chatgpt_account, "ISSUER", fake.url)
        monkeypatch.setitem(config.BASE_URLS, "openai_chatgpt_plan", f"{fake.url}/v1")
        threading.Thread(target=fake.serve_forever, daemon=True).start()
        yield fake
        fake.shutdown()
