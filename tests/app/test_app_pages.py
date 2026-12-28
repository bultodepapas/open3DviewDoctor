"""The pages: words for every code in both languages, nothing from elsewhere, and one walk
through them in headless Chrome (skipped without Playwright or Chrome)."""

import re
from pathlib import Path

from app_helpers import Model, fake_blender

from trasluz.app.results import STAGES
from trasluz.app.server import APP_DIR

SOURCES = {
    p.name: p.read_text()
    for p in sorted(APP_DIR.rglob("*"))
    if p.suffix in (".js", ".css", ".html")
}
SERVER = "\n".join(p.read_text() for p in Path(__file__).parents[2].glob("src/trasluz/app/*.py"))


def words():
    """key -> (English, Spanish) of strings.js, whose entries are plain two-item lists."""
    found = {}
    text = SOURCES["strings.js"].partition("const STRINGS = {")[2].partition("\n};")[0]
    one = r"'((?:[^'\\]|\\.)*)'"
    for key, en, es in re.findall(
        rf"^  '?([\w.-]+)'?: \[\s*{one},\s*{one},?\s*\],$", text, re.MULTILINE
    ):
        found[key] = (en, es)
    # A second entry of the same name would silently take the place of the first.
    assert len(found) == len(re.findall(r"^  '?[\w.-]+'?: \[", text, re.MULTILINE))
    return found


def test_every_word_exists_in_both_languages_with_the_same_places():
    for key, (en, es) in words().items():
        assert en and es, key
        assert sorted(re.findall(r"\{\w+\}", en)) == sorted(re.findall(r"\{\w+\}", es)), key


def test_every_key_the_pages_name_exists():
    known = words()
    for name, text in SOURCES.items():
        for key in re.findall(r"\bt\('([\w.]+)'", text):
            assert key in known, (name, key)


def test_every_code_and_state_of_the_server_has_words():
    known = words()
    codes = set(re.findall(r'(?:UploadRefused|ChatRefused|SettingsRefused)\("(\w+)"\)', SERVER))
    assert len(codes) > 12
    # No page sends these: its own form cannot produce them, or asks first.
    codes -= {"unknown_provider"}
    assert {c for c in codes if f"error_{c}" not in known} == set()
    states = (
        "uploading",
        "queued",
        "running",
        "complete",
        "stopped",
        "refused",
        "failed",
        "cancelled",
    )
    assert all(f"state_{s}" in known for s in states)
    assert all(f"stage_{s}" in known for s in STAGES)
    chat = set(re.findall(r'return "(no_\w+|provider_\w+)"', SERVER))
    assert chat and all(f"chat_{c}" in known for c in chat)


def test_the_full_notice_is_the_approved_one():
    approved = (Path(__file__).parents[2] / "docs/risks-and-compliance.md").read_text()
    quoted = re.findall(r"^> \*\*(open3DviewDoctor .*)\*\*$", approved, re.MULTILINE)
    page = re.findall(
        r"^  '(open3DviewDoctor (?:is|es) .*)',$", SOURCES["strings.js"], re.MULTILINE
    )
    assert len(quoted) == 2 and [p.replace("’", "'") for p in page] == quoted


def test_pages_name_no_other_server_and_write_no_html():
    for name, text in SOURCES.items():
        assert not re.search(r"https?://(?!www\.w3\.org)[\w]", text), name
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|eval\(|new Function", text), (
            name
        )


