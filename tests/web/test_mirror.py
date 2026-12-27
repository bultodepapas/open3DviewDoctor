"""The mirror test of the viewer: is anything drawn on the wrong side?

The phantom is defined in patient coordinates, so where its markers belong is known from
its definition: ``marker_right`` on the patient's right, ``marker_anterior`` in front,
``marker_superior`` towards the head. The tests look at the pixels Chrome drew, not at the
viewer's own numbers, and compare three things: the pixels, the letters shown next to them,
and what a person standing there would see.

One marker is not enough. If both the picture and its letters were mirrored, "the right
marker is next to the R" would still hold. In 3D the three markers together settle it,
because which one hides the block gives the depth: no rotation can turn the block into its
mirror image. In a single slice there is no depth, so the tests also fix which way round
the slices are shown.

What this proves: from the run folder to the screen, the viewer mirrors nothing, on a
plain grid and on a turned, left-handed one. What it does not prove: that the scan was
read the right way round (tests/ingest), that the exported file is (tests/export), or that
a segmentation model named the sides correctly (gate 2).
"""

from __future__ import annotations

import numpy as np
import pytest

from .conftest import pixels

COLOURS = {  # trasluz.phantoms.generate
    "block": (230, 159, 0),
    "marker_right": (86, 180, 233),
    "marker_anterior": (0, 158, 115),
    "marker_superior": (240, 228, 66),
}
GREY = {"block": 100, "marker_right": 200, "marker_anterior": 300, "marker_superior": 400}
TILE_LETTERS = """() => Object.fromEntries([...document.querySelectorAll('.tile .letter')]
  .filter((n) => n.textContent).map((n) => {
    const a = n.getBoundingClientRect();
    const b = document.querySelector('#images').getBoundingClientRect();
    return [n.textContent, [a.x + a.width / 2 - b.x, a.y + a.height / 2 - b.y]];
  }))"""


def spots_3d(page) -> dict[str, tuple[np.ndarray, int]]:
    """Where each structure's colour is on screen: its middle (x right, y down) and its size."""
    image = pixels(page, "#model")
    strong = image.max(axis=2) - image.min(axis=2) > 60
    # Light changes brightness, not the share of each colour channel.
    share = image / np.maximum(image.sum(axis=2, keepdims=True), 1)
    names = list(COLOURS)
    wanted = np.array([COLOURS[n] for n in names], dtype=float)
    wanted /= wanted.sum(axis=1, keepdims=True)
    nearest = np.linalg.norm(share[:, :, None] - wanted, axis=3).argmin(axis=2)
    found = {}
    for n, name in enumerate(names):
        y, x = np.nonzero(strong & (nearest == n))
        if len(x) > 80:
            found[name] = (np.array([x.mean(), y.mean()]), len(x))
    return found


def seen_from(page, side: str) -> dict:
    page.evaluate("(side) => { viewer.scene.view(side); viewer.scene.setCursor(null); }", side)
    return spots_3d(page)


def check_front(found: dict) -> None:
    block = found["block"][0]
    assert found["marker_right"][0][0] < block[0] - 50, "the patient's right is on the viewer's left"
    assert found["marker_superior"][0][1] < block[1] - 50, "the head is up"
    assert "marker_anterior" in found, "the front marker is between the viewer and the block"


def test_from_the_front(open_page, chiral_url):
    check_front(seen_from(open_page(chiral_url), "front"))


def test_from_behind(open_page, chiral_url):
    found = seen_from(open_page(chiral_url), "back")
    assert found["marker_right"][0][0] > found["block"][0][0] + 50
    assert found["marker_superior"][0][1] < found["block"][0][1] - 50
    assert "marker_anterior" not in found, "the block hides the front marker"


def test_from_the_patients_right(open_page, chiral_url):
    """Standing at the patient's right hand, facing the patient: their front is to the right."""
    found = seen_from(open_page(chiral_url), "right")
    assert found["marker_anterior"][0][0] > found["block"][0][0] + 50
    assert "marker_right" in found, "the right marker is between the viewer and the block"


def test_the_letters_of_the_3d_view_point_at_the_markers(open_page, chiral_url):
    page = open_page(chiral_url)
    for sideways, up in [(0, 0), (40, 25), (130, -30), (-110, 40)]:
        page.evaluate("([a, b]) => { viewer.scene.view('front'); viewer.scene.turn(a, b); }", [sideways, up])
        found = spots_3d(page)
        letters = {d["letter"]: d for d in page.evaluate("viewer.scene.directionsOnScreen()")}
        checked = 0
        for letter, name in {"R": "marker_right", "A": "marker_anterior", "S": "marker_superior"}.items():
            shown = np.array([letters[letter]["x"], letters[letter]["y"]])
            # Partly hidden, or pointing at the viewer: its place on screen says little.
            if name not in found or found[name][1] < 1500 or np.linalg.norm(shown) < 0.6:
                continue
            to_marker = found[name][0] - found["block"][0]
            cosine = shown @ to_marker / np.linalg.norm(shown) / np.linalg.norm(to_marker)
            # A mirrored letter would point the other way: a cosine below zero.
            assert cosine > 0.8, f"{letter} at {sideways}, {up}"
            checked += 1
        assert checked >= 1


