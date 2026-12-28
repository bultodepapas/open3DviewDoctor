"""The privacy boundary: canaries for a path, a name and the key, in whole sessions."""

import ast
import json
import re
import socket
import subprocess
import sys
from pathlib import Path

import numpy as np
import pydicom
import pytest
from agent_helpers import (
    KEY,
    OPEN,
    Scripted,
    from_result,
    last_results,
    only,
    run,
    session,
    workspace,
)
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid

import trasluz
from trasluz.agent import ChatSession, ProviderConfig
from trasluz.agent.messages import ProviderError
from trasluz.agent.privacy import holds_private_text
from trasluz.phantoms import chiral_block
from trasluz.tools import FileApprovals, Policy, Registry, StudyEntry, Workspace, WorkspaceConfig
from trasluz.tools.admin import add_phantom, save_config

FOLDER, NAME, TEXT = "CANARYFOLDER", "CANARY^NAME", "CANARY series text"
ROOT = Path(trasluz.__file__).parent


def write_ct(folder):
    """A small CT with a canary in every field that names somebody or something."""
    folder.mkdir(parents=True)
    study, series, frame = generate_uid(), generate_uid(), generate_uid()
    for k in range(12):
        meta = FileMetaDataset()
        meta.MediaStorageSOPClassUID, meta.MediaStorageSOPInstanceUID = (
            CTImageStorage,
            generate_uid(),
        )
        meta.TransferSyntaxUID = ExplicitVRLittleEndian
        ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
        ds.SOPClassUID, ds.SOPInstanceUID = CTImageStorage, meta.MediaStorageSOPInstanceUID
        ds.PatientName, ds.PatientID, ds.InstitutionName = NAME, "CANARY-ID", "CANARY CLINIC"
        ds.PatientBirthDate = ds.StudyDate = "19010203"
        ds.SeriesDescription = ds.StudyDescription = ds.ProtocolName = TEXT
        ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.FrameOfReferenceUID = study, series, frame
        ds.Modality, ds.SeriesNumber, ds.InstanceNumber = "CT", 1, k + 1
        ds.ImageType = ["ORIGINAL", "PRIMARY", "AXIAL"]
        ds.ImagePositionPatient, ds.ImageOrientationPatient = [0, 0, 2 * k], [1, 0, 0, 0, 1, 0]
        ds.PixelSpacing, ds.SliceThickness = [1, 1], 2
        ds.Rows = ds.Columns = 32
        ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
        ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 16, 15, 1
        ds.RescaleSlope, ds.RescaleIntercept = 1, 0
        ds.PixelData = np.full((32, 32), k, "<i2").tobytes()
        pydicom.dcmwrite(folder / f"CANARYFILE{k}.dcm", ds, enforce_file_format=True)


def everything_written(root):
    return b"".join(p.read_bytes() for p in root.rglob("*") if p.is_file())


