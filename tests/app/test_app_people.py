"""Two ways of using the installation, the names of exams, and the patients of a professional."""

import json
import re
import sys
from pathlib import Path

import pytest
from app_helpers import PASSWORD, Model, stop, until, zipped
from test_app_pages import words

from trasluz.app.files import now
from trasluz.ingest.about import KINDS, PARTS

sys.path.append(str(Path(__file__).parents[1] / "ingest"))
import synthetic_dicom as sd

UPLOAD = {"kind": "synthetic", "allowed": True}
HTML = "<img src=x onerror=alert(1)> & <b>knee</b>"


def files_with(app, text):
    """Files of the data directory that hold a text."""
    found = [p for p in app.data.rglob("*") if p.is_file() and text.encode() in p.read_bytes()]
    return sorted({p.name for p in found})


# -- who is using it -----------------------------------------------------------------------------


def test_the_answer_survives_a_restart_and_the_provider(start):
    page = start(worker=False)
    assert page.ok("GET", "session")["mode"] is None
    assert page.ask("PUT", "mode", {"mode": "administrator"})[0] == 400
    page.ok("PUT", "mode", {"mode": "professional"})
    page.ok("PUT", "settings", {"kind": "standin", "model": "standin"})
    page.ok("DELETE", "settings")
    stop(page.app)
    page = start(worker=False)
    assert page.ok("GET", "session")["mode"] == "professional"
    page.cookie = None
    assert page.ok("GET", "session")["mode"] is None  # nobody is told before the login


def test_changing_the_mode_loses_nothing(start):
    page = start(worker=False)
    page.ok("PUT", "mode", {"mode": "professional"})
    patient = page.ok("POST", "patients", {"label": "A-014"})["id"]
    page.ok("POST", "studies", UPLOAD | {"name": "First", "note": "n", "patient": patient})
    page.ok("POST", "studies", UPLOAD)
    before = page.ok("GET", "studies"), page.ok("GET", "patients")
    for mode in ("patient", "professional"):
        page.ok("PUT", "mode", {"mode": mode})
        assert (page.ok("GET", "studies"), page.ok("GET", "patients")) == before


# -- names ------------------------------------------------------------------------------------------


def test_a_name_is_given_at_creation_and_changed_later(start):
    page = start(worker=False)
    study = page.ok(
        "POST", "studies", UPLOAD | {"name": "  Knee\n before\u202e ", "note": "a\n\nb "}
    )
    assert (study["name"], study["note"]) == ("Knee before", "a\n\nb")
    named = page.ok("PUT", f"studies/{study['id']}", {"name": HTML})
    assert (named["name"], named["note"]) == (HTML, "a\n\nb")  # what is not named stays
    assert page.ok("PUT", f"studies/{study['id']}", {"name": " "})["name"] is None
    assert page.ok("POST", "studies/example", {"name": "Cube"})["name"] == "Cube"


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"name": "x" * 81}, 422),
        ({"note": "x" * 2001}, 422),
        ({"name": 5}, 400),
        ({"tags": "test"}, 400),
        ({"tags": [None]}, 400),
        ({"tags": ["x" * 33]}, 422),
        ({"tags": list("123456789")}, 422),
        ({"patient": "0" * 16}, 404),
        ({"state": "complete"}, 400),
        ({}, 400),
    ],
)
def test_what_cannot_be_said_of_a_study(start, body, status):
    page = start(worker=False)
    study = page.ok("POST", "studies", UPLOAD | {"name": "Knee"})["id"]
    assert page.ask("PUT", f"studies/{study}", body)[0] == status
    assert page.study(study)["name"] == "Knee" and page.study(study)["state"] == "uploading"


def test_tags_belong_to_an_exam_and_can_be_cleared(start):
    page = start(worker=False)
    tags = ["  Pelvis\n 1 ", "pelvis 1", " ", "Café\u202e"]
    study = page.ok("POST", "studies", UPLOAD | {"tags": tags})
    assert study["tags"] == ["Pelvis 1", "Café"]
    path = f"studies/{study['id']}"
    assert page.ok("PUT", path, {"name": "Test"})["tags"] == study["tags"]
    assert page.ok("GET", "studies")["studies"][0]["tags"] == study["tags"]
    assert page.ok("PUT", path, {"tags": []})["tags"] == []
    assert page.ok("POST", "studies/example")["tags"] == []


