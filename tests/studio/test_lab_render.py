"""Runs the templates in Blender on the asymmetric phantom and measures the pictures.

Every expected value comes from the phantom's definition (trasluz.phantoms.chiral_block): the
block is 40 mm wide, ``marker_right`` lies on the patient's right and ``marker_anterior`` in
front. Needs the lab container and Blender.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import validate_job

from trasluz import phantoms
from trasluz.run import run_study

pytestmark = pytest.mark.lab

STUDIO = Path(validate_job.__file__).parent
TOKENS = json.loads((STUDIO.parent / "design" / "tokens.json").read_text(encoding="utf-8"))
BLUE, GREEN, ORANGE = "marker_right", "marker_anterior", "block"


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    folder = tmp_path_factory.mktemp("studio")
    phantoms.chiral_block().save(folder / "phantom")
    result = run_study(
        folder / "phantom" / "image.nii.gz",
        folder / "run",
        labels_path=folder / "phantom" / "labels.nii.gz",
        table_path=folder / "phantom" / "structures.json",
    )
    return Path(result.glb_path)


def render(model, folder, template, *, script=None, version=2, **fields):
    if not shutil.which("blender"):
        pytest.skip("Blender is not installed")
    job = {
        "template": template,
        "version": version,
        "model": str(model),
        "out_dir": str(folder / "out"),
        "width": 600,
        "height": 600,
        "samples": 16,
        **({"model_sha256": validate_job.sha256(model)} if version == 2 else {}),
        **fields,
    }
    folder.mkdir(exist_ok=True)
    (folder / "job.json").write_text(json.dumps(job))
    script = script or STUDIO / "templates" / f"{template}.py"
    command = ["blender", "-b", "--offline-mode", "--factory-startup", "--disable-autoexec"]
    command += ["--python-exit-code", "1", "-P", str(script), "--", str(folder / "job.json")]
    # The looks take their turn at the graphics card themselves: behind the queue they would wait
    # for their own command to end.
    queue = None if template in ("look", "compare") else os.environ.get("TRASLUZ_GPU_RUN")
    done = subprocess.run(
        [queue, *command] if queue else command,
        capture_output=True, text=True, check=False, timeout=600,
    )  # fmt: skip
    return done, folder / "out"


def pixels(path):
    from PIL import Image

    return np.asarray(Image.open(path).convert("RGB")).astype(float)


def columns_of(picture, key):
    """Columns where the phantom's colour for this marker is seen, whatever its shading."""
    r, g, b = np.moveaxis(picture, -1, 0)
    seen = {
        BLUE: (b > 1.1 * g) & (b > 100) & (b > 1.6 * r),
        GREEN: (g > 3 * r) & (g > 1.2 * b),
        ORANGE: (r > 3 * b) & (r > 1.3 * g) & (r > 100),
    }[key]
    return np.nonzero(seen)[1]


def test_turntable(model, tmp_path):
    done, out = render(model, tmp_path, "turntable", frames=16, fps=8)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    record = json.loads((out / "render.json").read_text())
    assert (
        record["geometry"]["unchanged"] and record["geometry"]["largest_offset_from_file_mm"] < 1e-3
    )
    assert (out / "turntable.mp4").stat().st_size > 0
    assert len(record["pictures"]) == 16

    compared = 0
    for facts in record["pictures"]:
        picture = pixels(out / facts["file"])
        assert (picture[:, [0, -1]] > 200).all(), "the model or a mark touches the border"
        letters = {i["letter"]: i["x"] for i in facts["letters"]}
        assert letters
        top = picture[: int(0.08 * 600)].min(axis=-1) < 100
        for x in letters.values():  # each letter is really drawn where the record says
            assert top[:, int(x * 600) - 12 : int(x * 600) + 12].any()
        blue = columns_of(picture, BLUE)
        if "R" in letters and len(letters) == 2 and len(blue) > 200:
            # The marker on the patient's right is on the same side of the picture as "R".
            assert (np.median(blue) - 300) * (letters["R"] - 0.5) > 0, facts["file"]
            compared += 1
    assert compared >= 8

    # From the front: right marker on the left, and sizes read off the picture are true.
    front = record["pictures"][0]
    picture, scale = pixels(out / front["file"]), front["mm_per_pixel"]
    assert np.median(columns_of(picture, BLUE)) < 200
    block = columns_of(picture, ORANGE)
    # The 40 mm block takes 41 voxels of 1 mm, because both its ends lie on voxel centres.
    filled = phantoms.chiral_block().mask(ORANGE).data.any(axis=(1, 2)).sum()
    assert filled == 41
    assert (block.max() - block.min() + 1) * scale == pytest.approx(filled, abs=3 * scale)
    dark = picture[int(0.87 * 600) : int(0.915 * 600)].max(axis=-1) < 90
    bar = max(dark.sum(axis=1))
    assert bar * scale == pytest.approx(front["scale_bar_mm"], abs=2 * scale)

    # A quarter turn on, the camera is on the patient's left: the front is on the left.
    side = record["pictures"][4]
    assert [i["letter"] for i in side["letters"]] == ["L"]
    assert np.median(columns_of(pixels(out / side["file"]), GREEN)) < 300


