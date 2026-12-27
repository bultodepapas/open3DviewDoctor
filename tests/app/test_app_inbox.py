"""Studies put into the inbox folder of the data directory are taken in like uploads."""

import json
import os
import time

import pytest

from trasluz.app.files import AuditLog
from trasluz.app.inbox import Inbox
from trasluz.app.store import Store
from trasluz.app.uploads import Uploads
from trasluz.ingest.discover import Limits


@pytest.fixture
def place(tmp_path):
    before = os.umask(0o077)
    store = Store(tmp_path / "studies")
    woken = []

    def make(**more):
        uploads = Uploads(store, more.pop("limits", Limits()))
        more.setdefault("settled_s", 0.0)
        audit = AuditLog(tmp_path / "audit.jsonl")
        return Inbox(tmp_path / "inbox", store, uploads, audit, lambda: woken.append(1), **more)

    yield make, store, tmp_path, woken
    os.umask(before)


def events(folder):
    lines = (folder / "audit.jsonl").read_text().splitlines()
    return [{k: v for k, v in json.loads(x).items() if k != "time"} for x in lines]


def test_a_folder_becomes_a_queued_study_and_its_names_are_gone(place):
    make, store, tmp, woken = place
    inbox = make()
    entry = inbox.folder / "public" / "Surname^Name 1970"
    (entry / "series b").mkdir(parents=True)
    (entry / "series a").mkdir()
    (entry / "series a" / "two.dcm").write_bytes(b"22")
    (entry / "series b" / "one.dcm").write_bytes(b"1")
    (entry / ".DS_Store").write_bytes(b"x")
    (entry / "__MACOSX").mkdir()
    (entry / "__MACOSX" / "shadow").write_bytes(b"x")

    (study_id,) = inbox.look()
    study = store.get(study_id)
    assert (study.kind, study.state, study.files, study.bytes) == ("public", "queued", 2, 3)
    upload = store.folder(study_id) / "upload"
    assert [(p.name, p.read_bytes()) for p in sorted(upload.iterdir())] == [
        ("000000", b"22"),
        ("000001", b"1"),
    ]
    assert all(p.stat().st_mode & 0o077 == 0 for p in upload.iterdir())
    assert not entry.exists() and woken == [1]
    said = json.dumps(events(tmp)) + store.folder(study_id).joinpath("study.json").read_text()
    assert "Surname" not in said and "series" not in said
    assert events(tmp)[-1] == {
        "event": "inbox_taken", "study": study_id, "kind": "public", "files": 2, "bytes": 3,
    }  # fmt: skip
    assert inbox.look() == [], "nothing is taken in twice"


def test_a_single_file_is_one_study_of_the_kind_of_its_folder(place):
    make, store, _, _ = place
    inbox = make()
    (inbox.folder / "personal" / "study.zip").write_bytes(b"PK")
    (study_id,) = inbox.look()
    assert store.get(study_id).kind == "personal"
    workspace = json.loads((store.folder(study_id) / "workspace.json").read_text())
    assert workspace["studies"][0]["source"] == "upload/000000"
    assert workspace["studies"][0]["data_class"] == "personal"


def test_what_is_still_being_copied_is_left_alone(place):
    make, store, _, woken = place
    inbox = make(settled_s=30.0)
    hidden = inbox.folder / "public" / ".arriving"
    hidden.mkdir()
    (hidden / "a").write_bytes(b"1")
    fresh = inbox.folder / "public" / "fresh"
    (fresh / "deep").mkdir(parents=True)
    old = time.time() - 3600
    (fresh / "deep" / "a").write_bytes(b"1")
    os.utime(fresh / "deep" / "a", (old, old))  # a copy that kept the date of its original
    assert inbox.look() == [] and not store.all() and not woken
    assert hidden.is_dir() and fresh.is_dir()
    assert make(settled_s=0.0).look() != []
    assert hidden.is_dir(), "a hidden entry waits until it is renamed"


def test_what_cannot_be_a_study_is_moved_aside_and_the_log_says_why(place):
    make, store, tmp, _ = place
    inbox = make(limits=Limits(max_files=2, max_total_bytes=10))
    public = inbox.folder / "public"
    (public / "many").mkdir()
    for n in range(3):
        (public / "many" / str(n)).write_bytes(b"1")
    (public / "big").write_bytes(b"x" * 11)
    (public / "empty").mkdir()
    (public / "link").symlink_to(tmp)
    assert inbox.look() == [] and not store.all()
    assert sorted(p.name for p in (inbox.folder / "refused").iterdir()) == [
        "big", "empty", "link", "many",
    ]  # fmt: skip
    assert not list(public.iterdir())
    assert sorted(e["reason"] for e in events(tmp)) == [
        "empty", "not_a_study", "too_large", "too_many_files",
    ]  # fmt: skip
    (public / "big").write_bytes(b"x" * 11)
    inbox.look()
    assert (inbox.folder / "refused" / "big-2").is_file(), "an earlier refusal is not overwritten"


def test_a_link_inside_a_study_is_not_followed(place, tmp_path):
    make, store, _, _ = place
    inbox = make()
    secret = tmp_path / "elsewhere"
    secret.write_bytes(b"not part of the study")
    entry = inbox.folder / "synthetic" / "study"
    entry.mkdir()
    (entry / "a").write_bytes(b"1")
    (entry / "b").symlink_to(secret)
    (study_id,) = inbox.look()
    assert store.get(study_id).files == 1 and secret.is_file()


def test_the_application_looks_into_its_inbox(start):
    page = start()
    app = page.app
    assert sorted(p.name for p in app.inbox.folder.iterdir()) == [
        "personal", "public", "refused", "synthetic",
    ]  # fmt: skip
    assert app.inbox.folder.parent == app.data and app.inbox.folder.stat().st_mode & 0o077 == 0
    assert app.inbox.is_alive()