@pytest.mark.parametrize("kind", ["anthropic", "openai", "deepseek"])
def test_no_canary_leaves_or_is_logged(tmp_path, kind):
    root, log = tmp_path / f"{FOLDER}-ws", tmp_path / "audit.jsonl"
    write_ct(root / "studies" / FOLDER)
    entries = [
        StudyEntry(source=f"studies/{FOLDER}", data_class="synthetic"),
        add_phantom(root, "CANARYPHANTOM", chiral_block()),
    ]
    save_config(root, WorkspaceConfig(policy=OPEN, studies=entries))
    ws = Workspace(root)
    model = {"anthropic": "claude-opus-5-6", "openai": "gpt-6-luna", "deepseek": "deepseek-flash"}
    config = ProviderConfig(kind, model[kind], api_key=KEY)
    sent = {}

    def results(body):
        if kind == "anthropic":
            return last_results(body)
        return {
            m["tool_call_id"]: json.loads(m["content"])
            for m in body["messages"]
            if m["role"] == "tool"
        }

    def ids(body):
        first, second = results(body)["toolu_1"]["result"]["studies"]
        sent.update(first=first["study_id"], second=second["study_id"])
        return [
            ("list_series", {"study_id": sent["first"]}),
            ("build_model", {"study_id": sent["second"]}),
            ("list_series", {"study_id": f"../{FOLDER}x"[:3]}),
        ]

    def more(body):
        report = results(body)["toolu_3"]["result"]["report_id"]
        rest = {"language": "es", "audience": "patient"}
        return [
            ("get_report", {"report_id": report, "include_measurements": True}),
            ("get_report_text", {"report_id": report, **rest}),
            ("explain_request", {"report_id": report, "audience": "patient"}),
            ("render_view", {"report_id": report, "preset": "standard"}),
            ("get_skills", {"study_id": sent["second"], "report_id": report}),
        ]

    client = Scripted(
        [("list_studies", {})],
        ids,
        more,
        ProviderError("auth", status=401, code="invalid_key"),
        config=config,
    )
    # Native replies are the scripted model's own; for the chat format they have another shape.
    if kind != "anthropic":
        plain = client.send

        def send(body):
            reply = plain(body)
            calls = [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.name, "arguments": c.arguments},
                }
                for c in reply.calls
            ]
            native = {"role": "assistant", "content": None, "tool_calls": calls}
            return type(reply)(reply.stop, reply.text, reply.calls, native)

        client.send = send
    chat = ChatSession(Registry(ws, caller="t"), config, client=client, audit_path=log)
    events = run(chat.send("Hola"))
    done = [e.data for e in events if e.kind == "tool_result"]
    assert [d["ok"] for d in done] == [True, True, True, False, *[True] * 4, done[-1]["ok"]]
    assert len(client.bodies) == 4 and only(events, "error")["reason"] == "auth"

    out = b"".join(client.bodies) + json.dumps([e.data for e in events]).encode()
    for canary in ("CANARY", str(tmp_path), str(Path.home()), "19010203", KEY):
        assert canary.encode() not in out + log.read_bytes(), canary
    assert KEY.encode() not in everything_written(root)
    assert KEY not in repr(config) + repr(chat.__dict__) + str(config)

    # Nothing but text: no block or field that could carry a picture.
    for body in client.requests():
        for message in body["messages"]:
            content = message["content"]
            for block in content if isinstance(content, list) else []:
                assert block["type"] in ("text", "tool_use", "tool_result")
                assert isinstance(block.get("content", ""), str)
    assert not re.search(rb"[A-Za-z0-9+/]{200,}", b"".join(client.bodies))


def test_the_audit_log_holds_counts_and_no_text(tmp_path):
    log = tmp_path / "audit.jsonl"
    log.touch(mode=0o644)
    ws = workspace(tmp_path / "ws")
    chat, model = session(
        ws, [("list_studies", {}), ("CANARYTOOL", {})], *["CANARYANSWER normal"] * 2, audit_path=log
    )
    run(chat.send("CANARYQUESTION"))
    (line,) = [json.loads(x) for x in log.read_text().splitlines()]
    assert "CANARY" not in log.read_text() and log.stat().st_mode & 0o777 == 0o600
    assert line["provider"] == "anthropic" and line["model"] == "claude-opus-5-6"
    assert line["tools"] == ["list_studies", "(unknown)"] and line["requests"] == 3
    assert line["bytes_out"] == sum(map(len, model.bodies))
    assert line["outcome"] == "answered" and line["text_checks"] == ["withhold"] * 2
    assert line["second_try"] == "withheld"


def test_without_a_log_nothing_is_sent(tmp_path):
    chat, model = session(workspace(tmp_path / "ws"), audit_path=tmp_path / "no" / "audit.jsonl")
    assert only(run(chat.send("hola")), "error")["reason"] == "audit_unavailable"
    assert model.bodies == []


def test_a_message_with_the_key_or_a_study_folder_is_not_sent(tmp_path):
    ws = workspace(tmp_path / "ws")
    chat, model = session(ws, "Hola.")
    for text in (f"mi clave es {KEY}", f"abra {ws.root}/studies/a"):
        assert only(run(chat.send(text)), "error")["reason"] == "private_text"
    assert model.bodies == []
    run(chat.send("hola"))  # and the refused text is gone
    assert KEY.encode() not in model.bodies[0]


@pytest.mark.parametrize("folder", ['a "b"', "c\\d", "ñandú"])
def test_a_folder_with_unusual_characters_is_recognised(tmp_path, folder):
    ws = workspace(tmp_path / folder)
    config = ProviderConfig("anthropic", "m", api_key=KEY)
    inner = json.dumps({"path": str(ws.root)}, ensure_ascii=False)
    for value in (str(ws.root), inner):
        body = json.dumps({"content": value}, ensure_ascii=False).encode()
        assert holds_private_text(body, ws, config)


