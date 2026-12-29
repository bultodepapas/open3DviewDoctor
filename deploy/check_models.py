"""Fail the full build if the installed engine cannot serve its advertised tasks."""

import os
from pathlib import Path

from trasluz.segment import Settings
from trasluz.segment.totalseg import HELPER_TASKS, OPEN_TASKS, introspect


def main():
    settings = Settings.from_env()
    if not os.access(settings.totalseg_bin, os.X_OK):
        raise RuntimeError("TotalSegmentator executable is missing")
    for task in OPEN_TASKS + HELPER_TASKS:
        info = introspect(settings, task)  # Also refuses missing or enabled usage statistics.
        if Path(info["weights_dir"]).resolve() != Path("/opt/weights"):
            raise RuntimeError("Weights must be stored in the image outside /tmp")
        if info["licence_required"] or not info["weights"]["full"]:
            raise RuntimeError(f"Unavailable task: {task}")
        for part in info["weights"]["full"]:
            folder = Path(info["weights_dir"]) / part["folder"]
            if not any(folder.rglob("checkpoint_final.pth")):
                raise RuntimeError(f"Missing weights for {task}: {folder.name}")
        print(f"{task}: {info['versions']}")


if __name__ == "__main__":
    main()