def test_a_person_gets_from_the_first_start_to_an_answer(start, chrome, tmp_path, monkeypatch):
    monkeypatch.setenv("TRASLUZ_BLENDER", str(fake_blender(tmp_path)))
    app = start(login=False).app
    context = chrome.new_context(locale="en-US")
    page = context.new_page()
    trouble = []
    page.on("pageerror", lambda e: trouble.append(str(e)))
    page.on("console", lambda m: trouble.append(m.text) if m.type == "error" else None)
    page.on(
        "request",
        lambda r: None if r.url.startswith((app.url, "blob:", "data:")) else trouble.append(r.url),
    )
    page.goto(app.url)
    page.get_by_label("Code from the terminal").fill(app.auth.setup_code)
    page.get_by_label("New password (10").fill("a long password")
    page.get_by_label("The new password once more").fill("a long password")
    page.get_by_role("button", name="Save the password").click()
    page.get_by_role("button", name="I am looking at my own exams").click()

    start_button = page.get_by_role("button", name="Upload and build the 3D model")
    page.locator("input[type=file]").first.set_input_files(
        {"name": "scan.nii", "mimeType": "", "buffer": b"not an image"}
    )
    page.get_by_label("I may use these images").check()
    assert start_button.is_disabled()  # a NIfTI file: CT or MRI is not said yet
    page.get_by_label("MRI").check()
    start_button.click()
    page.get_by_text("The files could not be read as medical images").wait_for(timeout=60_000)

    page.get_by_role("link", name="My exams", exact=True).click()
    page.get_by_role("link", name="Add an exam").click()
    page.get_by_role("button", name="Add a test object").click()
    page.get_by_role("button", name="I have read this").click(timeout=60_000)
    viewer = page.frame_locator("iframe")
    page.set_viewport_size({"width": 1440, "height": 790})
    viewer.locator("body.workspace[data-ready]").wait_for(timeout=60_000)
    page.locator(".studio").wait_for(timeout=60_000)
    model = viewer.locator("#model")
    box = model.bounding_box()
    assert box["width"] * box["height"] > 0.65 * 1440 * 790
    for panel in ("#list", "#detail", "#slices"):
        assert viewer.locator(panel).is_hidden()
    page.locator("#exam-toggle").click()
    page.locator("#history").wait_for()
    page.keyboard.press("Escape")
    assert page.locator("#history").is_hidden()
    viewer.locator("#toggle-list").click()
    viewer.get_by_text("Marker right").first.wait_for(timeout=60_000)
    draft = "The wording of this text is a draft that awaits clinical review."
    viewer.locator("#toggle-detail").click()
    viewer.locator("#detail").get_by_text(draft).wait_for()
    viewer.locator("#toggle-images").click()
    viewer.locator("#slices").wait_for()
    page.keyboard.press("Escape")
    assert viewer.locator("#slices").is_hidden()
    assert viewer.locator("#detail").is_visible()
    assert viewer.locator("#toggle-images").evaluate("(b) => b === document.activeElement")
    viewer.locator("#toggle-detail").click()
    viewer.get_by_text("Marker right").first.click()
    viewer.locator("#detail").get_by_role("button", name="Close").click()
    assert viewer.locator("#detail").is_hidden()
    viewer.locator("#toggle-list").click()
    # On a laptop the model has most of the height, with and without the chat beside it.
    for view in ("patient", "clinician"):
        viewer.locator(f"label:has(input[value={view}])").click()
        assert viewer.locator("#scene .stage").bounding_box()["height"] > 0.6 * 790, view
        turn = viewer.get_by_role("button", name="Turn left").bounding_box()
        stage = viewer.locator("#scene .stage").bounding_box()
        assert stage["y"] < turn["y"] < stage["y"] + stage["height"]
    page.get_by_role("tab", name="Details and files").click()
    page.locator("table.structures").wait_for()
    page.locator("#panel").get_by_text(draft).wait_for()
    page.locator("#panel").get_by_role("link", name="Download").first.wait_for()
    assert page.locator("table.structures tbody tr").count() == 4
    page.get_by_role("tab", name="Pictures").click()
    page.locator(".gallery img").first.wait_for(timeout=60_000)
    page.locator("#panel").get_by_text(draft).wait_for()
    page.get_by_text("Drawn without the mark for their state").first.click()
    page.locator(".order li").get_by_text("right marker").first.wait_for()

    page.get_by_role("link", name="Settings").click()
    page.get_by_label("Provider").select_option("standin")
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_text("Saved.").wait_for()
    page.get_by_role("link", name="My exams", exact=True).click()
    page.get_by_role("link", name="Exam 2").click()
    page.get_by_role("button", name="Ask").click()
    begin = page.get_by_role("button", name="Start", exact=True)
    assert begin.is_disabled()
    page.get_by_label("I allow this for this study").check()
    begin.click()
    Model(
        app.data / "standin",
        [("list_studies", {})],
        [("render_view", {"report_id": "<report_id>", "views": ["superior"]})],
        "Your answer was received.",
    )
    page.get_by_label("Your question").fill("Please make a picture from above.")
    page.get_by_role("button", name="Send").click()
    page.get_by_text("From: above").wait_for()
    page.get_by_role("button", name="Approve").click()
    page.locator(".log").get_by_text("Your answer was received.").wait_for()
    page.get_by_role("tab", name="Pictures").click()
    page.locator("img[src*='superior.png']").wait_for()
    page.locator("label[lang=es]").click()
    page.get_by_role("tab", name="Detalles y archivos").wait_for()
    assert page.locator("html").get_attribute("lang") == "es"
    context.close()
    assert trouble == []