def test_level_l0_tells_the_provider_nothing_about_the_content(tmp_path):
    ws = workspace(tmp_path / "ws", OPEN.model_copy(update={"data_level": "L0"}))

    def series(body):
        return [("list_series", {"study_id": from_result("study_id", "studies", 0)(body)})]

    chat, model = session(ws, [("list_studies", {})], series, "No puedo.")
    run(chat.send("hola"))
    assert {t["name"] for t in model.requests()[0]["tools"]} == {"list_studies", "get_skills"}
    assert last_results(model.requests()[2])["toolu_2"]["error"]["code"] == "not_permitted"


def test_deepseek_gets_no_workspace_with_a_personal_study(tmp_path):
    """Decision 6: DeepSeek's hosted API is limited to public and synthetic data."""
    policy = Policy(data_level="L1", data_classes=("synthetic", "personal"))
    entry = add_phantom(tmp_path, "a", chiral_block()).model_copy(update={"data_class": "personal"})
    save_config(tmp_path, WorkspaceConfig(policy=policy, studies=[entry]))
    ws = Workspace(tmp_path)
    hosted = ProviderConfig("deepseek", "deepseek-flash", api_key=KEY)
    disguised = ProviderConfig(
        "openai_compatible", "deepseek-flash", api_key=KEY, base_url="https://api.deepseek.com/v1"
    )
    elsewhere = ProviderConfig("openai_compatible", "deepseek-flash", base_url="http://gpu.lan/v1")
    for config in (hosted, disguised):
        chat, model = session(ws, config=config)
        assert only(run(chat.send("hola")), "error")["reason"] == "personal_data_not_allowed"
        assert model.bodies == []
    chat, _ = session(ws, "Hola.", config=elsewhere)
    assert run(chat.send("hola"))[-1].data["outcome"] == "answered"


# -- the network ------------------------------------------------------------------

#: Modules that open connections. ``http.server`` only answers them, and the web server may need
#: the ones in ``_LISTENING`` for that too.
_NETWORK = re.compile(
    r"(urllib\.request|http\.client|socket|ssl|ftplib|smtplib|asyncio|xmlrpc|requests|httpx2?"
    r"|urllib3|aiohttp|websockets?|anthropic|openai|litellm)(\.|$)"
)
_LISTENING = ("socket", "ssl", "asyncio")


def imported(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            yield node.module
            yield from (f"{node.module}.{a.name}" for a in node.names)


def test_only_the_provider_modules_can_open_a_connection():
    found = set()
    for path in ROOT.rglob("*.py"):
        name = path.relative_to(ROOT)
        used = {m[1] for x in imported(path) if (m := _NETWORK.match(x))}
        if used - set(_LISTENING if name.parts[0] in ("app", "serve") else ()):
            found.add(str(name))
    assert found == {"agent/providers/_http.py"}


def test_the_pipeline_loads_no_provider_and_opens_no_connection(tmp_path):
    program = f"""
import socket, sys
def refuse(*a, **k): raise AssertionError("a connection was opened")
socket.socket.connect = socket.socket.connect_ex = socket.create_connection = refuse
from pathlib import Path
import trasluz, trasluz.cli, trasluz.run
from trasluz.phantoms import chiral_block
from trasluz.tools import Registry, Workspace, WorkspaceConfig, Policy
from trasluz.tools.admin import add_phantom, save_config
root = Path({str(tmp_path / "ws")!r})
policy = Policy(data_level="L1", preapproved=("build_model",))
save_config(root, WorkspaceConfig(policy=policy, studies=[add_phantom(root, "a", chiral_block())]))
r = Registry(Workspace(root), caller="t")
study = r.call("list_studies")["result"]["studies"][0]["study_id"]
assert r.call("build_model", {{"study_id": study}})["result"]["status"] == "complete"
assert not [m for m in sys.modules if m.startswith("trasluz.agent")]
import trasluz.agent
loaded = {{m for m in sys.modules if m.startswith("trasluz.agent.providers.")}}
assert not loaded, loaded
"""
    done = subprocess.run(
        [sys.executable, "-c", program], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr


def test_a_session_connects_only_through_its_provider(tmp_path, monkeypatch):
    def refuse(*_, **__):
        raise AssertionError("a connection was opened")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    ws = workspace(tmp_path / "ws")
    chat, _ = session(ws, [("list_studies", {})], "Hola.", approver=FileApprovals(ws))
    assert run(chat.send("hola"))[-1].data["outcome"] == "answered"