def test_tags_survive_a_restart_and_a_legacy_record_opens_without_them(start):
    page = start(worker=False)
    tagged = page.ok("POST", "studies/example", {"tags": ["Consultation", "Visita 2"]})
    legacy = page.ok("POST", "studies/example")
    path = page.app.store.folder(legacy["id"]) / "study.json"
    stop(page.app)
    record = json.loads(path.read_text())
    del record["tags"]
    path.write_text(json.dumps(record))
    page = start(worker=False)
    assert page.study(tagged["id"])["tags"] == tagged["tags"]
    assert page.study(legacy["id"])["tags"] == []


def test_own_words_are_in_the_record_only_and_never_reach_a_provider(start):
    page = start()
    patient = page.ok("POST", "patients", {"label": "Label-canary"})["id"]
    own = {"name": "Name-canary", "note": "Note-canary", "patient": patient, "tags": ["Tag-canary"]}
    study = page.ok("POST", "studies/example", own)["id"]
    page.wait(study, "complete")
    page.app.store.update(study, about={"kinds": ["MR"], "parts": [], "date": "2021-03-05"})
    page.ok("PUT", f"studies/{study}", {"name": "Name-canary 2"})
    page.ok("PUT", f"patients/{patient}", {"label": "Label-canary 2"})
    page.ok("PUT", "settings", {"kind": "standin", "model": "standin"})
    recipient = page.ok("GET", f"studies/{study}/chat")["provider"]["recipient"]
    page.ok("POST", f"studies/{study}/chat/consent", {"recipient": recipient})
    first, second = [("list_studies", {})], [("list_series", {"study_id": "<study_id>"})]
    model = Model(page.app.data / "standin", first, second, "Done.")
    question = {"text": "What is this?", "language": "en", "audience": "patient"}
    page.ok("POST", f"studies/{study}/chat", question)
    chat = page.app.chats.get(study)
    until(lambda: [e["kind"] for e in chat.after(0, 0)].count("done"))
    sent = json.dumps(model.requests)
    assert len(model.requests) == 3 and "canary" not in sent and "2021-03-05" not in sent
    assert (
        files_with(page.app, "Name-canary") == files_with(page.app, "Note-canary") == ["study.json"]
    )
    assert files_with(page.app, "Tag-canary") == ["study.json"]
    assert files_with(page.app, "Label-canary") == ["patients.json"]


# -- the description ----------------------------------------------------------------------------------


def dicom(tmp_path, **extra):
    tags = sd.ct(StudyDate="20210305", BodyPartExamined="KNEE", **extra)
    paths = sd.write_classic(sd.regular(), tmp_path / "dicom", tags)
    return zipped({p.name: p.read_bytes() for p in paths})


def test_an_upload_is_described_from_its_headers_apart_from_the_workspace(start, tmp_path):
    page = start()
    study = page.upload(dicom(tmp_path, StudyDescription="Free text canary"))
    ended = page.wait(study, "complete", "refused", "stopped", "failed")
    about = {"kinds": ["CT"], "parts": ["knee"], "date": "2021-03-05", "series": 1}
    assert ended["about"] == about
    folder = page.app.store.folder(study)
    for path in (folder / "private").rglob("*.json"):
        assert "2021-03-05" not in path.read_text(), path.name
    assert "canary" not in (folder / "study.json").read_text()


def test_a_study_from_before_is_described_once_the_service_is_idle(start, tmp_path):
    page = start()
    study = page.upload(dicom(tmp_path))
    ended = page.wait(study, "complete", "refused", "stopped", "failed")
    page.app.store.update(study, about=None)
    page.app.worker.wake()
    assert until(lambda: page.study(study)["about"]) == ended["about"]
    assert page.study(study)["state"] == ended["state"]


def test_every_code_has_words():
    known = words()
    assert all(f"image_{k}" in known for k in KINDS)
    assert all(f"part_{p}" in known for p in PARTS)


# -- patients -------------------------------------------------------------------------------------------


@pytest.fixture
def sorted_(start):
    page = start(worker=False)
    patient = page.ok("POST", "patients", {"label": "A-014"})["id"]
    ids = [page.ok("POST", "studies", UPLOAD | {"patient": patient})["id"] for _ in range(2)]
    return page, patient, ids


