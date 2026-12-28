"""One point in every view, the slabs of the other slices, and two versions on the images, on an exam
of the direction phantom. Sizes and places are those of ``exam.py``."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import numpy as np
import pytest

from .conftest import pixels
from .exam import BUMPS, CORONAL_STEP_MM, SAGITTAL_MM, TILT_DEG, TILTED_MM

SAGITTAL, TILTED, CORONAL = "s01-1", "s02-1", "s03-1"
#: Half a millimetre of the surface that follows the voxels, and rounding.
NEAR = 1.0


def clinician(page):
    page.locator("input[name=mode][value=clinician]").check(force=True)
    page.wait_for_timeout(300)


def go(page, *point):
    page.evaluate("(p) => viewer.goTo(p)", list(point))
    page.wait_for_timeout(200)


def open_series(page, *names):
    page.locator("#series-choice summary").click()
    for name in names:
        page.locator(f"#series-list input[value='{name}']").check()
    page.wait_for_function(
        "(names) => names.every((n) => viewer.others.get(n)?.data)", arg=list(names), timeout=30_000
    )
    page.wait_for_timeout(200)


def caption(page, name) -> str:
    return page.locator(f"[data-series='{name}'] figcaption").inner_text()


def place(page, name) -> dict:
    return page.evaluate("(n) => viewer.others.get(n).place", name)


def empty(page, canvas) -> bool:
    return page.evaluate(
        "(name) => { const c = document.querySelector(name);"
        "return c.getContext('2d').getImageData(0, 0, c.width, c.height).data.every((v) => v === 0); }",
        canvas,
    )


def view_of(page):
    """Each plane of the model's own series: where the point is, and how thick its pictures are."""
    return page.evaluate("viewer.slices.tiles().map((t) => [t.plane, t.place, t.stack.thickness, t.stack.from])")


@pytest.fixture
def page(open_page, exam_url):
    page = open_page(exam_url)
    clinician(page)
    return page


# -- what the server says ------------------------------------------------------------------------


def ask(url, path):
    try:
        with urllib.request.urlopen(url + path, timeout=60) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, None


def test_the_largest_changes_are_the_bumps_that_were_made(exam, exam_url):
    """The block of the AI version has two spikes, of 3 mm and of 1.5 mm. All else is as it was."""
    status, said = ask(exam_url, "study/changes.json?key=block")
    assert status == 200 and said["only_in"] is None
    assert len(said["places"]) == len(BUMPS)
    for got, (tip, height) in zip(said["places"], exam[1], strict=True):
        assert got["mm"] == pytest.approx(height, abs=1e-3)
        np.testing.assert_allclose(got["point"], tip, atol=1e-3)
        assert got["on"] == "b"
    assert ask(exam_url, "study/changes.json?key=marker_superior")[1]["places"] == []
    assert ask(exam_url, "study/changes.json?key=nothing")[1]["only_in"] == "neither"
    for bad in ("", "?key=", "?key=../model", "?key=b%20c"):
        assert ask(exam_url, f"study/changes.json{bad}")[0] == 404


def test_without_a_second_version_there_is_no_change(chiral_url):
    assert ask(chiral_url, "study/changes.json?key=block")[0] == 404


def test_the_series_that_share_the_coordinates_of_the_model(exam_url):
    said = ask(exam_url, "study/manifest.json")[1]
    own, *more = said["series"]
    assert (own["id"], own["file"]) == (SAGITTAL, None)
    assert [s["id"] for s in more] == [TILTED, CORONAL]
    assert [(s["slice_thickness_mm"], s["slice_spacing_mm"]) for s in said["series"]] == [
        SAGITTAL_MM, pytest.approx(TILTED_MM), (None, CORONAL_STEP_MM),
    ]  # fmt: skip
    # The fourth series has coordinates of its own: a place in it is another place in the body.
    assert said["series_elsewhere"] == 1
    with urllib.request.urlopen(exam_url + f"study/{more[0]['file']}", timeout=30) as answer:
        assert answer.status == 200


# -- one point in every view ---------------------------------------------------------------------


