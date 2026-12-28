"""Pack topology-independent endpoints for the common offline viewer."""

import sys

from canonical import document, folder, sealed, states, surfaces
from web13 import build_parts, cuts, encode, render, write_sidecar


def candidates(out):
    g, (main, review, illustrated) = states(out)
    items = {}
    for k in dict.fromkeys([*main, *review]):
        items[k] = [main[k]] if k in main else []
        if k in review and k not in g["context"]:
            items[k].append(review[k])
            if illustrated[k] is not review[k]:
                items[k].append(illustrated[k])
    return g, items


def projected(out):
    g, items = candidates(out)
    lineage = document(out / "lineage.json")
    if lineage.get("display_repairs"):
        raw = out / "reference-display.npz"
        if sealed(raw) != lineage["original_assembly"]:
            raise ValueError("Original overlay differs from repair input")
        original = surfaces(raw)
        for key in lineage["display_repairs"]:
            # Slot four holds the untouched pipeline outline, even on repaired parts.
            if len(items[key]) not in (1, 2, 3):
                raise ValueError("Unknown view")
            while len(items[key]) < 3:
                items[key].append(items[key][-1])
            items[key].append(original[key])
    return g, items


def translate(label):
    for source, target in (
        ("Kidney", "Riñón"),
        ("Hip bone", "Hueso ilíaco"),
        ("Gluteus medius", "Glúteo medio"),
        ("Gluteus maximus", "Glúteo mayor"),
        ("Posterior superficial fat candidate", "Grasa superficial posterior estimada"),
        ("Posterior skin location proxy", "Contorno posterior estimado"),
        ("partial", "parcial"),
    ):
        label = label.replace(source, target)
    return label


def pack(out):
    g, items = candidates(out)
    meta = g["alternate"] | g["parts"]
    main = {k: items[k][0] for k in meta}
    packed = build_parts(meta, main, main)
    for k, d in packed.items():
        for prop in ("layer", "origin", "scope", "open", "related"):
            if prop in meta[k]:
                d[prop] = meta[k][prop]
        d["label"] = translate(d["label"])
        d["faint"] = k in g["faint"]
        d["context"] = (
            -1
            if k in g["context"] or (k in g["parts"] and k in g["alternate"])
            else int(k not in g["parts"])
        )
        if len(items[k]) > 1:
            alt = g["alternate"][k]
            d["endpoints"] = []
            for m in items[k][1:]:
                other = build_parts({k: alt}, {k: m}, {k: m})[k]
                d["endpoints"].append({a: other[a] for a in ("n", "data")})
            d["otherPartial"] = alt["clipped"]
    path = out / "packed.txt"
    path.write_text(
        encode({"parts": packed, "home": g["home"], "title": "Modelo canónico", "canonical": True})
    )
    write_sidecar(path)


def publish(out):
    checked = document(out / "reopened.json")
    if not checked["intersections"]["passed"] or checked["hash"] != sealed(out / "anatomia.blend"):
        raise ValueError("Unchecked scene")
    for name, digest in checked["inputs"].items():
        if sealed(out / name) != digest:
            raise ValueError("Stale input")
    if document(out / "web-inputs.json") != bindings(out):
        raise ValueError("Stale viewer")
    render(out)


def bindings(out):
    return {
        n: sealed(out / n)
        for n in [
            "guide.json",
            "cards.json",
            "registration.json",
            "cuts.txt",
            "packed.txt",
            *document(out / "guide.json")["inputs"],
        ]
    }


def prepare(out, original=None):
    from canonical import copy_checked, put

    lineage = document(out / "lineage.json")
    if lineage.get("display_repairs"):
        if original is None or sealed(original / "assembly.npz") != lineage["original_assembly"]:
            raise ValueError("Original surfaces required")
        copy_checked(original / "assembly.npz", out / "reference-display.npz")
    cuts(out, projected)
    pack(out)
    put(out / "web-inputs.json", bindings(out))


if __name__ == "__main__":
    tag = folder(sys.argv[1])
    if sys.argv[2] == "prepare":
        prepare(tag, folder(sys.argv[3]) if len(sys.argv) > 3 else None)
    elif sys.argv[2] == "render":
        publish(tag)
    else:
        raise ValueError("Expected prepare or render")
