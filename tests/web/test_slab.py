"""Where a slice of one series lies in the picture of another. Every expected number follows from
the planes that a test defines; pixels have whole numbers at their centres."""

from __future__ import annotations

import numpy as np
import pytest

AXIAL = np.eye(3)
#: Columns: to the back, down, and from slice to slice to the left.
SAGITTAL = np.array([[0, 1, 0], [0, 0, -1], [1, 0, 0]], dtype=float).T
SHOW = """async ([here, k, there, m]) => {
  const s = await import('/js/slab.js');
  return s.bandOf(s.frameOf(s.stackOf(here), k), s.frameOf(s.stackOf(there), m));
}"""
PLACE = """async ([stack, point]) => {
  const s = await import('/js/slab.js');
  const { from, thickness, spacing } = s.stackOf(stack);
  return { ...s.placeIn(s.stackOf(stack), point), from, thickness, spacing };
}"""


def stack(axes, origin, *, pixel=1.0, step=1.0, shape=(101, 101, 21), thickness=None, shear=(0, 0, 0)):
    affine = np.eye(4)
    affine[:3, :3] = np.asarray(axes) * [pixel, pixel, step]
    affine[:3, 2] += shear
    affine[:3, 3] = origin
    return {"toPatient": affine.tolist(), "shape": list(shape), "axis": 2, "thickness": thickness}


def tilted(deg):
    """Axial slices turned about the left-right axis."""
    a = np.radians(deg)
    return np.array([[1, 0, 0], [0, np.cos(a), np.sin(a)], [0, -np.sin(a), np.cos(a)]]).T


@pytest.fixture(scope="module")
def page(chrome, chiral_url):
    context = chrome.new_context()
    page = context.new_page()
    page.goto(chiral_url)
    yield page
    context.close()


def band(page, here, k, there, m):
    return page.evaluate(SHOW, [here, k, there, m])


def place(page, one, point):
    return page.evaluate(PLACE, [one, list(point)])


def box(points):
    return [*np.min(points, axis=0), *np.max(points, axis=0)]


#: x from -50 to 50, y from -50 to 50; sagittal pictures of 0.5 mm pixels, y from -25, z from 25 down.
AX = stack(AXIAL, (-50, -50, -30), step=6.0, thickness=4.0, shape=(101, 101, 11))
SAG = stack(SAGITTAL, (-20, -25, 25), pixel=0.5, step=5.0, thickness=3.0, shape=(101, 101, 9))


def test_an_axial_slab_in_a_sagittal_picture(page):
    """Slice 6 is at z = 6 and 4 mm thick: z from 4 to 8, in rows of 0.5 mm that start at z = 25."""
    got = band(page, SAG, 0, AX, 6)
    np.testing.assert_allclose(box(got["area"]), [-0.5, 34, 100.5, 42], atol=1e-9)
    np.testing.assert_allclose(np.array(got["middle"])[:, 1], 38, atol=1e-9)
    # The faces in the order of the normal: the lower one, at z = 4, first.
    assert [np.array(e)[:, 1].tolist() for e in got["edges"]] == [pytest.approx([42, 42]), pytest.approx([34, 34])]


def test_a_sagittal_slab_in_an_axial_picture_ends_with_its_images(page):
    """Slice 3 is at x = -5, 3 mm thick. Its images reach from y = -25.25 to y = 25.25."""
    got = band(page, AX, 5, SAG, 3)
    np.testing.assert_allclose(box(got["area"]), [43.5, 24.75, 46.5, 75.25], atol=1e-9)
    np.testing.assert_allclose(np.array(got["middle"])[:, 0], 45, atol=1e-9)
    # The axial slice at z = 30 is above the sagittal images, which end at z = 25.25.
    assert band(page, AX, 10, SAG, 3) is None


@pytest.mark.parametrize("deg", [10, -35, 60])
def test_a_tilted_slab_is_wider_and_leans(page, deg):
    """Through a sagittal picture a slab of thickness t passes at its angle. It is t across, so
    t / cos(angle) along the rows' direction."""
    there = stack(tilted(deg), -tilted(deg) @ [50, 50, 0], thickness=4.0, shape=(101, 101, 1))
    got = band(page, SAG, 4, there, 0)
    a, b = np.array(got["middle"]) * 0.5 + [-25, 0]  # y in mm, and mm below z = 25
    along = (b - a) / np.linalg.norm(b - a)
    # Down the picture is towards the feet, so a slab that rises to the back runs up.
    assert along[1] / along[0] == pytest.approx(-np.tan(np.radians(deg)))
    lower, upper = (np.array(e) * 0.5 for e in got["edges"])
    across = np.array([-along[1], along[0]])
    assert abs((upper[0] - lower[0]) @ across) == pytest.approx(4.0)


