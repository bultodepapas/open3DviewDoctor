"""The agents' eyes: the numbers are right, and no pixel of a study leaves without consent."""

from __future__ import annotations

import base64
import json
import struct
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest
from modeler_helpers import bumped, moved, scene

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
from agent_helpers import CLAUDE, KEY, run, session
from tools_helpers import OPEN, build, code, make_workspace, ok

from trasluz.agent import ProviderConfig
from trasluz.core.volume import Volume
from trasluz.modeler.eyes import Eyes, NotShown
from trasluz.tools import Registry, Workspace
from trasluz.tools.admin import add_phantom


def pixels(png: bytes) -> np.ndarray:
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    columns, rows = struct.unpack(">II", png[16:24])
    at, data = 8, b""
    while at < len(png):
        size = struct.unpack(">I", png[at : at + 4])[0]
        if png[at + 4 : at + 8] == b"IDAT":
            data += png[at + 8 : at + 8 + size]
        at += size + 12
    raw = np.frombuffer(zlib.decompress(data), np.uint8).reshape(rows, 1 + 3 * columns)
    return raw[:, 1:].reshape(rows, columns, 3)


def grey_share(rgb) -> float:
    """Share of the pixels that are neither black nor a colour nor nearly white (letters)."""
    low, high = rgb.min(axis=2).astype(int), rgb.max(axis=2).astype(int)
    return float(((high - low < 6) & (high > 30) & (high < 235)).mean())


# -- the looks themselves ---------------------------------------------------------------


def given(run_, *keys, change=lambda m: m):
    return {f"s{n}": (change(run_.measured(k)), k, "surface") for n, k in enumerate(keys, 1)}


def test_the_numbers_of_a_slice_are_those_of_the_phantom(run):
    eyes = Eyes(run)
    assert [(s.id, s.source, s.count) for s in eyes.series] == [("v1", True, 21)]
    _, rows = eyes.slice(given(run, "block"), scan=True)
    row = rows[0]
    assert row["outline_overlap_pct"] == 100 and row["outline_mean_mm"] < 0.4
    assert row["edge_mean_mm"] < 0.6 and row["edge_found_pct"] > 90
    _, rows = eyes.slice(given(run, "block", change=lambda m: moved(m, (2, 0, 0))), scan=True)
    assert rows[0]["outline_overlap_pct"] < 97 and rows[0]["outline_overlap_pct_before"] == 100
    assert rows[0]["edge_mean_mm"] > rows[0]["edge_mean_mm_before"]