def test_a_study_moves_between_patients(sorted_):
    page, patient, (one, two) = sorted_
    other = page.ok("POST", "patients", {"label": "B-002"})["id"]
    page.ok("PUT", f"studies/{one}", {"patient": other})
    page.ok("PUT", f"studies/{two}", {"patient": None})
    counts = {p["label"]: p["studies"] for p in page.ok("GET", "patients")["patients"]}
    assert counts == {"A-014": 0, "B-002": 1} and page.study(two)["patient"] is None
    assert page.ask("POST", "patients", {"label": " "}) == (422, {"error": "label_missing"})
    assert page.ok("DELETE", f"patients/{patient}") == {}


def test_deleting_a_patient_asks_what_becomes_of_the_studies(sorted_):
    page, patient, ids = sorted_
    refused = page.ask("DELETE", f"patients/{patient}")
    assert refused == (409, {"error": "patient_has_studies", "studies": 2})
    page.ok("DELETE", f"patients/{patient}?studies=keep")
    assert page.ok("GET", "patients")["patients"] == []
    assert [page.study(i)["patient"] for i in ids] == [None, None]


def test_deleting_a_patient_with_the_studies_is_all_or_nothing(sorted_):
    page, patient, ids = sorted_
    folders = [page.app.store.folder(i) for i in ids]
    page.app.store.update(ids[0], state="running")
    assert page.ask("DELETE", f"patients/{patient}?studies=delete")[0] == 409
    assert all(f.is_dir() for f in folders) and page.ok("GET", "patients")["patients"]
    page.app.store.update(ids[0], state="failed")
    page.ok("DELETE", f"patients/{patient}?studies=delete")
    assert not any(f.exists() for f in folders) and page.ok("GET", "studies")["studies"] == []


# -- the pages --------------------------------------------------------------------------------------------


@pytest.fixture
def browse(chrome):
    contexts, trouble = [], []

    def browse(app, **options):
        context = chrome.new_context(**({"locale": "en-US"} | options))
        contexts.append(context)
        page = context.new_page()
        page.on("pageerror", lambda e: trouble.append(str(e)))
        page.on("dialog", lambda d: trouble.append(d.message))
        page.goto(app.url)
        page.locator("input[type=password]").fill(PASSWORD)
        page.locator("button.main").click()
        return page

    yield browse
    for context in contexts:
        context.close()
    assert trouble == []


def give(app, about=None, state="cancelled", **own):
    study = app.store.create("personal", **own).id
    return app.store.update(study, state=state, finished=now(), about=about or {}).id


def test_the_question_comes_once_and_a_name_is_text(start, browse):
    app = start(worker=False).app
    give(app, {"kinds": ["MR"], "parts": ["knee"], "date": "2021-03-05", "series": 3}, name=HTML)
    give(app, {"kinds": ["CT"], "parts": ["chest"], "date": "2022-03-05", "series": 1})
    page = browse(app)
    page.get_by_role("button", name="I am looking at my own exams").click()
    names = page.locator("#studies a.name")
    names.first.wait_for()
    assert names.all_inner_texts() == ["CT · Chest", HTML]  # the latest exam first
    assert page.locator("#studies img, #studies b").count() == 0
    assert "MRI · Knee · Mar 5, 2021 · 3 series · Exam 1" in page.locator("#studies").inner_text()
    page.get_by_label("Sort by").select_option("state")
    page.reload()
    names.first.wait_for()
    assert page.get_by_label("Sort by").input_value() == "state"
    page.get_by_role("button", name="Give it a name CT · Chest").click()
    page.get_by_label("Name", exact=True).fill("Winter")
    page.get_by_role("button", name="Save").click()
    page.get_by_role("link", name="Winter").wait_for()
    names.filter(has_text="img").click()
    page.locator("h1").filter(has_text=HTML).wait_for()
    page.get_by_role("link", name="Settings").click()
    page.get_by_role("button", name="I am a medical professional").click()
    page.get_by_role("link", name="Patients").click()
    page.get_by_role("link", name="No patient yet").wait_for()
    assert page.locator("table.exams tbody tr:not(.group)").count() == 2


