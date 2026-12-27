"""Optional 2-D MuscleMap inference per original axial group, entirely offline."""

import hashlib
import json
import re
from pathlib import Path

from musclemap_mlx import run

base = Path.cwd().parent
weights = base / "muscle-weights"
for folder, prefix in [("base", "ax"), ("axial-fit", "fit")]:
    root = base / folder
    reg = json.loads((root / "registration.json").read_text())
    for key, entry in reg["series"].items():
        if not re.fullmatch(prefix + r"\d+", key):
            continue
        out = Path("muscles") / key
        path = root / (key + ".nii.gz")
        if reg["inputs"][path.name] != hashlib.sha256(path.read_bytes()).hexdigest():
            raise ValueError("Input changed")
        if (out / "mask.nii.gz").exists():
            continue
        result = run(
            chunk_size=1,
            image_path=path,
            weights_path=weights,
            output_dir=out,
            precision="source-fp32",
        )
        (out / "model.json").write_text(json.dumps(result, indent=2, default=str))
        print(key, entry["accepted"], flush=True)
