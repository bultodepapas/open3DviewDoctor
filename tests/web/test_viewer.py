"""What a person can do in the viewer, tried on phantoms in headless Chrome."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from trasluz.core.report import NOTICE_EN, NOTICE_ES

from .conftest import forget_inferred, pixels

ROOT = Path(__file__).resolve().parents[2]
PHRASES = json.loads((ROOT / "src/trasluz/explain/resources/phrases.json").read_text())


def text(page, selector: str) -> str:
    return page.evaluate(f"document.querySelector({selector!r}).textContent")


def choose(page, name: str, value: str) -> None:
    page.locator(f"label:has(input[name={name}][value={value}])").click()


def crosshair(page) -> np.ndarray:
    return np.array(page.evaluate("viewer.slices.crosshair()"))


def selected(page) -> str | None:
    return page.evaluate("viewer.state.selected")


def outline(page) -> int:
    """Pixels of the line around the selection. Nothing else in the 3D view has its colour."""
    line = json.loads((ROOT / "design/tokens.json").read_text())["scene"]["selection"]["line_light"]
    colour = [int(line[n : n + 2], 16) for n in (1, 3, 5)]
    return int((np.abs(pixels(page, "#model") - colour).max(axis=2) < 8).sum())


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
    assert outline(page) == 0
    for key in ("marker_right", "marker_anterior", "marker_superior"):
        page.locator(f"[data-id={key}]").click()
        assert selected(page) == key
        assert page.locator(f"[data-id={key}]").get_attribute("aria-selected") == "true"
        assert outline(page) > 100
        off = phantom.labels.patient_to_index(crosshair(page)) - phantom.labels.patient_to_index(
            phantom.truth[key].centroid_lps
        )
        assert np.abs(off).max() <= 1.0, f"{key}: {off} voxels"


def test_a_click_on_a_slice_selects_what_is_there(open_page, chiral_url):
    """The places to click are read off the picture, not asked from the viewer."""
    page = open_page(chiral_url)
    page.evaluate("viewer.slices.setContrast(0, 400)")
    page.evaluate("document.querySelector('#overlay').style.visibility = 'hidden'")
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
    page.evaluate("viewer.scene.view('front')")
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
    # The very place that was clicked: marker_right is 8 x 8 x 8.8 mm around (-32, 0, 0), and from
    # the front only its face at y = -4 is seen. Its surface follows the voxels, half a mm around.
    point = page.evaluate("viewer.slices.point")
    assert point[1] == pytest.approx(-4, abs=0.8)
    assert abs(point[0] + 32) <= 4.5 and abs(point[2]) <= 4.9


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
        "axial",
        "coronal",
        "sagittal",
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


def test_plane_labels_use_the_space_above_a_row_of_slices(open_page, chiral_url):
    page = open_page(chiral_url, width=1408, height=634)
    choose(page, "mode", "clinician")
    page.wait_for_timeout(200)
    # The three short tiles have a black margin above them for the plane and orientation.
    first_row = page.locator(".tile.first-row")
    assert first_row.count() == 3
    for tile in first_row.all():
        image = tile.bounding_box()
        caption = tile.locator(".plane").bounding_box()
        orientation = tile.locator(".letter.top").bounding_box()
        assert caption["y"] + caption["height"] <= orientation["y"]
        assert orientation["y"] + orientation["height"] <= image["y"]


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
                a["x"] + a["width"] <= b["x"]
                or b["x"] + b["width"] <= a["x"]
                or a["y"] + a["height"] <= b["y"]
                or b["y"] + b["height"] <= a["y"]
            )
            assert apart


def test_many_triangles_raise_a_warning(open_page, chiral_url):
    page = open_page(chiral_url)
    assert text(page, "#messages") == ""
    page.evaluate("Object.defineProperty(viewer.scene, 'visibleTriangles', { get: () => 400001 })")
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


def look(page) -> np.ndarray:
    """The 3D picture alone, without the words and buttons over it."""
    page.evaluate("""for (const n of document.querySelectorAll('.pad, #trust, #compass'))
                       n.style.visibility = 'hidden'""")
    return pixels(page, "#model")


def ink(image: np.ndarray) -> int:
    """Pixels of the dashes: the dark ink of the light theme."""
    return int((np.abs(image - (27, 32, 38)).max(axis=2) < 10).sum())


def test_the_marks_are_off_until_someone_asks(open_page, cut_url):
    """The picture always says how many are to be checked. The dashes come with the switch."""
    page = open_page(cut_url)
    state = PHRASES["state"]["check_with_care"]["en"]
    assert state in text(page, "#trust") and " of 3" in text(page, "#trust")
    plain = look(page)
    assert ink(plain) == 0
    page.locator("label:has(#marks)").click()
    assert ink(look(page)) > 100
    assert f"Dashed edge: {state}" in text(page, "#trust")
    assert "the images end here" in text(page, "#trust")
    page.locator("label:has(#marks)").click()
    assert ink(look(page)) == 0


@pytest.mark.parametrize("tier", ["C", "D"])
def test_what_was_not_measured_never_looks_measured(open_page, chiral_url, tier):
    """Seen through and hatched, with the marks off, however the opacity is set."""
    page = open_page(chiral_url)
    page.evaluate("viewer.scene.view('front')")
    solid = look(page)
    page.evaluate(
        """(tier) => { const { scene } = viewer; const s = scene.structures.get('block');
             scene.scene.remove(s.mesh); scene.names.remove(s.name); scene.structures.delete('block');
             scene._add({ geometry: s.mesh.geometry, material: { color: s.colour } },
                        { ...s.facts, tier }, { colour: s.colour });
             scene.setOpacity('block', 1); }""",
        tier,
    )
    assert page.evaluate("viewer.scene.marks") is False
    other = look(page)
    # On the flat front of the block, where both ends of a short step lie on it: lines make the
    # brightness go up and down where it was even.
    block = (solid[:, :, 0] > 150) & (solid[:, :, 2] < 60)
    step = block[:, 4:] & block[:, :-4]
    rough = [np.abs(im[:, 4:] - im[:, :-4]).mean(axis=2)[step].mean() for im in (solid, other)]
    assert step.sum() > 5000 and rough[1] > rough[0] + 2, rough
    assert page.evaluate("viewer.scene.structures.get('block').mesh.material.transparent") is True


def test_the_model_fills_the_picture_from_every_side(open_page, chiral_url):
    page = open_page(chiral_url)
    page.evaluate("viewer.scene.setCursor(null)")
    for side in ("open", "front", "left", "top", "bottom"):
        page.evaluate("(side) => viewer.scene.view(side)", side)
        image = look(page)
        there = image.max(axis=2) - image.min(axis=2) > 60
        rows, columns = np.nonzero(there.any(axis=1))[0], np.nonzero(there.any(axis=0))[0]
        high = (rows[-1] - rows[0]) / image.shape[0]
        wide = (columns[-1] - columns[0]) / image.shape[1]
        assert max(high, wide) > 0.75, side
        assert rows[0] > 0 and rows[-1] < image.shape[0] - 1, side
        assert columns[0] > 0 and columns[-1] < image.shape[1] - 1, side


def test_a_mouse_over_the_model_shows_the_name(open_page, chiral_url):
    page = open_page(chiral_url)
    page.evaluate("viewer.scene.view('front')")
    image = pixels(page, "#model")
    y, x = np.nonzero((image[:, :, 2] > 180) & (image[:, :, 0] < 120))
    box = page.locator("#model").bounding_box()
    page.mouse.move(box["x"] + np.median(x), box["y"] + np.median(y))
    page.wait_for_timeout(200)
    assert "Marker right" in text(page, "#hover-name")
    page.mouse.move(5, 5)
    page.wait_for_timeout(200)
    assert not page.locator("#hover-name").is_visible()


def test_a_saved_picture_carries_the_notice(open_page, chiral_url):
    page = open_page(chiral_url)
    with page.expect_download() as waiting:
        page.get_by_role("button", name="Save this picture").click()
    from PIL import Image

    saved = Image.open(waiting.value.path())
    size = page.evaluate("[viewer.scene.canvas.width, viewer.scene.canvas.height]")
    assert saved.width == size[0] and saved.height > size[1], "the words stand below the picture"


# -- the version an agent worked on ------------------------------------------------------------


def shown(page) -> set[str]:
    return set(
        page.evaluate("[...viewer.scene.structures].filter(([, s]) => s.visible).map(([k]) => k)")
    )


def test_the_address_opens_the_version_of_the_agent(open_page, agent_url):
    assert open_page(agent_url).evaluate("viewer.state.version") == "measured"
    page = open_page(f"{agent_url}?version=agent")
    assert page.evaluate("viewer.state.version") == "agent"
    assert page.locator("input[name=version][value=inferred]").is_checked()
    assert "modelled by the AI" in text(page, "#version-note")


def test_a_version_in_the_path_of_the_application_is_the_agents(open_page, chiral_url):
    asked = """async ([path, search]) => {
        const { askedVersion } = await import('./js/study.js');
        return askedVersion({ pathname: path, search }); }"""
    page = open_page(chiral_url)
    study = "/view/0123456789abcdef"
    for path, search, version in [
        (f"{study}/", "", "measured"),
        (f"{study}/2/", "?audience=patient", "measured"),
        (f"{study}/2.1/", "", "agent"),
        (f"{study}/2.1h/", "?audience=patient", "agent"),
        (f"{study}/2.1/", "?version=measured", "measured"),
        (f"{study}/2/", "?version=agent", "agent"),
        ("/", "?version=other", "measured"),
    ]:
        assert page.evaluate(asked, [path, search]) == version, (path, search)


def test_what_was_inferred_has_its_own_look_words_and_switch(open_page, agent_url):
    page = open_page(f"{agent_url}?version=agent")
    inferred, illustration = "marker_right__inferred", "marker_anterior__illustration"
    # On with the agent's version. An illustration waits until someone turns it on.
    assert inferred in shown(page) and illustration not in shown(page)
    assert "inferred by the AI" in text(page, "#version-note")
    assert "Grey dots" in text(page, "#trust")
    names = page.locator("input[name=version] + span").all_text_contents()
    assert names == ["Measured model", "With modelled", "With inferred"]
    page.evaluate("viewer.scene.setCursor(null); viewer.scene.view('front')")
    dotted = look(page)
    page.evaluate("(key) => viewer.scene.setVisible(key, false)", inferred)
    without = look(page)
    there = np.abs(dotted - without).max(axis=2) > 25
    assert there.sum() > 200
    # Grey, in dots: along a row it goes up and down.
    grey = dotted[there]
    assert np.median(grey.max(axis=1) - grey.min(axis=1)) < 40
    page.locator("label:has(input[name=version][value=agent])").click()
    assert inferred not in shown(page) and "block" in shown(page)
    assert "Grey dots" not in text(page, "#trust")
    page.locator("label:has(input[name=version][value=inferred])").click()
    assert inferred in shown(page)
    page.evaluate("(key) => viewer.scene.select(key)", inferred)
    page.locator("label:has(input[name=version][value=measured])").click()
    wait_until(page, "viewer.state.version === 'measured'")
    assert shown(page) == {"block", "marker_right", "marker_anterior", "marker_superior"}


def test_a_kind_the_viewer_does_not_know_is_not_drawn_as_measured(open_page, agent_url):
    """Tier D with any other word is an illustration: off until someone turns it on."""
    page = open_page(f"{agent_url}?version=agent", before=forget_inferred)
    assert "marker_right__inferred" not in shown(page)
    assert page.locator("input[name=version][value=inferred]").is_hidden()


# -- the look of a choice (docs/design.md, "Looks") -------------------------------------------


def test_a_chosen_structure_gives_light_once_and_then_stays_steady(open_page, chiral_url):
    page = open_page(chiral_url, reduced_motion="no-preference")
    page.evaluate("viewer.scene.setCursor(null); viewer.scene.view('front')")
    before = look(page)
    page.evaluate("viewer.scene.select('marker_right')")
    wait_until(page, "viewer.scene.pulse > 1")
    page.wait_for_timeout(1000)
    assert page.evaluate("viewer.scene.pulse") == 1
    after = look(page)
    page.wait_for_timeout(700)
    assert np.abs(look(page) - after).max() == 0, "the light goes on changing"
    # Light lies around the marker as well, on what was empty background.
    marker = (before[:, :, 2] > 180) & (before[:, :, 0] < 120)
    rows, columns = np.nonzero(marker)
    beside = np.s_[int(np.median(rows)), columns.min() - 14 : columns.min() - 6]
    assert np.abs(after[beside] - before[beside]).mean() > 4


def test_with_reduced_motion_the_light_does_not_swell(open_page, chiral_url):
    page = open_page(chiral_url, reduced_motion="reduce")
    page.evaluate("viewer.scene.select('marker_right')")
    assert page.evaluate("viewer.scene.pulse") == 1
    page.wait_for_timeout(100)
    assert page.evaluate("viewer.scene.pulse") == 1


def _glass(page):
    page.locator("label:has(#glass)").click()


def test_see_through_shows_what_is_inside_and_comes_back(open_page, chiral_url):
    page = open_page(chiral_url)
    page.evaluate("viewer.scene.setCursor(null); viewer.scene.view('back')")
    solid = look(page)  # from behind the block hides the marker in front of it
    hidden = "viewer.scene.setVisible('marker_anterior', {})"
    page.evaluate(hidden.format("false"))
    assert np.abs(look(page) - solid).max() < 40, "the marker can be seen from behind"
    page.evaluate(hidden.format("true"))
    _glass(page)
    seen = look(page)
    page.evaluate(hidden.format("false"))
    assert (np.abs(look(page) - seen).max(axis=2) > 8).sum() > 200
    page.evaluate(hidden.format("true"))
    _glass(page)
    assert np.abs(look(page) - solid).max() == 0


@pytest.mark.parametrize("glass", [False, True])
def test_an_inferred_point_never_wears_the_colour_of_a_surface(open_page, chiral_url, glass):
    """The points an AI agent placed without an image are grey and crossed, in every look."""
    page = open_page(chiral_url)
    page.evaluate("viewer.scene.setCursor(null); viewer.scene.view('front')")
    block = look(page)
    block = (block[:, :, 0] > 150) & (block[:, :, 2] < 60)
    page.evaluate(
        """() => { const { scene } = viewer; const s = scene.structures.get('block');
             const geometry = s.mesh.geometry.clone();
             const points = geometry.attributes.position;
             const rests = new points.constructor(new Float32Array(points.count).fill(2), 1);
             geometry.setAttribute('_evidence', rests);
             scene.scene.remove(s.mesh); scene.names.remove(s.name); scene.structures.delete('block');
             scene._add({ geometry, material: { color: s.colour } },
                        { ...s.facts, tier: 'C' }, { colour: s.colour });
             scene.setOpacity('block', 1); }"""
    )
    if glass:
        _glass(page)
    picture = look(page)[block]
    assert np.median(picture.max(axis=1) - picture.min(axis=1)) < 40


def _cut(page):
    page.locator("label:has(#cut)").click()
    page.wait_for_timeout(300)


POINTS = """() => JSON.stringify([...viewer.scene.structures].map(([key, s]) =>
    [key, [...s.mesh.geometry.attributes.position.array].reduce((a, b) => a + b, 0)]))"""


@pytest.mark.parametrize("url", ["chiral_url", "oblique_url"])
def test_the_cut_stands_where_the_image_stands(open_page, request, url):
    """The picture on the cut is one image of the scan, grey value for grey value, at its own place."""
    page = open_page(request.getfixturevalue(url))
    before = page.evaluate(POINTS)
    _cut(page)
    off = page.evaluate(
        """() => { const { slices, scene } = viewer;
             const [x, y, z] = slices.crosshair(); // LPS mm to glTF, metres
             return scene.cut.distanceToPoint(scene.camera.position.clone().set(x / 1000, z / 1000, -y / 1000)); }"""
    )
    assert abs(off) < 1e-6
    wrong = page.evaluate(
        """() => { const { slices } = viewer;
             const plane = slices.cutPlane;
             const through = { sagittal: 0, coronal: 1, axial: 2 }[plane];
             const [across, down] = [0, 1, 2].filter((a) => a !== through);
             const { at } = slices.imageAt(plane);
             const image = slices._image(through, across, down, at);
             const grey = image.getContext('2d').getImageData(0, 0, image.width, image.height).data;
             const { low, high } = slices.contrast;
             let wrong = 0;
             const v = [at, at, at];
             for (v[down] = 0; v[down] < image.height; v[down]++) for (v[across] = 0; v[across] < image.width; v[across]++) {
               const wanted = 255 * (slices.nv.volumes[0].getValue(...v) - low) / (high - low);
               const seen = grey[4 * (v[down] * image.width + v[across])];
               if (Math.abs(seen - Math.min(255, Math.max(0, wanted))) > 0.51) wrong += 1;
             }
             return wrong; }"""
    )
    assert wrong == 0
    assert page.evaluate(POINTS) == before, "a point of the model moved"


def test_the_cut_opens_the_half_towards_the_viewer_and_closes_again(open_page, chiral_url):
    page = open_page(chiral_url)
    page.evaluate("viewer.scene.setCursor(null); viewer.scene.view('right')")
    whole = look(page)
    _cut(page)
    for side in ("left", "right", "front", "back"):
        page.evaluate(f"viewer.scene.view('{side}')")
        look(page)
        assert page.evaluate("viewer.scene.cut.distanceToPoint(viewer.scene.camera.position)") <= 0
    assert "Cut open" in text(page, "#trust")
    first = text(page, "#cut-image")
    page.locator("#cut-at").focus()
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    assert text(page, "#cut-image") != first
    page.keyboard.press("ArrowLeft")
    _cut(page)
    assert page.locator("#cut-choice").is_hidden()
    page.evaluate("viewer.scene.setCursor(null); viewer.scene.view('right')")
    assert np.abs(look(page) - whole).max() == 0


@pytest.mark.parametrize("facts", [{"tier": "D"}, {"modelled_by_ai": True}])
def test_only_what_was_measured_has_the_image_on_its_cut(open_page, chiral_url, facts):
    page = open_page(chiral_url)
    faces = """() => new Promise((done) => { const { slices } = viewer; const cut = slices.cut;
        slices.cut = (f, dimmed) => { slices.cut = cut; done(f.map((s) => s.key)); return cut.call(slices, f, dimmed); };
        document.getElementById('cut').click(); })"""
    assert "block" in page.evaluate(faces)
    _cut(page)
    page.evaluate(
        "(facts) => { const s = viewer.study.structures.find((s) => s.key === 'block');"
        " if (facts.tier) s.tier = facts.tier; else s.ai = { ...s.ai, ...facts }; }",
        facts,
    )
    assert "block" not in page.evaluate(faces)


def _spine(page):
    """The page is told that the exam is of the spine and that the block is not part of it."""

    def answer(route):
        reply = route.fetch()
        route.fulfill(response=reply, json=reply.json() | {"around_the_spine": ["block"]})

    page.route("**/study/manifest.json", answer)


FAINT = "[...viewer.scene.structures].filter(([, s]) => s.faded).map(([key]) => key)"


def test_an_exam_of_the_spine_opens_with_the_rest_faint_and_says_so(open_page, chiral_url):
    page = open_page(chiral_url, before=_spine)
    everything = page.evaluate("viewer.study.structures.length")
    assert page.evaluate(FAINT) == ["block"]
    assert "Showing the spine; other structures are faint." in text(page, "#trust")
    page.locator("#more").click()  # the short list begins with the spine
    row = page.locator('[data-id="block"]')
    assert "faint" in row.inner_text()
    assert row.get_by_role("checkbox").get_attribute("aria-checked") == "mixed"
    # Nothing is taken away: it is drawn, listed and counted.
    assert "block" in shown(page) and page.evaluate("viewer.study.structures.length") == everything
    page.get_by_role("button", name="Show all in full").click()
    assert page.evaluate(FAINT) == [] and "drawn in full" in text(page, "#trust")
    page.get_by_role("button", name="Put the spine first").press("Enter")
    assert page.evaluate(FAINT) == ["block"]


def test_a_faint_structure_can_be_turned_on_alone(open_page, chiral_url):
    page = open_page(chiral_url, before=_spine)
    page.locator("#more").click()
    box = page.locator('[data-id="block"]').get_by_role("checkbox")
    box.click()  # from faint to full, then hidden, then full
    assert page.evaluate(FAINT) == [] and box.get_attribute("aria-checked") == "true"
    box.click()
    assert "block" not in shown(page)
    box.click()
    assert page.evaluate(FAINT) == [] and "block" in shown(page)


def test_a_chosen_structure_is_never_faint(open_page, chiral_url):
    page = open_page(chiral_url, before=_spine)
    page.locator("#more").click()
    page.locator('[data-id="block"] .name').click()
    assert selected(page) == "block" and "block" not in page.evaluate(FAINT)


def test_other_exams_open_as_before(open_page, chiral_url):
    page = open_page(chiral_url)
    assert page.evaluate(FAINT) == [] and page.locator("#spine-first").count() == 0


def test_window_and_level_refresh_the_cut_without_moving_it(open_page, chiral_url):
    page = open_page(chiral_url)
    choose(page, "mode", "clinician")
    page.select_option("#planes", "axial")
    _cut(page)
    before = crosshair(page)
    grey = """() => {
        const image = viewer.scene.sheets[1].sheet.material.map.image;
        const g = document.createElement('canvas').getContext('2d');
        g.drawImage(image, -Math.floor(image.width/2), -Math.floor(image.height/2));
        return g.getImageData(0, 0, 1, 1).data[0];
    }"""
    for control, key in [("#window", "End"), ("#level", "Home")]:
        old = page.evaluate(grey)
        page.locator(control).press(key)
        page.wait_for_timeout(250)
        low, high = page.evaluate("[viewer.slices.contrast.low, viewer.slices.contrast.high]")
        expected = np.clip(255 * (100 - low) / (high - low), 0, 255)
        assert page.evaluate(grey) == pytest.approx(expected, abs=1)
        assert page.evaluate(grey) != old
        np.testing.assert_allclose(crosshair(page), before)


def test_isolation_and_export_describe_only_the_visible_model(open_page, chiral_url):
    page = open_page(chiral_url, before=_spine)
    page.locator("#spine-first").click()
    page.locator("[data-id=marker_right] .name").click()
    page.get_by_role("button", name="Show only this").click()
    choose(page, "mode", "clinician")
    assert shown(page) == {"marker_right"}
    assert "1 of 4 visible" in text(page, "#trust")
    assert "drawn in full" not in text(page, "#trust")
    page.evaluate("""() => {
        const original = CanvasRenderingContext2D.prototype.fillText;
        window.exported = [];
        CanvasRenderingContext2D.prototype.fillText = function(word, ...rest) {
            if (!this.canvas.isConnected) window.exported.push(word);
            return original.call(this, word, ...rest);
        };
    }""")
    with page.expect_download():
        page.locator("#save").click()
    words = page.evaluate("exported.join(' ')")
    assert "1 of 4 visible" in words and "Put the spine first" not in words
    assert NOTICE_EN in words


def test_cut_axis_lock_flip_and_independent_image(open_page, oblique_url):
    page = open_page(oblique_url)
    points = page.evaluate(POINTS)
    _cut(page)
    for plane in ("coronal", "axial", "sagittal"):
        page.select_option("#cut-axis", plane)
        page.wait_for_function("(axis) => viewer.slices.cutPlane === axis", arg=plane)
        assert page.locator("#planes").input_value() == plane
        page.wait_for_function(
            "(axis) => document.querySelector('#cut-at').ariaValueText.startsWith(axis)",
            arg=plane.capitalize(),
        )
    page.locator("#cut-lock").check()
    page.wait_for_function("() => viewer.scene.fixedCut")
    normal = "viewer.scene.cut.normal.toArray()"
    locked = np.array(page.evaluate(normal))
    for direction in ("left", "right", "front", "back"):
        page.evaluate("(d) => { viewer.scene.view(d); viewer.scene.drawNow(); }", direction)
        np.testing.assert_allclose(page.evaluate(normal), locked)
    page.click("#cut-next")
    page.click("#cut-flip")
    np.testing.assert_allclose(page.evaluate(normal), -locked, atol=1e-6)
    page.click("#cut-flip")
    choose(page, "mode", "clinician")
    assert page.evaluate(
        "viewer.slices.planes === 'multi' && viewer.slices.cutPlane === 'sagittal'"
    )
    np.testing.assert_allclose(page.evaluate(normal), locked, atol=1e-6)
    page.select_option("#cut-kind", "plane")
    page.wait_for_function("() => !viewer.scene.cut && viewer.scene.sheets[0].sheet.visible")
    assert page.locator("#cut-flip").is_disabled()
    page.select_option("#cut-kind", "model")
    page.wait_for_function(
        "() => !!viewer.scene.cut && viewer.scene.sheets.every(s => !s.sheet.visible)"
    )
    page.select_option("#cut-axis", "coronal")
    page.wait_for_function(
        "() => !viewer.scene.fixedCut && !document.querySelector('#cut-lock').checked"
    )
    page.click("#cut-reset")
    page.wait_for_function("() => !viewer.scene.fixedCut && viewer.scene.sheets[1].sheet.visible")
    assert page.evaluate(POINTS) == points


@pytest.mark.parametrize("width", [320, 390])
def test_cut_tools_on_touch_do_not_cover_the_model(open_page, chiral_url, width):
    page = open_page(chiral_url, width=width, height=844, has_touch=True, is_mobile=True)
    choose(page, "language", "es")
    page.tap("#layers")
    page.tap("#marks")
    page.tap("#layers")
    page.tap("#cut")
    page.select_option("#cut-axis", "sagittal")
    page.tap("#cut-flip")
    assert page.locator("#cut-lock").is_checked()
    assert page.evaluate("""() => {
        const model = document.querySelector('#model').getBoundingClientRect();
        return document.querySelector('#trust').getBoundingClientRect().bottom <= model.top + 1
          && model.height > 200
          && ['#scene-tools', '#cut-choice', '#scene'].every(id => {
            const el = document.querySelector(id);
            return el.scrollWidth <= el.clientWidth;
          });
    }""")


@pytest.mark.parametrize("url", ["chiral_url", "oblique_url"])
def test_oblique_cut_pivots_about_the_cursor_without_a_source_image(open_page, request, url):
    page = open_page(request.getfixturevalue(url))
    points = page.evaluate(POINTS)
    _cut(page)
    normal = "viewer.scene.cut.normal.toArray()"
    base = np.array(page.evaluate(normal))
    page.select_option("#cut-kind", "oblique")
    page.locator("#cut-lock").check()
    for angle in (0, 30, 45, 90):
        page.locator("#cut-tilt").fill(str(angle))
        page.wait_for_function(
            "(a) => document.querySelector('output[for=cut-tilt]').value === a", arg=f"{angle}°"
        )
        assert abs(base @ page.evaluate(normal)) == pytest.approx(
            np.cos(np.radians(angle)), abs=1e-6
        )
        assert page.evaluate("""() => {
            const {scene, slices} = viewer;
            const [x,y,z] = slices.point;
            const pivot = scene.camera.position.clone().set(x/1000,z/1000,-y/1000);
            return Math.abs(scene.cut.distanceToPoint(pivot)) < 1e-7 &&
              scene.sheets.every(({sheet}) => !sheet.visible && !sheet.material.map);
        }""")
    assert "No image" in text(page, "#trust")
    page.locator("#cut-turn").fill("30")
    page.wait_for_function("() => document.querySelector('output[for=cut-turn]').value === '30°'")
    limits = page.evaluate("""() => {
        const {scene, slices} = viewer;
        const distances = slices.volumeCorners().map(([x,y,z]) =>
            scene.cut.distanceToPoint(scene.camera.position.clone().set(x/1000,z/1000,-y/1000)));
        return [Math.min(...distances), Math.max(...distances)];
    }""")
    sign = page.evaluate("viewer.scene.cutSign")
    start = page.evaluate("viewer.scene.cut.constant")
    for offset in (-100, 50, 100):
        page.locator("#cut-offset").fill(str(offset))
        page.wait_for_function(
            "(v) => document.querySelector('output[for=cut-offset]').value === v", arg=f"{offset}%"
        )
        expected = start - limits[int(offset * sign > 0)] * abs(offset) / 100
        assert page.evaluate("viewer.scene.cut.constant") == pytest.approx(expected, abs=1e-7)
    page.click("#cut-reset")
    assert page.locator("#cut-tilt").input_value() == "0"
    assert page.evaluate(POINTS) == points


def test_layers_change_only_the_display_and_reset(open_page, chiral_url):
    page = open_page(chiral_url, before=_spine)
    points = page.evaluate(POINTS)
    colour = "viewer.scene.colourOf('marker_right')"
    original = page.evaluate(colour)
    page.click("#layers")
    page.locator("#context-opacity").fill("8")
    assert page.evaluate(
        "viewer.scene.structures.get('block').mesh.material.opacity"
    ) == pytest.approx(0.08)
    page.click("[data-id=marker_right] .name")
    page.locator("#part-colour").fill("#623de1")
    assert page.evaluate(colour) == "#623de1"
    assert page.evaluate("viewer.slices.tint.colour") == "#623de1"
    assert (
        page.evaluate("viewer.slices.outlines.find(o => o.key === 'marker_right').colour")
        == "#623de1"
    )
    swatch = page.locator("[data-id=marker_right] .swatch")
    assert swatch.evaluate("e => e.style.backgroundColor") == "rgb(98, 61, 225)"
    assert "Custom display colours" in text(page, "#trust")
    page.locator("#colour-group").check()
    page.locator("#part-colour").fill("#716999")
    assert page.evaluate("viewer.scene.colourOf('block')") == "#716999"
    page.select_option("#palette", "system")
    assert page.evaluate(colour) == original
    page.select_option("#palette", "custom")
    assert page.evaluate(colour) == "#716999"
    page.click("#reset-colours")
    assert page.evaluate(colour) == original and page.evaluate(POINTS) == points
    assert page.evaluate("viewer.slices.tint.colour") == original
    assert not page.evaluate("Object.values(localStorage).some(v => v.includes('716999'))")


def test_custom_colours_do_not_cross_versions_or_repaint_ai(open_page, agent_url):
    page = open_page(agent_url)
    page.click("#layers")
    page.click("[data-id=block] .name")
    page.locator("#part-colour").fill("#a86bb5")
    page.locator("label:has(input[name=version][value=agent])").click()
    page.wait_for_function("() => viewer.state.version === 'agent'")
    assert page.locator("#part-colour").is_disabled()
    assert page.evaluate("viewer.scene.colourOf('block')") != "#a86bb5"
    page.locator("label:has(input[name=version][value=measured])").click()
    page.wait_for_function("() => viewer.state.version === 'measured'")
    assert page.evaluate("viewer.scene.colourOf('block')") == "#a86bb5"
