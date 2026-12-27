"""What a person can do in the viewer, tried on phantoms in headless Chrome."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from trasluz.core.report import NOTICE_EN, NOTICE_ES

from .conftest import pixels

PHRASES = json.loads(
    (Path(__file__).resolve().parents[2] / "src/trasluz/explain/resources/phrases.json").read_text()
)


def text(page, selector: str) -> str:
    return page.evaluate(f"document.querySelector({selector!r}).textContent")


def choose(page, name: str, value: str) -> None:
    page.locator(f"label:has(input[name={name}][value={value}])").click()


def crosshair(page) -> np.ndarray:
    return np.array(page.evaluate("viewer.slices.crosshair()"))


def selected(page) -> str | None:
    return page.evaluate("viewer.state.selected")


def white_outline(page) -> int:
    """Pixels of the selection's outline. Nothing else in the 3D view is pure white, except the
    buttons over its corner."""
    page.evaluate("document.querySelector('.pad').hidden = true")
    return int((pixels(page, "#model").min(axis=2) > 253).sum())


def test_it_loads_without_errors_or_requests_elsewhere(open_page, chiral_url):
    page = open_page(chiral_url)  # open_page fails on any of those
    assert page.evaluate("viewer.scene.structures.size") == 4
    assert page.evaluate("viewer.slices.ready && viewer.labels !== null")
    served = {address.removeprefix(chiral_url).partition("/")[0] for address in page.requested}
    assert "study" in served and "vendor" in served
    assert page.locator(".cover:visible").count() == 0


@pytest.mark.parametrize("url", ["chiral_url", "oblique_url"])
def test_the_list_selects_in_3d_and_moves_the_slices(open_page, request, url):
    page = open_page(request.getfixturevalue(url))
    phantom = request.getfixturevalue(url.removesuffix("_url"))
    assert white_outline(page) == 0
    for key in ("marker_right", "marker_anterior", "marker_superior"):
        page.locator(f"[data-id={key}]").click()
        assert selected(page) == key
        assert page.locator(f"[data-id={key}]").get_attribute("aria-selected") == "true"
        assert white_outline(page) > 100
        off = phantom.labels.patient_to_index(crosshair(page)) - phantom.labels.patient_to_index(
            phantom.truth[key].centroid_lps
        )
        assert np.abs(off).max() <= 1.0, f"{key}: {off} voxels"


def test_a_click_on_a_slice_selects_what_is_there(open_page, chiral_url):
    """The places to click are read off the picture, not asked from the viewer."""
    page = open_page(chiral_url)
    page.evaluate("viewer.slices.setContrast(0, 400)")
    grey = pixels(page, "#images").mean(axis=2)
    box = page.locator("#images").bounding_box()
    for key, value in {"marker_right": 200, "marker_anterior": 300, "block": 100}.items():
        y, x = np.nonzero(np.abs(grey - 255 * value / 400) < 6)
        # Off the middle, where the crosshair and its lines are.
        at = np.median(x) + 6, np.median(y) + 6
        page.mouse.click(box["x"] + at[0], box["y"] + at[1])
        page.wait_for_timeout(100)
        assert selected(page) == key
        assert page.locator(f"[data-id={key}]").get_attribute("aria-selected") == "true"
    page.mouse.click(box["x"] + 30, box["y"] + box["height"] - 60)
    assert selected(page) is None, "nothing is there"


def test_a_click_in_3d_selects_and_a_drag_does_not(open_page, chiral_url):
    page = open_page(chiral_url)
    image = pixels(page, "#model")
    y, x = np.nonzero((image[:, :, 2] > 180) & (image[:, :, 0] < 120))  # only marker_right is blue
    box = page.locator("#model").bounding_box()
    at = box["x"] + np.median(x), box["y"] + np.median(y)
    page.mouse.move(*at)
    page.mouse.down()
    page.mouse.move(at[0] + 40, at[1] + 10)
    page.mouse.up()
    assert selected(page) is None
    page.evaluate("viewer.scene.view('front')")
    page.wait_for_timeout(200)
    page.mouse.click(*at)
    assert selected(page) == "marker_right"
    np.testing.assert_allclose(crosshair(page), [-32, 0, 0], atol=1.0)


def test_the_two_views(open_page, chiral_url):
    page = open_page(chiral_url)
    page.locator("[data-id=block]").click()
    simple = text(page, "#detail")
    assert PHRASES["state"]["consistent"]["en"] in simple and PHRASES["tier"]["B"]["en"] in simple
    assert "cm³" not in simple and "mm" not in simple, "numbers are hidden in the simple view"
    assert page.evaluate("viewer.slices.tiles().length") == 1
    choose(page, "mode", "clinician")
    page.wait_for_timeout(300)
    full = text(page, "#detail")
    assert "cm³" in full and PHRASES["gate"]["5"]["en"] in full
    assert page.evaluate("viewer.slices.tiles().map((t) => t.plane).sort()") == [
        "axial", "coronal", "sagittal",
    ]
    assert selected(page) == "block", "the choice survives the change"


def test_the_two_languages(open_page, chiral_url):
    page = open_page(chiral_url)
    page.locator("[data-id=marker_right]").click()
    assert text(page, "#notice") == NOTICE_EN
    assert PHRASES["state"]["check_with_care"]["en"] in text(page, "#detail")
    choose(page, "language", "es")
    assert page.evaluate("document.documentElement.lang") == "es"
    assert text(page, "#notice") == NOTICE_ES
    assert PHRASES["state"]["check_with_care"]["es"] in text(page, "#detail")
    assert PHRASES["state"]["check_with_care"]["en"] not in text(page, "main")
    page.wait_for_load_state("networkidle")  # a request cut off by the reload counts as a failure
    page.reload()
    page.wait_for_selector("body[data-ready]")
    assert text(page, "#notice") == NOTICE_ES, "the choice is remembered"
    kept = set(page.evaluate("Object.keys(localStorage)"))
    assert kept <= {"viewer.language", "viewer.mode", "viewer.theme"}, "nothing about the study"


def test_every_interface_text_exists_in_both_languages(open_page, chiral_url):
    page = open_page(chiral_url)
    for language in ("en", "es"):
        choose(page, "language", language)
        empty = page.evaluate(
            "[...document.querySelectorAll('[data-ui]')].filter((n) => !n.textContent.trim()).length"
        )
        assert empty == 0


def test_the_keyboard_alone_is_enough(open_page, chiral_url):
    page = open_page(chiral_url)
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")  # the link that skips to the list
    row = "document.activeElement.closest('[role=row]')?.dataset.id"
    for _ in range(4):
        if page.evaluate(row):
            break
        page.keyboard.press("Tab")
    assert page.evaluate(row) == "group:phantom"
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    assert page.evaluate(row) == "marker_right"
    page.keyboard.press("Enter")
    assert selected(page) == "marker_right"
    np.testing.assert_allclose(crosshair(page), [-32, 0, 0], atol=1.0)
    assert page.evaluate(row) == "marker_right", "the focus stays where it was"
    assert "Marker right" in text(page, "#live")
    page.keyboard.press("Space")
    assert page.evaluate("viewer.scene.structures.get('marker_right').visible") is False
    page.keyboard.press("Space")
    assert page.evaluate("viewer.scene.structures.get('marker_right').visible") is True
    page.keyboard.press("End")
    assert page.evaluate(row) == "marker_superior"


def test_the_list_has_the_roles_a_screen_reader_needs(open_page, chiral_url):
    page = open_page(chiral_url)
    assert page.get_by_role("grid", name="Structures").count() == 1
    assert page.get_by_role("row", selected=False).count() >= 4
    assert page.get_by_role("checkbox", name="Show Block", checked=True).count() == 1
    unnamed = page.evaluate(
        """[...document.querySelectorAll('button, select, input')].filter((n) =>
             !(n.textContent.trim() || n.getAttribute('aria-label') || n.labels?.[0]?.textContent.trim())
           ).map((n) => n.outerHTML)"""
    )
    assert unnamed == []


def test_the_tick_scrolls_with_its_box(open_page, chiral_url):
    """It is placed against the nearest positioned element, which has to be the box itself."""
    page = open_page(chiral_url)
    box = page.locator("[role=checkbox]").first
    style = "(e, part) => getComputedStyle(e, part).position"
    assert box.evaluate(style, "::after") == "absolute"
    assert box.evaluate(style) == "relative"


def test_search_hide_and_show_only_this(open_page, chiral_url):
    page = open_page(chiral_url)
    page.get_by_label("Search by name").fill("MARKER ant")
    assert page.locator(".row").count() == 1
    page.get_by_label("Search by name").fill("zzz")
    assert page.locator("#no-match").is_visible()
    page.get_by_label("Search by name").fill("")
    page.locator("[data-id=block]").click()
    shown = "[...viewer.scene.structures].filter(([, s]) => s.visible).map(([k]) => k)"
    page.get_by_role("button", name="Show only this").click()
    assert page.evaluate(shown) == ["block"]
    page.get_by_role("button", name="Show only this").click()
    assert len(page.evaluate(shown)) == 4


def test_a_cut_off_structure_is_marked_as_partial(open_page, cut_url):
    page = open_page(cut_url)
    row = page.locator("[data-id=block]")
    assert "partial" in row.text_content()
    assert PHRASES["state"]["check_with_care"]["en"] in row.text_content()
    choose(page, "mode", "clinician")
    row.click()
    assert "Volume within the scan" in text(page, "#detail")


def test_a_stopped_run_shows_the_reason_and_the_images_only(open_page, stopped_url):
    page = open_page(stopped_url)
    cover = page.locator("#scene-cover")
    assert "There is no 3D model" in cover.text_content()
    assert len(cover.locator("li").all_text_contents()[0]) > 20, "the reason from the report"
    assert not page.locator("#list").is_visible()
    assert page.evaluate("viewer.scene") is None
    assert pixels(page, "#images").max() > 100, "the images are shown"
    assert page.evaluate("viewer.labels") is None, "outlines that did not pass are not drawn"
    letters = page.locator(".tile .letter").all_text_contents()
    assert "R?" in letters and "L?" in letters, "left and right are in doubt here"
    assert text(page, "#notice") == NOTICE_EN
    assert "3D model was built" not in text(page, "#detail")


def test_buttons_on_narrow_images_do_not_overlap(open_page, chiral_url):
    page = open_page(chiral_url, width=390, height=844, has_touch=True, is_mobile=True)
    choose(page, "mode", "clinician")
    page.locator("#slices").scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    boxes = [b.bounding_box() for b in page.locator(".tile-tools button").all()]
    assert len(boxes) == 6
    for n, a in enumerate(boxes):
        for b in boxes[n + 1 :]:
            apart = (
                a["x"] + a["width"] <= b["x"] or b["x"] + b["width"] <= a["x"]
                or a["y"] + a["height"] <= b["y"] or b["y"] + b["height"] <= a["y"]
            )
            assert apart


def test_many_triangles_raise_a_warning(open_page, chiral_url):
    page = open_page(chiral_url)
    assert text(page, "#messages") == ""
    page.evaluate(
        "Object.defineProperty(viewer.scene, 'visibleTriangles', { get: () => 400001 })"
    )
    choose(page, "language", "es")
    assert "400.001" in text(page, "#messages") or "400 001" in text(page, "#messages")


@pytest.mark.parametrize("mode", ["patient", "clinician"])
def test_a_phone(open_page, chiral_url, mode):
    page = open_page(chiral_url, width=390, height=844, has_touch=True, is_mobile=True)
    choose(page, "mode", mode)
    page.wait_for_timeout(200)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    notice = page.locator("#notice").bounding_box()
    assert notice["y"] + notice["height"] <= 845, "the notice is on screen"
    assert not page.locator("#grid").is_visible()
    page.locator("#sheet").click()
    page.locator("[data-id=marker_right]").click()
    assert selected(page) == "marker_right"
    assert not page.locator("#grid").is_visible(), "the sheet closes after a choice"
    small = page.evaluate(
        """[...document.querySelectorAll('button, select')].filter((n) => n.offsetParent)
             .map((n) => n.getBoundingClientRect()).filter((b) => b.height < 43.5 || b.width < 43.5).length"""
    )
    assert small == 0, "every control is large enough for a finger"


def wait_until(page, condition: str) -> None:
    """Playwright's own wait builds a function from a string, which the page's policy forbids."""
    for _ in range(200):
        if page.evaluate(condition):
            return
        page.wait_for_timeout(50)
    raise AssertionError(condition)


def test_lighter_versions_first_then_the_finest_and_a_choice(open_page, chiral_url):
    page = open_page(chiral_url)
    names = page.evaluate("viewer.study.levels.map((l) => l.name)")
    assert len(names) == 3
    wait_until(page, "viewer.level === viewer.study.levels.at(-1)")
    centres = "[...viewer.scene.structures.keys()].map((k) => viewer.scene.centreOf(k))"
    fine = page.evaluate(centres)
    choose(page, "mode", "clinician")
    page.locator("#surface").select_option(names[0])
    wait_until(page, "viewer.level === viewer.study.levels[0]")
    assert len(fine) == 4
    # The same place in the same unit: millimetres.
    assert np.allclose(page.evaluate(centres), fine, atol=1.0)
