"""Browser tests of the viewer, in headless Chrome, on phantoms only.

Playwright is not a dependency of the project. Without it, without Pillow or without
Google Chrome, the tests that need them are skipped.
"""

from __future__ import annotations

import io
import shutil
from contextlib import contextmanager
from threading import Thread

import numpy as np
import pytest

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.phantoms import chiral_block
from trasluz.phantoms.generate import Item, Phantom, render
from trasluz.phantoms.grids import make_grid, rotation_xyz
from trasluz.phantoms.shapes import Sphere
from trasluz.run import run_study
from trasluz.serve import make_server

READY_MS = 60_000


@pytest.fixture(scope="session")
def chrome():
    playwright = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")
    pytest.importorskip("PIL", reason="Pillow is not installed")
    with playwright.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", args=["--ignore-gpu-blocklist"])
        except playwright.Error as error:
            pytest.skip(f"Google Chrome did not start: {error}")
        yield browser
        browser.close()


def build_run(phantom: Phantom, folder) -> object:
    """The real chain on a phantom, with its label map placed where segmentation leaves it."""
    made, study, out = folder / "phantom", folder / "study", folder / "run"
    phantom.save(made)
    study.mkdir()
    shutil.copy(made / "image.nii.gz", study)
    result = run_study(
        study, out, labels_path=made / "labels.nii.gz", table_path=made / "structures.json"
    )
    (out / "segment").mkdir(exist_ok=True)
    for name in ("labels.nii.gz", "structures.json"):
        shutil.copy(made / name, out / "segment" / name)
    return result


@contextmanager
def serving(run_dir):
    with make_server(run_dir) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        yield server.url
        server.shutdown()


@pytest.fixture(scope="session")
def chiral():
    return chiral_block()


@pytest.fixture(scope="session")
def chiral_url(chiral, tmp_path_factory):
    result = build_run(chiral, tmp_path_factory.mktemp("chiral"))
    assert result.status == "complete"
    with serving(result.out_dir) as url:
        yield url


@pytest.fixture(scope="session")
def oblique():
    """The same block on a turned, uneven grid whose index axes are left-handed."""
    return chiral_block(
        spacing=(1.0, 1.25, 3.0), direction=rotation_xyz(8, -7, 11), reversed_axes=(0,)
    )


@pytest.fixture(scope="session")
def oblique_url(oblique, tmp_path_factory):
    assert np.linalg.det(oblique.image.affine[:3, :3]) < 0
    result = build_run(oblique, tmp_path_factory.mktemp("oblique"))
    assert result.status == "complete"
    with serving(result.out_dir) as url:
        yield url


@pytest.fixture(scope="session")
def cut_url(chiral, tmp_path_factory):
    """The block cut off by the top edge of the scan."""

    def crop(v: Volume) -> Volume:
        return Volume(data=v.data[:, :, :48].copy(), affine=v.affine)

    phantom = Phantom("cut", crop(chiral.image), crop(chiral.labels), chiral.table, chiral.truth)
    result = build_run(phantom, tmp_path_factory.mktemp("cut"))
    assert result.status == "complete"
    with serving(result.out_dir) as url:
        yield url


@pytest.fixture(scope="session")
def stopped_url(tmp_path_factory):
    """A phantom that the orientation gate stops: the two names are on each other's side."""
    items = [
        Item("liver", Sphere((60.0, 0.0, 0.0), 30.0), 100.0),  # +x is the patient's left
        Item("spleen", Sphere((-60.0, 0.0, 0.0), 20.0), 200.0),
    ]
    shape = (81, 41, 41)
    phantom = render("swapped", items, shape, make_grid(shape, (3.0, 3.0, 3.0)))
    table = StructureTable(
        structures=[Structure(**{**s.model_dump(), "group": "organ"}) for s in phantom.table.structures]
    )
    phantom = Phantom("swapped", phantom.image, phantom.labels, table, phantom.truth)
    result = build_run(phantom, tmp_path_factory.mktemp("stopped"))
    assert result.status == "stopped" and not (result.out_dir / "model.glb").exists()
    with serving(result.out_dir) as url:
        yield url


@pytest.fixture
def open_page(chrome):
    """Opens a run in a fresh profile. Any console error or request elsewhere fails the test."""
    contexts, problems = [], []

    def go(url: str, *, width: int = 1440, height: int = 900, **options):
        context = chrome.new_context(
            viewport={"width": width, "height": height}, locale="en-GB", **options
        )
        contexts.append(context)
        page = context.new_page()
        page.requested = []
        page.on("request", lambda r: page.requested.append(r.url))
        page.on("pageerror", lambda e: problems.append(f"error: {e}"))
        page.on(
            "console",
            lambda m: problems.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None,
        )
        page.on("requestfailed", lambda r: problems.append(f"failed: {r.url}"))
        page.goto(url)
        page.wait_for_selector("body[data-ready]", timeout=READY_MS)
        page.wait_for_timeout(300)
        for address in page.requested:
            assert address.startswith((url, "data:", f"blob:{url}")), f"another origin: {address}"
        return page

    yield go
    for context in contexts:
        context.close()
    assert problems == []


def pixels(page, selector: str) -> np.ndarray:
    """What is on screen inside an element, as (height, width, 3)."""
    from PIL import Image

    page.wait_for_timeout(200)
    image = Image.open(io.BytesIO(page.locator(selector).screenshot()))
    return np.asarray(image.convert("RGB")).astype(float)