def test_every_series_goes_to_the_point_and_says_where_it_is(page):
    """The point is 1 mm to the left of a sagittal slice and 2.5 mm behind a coronal one."""
    open_series(page, TILTED, CORONAL)
    go(page, 1, 2.5, 0)
    tiles = {plane: (at, thick, source) for plane, at, thick, source in view_of(page)}
    assert abs(tiles["sagittal"][0]["off"]) == pytest.approx(1, abs=1e-6) and tiles["sagittal"][1] == 4
    # The other two planes of the model's series are put together from its slices.
    assert {tiles[p][2] for p in ("axial", "coronal")} == {"voxel"}
    at = place(page, CORONAL)
    assert (at["where"], at["slice"], abs(at["off"])) == ("slice", 6, pytest.approx(2.5, abs=1e-4))
    assert "image 7 of 13" in caption(page, CORONAL) and "2.5 mm from the slice centre" in caption(page, CORONAL)
    assert "thickness not stated; slice spacing 6 mm" in caption(page, CORONAL)
    # The tilted slices go through the middle of the phantom. Their normal is (0, -sin, cos).
    off = -2.5 * np.sin(np.radians(TILT_DEG))
    at = place(page, TILTED)
    assert (at["slice"], abs(at["off"])) == (4, pytest.approx(abs(off), abs=1e-3))
    assert "slice 3 mm thick" in caption(page, TILTED)
    words = page.locator("#views-at").inner_text()
    assert "MR · sagittal (s01-1)" in words
    assert "Sagittal: image 9 of 17 · point 1 mm from the slice centre · slice 4 mm thick" in words


def test_a_series_that_does_not_cover_the_point_shows_no_slice(page):
    """The upper marker is at z = 34. The tilted slices end about 18 mm above the middle."""
    open_series(page, TILTED, CORONAL)
    go(page, 0, 0, 34)
    assert place(page, TILTED)["where"] == "outside"
    pane = page.locator(f"[data-series='{TILTED}']")
    assert pane.locator(".missed").inner_text() == "This series does not cover the point."
    assert "image" not in caption(page, TILTED)
    assert empty(page, f"[data-series='{TILTED}'] canvas"), "nothing but the message"
    assert not empty(page, f"[data-series='{CORONAL}'] canvas")
    assert all(b.is_disabled() for b in pane.locator("button").all())
    go(page, 0, 0, 0)
    assert pane.locator(".missed").is_hidden() and "image 5 of 9" in caption(page, TILTED)


def test_a_point_outside_the_series_of_the_model(page):
    """The sagittal slices end 42.5 mm to each side, the coronal pictures 50 mm."""
    open_series(page, CORONAL)
    go(page, 47, 0, 0)
    assert page.evaluate("viewer.slices.outside") is True
    assert "This series does not cover the point." in page.locator("#views-at").inner_text()
    assert page.locator("#tiles .missed").first.is_visible()
    assert place(page, CORONAL)["where"] == "slice"
    go(page, 0, 0, 0)
    assert page.evaluate("viewer.slices.outside") is False


def test_a_click_in_one_series_moves_the_others(page):
    """14 mm to the left and 6 mm up on the coronal slice at y = 0 is inside the block."""
    open_series(page, TILTED, CORONAL)
    go(page, 0, 0, 0)
    box = page.locator(f"[data-series='{CORONAL}'] canvas").bounding_box()
    at = page.evaluate(
        """(name) => { const v = viewer.others.get(name);
        const i = v.place; return v.toScreen(i.column + 14, i.row - 6); }""", CORONAL)  # fmt: skip
    page.mouse.click(box["x"] + at[0], box["y"] + at[1])
    page.wait_for_timeout(200)
    np.testing.assert_allclose(page.evaluate("viewer.slices.point"), [14, 0, 6], atol=NEAR)
    assert page.evaluate("viewer.state.selected") == "block"
    # To the left is to the right of the picture, seen from the front.
    letters = page.locator(f"[data-series='{CORONAL}'] .letter")
    assert letters.all_inner_texts() == ["R", "L", "S", "I"]
    page.locator(f"[data-series='{CORONAL}'] button[data-step='1']").click()
    page.wait_for_timeout(200)
    assert abs(page.evaluate("viewer.slices.point")[1]) == pytest.approx(CORONAL_STEP_MM, abs=1e-3)


def test_a_click_on_the_model_sets_the_point_in_every_series(page):
    open_series(page, CORONAL)
    page.evaluate("viewer.scene.view('front')")
    page.wait_for_timeout(200)
    image = pixels(page, "#model")
    y, x = np.nonzero((image[:, :, 2] > 180) & (image[:, :, 0] < 120))  # only marker_right is blue
    box = page.locator("#model").bounding_box()
    page.mouse.click(box["x"] + np.median(x), box["y"] + np.median(y))
    page.wait_for_timeout(300)
    assert page.evaluate("viewer.state.selected") == "marker_right"
    # Its front is at y = -4, a coronal slice every 6 mm: the nearest is the one at y = -6.
    point = page.evaluate("viewer.slices.point")
    assert point[1] == pytest.approx(-4, abs=NEAR)
    at = place(page, CORONAL)
    middle = -6 if point[1] < -3 else 0
    assert abs(at["off"]) == pytest.approx(abs(point[1] - middle), abs=1e-3)


