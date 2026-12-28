"""The sandbox itself, where it can be built. TRASLUZ_BLENDER or a Blender on the path is needed."""

from __future__ import annotations

import pytest

from trasluz.modeler import sandbox
from trasluz.modeler.sandbox import Limits, run_contained
from trasluz.modeler.workspace import Modelling, StepRefused

pytestmark = pytest.mark.lab
PYTHON = "/usr/bin/python3"


@pytest.fixture
def box(tmp_path):
    if not sandbox.contained():
        pytest.skip("this machine cannot build the sandbox")
    for name in ("in", "out"):
        (tmp_path / "box" / name).mkdir(parents=True)
    return tmp_path / "box"


def sh(box, text, **limits):
    return run_contained(box, ["/usr/bin/sh", "-c", text], Limits(**{"wall_s": 60, **limits}))


def test_only_the_box_and_the_programs_exist(box):
    secret = box.parent / "secret.txt"
    secret.write_text("not for you")
    seen = sh(box, "ls /; echo --; ls -A /home /srv /root /mnt /real; cat " + str(secret)).log
    top = set(seen.split("--")[0].split())
    assert top <= {"bin", "blender", "dev", "etc", "lib", "lib32", "lib64", "libx32", "proc",
                   "sbin", "studio", "tmp", "usr", "work", "real"}  # fmt: skip
    assert "not for you" not in seen
    assert "not for you" not in sh(box, f"cat /proc/1/root{secret}; ls /proc/1/root").log


def test_there_is_no_network(box):
    code = "import socket; s=socket.socket(); s.settimeout(3); s.connect(('1.1.1.1', 53))"
    assert "unreachable" in run_contained(box, [PYTHON, "-c", code], Limits(wall_s=20)).log
    interfaces = sh(box, "cat /proc/net/dev").log.splitlines()[2:]
    assert [line.split(":")[0].strip() for line in interfaces] == ["lo"]


def test_no_privilege_and_no_way_back_to_one(box):
    said = sh(box, "cat /proc/self/status; unshare -U true && echo REGAINED; mount -t tmpfs x /tmp && echo MOUNTED").log
    for name in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"):
        assert f"{name}:\t0000000000000000" in said
    assert "NoNewPrivs:\t1" in said and "REGAINED" not in said and "MOUNTED" not in said


def test_only_plain_results_leave_the_box(box):
    done = sh(
        box,
        "echo 1 > /work/out/result.json; echo 2 > /work/out/a.npz; ln -s /etc/passwd /work/out/b.npz;"
        "echo 3 > /work/out/c.sh; touch /work/in/x /usr/x /x; true",
    )
    assert done.status == "done"
    assert sorted(p.name for p in (box / "out").iterdir()) == ["a.npz", "result.json"]
    assert not list((box / "in").iterdir())


def test_limits_end_it(box):
    forever = [PYTHON, "-c", "while True: pass"]
    assert run_contained(box, forever, Limits(wall_s=3)).status == "time_limit"
    greedy = [PYTHON, "-c", "x = bytearray(3 * 1024**3); print(len(x))"]
    out = run_contained(box, greedy, Limits(wall_s=30, memory_mb=500))
    assert out.status in ("memory_limit", "failed") and str(3 * 1024**3) not in out.log
    assert "of 500 MB of memory" in out.used or "MemoryError" in out.log
    sh(box, "dd if=/dev/zero of=/work/out/big.npz bs=1M count=100", result_mb=20)
    assert sum(p.stat().st_size for p in (box / "out").iterdir()) <= 20_000_000


def test_blender_steps_and_scripts_run_inside(run, tmp_path, box):
    space = Modelling.create(tmp_path / "ws", run, {"s1": "block"}, made_by="a", opened_by="b")
    for operation in ({"name": "remesh"}, {"name": "decimate"}):
        verdict, kept = space.apply("s1", [operation])
        assert verdict.decision == "measured" and kept, verdict.reasons
    code = (
        "import bpy, workshop\np = workshop.load('s1')\nprint('blender', bpy.app.version[0] >= 5)\n"
        "workshop.save('s1', p.points, p.triangles)"
    )
    ((_, verdict, _),), printed = space.script(code, ["s1"])
    assert verdict.decision == "measured" and printed == "blender True"
    with pytest.raises(StepRefused) as error:
        space.script("1 / 0", ["s1"])
    assert error.value.code == "script_error"
    assert space.printed == ""
    with pytest.raises(StepRefused):
        space.script("print('so far', 6 * 7)\n1 / 0", ["s1"])
    assert "so far 42" in space.printed


def test_what_a_script_printed_survives_its_end_by_force(run, tmp_path, box, monkeypatch):
    space = Modelling.create(tmp_path / "ws", run, {"s1": "block"}, made_by="a", opened_by="b")
    real = sandbox.run_script
    monkeypatch.setattr(sandbox, "run_script", lambda b, limits=None: real(b, Limits(wall_s=20)))
    with pytest.raises(StepRefused) as error:
        space.script("print('so far', 6 * 7)\nwhile True: pass", ["s1"])
    assert error.value.code == "time_limit" and "so far 42" in space.printed