def test_the_check_catches_a_mirrored_mesh(open_page, chiral_url):
    page = open_page(chiral_url)
    page.evaluate("for (const s of viewer.scene.structures.values()) s.mesh.scale.x = -1")
    with pytest.raises(AssertionError, match="right is on the viewer's left"):
        check_front(seen_from(page, "front"))


def spots_2d(page, plane: str, points: dict[str, float]) -> tuple[dict, dict]:
    """Middle of each structure in a slice, told apart by its grey level, and the letters."""
    page.evaluate(
        """(plane) => { viewer.slices.setPlanes(plane); viewer.slices.setContrast(0, 400);
             document.querySelector('#overlay').style.visibility = 'hidden';
             document.querySelector('#tiles').style.visibility = 'visible'; }""",
        plane,
    )
    page.wait_for_timeout(300)
    letters = page.evaluate(TILE_LETTERS)
    page.evaluate("document.querySelector('#tiles').style.visibility = 'hidden'")
    image = pixels(page, "#images")
    grey = image.mean(axis=2)
    found = {}
    for name, value in points.items():
        y, x = np.nonzero(np.abs(grey - 255 * value / 400) < 6)
        if len(x) > 60:
            found[name] = np.array([np.median(x), np.median(y)])
    return found, {k: np.array(v) for k, v in letters.items()}


PLANES = {
    # plane: (marker shown at the left, marker shown at the top)
    "axial": ("marker_right", "marker_anterior"),
    "coronal": ("marker_right", "marker_superior"),
    "sagittal": ("marker_anterior", "marker_superior"),
}
LETTER = {"marker_right": "R", "marker_anterior": "A", "marker_superior": "S"}


def check_plane(page, plane: str) -> None:
    left, top = PLANES[plane]
    found, letters = spots_2d(page, plane, {n: GREY[n] for n in ("block", left, top)})
    assert set(found) == {"block", left, top}
    for name, axis in ((left, 0), (top, 1)):
        step = found[name] - found["block"]
        assert step[axis] < -15 and abs(step[1 - axis]) < 15, f"{name} in the {plane} plane"
        own = np.linalg.norm(letters[LETTER[name]] - found[name])
        others = [np.linalg.norm(at - found[name]) for k, at in letters.items() if k != LETTER[name]]
        assert own < min(others), f"{name} is nearest to its own letter in the {plane} plane"


@pytest.mark.parametrize("plane", PLANES)
def test_the_slices_and_their_letters(open_page, chiral_url, plane):
    check_plane(open_page(chiral_url), plane)


def test_the_check_catches_a_mirrored_slice(open_page, chiral_url):
    page = open_page(chiral_url)
    page.evaluate("document.querySelector('#images').style.transform = 'scaleX(-1)'")
    with pytest.raises(AssertionError, match="marker_right in the axial plane"):
        check_plane(page, "axial")


def test_a_turned_left_handed_grid(open_page, oblique_url, oblique):
    """The volume, the label map and the surface agree when the grid follows no patient axis."""
    page = open_page(oblique_url)
    for plane in PLANES:
        for name, grey in GREY.items():
            page.evaluate("(plane) => { document.querySelector('#overlay').style.visibility = '';"
                          "viewer.slices.setPlanes(plane); }", plane)
            page.locator(f"[data-id={name}]").click()
            page.wait_for_timeout(200)
            spot = page.evaluate(
                """() => { const s = viewer.slices; const [t] = s.tiles(); const at = s.crosshair();
                     let best = [Infinity];
                     for (let x = t.x; x < t.x + t.w; x++) for (let y = t.y; y < t.y + t.h; y++) {
                       const p = t.toPatient(x + 0.5, y + 0.5);
                       const d = Math.hypot(...p.map((v, n) => v - at[n]));
                       if (d < best[0]) best = [d, x, y];
                     } return best; }"""
            )
            page.evaluate("""() => { viewer.slices.setContrast(0, 400);
                document.querySelector('#overlay').style.visibility = 'hidden';
                document.querySelector('#tiles').style.visibility = 'hidden'; }""")
            image = pixels(page, "#images")
            value = image[int(spot[2]), int(spot[1])].mean()
            assert abs(value - 255 * grey / 400) < 8, f"{name}, {plane}"