def test_context_keeps_the_colour_of_a_chosen_structure(model, tmp_path):
    done, out = render(
        model, tmp_path, "context", focus=[ORANGE], views=["anterior", "posterior", "inferior"]
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    stored = phantoms.chiral_block().table.by_key(ORANGE).colour
    # The face towards the camera, seen through nothing that could tint it.
    middle = pixels(out / "posterior.png")[330:350, 300:320].reshape(-1, 3)
    assert np.abs(np.median(middle, axis=0) - stored).max() < 0.12 * 255
    ratio = np.median(middle, axis=0) / max(stored)
    assert (ratio <= np.array(stored) / max(stored) + 0.02).all()
    record = json.loads((out / "render.json").read_text())
    roles = {s["key"]: s["role"] for s in record["structures"]}
    assert roles[ORANGE] == "focus" and roles[BLUE] == "context"
    # From behind and from below, left and right swap or stay as the coordinates say.
    sides = {p["view"]: {i["letter"]: i["x"] for i in p["letters"]} for p in record["pictures"]}
    assert sides["anterior"]["R"] < 0.5 < sides["anterior"]["L"]
    assert sides["posterior"]["L"] < 0.5 < sides["posterior"]["R"]
    assert sides["inferior"]["R"] < 0.5 < sides["inferior"]["L"]


def test_still_version_1_keeps_working_and_proves_its_geometry(model, tmp_path):
    done, out = render(model, tmp_path, "still", version=1, views=["anterior", "left"])
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    record = json.loads((out / "render.json").read_text())
    assert record["geometry"]["unchanged"]
    assert record["views"] == ["anterior.png", "left.png"]


@pytest.mark.parametrize(
    "damage",
    [
        "obj.data.vertices[5].co.x += 1e-7",
        "obj.modifiers.new('smooth', 'SMOOTH')",
        "obj.scale.x = -1",
    ],
)
def test_a_template_that_moves_a_vertex_fails(model, tmp_path, damage):
    """The geometry lock is worth nothing unless it is seen to fail."""
    copy = tmp_path / "studio"
    shutil.copytree(STUDIO, copy / "studio", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(STUDIO.parent / "design", copy / "design")
    script = copy / "studio" / "templates" / "turntable.py"
    line = '    if job["fps"]:\n'
    source = script.read_text(encoding="utf-8")
    assert source.count(line) == 1
    spoil = f"    obj = studio.objects['{ORANGE}']; {damage}; bpy.context.view_layer.update()\n"
    script.write_text(source.replace(line, spoil + line), encoding="utf-8")
    done, out = render(model, tmp_path / "job", "turntable", script=script, frames=4, samples=1)
    assert done.returncode == 1
    assert "the geometry changed inside Blender" in done.stderr
    assert not (out / "render.json").exists()


def test_refusals_inside_blender(model, tmp_path):
    for number, (fields, reason) in enumerate(
        [
            ({"hide": ["liver"]}, "no structure called liver"),
            ({"python": "import os"}, "unknown field"),
            ({"model_sha256": "0" * 64}, "SHA-256 differs"),
        ]
    ):
        done, out = render(model, tmp_path / str(number), "turntable", frames=4, **fields)
        assert done.returncode == 1
        assert reason in done.stderr
        assert not (out / "render.json").exists()


# -- looks ------------------------------------------------------------------------------------

#: The phantom's shapes under the names of a spine, so that every look has something to draw.
SPINE = {
    "block": "vertebrae_L3",
    "marker_superior": "vertebrae_L2",
    "marker_anterior": "intervertebral_disc_L3_L4",
    "marker_right": "spinal_cord",
}


@pytest.fixture(scope="module")
def spine(tmp_path_factory):
    folder = tmp_path_factory.mktemp("spine")
    phantoms.chiral_block().save(folder / "phantom")
    path = folder / "phantom" / "structures.json"
    table = json.loads(path.read_text(encoding="utf-8"))
    for structure in table["structures"]:
        structure["key"] = SPINE[structure["key"]]
    path.write_text(json.dumps(table), encoding="utf-8")
    result = run_study(
        folder / "phantom" / "image.nii.gz",
        folder / "run",
        labels_path=folder / "phantom" / "labels.nii.gz",
        table_path=path,
    )
    assert result.status == "complete", result
    return Path(result.glb_path), folder / "phantom" / "image.nii.gz"


@pytest.mark.parametrize("look", validate_job.LOOKS)
def test_every_look_keeps_the_shapes_the_sides_and_the_words(spine, tmp_path, look):
    model, image = spine
    more = {"lantern": {"focus": ["vertebrae_L3"]}, "cutaway": {"image": str(image)}}.get(look, {})
    done, out = render(
        model, tmp_path, "look", look=look, views=["anterior", "posterior_left"], samples=8, **more
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    record = json.loads((out / "render.json").read_text())
    assert record["look"] == look and record["geometry"]["unchanged"]
    assert record["geometry"]["largest_offset_from_file_mm"] < 1e-3
    front, back = record["pictures"]
    sides = [{i["letter"]: i["x"] for i in p["letters"]} for p in (front, back)]
    assert sides[0]["R"] < sides[0]["L"] and sides[1]["L"] < sides[1]["R"]
    assert front["key"], "the picture does not say what its surfaces rest on"
    picture = pixels(out / front["file"])
    assert picture[150:420, 100:500].std() > 5, "nothing was drawn"
    moved = record["geometry"].get("moved_apart_mm") or {}
    assert bool(moved) == (look == "apart")
    if moved:  # two vertebrae and a disc, straight up in equal steps. The middle one stays.
        gap = TOKENS["look"]["preset"]["apart"]["gap_mm"]
        assert sorted(by for _, _, by in moved.values()) == pytest.approx([-gap, 0, gap])
        assert all(x == y == 0 for x, y, _ in moved.values())
    # The cord lies on the patient's right: on the same side of the picture as the letter.
    if look in ("atlas", "crystal", "clay"):
        r, g, b = np.moveaxis(picture, -1, 0)
        cord = np.nonzero((r > 1.5 * b) & (g > 1.25 * b) & (r > 110))[1]
        assert len(cord) > 50 or look == "clay"
        if len(cord) > 50:
            assert np.median(cord) < 300


@pytest.mark.parametrize(
    "damage", ["obj.data.vertices[5].co.x += 1e-7", "obj.matrix_world.translation.z += 0.001"]
)
def test_a_look_that_moves_something_without_saying_so_fails(spine, tmp_path, damage):
    copy = tmp_path / "studio"
    shutil.copytree(STUDIO, copy / "studio", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(STUDIO.parent / "design", copy / "design")
    script = copy / "studio" / "templates" / "look.py"
    source, line = script.read_text(encoding="utf-8"), "    stage.finish(\n"
    assert source.count(line) == 1
    spoil = f"    import bpy; obj = stage.objects['vertebrae_L3']; {damage}; bpy.context.view_layer.update()\n"
    script.write_text(source.replace(line, spoil + line), encoding="utf-8")
    done, out = render(
        spine[0], tmp_path / "job", "look", script=script, look="apart", samples=1, views=["left"]
    )
    assert done.returncode == 1
    assert "the geometry changed inside Blender" in done.stderr
    assert not (out / "render.json").exists()


# -- a close view, a second file, and two models beside each other -----------------------------


def rewritten(source, target, change):
    """A copy of a GLB: ``change`` gets the name of each structure, its extras and its place (metres),
    may alter the last two, and returns the new name, or None to leave the structure out."""
    raw = Path(source).read_bytes()
    size = int.from_bytes(raw[12:16], "little")
    doc, kept = json.loads(raw[20 : 20 + size]), []
    for node in doc["nodes"]:
        node.setdefault("translation", [0.0, 0.0, 0.0])
        if name := change(node["name"], node["extras"], node["translation"]):
            kept.append(node | {"name": name})
    doc["nodes"], doc["scenes"] = kept, [{"nodes": list(range(len(kept)))}]
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    rest = raw[20 + size :]
    whole = (20 + len(text) + len(rest)).to_bytes(4, "little")
    target.write_bytes(raw[:8] + whole + len(text).to_bytes(4, "little") + raw[16:20] + text + rest)
    return target


def record_of(done, out):
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    return json.loads((out / "render.json").read_text())


def test_two_models_say_how_far_apart_they_are(spine, tmp_path):
    model, _ = spine

    def move(name, extras, place):
        if name == "vertebrae_L3":
            place[0] += 0.002
        return name

    other = rewritten(model, tmp_path / "other.glb", move)
    fields = {"other_model": str(other), "other_model_sha256": validate_job.sha256(other)}
    done, out = render(
        model, tmp_path / "job", "compare", **fields, run=1, other_run=2, views=["left"],
        width=1200, height=800, samples=8,
    )  # fmt: skip
    record = record_of(done, out)
    assert record["geometry"]["unchanged"] and record["other_geometry"]["unchanged"]
    # Moved by 2 mm, so no point is farther from where it was, and those on the two ends are.
    moved = record["distance"]["vertebrae_L3"]
    assert moved["largest_mm"] == pytest.approx(2, abs=0.01) and not moved["same"]
    assert moved["p95_mm"] <= 2.01
    assert all(f["same"] and f["largest_mm"] == 0 for n, f in record["distance"].items() if n != "vertebrae_L3")
    assert record["scale_ends_at_mm"] == min(s for s in TOKENS["compare"]["steps_mm"] if s >= 2)
    said = record["pictures"][0]["says"]
    assert said["titles"][:2] == ["Run 1", "Run 2"]
    assert any("all within 2" in line for line in said["legend"])
    # The third panel has the colour of the scale, the first has none.
    picture = pixels(out / "left.png")
    blue = picture[..., 2] - picture[..., 0]
    assert blue[150:500, 800:].max() > blue[150:500, :400].max() + 20


def test_a_close_pair_leaves_its_titles_and_words_on_plain_ground(spine, tmp_path):
    model, _ = spine
    fields = {"other_model": str(model), "other_model_sha256": validate_job.sha256(model)}
    done, out = render(
        model, tmp_path / "job", "compare", **fields, titled="before_and_now", close=["vertebrae_L3"],
        views=["left"], width=1200, height=736, samples=8,
    )  # fmt: skip
    record = record_of(done, out)
    assert record["pictures"][0]["says"]["titles"][:2] == ["Before", "Now"]
    # What stands around the vertebra ends before the row of titles, and before the lines below.
    picture = pixels(out / "left.png")
    for row in (0.112, 0.757):
        line = picture[round(row * picture.shape[0])].astype(int)
        assert np.abs(np.diff(line, axis=0)).max() < 12


def test_a_structure_with_another_name_is_compared_with_its_kind(spine, tmp_path):
    model, _ = spine
    names = {"vertebrae_L3": "vertebrae_L4", "vertebrae_L2": None}
    other = rewritten(model, tmp_path / "other.glb", lambda n, *_: names.get(n, n))
    fields = {"other_model": str(other), "other_model_sha256": validate_job.sha256(other)}
    done, out = render(
        model, tmp_path / "job", "compare", **fields, views=["left"], width=1200, height=800, samples=1
    )
    facts = record_of(done, out)["distance"]["vertebrae_L4"]
    assert set(facts["compared_with"]) == {"vertebrae_L2", "vertebrae_L3"}
    assert facts["largest_mm"] == pytest.approx(0, abs=1e-3)


def test_an_added_file_carries_its_words_beside_the_model(spine, tmp_path):
    """Four illustrations in a second file, and one inferred part in the first: more than four, so
    the first of each kind has its word and the caption counts the rest."""
    model, _ = spine

    def infer(name, extras, place):
        if name == "vertebrae_L2":
            extras.update(tier="D", modelled_by_ai=True, decision="inferred", basis="neighbour")
        return name

    def illustrate(name, extras, place):
        extras.update(tier="D", modelled_by_ai=True, decision="illustration")
        # Beside the others, seen from the left, and the one behind the block beside that.
        place[2] += 0.12 if name == "spinal_cord" else 0.06
        return f"{name}__drawn"

    first = rewritten(model, tmp_path / "first.glb", infer)
    more = rewritten(model, tmp_path / "more.glb", illustrate)
    done, out = render(
        first, tmp_path / "job", "look", look="atlas", views=["left"], samples=4,
        more=str(more), more_sha256=validate_job.sha256(more),
    )  # fmt: skip
    record = record_of(done, out)
    assert sum(s["key"].endswith("__drawn") for s in record["structures"]) == 4
    (picture,) = record["pictures"]
    assert sum("illustration" in n for n in picture["names"]) == 1
    assert sum("inferred" in n for n in picture["names"]) == 1
    said = " ".join(picture["key"])
    assert "XXX Illustration, not your anatomy: 4" in said and "Inferred, not seen in the images: 1" in said


def test_a_close_view_frames_the_structure(spine, tmp_path):
    model, _ = spine
    found = {}
    for name, close in (("far", []), ("near", ["intervertebral_disc_L3_L4"])):
        done, out = render(
            model, tmp_path / name, "look", look="clay", views=["left"], samples=1, close=close
        )
        record = record_of(done, out)
        assert record["close"] == close and record["geometry"]["unchanged"]
        found[name] = record["pictures"][0]["mm_per_pixel"]
    assert found["near"] < 0.7 * found["far"]


def test_a_separate_part_is_not_left_out(spine, tmp_path):
    """What the merge calls "vertebrae_L3__beyond" is bone as the vertebra is, in every arrangement."""
    model, _ = spine

    def beyond(name, extras, place):
        extras.update(tier="D", modelled_by_ai=True, decision="illustration")
        place[2] += 0.06
        return "vertebrae_L3__beyond" if name == "vertebrae_L3" else None

    more = rewritten(model, tmp_path / "more.glb", beyond)
    for look in ("apart", "cutaway"):
        done, out = render(
            model, tmp_path / look, "look", look=look, views=["left"], samples=1,
            more=str(more), more_sha256=validate_job.sha256(more),
        )  # fmt: skip
        record = record_of(done, out)
        assert "vertebrae_L3__beyond" not in record["left_out"]
        assert "XXX Illustration, not your anatomy: 1" in " ".join(record["pictures"][0]["key"])


def test_what_is_around_the_spine_is_faint_or_left_out(spine, tmp_path):
    model, _ = spine
    for look, missing in (("atlas", []), ("apart", ["vertebrae_L2"])):
        done, out = render(
            model, tmp_path / look, "look", look=look, views=["left"], samples=1, around=["vertebrae_L2"]
        )
        record = record_of(done, out)
        assert record["around"] == ["vertebrae_L2"]
        assert ("vertebrae_L2" in record["left_out"]) == bool(missing)
        assert record["pictures"][0]["names"] == ["L3"] and record["geometry"]["unchanged"]