# -- the slabs -----------------------------------------------------------------------------------


def test_the_band_of_another_series_is_as_thick_as_its_slices(page):
    """In the coronal pictures of 1 mm pixels a sagittal slice is a band of 4 columns, although the
    slices are 5 mm apart. Without a stated thickness the band of a coronal slice is 6 mm."""
    open_series(page, CORONAL, TILTED)
    go(page, 0, 0, 0)
    width = """async ([here, there]) => {
      const { bandOf } = await import('/js/slab.js');
      const views = [...viewer.slices.frames(), ...[...viewer.others.values()].map((v) => v.frame())];
      const named = (n) => views.find((f) => (f.plane ?? f.id) === n);
      const band = bandOf(named(here), named(there));
      return band && band.area;
    }"""
    area = np.array(page.evaluate(width, [CORONAL, "sagittal"]))
    assert np.ptp(area[:, 0]) == pytest.approx(SAGITTAL_MM[0], abs=1e-4)
    area = np.array(page.evaluate(width, [TILTED, CORONAL]))
    assert np.ptp(area[:, 1]) == pytest.approx(CORONAL_STEP_MM / np.cos(np.radians(TILT_DEG)), abs=1e-3)


def test_the_images_can_be_seen_with_nothing_drawn_on_them(page):
    open_series(page, CORONAL)
    go(page, 0, 0, 0)
    pane = f"[data-series='{CORONAL}'] canvas"

    def coloured():
        image = pixels(page, pane)
        return int((np.ptp(image, axis=2) > 30).sum())

    drawn = pixels(page, "#overlay")
    assert coloured() > 100
    page.locator("#bare").check()
    page.wait_for_timeout(300)
    assert coloured() == 0
    assert (pixels(page, "#overlay") != drawn).any()
    assert empty(page, "#overlay")


def test_a_close_up_has_the_point_in_the_middle_and_the_images_where_they_belong(page):
    """marker_right is 8.8 mm high around z = 0. In the coronal picture its bright rows must come out
    there, by the mapping that places outlines and clicks, whole and four times closer."""
    open_series(page, CORONAL)
    page.locator("#bare").check()
    page.evaluate("viewer.slices.setContrast(0, 200)")
    go(page, -32, 0, 0)

    def tile():
        return page.evaluate(
            "() => { const t = viewer.slices.tiles().find((t) => t.plane === 'coronal');"
            "return { x: t.x, y: t.y, w: t.w, h: t.h, at: t.toScreen(t.place.column, t.place.row),"
            " z0: t.toPatient(t.x, t.y)[2], z1: t.toPatient(t.x, t.y + t.h)[2] }; }"
        )

    page.evaluate("document.querySelector('#tiles').style.visibility = 'hidden'")
    sizes = []
    for close in (False, True):
        page.locator("#close-up").set_checked(close)
        page.wait_for_timeout(400)
        t = tile()
        grey = pixels(page, "#images").mean(axis=2)
        column = grey[round(t["y"]) : round(t["y"] + t["h"]), round(t["at"][0])]
        rows = np.nonzero(column > 128)[0]
        z = t["z0"] + (np.array([rows.min(), rows.max() + 1]) / t["h"]) * (t["z1"] - t["z0"])
        np.testing.assert_allclose(z, [4.4, -4.4], atol=1.1)
        sizes.append(len(rows))
    assert sizes[1] / sizes[0] == pytest.approx(4, rel=0.15)
    np.testing.assert_allclose(t["at"], [t["x"] + t["w"] / 2, t["y"] + t["h"] / 2], atol=0.5)
    middle = page.evaluate(
        "(n) => { const v = viewer.others.get(n);"
        "return [v.toScreen(v.place.column, v.place.row), [v.stage.clientWidth / 2, v.stage.clientHeight / 2]]; }",
        CORONAL,
    )
    np.testing.assert_allclose(middle[0], middle[1], atol=0.5)


# -- two versions --------------------------------------------------------------------------------