def test_a_lump_is_seen_on_its_slice(run):
    e = run.evidence("block")
    k = int(e.slices[len(e.slices) // 2])
    index = np.argwhere(e.mask.data[:, :, k])
    spot = e.mask.index_to_patient(np.append(index[index[:, 0].argmax()][:2], k))
    _, rows = Eyes(run).montage(
        given(run, "block", change=lambda m: bumped(m, spot, 5.0, 3.0)), scan=False
    )
    worst = max(rows, key=lambda r: r["outline_p95_mm"])
    labels = np.flatnonzero((run.labels.data == run.structure("block").label).any(axis=(0, 1)))
    assert worst["slice"] == labels[len(labels) // 2] + 1


def test_without_the_scan_no_pixel_of_it_is_drawn(run):
    """The strict form: another scan under the same label map gives the very same picture."""
    eyes, other = Eyes(run), Eyes(run)
    v = other.one(None)
    noise = np.random.default_rng(0).integers(0, 900, v.volume.shape).astype(np.float32)
    v.__dict__["volume"] = Volume(noise, v.volume.affine)
    parts = given(run, "block", "ball_left")
    for look in ("slice", "montage"):
        drawn = [getattr(e, look)(parts, scan=False)[0] for e in (eyes, other)]
        assert not drawn[0].holds_scan and np.array_equal(drawn[0].rgb, drawn[1].rgb)
        drawn = [getattr(e, look)(parts, scan=True)[0] for e in (eyes, other)]
        assert drawn[0].holds_scan and not np.array_equal(drawn[0].rgb, drawn[1].rgb)
    with pytest.raises(NotShown, match="needs_scan"):
        eyes.slice(parts, scan=False, simulated=True)
    assert not eyes.surface(given(run, "block"))[0].holds_scan


@pytest.mark.parametrize(
    ("ask", "why"),
    [
        (lambda e, g: e.slice(g, series="v9", scan=True), "unknown_series"),
        (lambda e, g: e.slice(g, number=99, scan=True), "no_such_slice"),
        (lambda e, g: e.surface(g), "one_structure"),
    ],
)
def test_what_cannot_be_shown_is_refused(run, ask, why):
    with pytest.raises(NotShown) as error:
        ask(Eyes(run), given(run, "block", "ball_left"))
    assert error.value.code == why


def test_a_scan_that_is_no_ct_has_no_shadow_to_compare_with(run):
    picture, rows = Eyes(run).shadow(given(run, "block"), scan=True)
    assert not picture.holds_scan and not rows and "only a CT" in picture.facts["compared_with"]


# -- through the tools ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    root = tmp_path_factory.mktemp("looking")
    workspace = make_workspace(root, [add_phantom(root, "a", scene())], OPEN)
    build(Registry(workspace, caller="set-up"))
    return workspace


def modeller(place, name, sees=True, **policy):
    r = Registry(
        place, session=place.session(name), caller=name, policy=OPEN.model_copy(update=policy)
    )
    r.session.sees_pictures = sees
    report = ok(r.call("list_studies"))["studies"][0]["latest"]["report_id"]
    return r, ok(r.call("model_open", {"report_id": report}))["workspace_id"], report


def look(registry, space, what="slice", ids=("s1",), **more):
    return registry.call(
        "model_look", {"workspace_id": space, "structure_ids": list(ids), "what": what, **more}
    )


def as_personal(place, agreed):
    """The same workspace with its study marked as a person's own."""
    config = json.loads((place.root / "workspace.json").read_text())
    config["studies"][0] |= {"data_class": "personal", "pictures_to_provider": agreed}
    config["policy"]["data_classes"] = ["personal"]
    (place.root / "workspace.json").write_text(json.dumps(config))
    return Workspace(place.root)


def test_a_look_gives_a_picture_and_numbers(place):
    r, space, _ = modeller(place, "one")
    out = ok(look(r, space))
    assert out["picture"]["code"] == "with_scan" and out["rows"][0]["outline_overlap_pct"] == 100
    assert out["series"] == [{"id": "v1", "direction": "axial", "slices": 21, "built_from": True}]
    assert len(r.session.pictures) == 1 and grey_share(pixels(r.session.pictures[0])) > 0.2
    for what in ("montage", "surface", "shadow", "simulated"):
        assert ok(look(r, space, what))["drawn"]
    assert code(look(r, space, "surface", ("s1", "s2"))) == "no_look"
    assert code(look(r, space, "slice", part="bridge1")) == "no_look"


def test_blind_or_out_of_pictures_leaves_the_numbers(place):
    r, space, _ = modeller(place, "blind", sees=False)
    out = ok(look(r, space))
    assert out["picture"]["code"] == "cannot_see" and out["rows"] and not r.session.pictures
    r, space, _ = modeller(place, "poor", max_pictures=1)
    assert ok(look(r, space))["picture"]["code"] == "with_scan"
    out = ok(look(r, space))
    assert out["picture"]["code"] == "no_more_pictures" and out["rows"]
    assert len(r.session.pictures) == 1


def test_a_persons_own_images_need_a_consent_of_their_own(place):
    kept = (place.root / "workspace.json").read_text()
    try:
        for agreed, expected in ((False, "without_scan"), (True, "with_scan")):
            ws = as_personal(place, agreed)
            r, space, _ = modeller(ws, f"own-{int(agreed)}", data_classes=("personal",))
            out = ok(look(r, space))
            assert out["picture"]["code"] == expected
            assert (grey_share(pixels(r.session.pictures[0])) > 0.2) is agreed
            again = look(r, space, "simulated")
            assert again["ok"] is agreed
    finally:
        (place.root / "workspace.json").write_text(kept)


def test_the_policy_cannot_open_all_personal_studies_at_once():
    from pydantic import ValidationError

    from trasluz.tools import Policy

    with pytest.raises(ValidationError):
        Policy(picture_classes=("personal",))


def test_the_second_agent_looks_at_what_was_handed_in(place):
    r, space, report = modeller(place, "maker", preapproved=(*OPEN.preapproved, "model_submit"))
    given_ = {"workspace_id": space, "structure_ids": ["s1"], "operations": [{"name": "rebuild"}]}
    ok(r.call("model_apply", given_))
    other, _, _ = modeller(place, "checker")
    ok(r.call("model_submit", {"workspace_id": space}))
    found = ok(other.call("list_studies"))["studies"][0]["latest"]["report_id"]
    theirs = ok(other.call("audit_get", {"report_id": found}))["workspace_id"]
    ask = {"workspace_id": theirs, "structure_ids": ["s1"], "what": "surface"}
    assert ok(other.call("audit_look", ask))["drawn"]["before_and_now"] is True
    assert code(other.call("audit_look", ask | {"structure_ids": ["s2"]})) == "unknown_part"
    assert code(r.call("audit_look", ask | {"workspace_id": space})) == "own_work"
    assert report


# -- to the provider ---------------------------------------------------------------------------


def talk(place, config, name):
    """One question, one look, one answer. Returns the bodies that went out."""
    r, space, _ = modeller(place, name)
    ask = {"workspace_id": space, "structure_ids": ["s1"], "what": "slice"}
    chat, client = session(place, [("model_look", ask)], "OK.", registry=r, config=config)
    events = run(chat.send("Look at it."))
    return client.requests()[1]["messages"], events, client


def test_a_picture_reaches_a_claude_model_inside_the_result(place):
    messages, events, client = talk(place, CLAUDE, "claude")
    result = messages[-1]["content"][0]
    assert [b["type"] for b in result["content"]] == ["text", "image"]
    png = base64.b64decode(result["content"][1]["source"]["data"])
    assert pixels(png).shape[2] == 3
    said = next(e for e in events if e.kind == "tool_result").data
    assert said["pictures"] == 1 and base64.b64encode(png).decode() not in json.dumps(said)
    assert b"image/png" not in client.bodies[0]


def test_a_picture_follows_the_results_in_chat_completions(place):
    config = ProviderConfig("openai", "gpt-6-luna", api_key=KEY)
    messages, _, _ = talk(place, config, "openai")
    assert messages[-2]["role"] == "tool" and isinstance(messages[-2]["content"], str)
    assert messages[-1]["role"] == "user"
    assert messages[-1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")


@pytest.mark.parametrize(
    ("kind", "model", "more", "sees"),
    [
        ("deepseek", "deepseek-flash", {}, True),
        ("deepseek", "deepseek-v4-pro", {}, False),
        ("openai", "some-other-model", {}, False),
        ("openai_compatible", "local", {"base_url": "http://localhost:1"}, False),
        ("openai_compatible", "local", {"base_url": "http://localhost:1", "vision": True}, True),
    ],
)
def test_who_is_taken_to_see(kind, model, more, sees):
    assert ProviderConfig(kind, model, api_key=KEY, **more).sees_pictures is sees


def test_a_model_without_eyes_is_sent_text_alone(place):
    config = ProviderConfig("deepseek", "deepseek-v4-pro", api_key=KEY)
    messages, _, client = talk(place, config, "deepseek")
    assert messages[-1]["role"] == "tool" and b"image_url" not in client.bodies[1]
    assert "cannot_see" in messages[-1]["content"]


def test_a_stand_in_gets_the_picture_as_a_file(tmp_path):
    from trasluz.agent.messages import AssistantTurn, Request, UserTurn
    from trasluz.agent.providers.standin import StandIn

    client = StandIn(ProviderConfig("standin", "standin", exchange_dir=tmp_path))
    turns = (UserTurn(texts=("Hi",)), AssistantTurn([]),
             UserTurn((("a", '{"ok": true}'),), (), (("a", b"\x89PNG-made-up"),)))  # fmt: skip
    body = json.loads(client.encode(Request("s", [], turns)))
    client._pictures_as_files(body)
    source = body["messages"][-1]["content"][0]["content"][1]["source"]
    assert (tmp_path / source["name"]).read_bytes() == b"\x89PNG-made-up"
