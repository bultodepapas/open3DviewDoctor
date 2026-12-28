"""Produce a standalone private comparison. Embed only checked, local PNGs."""

import argparse
import base64
import json
from pathlib import Path

from scanner import LEVELS, document, inputs, sealed

from trasluz.core.hashing import write_sidecar


def pages(folder, files, names):
    result = []
    for name in names:
        path = folder / name
        if Path(name).name != name or sealed(path) != files[name]:
            raise ValueError("Unverified image")
        result.append(base64.b64encode(path.read_bytes()).decode("ascii"))
    return result


def read_pulse(out, folder):
    item = document(folder / "pulse.json")
    if item["geometry"] != sealed(out / "geometry.json") or item["series"] != "source":
        raise ValueError("Wrong pulse")
    return item


def build(out, save, pulses):
    plan, guide, _ = inputs(out)
    results = document(out / "results.json")
    report = document(out / "reopened.json")
    audit = document(out / "residuals.json")
    if (
        audit["results"] != report["results"]
        or report["hash"] != sealed(out / "scanner.blend")
        or report["results"] != sealed(out / "results.json")
        or results["geometry"] != sealed(out / "geometry.json")
    ):
        raise ValueError("Different simulation")
    data = {"levels": LEVELS, "series": {}, "pulses": []}
    ids = {(c["series"], c["slice"]): i for i, c in enumerate(guide["cards"], 1)}
    for k, series in results["series"].items():
        row = plan["stacks"][k]
        for name, digest in series["grids"].items():
            if Path(name).name != name or sealed(out / "grids" / name) != digest:
                raise ValueError("Grid mismatch")
        residual = audit["series"][k]
        if sealed(out / "residuals" / (k + "-difference.nii.gz")) != residual["digest"]:
            raise ValueError("Residual mismatch")
        worst = max(
            (r for r in residual["planes"] if r["evaluation"] and r["valid"]),
            key=lambda r: r["mae"],
            default=None,
        )
        frames = []
        for n in range(1, row["shape"][2] + 1):
            frame = series["frames"][str(n)]
            names = [f"{k}-{n}-{suffix}.png" for suffix in ("mr", "sim", "mask")]
            frames.append({"id": ids[k, n], "png": pages(out / "images", frame["files"], names)})
        data["series"][k] = {
            "timing": {
                key: row[key]
                for key in ("te_ms", "tr_ms", "inversion_ms", "thickness_mm", "field_T", "spacing")
            },
            "scores": series["scores"],
            "worst": worst,
            "coeff": [list(map(abs, a[-len(LEVELS) :])) for a in series["weights"]],
            "frames": frames,
        }
    if pulses:
        a, b = [read_pulse(out, d) for d in pulses]
        if any(a[key] != b[key] for key in ("sequence", "seed", "noise", "bandwidth")):
            raise ValueError("Pulse controls differ")
        for folder, r in zip(pulses, (a, b), strict=True):
            if set(r["centers_ms"]) != {LEVELS[-1]}:
                raise ValueError("Expected one override at the last level")
            names = [f"pulse-{i + 1}.png" for i in range(len(data["series"]["source"]["frames"]))]
            data["pulses"].append(
                {"ms": r["centers_ms"][LEVELS[-1]], "png": pages(folder, r["files"], names)}
            )
    code = Path(__file__).resolve().parent
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    html = (code / "review.html").read_text().replace("/*JS*/", (code / "review.js").read_text())
    if plan.get("edition") == "GOLD 03":
        html = html.replace("GOLD 02", "GOLD 03")
    if "control" in results:
        html = html.replace("<h1>Resonancia virtual</h1>", "<h1>Centro conservado</h1>").replace(
            "El brillo es relativo.",
            "GOLD 03 conserva la contribución central y la calibración de GOLD 02 donde caben. El peso adicional se asigna a la periferia. El brillo es relativo.",
        )
    with save.open("x", encoding="utf-8") as f:
        f.write(html.replace("/*DATA*/", payload))
    write_sidecar(save)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("save", type=Path)
    p.add_argument("--pulses", type=Path, nargs=2)
    build(**vars(p.parse_args()))
