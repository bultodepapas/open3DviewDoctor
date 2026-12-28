"""An optional, fixed prompt. The API process does not read the study or the experiment."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_api import TASK, ask, choice, obj

if __name__ == "__main__":
    if not os.environ.get("DEEPSEEK_API_KEY"):
        line = next(
            s for s in Path(".env").read_text().splitlines() if s.startswith("DEEPSEEK_API_KEY=")
        )
        os.environ["DEEPSEEK_API_KEY"] = line.partition("=")[2].strip().strip("'").strip('"')
    TASK["finish"] = (
        obj(view=choice("lateral", "posterior", "detail")),
        """Pick an additional orthographic camera for a generic educational Blender spine atlas.
        There is already an oblique front overview. We want to see posterior elements and disc
        margins with less overlap. Lateral gives the full profile, posterior looks along the
        anteroposterior axis, detail is an oblique view of a single vertebra and its neighbours.
        Select a camera only. Frozen geometry cannot change. Call the tool once.""",
    )
    dest = Path(sys.argv[1])
    dest.mkdir(mode=0o700, exist_ok=True)
    if (dest / "finish.json").exists():
        raise FileExistsError("Decision already exists")
    ask("finish", dest)
