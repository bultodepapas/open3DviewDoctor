"""Runs one model command and samples the memory it uses.

Runs inside the model environment, under the GPU lock, so what it reads belongs to
this job and not to one that ran before it. Standard library, plus pynvml if present.

    python _monitor.py --metrics m.json --log run.log [--min-free-mb N] [--timeout S] -- cmd...

Exit code: that of the command; 75 when too little GPU memory was free to start;
124 when the time limit was reached.
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time

INSUFFICIENT_VRAM = 75
TIMED_OUT = 124


class Gpu:
    """Device-wide readings. Per-process figures are not available across container borders."""

    def __init__(self):
        self.handle = None
        try:
            import pynvml
        except ImportError:
            return
        try:
            pynvml.nvmlInit()
            self.handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            self.nvml = pynvml
        except pynvml.NVMLError:
            self.handle = None

    def memory_mb(self):
        if self.handle is None:
            return None, None
        m = self.nvml.nvmlDeviceGetMemoryInfo(self.handle)
        return m.used / 2**20, m.free / 2**20

    def temperature(self):
        if self.handle is None:
            return None
        return self.nvml.nvmlDeviceGetTemperature(self.handle, self.nvml.NVML_TEMPERATURE_GPU)


def _pss_mb(pid):
    """Proportional set size: shared pages are split between the processes that share them."""
    try:
        with open(f"/proc/{pid}/smaps_rollup") as f:
            for line in f:
                if line.startswith("Pss:"):
                    return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0.0


def tree_memory_mb(root):
    """Memory of a process and all its descendants, or None where /proc does not exist."""
    if not os.path.isdir("/proc/self"):
        return None
    children = {}
    for name in os.listdir("/proc"):
        if name.isdigit():
            try:
                with open(f"/proc/{name}/stat") as f:
                    parent = int(f.read().rsplit(")", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                continue
            children.setdefault(parent, []).append(int(name))
    total, queue = 0.0, [root]
    while queue:
        pid = queue.pop()
        total += _pss_mb(pid)
        queue.extend(children.get(pid, []))
    return total


def _round(x):
    return None if x is None else round(x, 1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--metrics", required=True)
    p.add_argument("--log", required=True)
    p.add_argument("--min-free-mb", type=float, default=0.0)
    p.add_argument("--timeout", type=float, default=0.0)
    p.add_argument("--interval", type=float, default=0.25)
    p.add_argument("command", nargs=argparse.REMAINDER)
    a = p.parse_args()
    command = a.command[1:] if a.command[:1] == ["--"] else a.command

    gpu = Gpu()
    used0, free0 = gpu.memory_mb()
    m = {
        "gpu_readable": gpu.handle is not None,
        "vram_used_before_mb": _round(used0),
        "vram_free_before_mb": _round(free0),
        "vram_used_peak_mb": _round(used0),
        "ram_peak_mb": None,
        "gpu_temp_before_c": gpu.temperature(),
        "gpu_temp_max_c": gpu.temperature(),
        "samples": 0,
        "sample_interval_s": a.interval,
        "how": "VRAM: NVML, whole device, so it includes other users of the card. "
        "RAM: sum of the proportional set size of the job's process tree. "
        "Both sampled, so a shorter peak can be missed.",
    }

    def finish(code, wall):
        m["returncode"], m["wall_s"] = code, round(wall, 2)
        with open(a.metrics, "w") as f:
            json.dump(m, f)
        sys.exit(code if 0 <= code < 256 else 128 + abs(code))

    if a.min_free_mb and free0 is not None and free0 < a.min_free_mb:
        finish(INSUFFICIENT_VRAM, 0.0)

    start = time.monotonic()
    timed_out = False
    with open(a.log, "wb") as log:
        child = subprocess.Popen(
            command, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True
        )

        def stop(*_):
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        signal.signal(signal.SIGTERM, lambda *_: (stop(), sys.exit(143)))
        while child.poll() is None:
            used, _ = gpu.memory_mb()
            if used is not None:
                m["vram_used_peak_mb"] = max(m["vram_used_peak_mb"], _round(used))
                m["gpu_temp_max_c"] = max(m["gpu_temp_max_c"], gpu.temperature())
            ram = tree_memory_mb(child.pid)
            if ram is not None:
                m["ram_peak_mb"] = max(m["ram_peak_mb"] or 0.0, _round(ram))
            m["samples"] += 1
            if a.timeout and time.monotonic() - start > a.timeout:
                timed_out = True
                stop()
                child.wait()
                break
            time.sleep(a.interval)
    finish(TIMED_OUT if timed_out else child.returncode, time.monotonic() - start)


if __name__ == "__main__":
    main()
