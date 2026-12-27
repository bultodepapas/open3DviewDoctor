"""Where the segmentation environment lives, and the privacy setting it must have."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


class SegmentationError(RuntimeError):
    """The segmentation stage could not produce a result that may be used."""


class UsageStatsEnabled(SegmentationError):
    """TotalSegmentator would report usage to an outside server. The runner refuses to start."""


@dataclass(frozen=True)
class Settings:
    """Paths of the separate model environment. Nothing here is imported into this process."""

    totalseg_bin: Path
    seg_python: Path
    totalseg_home: Path
    gpu_run: str | None = None
    work_dir: Path | None = None

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        e = os.environ if env is None else env
        missing = [
            k for k in ("TRASLUZ_TOTALSEG_BIN", "TRASLUZ_SEG_PYTHON", "TOTALSEG_HOME_DIR") if not e.get(k)
        ]
        if missing:
            raise SegmentationError(f"environment variables not set: {', '.join(missing)}")
        work = e.get("TRASLUZ_LAB_WORK")
        return cls(
            totalseg_bin=Path(e["TRASLUZ_TOTALSEG_BIN"]),
            seg_python=Path(e["TRASLUZ_SEG_PYTHON"]),
            totalseg_home=Path(e["TOTALSEG_HOME_DIR"]),
            gpu_run=e.get("TRASLUZ_GPU_RUN") or None,
            work_dir=Path(work) / "segment" if work else None,
        )


def require_usage_stats_off(totalseg_home: Path) -> None:
    """Refuse to go on unless the configuration exists and says ``send_usage_stats: false``.

    TotalSegmentator writes a new configuration with statistics switched on when the
    file is missing, so a missing file is as bad as a wrong one.
    """
    path = totalseg_home / "config.json"
    if not path.is_file():
        raise UsageStatsEnabled(
            f"{path} is missing; TotalSegmentator would create it with usage statistics switched on"
        )
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        raise UsageStatsEnabled(f"{path} is not valid JSON") from err
    if not isinstance(config, dict) or config.get("send_usage_stats") is not False:
        raise UsageStatsEnabled(f"{path} must contain \"send_usage_stats\": false")