def test_a_professional_sorts_searches_and_deletes(start, browse):
    api = start(worker=False)
    api.ok("PUT", "mode", {"mode": "professional"})
    give(api.app, {"kinds": ["MR"], "parts": ["spine_low"], "date": "2021-03-05", "series": 3})
    give(
        api.app,
        {"kinds": ["CT"], "parts": ["chest"], "date": "2022-03-05", "series": 1},
        note="Café",
    )
    page = browse(api.app)
    page.get_by_role("button", name="New patient").click()
    page.get_by_label("Label").fill(HTML)
    page.get_by_role("button", name="Save").click()
    page.get_by_text("This patient has no exams yet.").wait_for()
    assert page.locator("h1").inner_text() == HTML
    page.get_by_role("link", name="Back to the patients").click()
    page.get_by_role("button", name="Edit MRI").click()
    page.get_by_label("Patient", exact=True).select_option(HTML)
    page.get_by_role("button", name="Save").click()
    groups = page.locator("tr.group a")
    until(lambda: page.locator("tr.group").first.inner_text().endswith("1 exam"))
    assert groups.all_inner_texts() == [HTML, "No patient yet"]
    rows = page.locator("table.exams tbody tr:not(.group)")
    assert "Lumbar spine" in rows.first.inner_text()
    for query, n in (("cafe", 1), ("lumbar", 1), ("onerror", 1), ("nothing like it", 0), ("", 2)):
        page.get_by_label("Search patients").fill(query)
        until(lambda n=n: rows.count() == n)
    page.get_by_label("Kind of scan").select_option("CT")
    until(lambda: rows.count() == 1)
    page.get_by_label("Kind of scan").select_option("")
    groups.first.focus()
    page.keyboard.press("ArrowDown")
    assert page.evaluate("document.activeElement.textContent") == "Exam 1"
    groups.first.click()
    page.get_by_role("button", name="Delete this patient").click()
    page.locator("dialog").get_by_text("MRI · Lumbar spine").wait_for()
    page.get_by_role("button", name="Delete the patient").click()
    page.get_by_role("link", name="No patient yet").wait_for()
    until(lambda: rows.count() == 2)
    assert api.ok("GET", "patients")["patients"] == []


def test_a_professional_starts_with_the_report_and_its_numbers(start, browse):
    api = start()
    api.ok("PUT", "mode", {"mode": "professional"})
    study = api.ok("POST", "studies/example")["id"]
    api.wait(study, "complete")
    page = browse(api.app, viewport={"width": 1280, "height": 800})
    page.get_by_role("link", name="Exam 1").click()
    table = page.locator("table.structures")
    table.wait_for()
    assert page.get_by_role("tab").all_inner_texts()[:2] == ["Report", "Model and images"]
    until(lambda: re.search(r"cm³", table.inner_text()))
    page.get_by_role("tab", name="Model and images").click()
    # The notice stands in the place of the model, which is loaded after it.
    assert page.locator("iframe").count() == 0
    page.get_by_role("button", name="I have read this").click()
    viewer = page.frame_locator("iframe")
    viewer.locator("input[value=clinician]:checked").wait_for(state="attached", timeout=60_000)
    # While the pictures are being made the model has the page already, not the list of stages.
    api.app.store.update(study, state="running", pictures={"state": "running"})
    page.reload()
    page.get_by_role("tab", name="Model and images").click()
    page.get_by_text("The pictures are being made.").wait_for()
    page.get_by_role("button", name="Stop this job").wait_for()
    assert page.locator("ol.stages").count() == 0
    assert page.locator("iframe").bounding_box()["height"] > 0.6 * 800


@pytest.mark.parametrize("mode", ["patient", "professional"])
def test_nothing_is_wider_than_a_phone(start, browse, mode):
    api = start(worker=False)
    api.ok("PUT", "mode", {"mode": mode})
    patient = api.ok("POST", "patients", {"label": "W" * 60})["id"]
    about = {"kinds": ["MR"], "parts": ["spine_chest"], "date": "2021-03-05", "series": 3}
    study = give(
        api.app, about, name="W" * 80, note="W" * 300, patient=patient, tags=["W" * 32, "Café"]
    )
    page = browse(api.app, locale="es-ES", viewport={"width": 320, "height": 700})
    page.locator("a.name").first.wait_for()
    for address in ("#/", "#/add", f"#/patient/{patient}", f"#/study/{study}", "#/settings"):
        page.evaluate(f"location.hash = '{address}'")
        page.wait_for_timeout(300)
        wide = page.evaluate(
            "[document.documentElement, document.getElementById('main')]"
            ".map((e) => e.scrollWidth - e.clientWidth)"
        )
        assert max(wide) <= 0, (address, wide)


