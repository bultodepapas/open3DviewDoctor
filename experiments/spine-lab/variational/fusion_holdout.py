"""Local retrospective masked-slice audit. Keep all outputs in the owner lab."""

import argparse
import os
from pathlib import Path

import fusion_build
import fusion_volume
import numpy as np
import weave
from assess import frozen, private_output
from elastic import Slab
from inputs import registered, sealed
from reference import put
from scipy.ndimage import gaussian_filter
from weave_build import KEYS, crop

from trasluz.core.hashing import sha256_file, write_sidecar


def mask(roi, thickness):
    """Remove regularly spaced interior planes before scaling any input."""
    hide = np.arange(1, roi.shape[2] - 1, 3)
    if not len(hide):
        raise ValueError("No interior slices")
    keep = np.ones(roi.shape[2], bool)
    keep[hide] = False
    observed = roi.data[:, :, keep]
    lo, hi = np.percentile(observed, [0.25, 99.8])
    if not np.isfinite(observed).all() or not hi > lo:
        raise ValueError("Invalid reference contrast")
    x = np.full(roi.shape, np.nan, dtype="f")
    x[:, :, keep] = (observed - lo) / (hi - lo)
    # The solvers read image and thickness only. Never estimate noise or
    # contrast from a hidden value, even as ancillary Slab metadata.
    return Slab(roi.with_data(x), thickness, 1.0, 0.0), hide, lo, hi


def predict(slab, hide, views):
    raw = slab.image.data
    if not np.isnan(raw[:, :, hide]).all():
        raise ValueError("Target still present")
    yield "linear", 0.5 * (raw[:, :, hide - 1] + raw[:, :, hide + 1])
    for name, solver in (("weave", weave), ("fusion", fusion_volume)):
        prediction = solver.reconstruct(slab, views, hidden=hide, factor=3).prediction
        yield name, prediction[:, :, hide]


def audit(roi, thickness, views):
    slab, hide, lo, hi = mask(roi, thickness)
    predictions = dict(predict(slab, hide, views))
    target = (roi.data[:, :, hide].astype(float) - lo) / (hi - lo)
    # Use the same observed, smoothed in-plane gradients for every method.
    # No comparison-dependent mask or interpolation at the reference plane.
    smooth = gaussian_filter(target, (1.0, 1.0, 0.0))
    gradient = np.hypot(*np.gradient(smooth, *roi.spacing[:2], axis=(0, 1)))
    edge = gradient >= np.quantile(gradient, 0.90, axis=(0, 1), keepdims=True)
    if not np.isfinite(target).all() or not edge.any():
        raise ValueError("No test target")
    scores = {}
    for method, estimate in predictions.items():
        if estimate.shape != target.shape or not np.isfinite(estimate).all():
            raise ValueError("Invalid prediction")
        error = abs(estimate - target)
        scores[method] = [
            float(error.mean()),
            float(error[edge].mean()),
            float(np.quantile(error, 0.95)),
        ]
    return scores


def render(scores):
    labels = (("linear", "Lineal"), ("weave", "Versión 15"), ("fusion", "Fusión 16"))
    rows = "".join(
        "<tr><th scope='row'>"
        + label
        + "</th>"
        + "".join(f"<td>{v:.6f}</td>" for v in scores[key])
        + "</tr>"
        for key, label in labels
    )
    return (
        """<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>Predicción de cortes ocultos</title>
<style>
body{margin:3rem auto;padding:0 5%;max-width:48rem;font:1rem/1.55 system-ui,sans-serif;color:#172f47}
h1{line-height:1.15}p{max-width:66ch}section{overflow:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:.65em;text-align:right;border-bottom:1px solid #c6d7df}th:first-child{text-align:left}
thead{background:#e6eff9}a{color:#154cab}small{color:#4f6379}
</style><main>
<small>Spine Lab · Prueba retrospectiva local</small>
<h1>¿Qué tan bien se predicen los cortes ocultos?</h1>
<p>Se ocultó uno de cada tres cortes interiores antes de normalizar los grises.
Se conservaron sus dos vecinos. Cada método se comparó con las mismas imágenes adquiridas,
sin usar sus píxeles en el ajuste de intensidad.</p>
<p><strong>Un error menor indica mejor coincidencia de grises.</strong>
El error se expresa como fracción del rango de contraste de los cortes conservados.</p>
<section tabindex="0" aria-label="Errores de gris"><table><thead><tr><th>Método</th>
<th>Error medio</th><th>Media en bordes</th><th>Percentil 95</th></tr></thead><tbody>"""
        + rows
        + """</tbody></table></section>
<p>El método lineal promedia los dos cortes vecinos. Las versiones 15 y 16 integran sus
predicciones sobre el espesor del corte oculto y pueden utilizar series transversales.
Se usa el error absoluto. La columna de bordes usa los píxeles con mayor gradiente tras
un suavizado, a partir del percentil 90 en cada corte.</p>
<p>La región y el registro proceden del procesamiento previo del estudio completo.
Este ensayo evalúa la predicción de grises con ruido y movimiento. No determina
la precisión de la malla ni permite recuperar con certeza el detalle entre cortes.
Sin validación clínica.</p>
<p><a href="../fusion-16/interpolar.html">Explorar interpolación</a></p></main></html>"""
    )


def build(manifest, volumes, base, parent, out):
    private_output(out)
    source = out.parent / "fusion-16"
    meta = fusion_build.check(source)
    _, _, (_, before) = frozen(manifest, base, parent)
    stamp = sealed(parent / "checked.json")
    code = sha256_file(Path(__file__))
    inputs = {k: sealed(volumes / (k + ".nii.gz")) for k in KEYS}
    if stamp != meta["parent"] or inputs != meta["inputs"]:
        raise ValueError("Unmatched parent or series")
    _, local = registered(manifest, volumes, KEYS)
    image, thickness = local["source"]
    roi = crop(image, np.concatenate([mesh.points for mesh in before.values()]))
    if not np.allclose(roi.affine, meta["crop_affine"]):
        raise ValueError("Unmatched region")
    views = [Slab.prepare(*local[k]) for k in KEYS[1:]]
    scores = audit(roi, thickness, views)
    if (
        code != sha256_file(Path(__file__))
        or meta != fusion_build.check(source)
        or sealed(parent / "checked.json") != stamp
        or any(sealed(volumes / (k + ".nii.gz")) != v for k, v in inputs.items())
    ):
        raise ValueError("Audit inputs changed")
    out.mkdir(mode=0o700)
    path = out / "ocultos.html"
    with path.open("x") as f:
        f.write(render(scores))
    put(
        out / "audit.json",
        {
            "code": code,
            "reference": sealed(source / "fusion.json"),
            "scores": scores,
            "page": write_sidecar(path),
            "retrospective": True,
        },
    )
    if path.read_text() != render(scores) or sealed(path) != sha256_file(path):
        raise ValueError("Audit changed")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "volumes", "base", "parent", "out"):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