def test_the_outlines_of_two_versions(page):
    page.locator("#compare").check()
    page.wait_for_function("() => viewer.versions.surfaces")
    page.wait_for_timeout(300)
    legend = page.locator("#two-legend").inner_text()
    assert "Measured model" in legend and "not measured" in legend
    lines = page.locator("#two-legend .line")
    styles = [lines.nth(n).evaluate("(e) => getComputedStyle(e).borderTopStyle") for n in (0, 1)]
    assert styles == ["solid", "dashed"]


def test_going_to_the_largest_change_and_the_next(page, exam):
    open_series(page, CORONAL)
    page.locator("#compare").check()
    page.wait_for_function("() => viewer.versions.surfaces")
    assert page.locator("#change-largest").is_disabled()
    page.locator("[data-id=block]").click()
    tips = exam[1]
    page.locator("#change-largest").click()
    page.wait_for_function("() => document.querySelector('#change-at').textContent.includes('mm')", timeout=60_000)
    words = page.locator("#change-at").inner_text()
    assert "3 mm" in words and "1 of 2" in words and "not an error" in words
    np.testing.assert_allclose(page.evaluate("viewer.slices.point"), tips[0][0], atol=1e-2)
    assert page.locator("#close-up").is_checked(), "3 mm cannot be seen on a whole image"
    page.locator("#change-next").click()
    page.wait_for_timeout(200)
    assert "1.5 mm" in page.locator("#change-at").inner_text()
    np.testing.assert_allclose(page.evaluate("viewer.slices.point"), tips[1][0], atol=1e-2)
    assert page.locator("#change-next").is_disabled()
    # The coronal series is at the slice nearest to the second spike.
    assert place(page, CORONAL)["where"] == "slice"
    page.locator("[data-id=marker_superior]").click()
    assert "mm" not in page.locator("#change-at").inner_text()
    page.locator("#change-largest").click()
    page.wait_for_function("() => document.querySelector('#change-at').textContent.includes('same')", timeout=60_000)


# -- the rest of the viewer stays as it was ------------------------------------------------------


def test_one_series_and_one_version_have_no_controls_for_more(open_page, chiral_url):
    page = open_page(chiral_url)
    clinician(page)
    for name in ("#series-choice", "#two-versions"):
        assert page.locator(name).is_hidden()
    assert "Axial: image" in page.locator("#views-at").inner_text()


def test_the_simple_view_has_none_of_this(open_page, exam_url):
    page = open_page(exam_url)
    for name in ("#views-at", "#series-choice", "#two-versions", "#bare", "#series-views"):
        assert page.locator(name).is_hidden(), name
    assert "mm" not in page.locator("main").inner_text()


@pytest.mark.parametrize("language", ["en", "es"])
def test_on_a_phone_nothing_is_cut_off(open_page, exam_url, language):
    page = open_page(exam_url, width=390, height=844, has_touch=True)
    page.locator(f"input[name=language][value={language}]").check(force=True)
    clinician(page)
    open_series(page, TILTED, CORONAL)
    page.locator("#compare").check()
    page.wait_for_function("() => viewer.versions.surfaces")
    page.wait_for_timeout(300)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    for name in (TILTED, CORONAL):
        box = page.locator(f"[data-series='{name}'] canvas").bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 390 and box["height"] > 150
    unnamed = page.evaluate(
        "[...document.querySelectorAll('button, input, select')].filter((e) => e.checkVisibility()"
        " && !e.getAttribute('aria-label') && !e.textContent.trim() && !e.labels?.length).length"
    )
    assert unnamed == 0


def test_cut_suspends_without_coverage_and_resumes_at_the_new_point(page):
    page.locator("#cut").check()
    go(page, 0, 0, 0)
    assert page.evaluate("!!viewer.scene.cut")
    for x, reason in [(47, "outside"), (2.5, "between")]:
        go(page, x, 0, 0)
        assert page.evaluate(
            "viewer.scene.cut === null && viewer.scene.sheets.every(s => !s.sheet.visible)"
        )
        assert page.locator("#cut-at").is_disabled()
        assert page.locator("#cut-image").inner_text() == ""
        assert reason in page.locator("#trust").inner_text()
        assert page.locator("#cut").is_checked()
        go(page, 5, 0, 0)
        assert page.evaluate("viewer.scene.sheets.every(s => s.sheet.visible)")
        assert page.evaluate("Math.abs(viewer.scene.cut.constant)") == pytest.approx(0.005)
        assert page.locator("#cut-at").is_enabled()