def test_upload_tags_survive_a_language_change_and_filter_both_lists(start, browse):
    api = start(worker=False)
    api.ok("PUT", "mode", {"mode": "patient"})
    page = browse(api.app, viewport={"width": 390, "height": 844}, has_touch=True)
    page.set_default_timeout(6000)
    page.locator("input[type=file]").first.set_input_files(
        {"name": "demo.nii", "mimeType": "", "buffer": b"synthetic"}
    )
    page.get_by_label("MRI").check()
    page.get_by_label("I may use these images").check()
    page.get_by_label("Name for this exam").fill("Demo")
    page.get_by_role("button", name="Follow-up").tap()
    page.get_by_label("Tags", exact=True).fill("Café")
    page.locator("label[lang=es]").tap()
    page.get_by_role("button", name="Quitar Seguimiento").wait_for()
    assert page.locator("#allowed").is_checked()
    assert page.locator("input[value=MR]").is_checked()
    assert page.locator(".metadata button.main").is_enabled()
    assert page.get_by_label("Etiquetas", exact=True).input_value() == "Café"
    page.locator(".metadata button.main").tap()
    page.locator(".study-head h1").wait_for()
    study = api.ok("GET", "studies")["studies"][0]
    assert study["name"] == "Demo" and study["tags"] == ["Follow-up", "Café"]
    assert study["scan"] == "MR" and study["files"] == 1
    give(api.app, name="Second")
    page.locator("nav a").first.tap()
    page.locator("#studies").wait_for()
    for query in ("cafe", "Follow-up", "seguimiento"):
        page.locator("#search").fill(query)
        assert page.locator("#studies a.name").all_text_contents() == ["Demo"]
    page.locator("#search").fill("")
    page.locator("#filter-tag").select_option(label="Seguimiento")
    assert page.locator("#studies a.name").all_text_contents() == ["Demo"]
    page.locator("#filter-tag").select_option("")
    page.locator("#studies li", has_text="Demo").locator("button").tap()
    page.get_by_role("button", name="Quitar Seguimiento").tap()
    custom = page.locator("dialog").get_by_label("Etiquetas", exact=True)
    custom.fill("<b>tag</b>")
    custom.press("Enter")
    page.get_by_role("button", name="Guardar").tap()
    page.locator("#studies .tag", has_text="<b>").wait_for()
    assert page.locator("#studies b").count() == 0
    api.ok("PUT", "mode", {"mode": "professional"})
    page.reload()
    page.locator("#search").fill("cafe")
    assert page.locator(".exams .tag").all_text_contents() == ["Café", "<b>tag</b>"]
    page.locator("#search").fill("seguimiento")
    assert page.locator(".exams").count() == 0


def test_professional_assigns_a_patient_during_upload(start, browse):
    api = start(worker=False)
    api.ok("PUT", "mode", {"mode": "professional"})
    page = browse(api.app)
    page.set_default_timeout(6000)
    page.get_by_role("link", name="Add an exam").click()
    page.get_by_role("button", name="New patient").click()
    page.get_by_label("Label", exact=True).fill("Case 7")
    page.get_by_role("button", name="Save").click()
    page.locator("#patient-of option:checked", has_text="Case 7").wait_for(state="attached")
    page.get_by_role("button", name="Baseline").click()
    page.get_by_role("button", name="Add a test object").click()
    page.locator(".study-head h1").wait_for()
    patient = api.ok("GET", "patients")["patients"][0]
    assert patient["studies"] == 1
    study = api.ok("GET", "studies")["studies"][0]
    assert study["patient"] == patient["id"] and study["tags"] == ["Baseline"]


def test_replacing_files_resets_consent_and_modality_but_keeps_tags(start, browse):
    api = start(worker=False)
    api.ok("PUT", "mode", {"mode": "patient"})
    page = browse(api.app)
    page.set_default_timeout(6000)
    picker = page.locator("input[type=file]").first
    picker.set_input_files({"name": "a.nii", "mimeType": "", "buffer": b"synthetic"})
    page.get_by_label("MRI").check()
    page.locator("#allowed").check()
    page.get_by_role("button", name="Consultation").click()
    assert page.locator(".metadata button.main").is_enabled()
    picker.set_input_files({"name": "b.nii.gz", "mimeType": "", "buffer": b"synthetic"})
    assert not page.get_by_label("MRI").is_checked()
    assert not page.locator("#allowed").is_checked()
    assert page.locator(".metadata button.main").is_disabled()
    page.get_by_role("button", name="Remove selection").click()
    page.get_by_role("button", name="Remove Consultation").wait_for()
    assert page.locator(".chosen").inner_text() == ""
    assert api.ok("GET", "studies")["studies"] == []