def test_a_mirrored_grid_gives_the_same_place_in_the_patient(page):
    """The same slab with its columns counted from the other side, and its slices from the top."""
    plain = band(page, SAG, 0, AX, 6)
    flipped = stack(AXIAL * [-1, 1, -1], (50, -50, 30), step=6.0, thickness=4.0, shape=(101, 101, 11))
    np.testing.assert_allclose(box(band(page, SAG, 0, flipped, 4)["area"]), box(plain["area"]), atol=1e-9)
    # And in a picture whose columns run to the left of the patient's front, the band is mirrored:
    # sagittal at x = -5, 3 mm thick, in columns that start at x = 50 and go to the right.
    got = band(page, flipped, 5, SAG, 3)
    np.testing.assert_allclose(box(got["area"]), [53.5, 24.75, 56.5, 75.25], atol=1e-9)


def test_a_sheared_stack_is_as_thick_as_it_says(page):
    """Each slice is 2 mm further to the back than the one below. The slab is still flat, and the
    distance between slices is along the normal."""
    there = stack(AXIAL, (-50, -30, -30), step=6.0, thickness=4.0, shape=(101, 41, 11), shear=(0, 2, 0))
    got = band(page, SAG, 0, there, 6)
    # y from -30 + 12 - 0.5 to -30 + 12 + 40.5, in columns of 0.5 mm from y = -25.
    np.testing.assert_allclose(box(got["area"]), [13, 34, 95, 42], atol=1e-9)
    at = place(page, there, (0, 0, 6))
    assert (at["slice"], at["row"], at["spacing"]) == (6, pytest.approx(18), pytest.approx(6))


def test_the_thickness_is_not_the_spacing(page):
    thin, thick = (stack(AXIAL, (-50, -50, -30), step=6.0, thickness=t, shape=(101, 101, 11)) for t in (1.0, 9.0))
    rows = [box(band(page, SAG, 0, one, 6)["area"]) for one in (thin, thick)]
    assert [r[3] - r[1] for r in rows] == [pytest.approx(2), pytest.approx(18)]
    unknown = stack(AXIAL, (-50, -50, -30), step=6.0, shape=(101, 101, 11))
    low = box(band(page, SAG, 0, unknown, 6)["area"])
    assert low[3] - low[1] == pytest.approx(12)
    said = place(page, unknown, (0, 0, 0))
    assert (said["from"], said["thickness"]) == ("spacing", pytest.approx(6))
    assert place(page, thin, (0, 0, 0))["from"] == "header"


def test_parallel_slices_have_no_band(page):
    assert band(page, AX, 5, stack(tilted(0.5), (-50, -50, 0), thickness=4.0), 0) is None
    assert band(page, AX, 5, AX, 5) is None


def test_a_slab_that_the_picture_only_grazes(page):
    """Its centre passes above the picture, at z = 26, and its lower face through it, at z = 24."""
    there = stack(AXIAL, (-50, -50, 26), thickness=4.0, shape=(101, 101, 1))
    got = band(page, SAG, 0, there, 0)
    np.testing.assert_allclose(box(got["area"]), [-0.5, -0.5, 100.5, 2], atol=1e-9)
    assert got["middle"] is None and got["edges"][1] is None and got["edges"][0] is not None


@pytest.mark.parametrize(
    ("point", "where", "slice_", "off"),
    [
        ((0, 0, 7.5), "slice", 6, 1.5),
        ((0, 0, 8.0), "slice", 6, 2.0),
        ((0, 0, 8.5), "gap", 6, 2.5),
        ((0, 0, 9.5), "gap", 7, -2.5),
        ((0, 0, 32.9), "gap", 10, 2.9),
        ((0, 0, 33.2), "outside", 10, 3.2),
        ((0, 0, -40), "outside", 0, -10),
        ((50.4, 0, 0), "slice", 5, 0),
        ((50.6, 0, 0), "outside", 5, 0),
    ],
)
def test_the_nearest_slice_and_whether_it_holds_the_point(page, point, where, slice_, off):
    """Slices every 6 mm from z = -30 to z = 30, 4 mm thick, and 101 pixels of 1 mm each way."""
    got = place(page, AX, point)
    assert (got["where"], got["slice"]) == (where, slice_)
    assert got["off"] == pytest.approx(off)
    assert [got["column"], got["row"]] == pytest.approx([point[0] + 50, point[1] + 50])
