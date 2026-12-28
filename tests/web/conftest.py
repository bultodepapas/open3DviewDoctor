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

from .exam import build_exam, bumped

READY_MS = 60_000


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


def add_agent_version(
    run_dir, *, modelled: str, inferred: str, illustrated: str, higher_mm: float = 15.0,
    reshape=lambda mesh: mesh,
) -> None:
    """An AI version of a run, written by hand: no agent worked on it. One surface counts as
    modelled, one part as inferred and one as an illustration; their shapes are measured ones, and
    that of the modelled one goes through ``reshape``."""
    from trasluz.core.hashing import sha256_file, write_sidecar
    from trasluz.core.structures import State, Tier
    from trasluz.export import GlbStructure, write_glb
    from trasluz.modeler import merge, phrases, rules
    from trasluz.modeler.rundir import RunFolder

    run, folder = RunFolder(run_dir), run_dir / "agent"
    folder.mkdir()
    here, drawn, marks, records = [], [], {}, []
    for key in run.shown():
        said = run.said(key)
        structure, mesh = run.structure(key), run.measured(key)
        mesh = reshape(mesh) if key == modelled else mesh
        kinds = {modelled: ("modelled", Tier.C), inferred: ("inferred", Tier.D)}
        kind, tier = kinds.get(key) or {illustrated: ("illustration", Tier.D)}.get(key, (None, None))
        parts = []
        if kind != "modelled":
            here.append(GlbStructure(structure, mesh, said.tier, said.state, partial=False))
            marks[key] = {"decision": "measured", "modelled_by_ai": False}
        if kind:
            node = key if kind == "modelled" else f"{key}__{kind}"
            moved = type(mesh)(mesh.points + (0 if node == key else [0.0, 0.0, higher_mm]), mesh.triangles)
            item = GlbStructure(
                structure.model_copy(update={"key": node}), moved, tier, State.CARE,
                partial=False,
            )  # fmt: skip
            (here if kind == "modelled" else drawn).append(item)
            marks[node] = {"decision": kind, "modelled_by_ai": True}
            parts.append(
                merge.PartRecord(
                    node=node, part="main", role="surface", tier=tier, state=State.CARE,
                    decision=kind, basis={"kind": "neighbour"} if kind == "inferred" else None,
                    modelled_by_ai=True, reasons=[], cautions=[], history=[], numbers={},
                    text=phrases.say("decision", kind),
                )
            )  # fmt: skip
        records.append(merge.StructureRecord(key=key, shown="measured", parts=parts))
    for items, name in ((here, merge.AGENT_GLB), (drawn, merge.ILLUSTRATIONS_GLB)):
        write_glb(items, folder / name)
        # As in ``merge``: no image speaks for any point of what is in the second file.
        rests = {i.structure.key: np.full(len(i.mesh.points), 2) for i in drawn if items is drawn}
        merge.add_node_extras(folder / name, marks, rests)
        write_sidecar(folder / name)
    record = merge.AgentModel(
        rules_version=rules.VERSION, made_by="test", measured_model_sha256=run.model_sha256,
        model_sha256=sha256_file(folder / merge.AGENT_GLB),
        illustrations=merge.Illustrations(sha256=sha256_file(folder / merge.ILLUSTRATIONS_GLB)),
        changed=True, audit="not_audited", note=phrases.say("note", "agent_version"),
        audit_text=phrases.say("audit", "not_audited"), counts={}, structures=records,
    )  # fmt: skip
    path = folder / merge.AGENT_RECORD
    path.write_text(record.model_dump_json(), encoding="utf-8")
    write_sidecar(path)


def forget_inferred(page) -> None:
    """The record and the file of a program with another word for what was inferred."""

    def answer(route):
        text = route.fetch().body().replace(b'"inferred"', b'"imagined"')
        route.fulfill(body=text, content_type="application/json")

    page.route("**/study/agent/agent-model.json", answer)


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
def agent_url(chiral, tmp_path_factory):
    result = build_run(chiral, tmp_path_factory.mktemp("agent"))
    add_agent_version(
        result.out_dir, modelled="block", inferred="marker_right", illustrated="marker_anterior"
    )
    with serving(result.out_dir) as url:
        yield url


@pytest.fixture(scope="session")
def exam(tmp_path_factory):
    """Several series, and an AI version whose block has two spikes. Gives the run and their tips."""
    result = build_exam(tmp_path_factory.mktemp("exam"))
    assert result.status == "complete", result.reason
    tips = []

    def reshape(mesh):
        mesh, found = bumped(mesh)
        tips.extend(found)
        return mesh

    add_agent_version(
        result.out_dir, modelled="block", inferred="marker_right", illustrated="marker_anterior",
        reshape=reshape,
    )
    return result.out_dir, tips


@pytest.fixture(scope="session")
def exam_url(exam):
    with serving(exam[0]) as url:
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

    def go(url: str, *, width: int = 1440, height: int = 900, before=None, **options):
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
        if before:
            before(page)
        page.goto(url)
        page.wait_for_selector("body[data-ready]", timeout=READY_MS)
        page.wait_for_timeout(300)
        for address in page.requested:
            here = url.split("?")[0]
            assert address.startswith((here, "data:", f"blob:{here}")), f"another origin: {address}"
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
