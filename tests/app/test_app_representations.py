"""A private gallery belongs to one exam. Only phantoms and fake scene bytes here."""

import gzip
import io
import json
import runpy
import shutil
import tarfile
from pathlib import Path

import pytest
from app_helpers import Page
from test_app_demo import bundle  # noqa: F401
from test_app_runs import again, example, wide, window  # noqa: F401

from trasluz.core.hashing import sha256_file
from trasluz.core.run_folder import volume_of_the_model


def attach(page, study, sample):
    root = page.app.store.folder(study) / "representations"
    source = volume_of_the_model(page.app.results.out(page.app.store.get(study)))
    data = json.loads(gzip.decompress(sample))
    del data["cards"]
    entries = {}
    for key in ("gold-03", "v13"):
        folder = root / key
        folder.mkdir(parents=True)
        data["edition"] = key.replace("-", " ").upper()
        (folder / "scene.blend").write_bytes(key.encode())
        (folder / "preview.json.gz").write_bytes(gzip.compress(json.dumps(data).encode()))
        entries[key] = {"label": data["edition"]} | {
            p.name: sha256_file(p) for p in folder.iterdir()
        }
    index = {"format": 1, "source": sha256_file(source), "study": study, "entries": entries}
    (root / "index.json").write_text(json.dumps(index))
    return root


def test_private_pair(start, bundle):  # noqa: F811
    page = start()
    study = example(page)
    root = attach(page, study, bundle)
    assert page.study(study)["representations"][0] == {"key": "gold-03", "label": "GOLD 03"}
    url = f"/api/studies/{study}/representations/gold-03/"
    for part in ("preview", "blender"):
        assert Page(page.app).raw("GET", url + part)[0] == 401
    status, headers, data = page.raw("GET", url + "blender")
    assert status == 200 and "gold-03.blend" in headers["Content-Disposition"]
    assert data == b"gold-03"
    assert page.raw("GET", url + "preview")[2] == (root / "gold-03/preview.json.gz").read_bytes()
    other = example(page)
    shutil.copytree(root, page.app.store.folder(other) / "representations")
    assert not page.study(other)["representations"]
    assert page.raw("GET", url.replace(study, other) + "blender")[0] == 404
    (root / "gold-03/scene.blend").write_bytes(b"changed")
    assert page.raw("GET", url + "blender")[0] == 404
    index = json.loads((root / "index.json").read_text())
    index["source"] = "0" * 64
    (root / "index.json").write_text(json.dumps(index))
    assert page.raw("GET", url + "preview")[0] == 404


def test_desktop_picker(start, window, bundle):  # noqa: F811
    page = start()
    page.ok("PUT", "mode", {"mode": "patient"})
    study = example(page)
    attach(page, study, bundle)
    again(page, study)
    w = window(page, f"#/study/{study}", width=1440, locale="es-ES")
    picker = w.locator("#representation")
    picker.wait_for()
    assert picker.input_value() == "run:2"
    assert picker.locator("option:checked").text_content().startswith("#2 · ")
    assert not wide(w)
    picker.select_option("scene:gold-03")
    w.locator("#gold-model").wait_for()
    assert picker.input_value() == "scene:gold-03"
    w.locator('[aria-controls="gold-images"]').click()
    w.locator("#gold-images select").select_option("ax")
    w.locator("#gold-images input[type=range]").first.fill("35")
    assert w.locator("#gold-images output").first.inner_text() == "35°"
    w.locator('[aria-controls="gold-layers"]').click()
    w.locator("#gold-layers input[type=range]").fill("20")
    picker.select_option("scene:v13")
    w.locator("#representation option[value='scene:v13']:checked").wait_for(state="attached")
    w.locator("#gold-model").wait_for()
    w.get_by_text("Descargar .blend", exact=True).click()
    with w.expect_download() as download:
        w.locator("dialog button").filter(has_text="Descargar").click()
    assert download.value.path().read_bytes() == b"v13"
    picker.select_option("run:1")
    w.locator(".studio iframe").wait_for()
    assert picker.input_value() == "run:1"
    assert not wide(w) and not w.trouble


def test_installer_requires_one_matching_exam(start, bundle, tmp_path):  # noqa: F811
    script = Path(__file__).parents[2] / "experiments/spine-lab/install_gallery.py"
    install = runpy.run_path(str(script))["install"]
    page = start()
    study = example(page)
    root = attach(page, study, bundle)
    source = root.rename(tmp_path / "staged")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        tar.add(source, arcname=".")
    archive = buffer.getvalue()
    install(page.app.data, io.BytesIO(archive))
    assert len(page.study(study)["representations"]) == 2
    with pytest.raises(FileExistsError):
        install(page.app.data, io.BytesIO(archive))
    example(page)
    with pytest.raises(ValueError, match="one matching study"):
        install(page.app.data, io.BytesIO(archive))
    page.ok("DELETE", f"studies/{study}")
    assert not root.exists()
