"""Build a private offline study index, preserving counterevidence and minority decisions."""

import sys
from html import escape

from first11 import HERE, check, folder, verified, verify_sidecar

from trasluz.core.hashing import write_sidecar


def fmt(value):
    return "—" if value is None else f"{value:.3f}"


def signed(value):
    return f"{value:+.3f}" if abs(value) > 0.0005 else "0.000"


def table(headers, rows):
    return (
        '<div class="scroll"><table><thead><tr>'
        + "".join(f"<th>{h}</th>" for h in headers)
        + "</tr></thead><tbody>"
        + "".join("<tr>" + "".join(f"<td>{t}</td>" for t in row) + "</tr>" for row in rows)
        + "</tbody></table></div>"
    )


def article(out):
    req, _ = check(out)

    def load(name):
        return verified(out / (name + ".json"))

    guide, review, lock, audit, local, context, scene, exports = [
        load(n)
        for n in ("guide", "review", "pass2", "audit", "witness", "context", "reopened", "exports")
    ]
    for path, expected in (
        ("request.json", review["request"]),
        ("request.json", lock["request"]),
        ("review.json", lock["review"]),
        ("baseline.npz", lock["first"]),
        ("candidate.npz", lock["second"]),
        ("pass2.json", audit["parent"]),
        ("audit.json", local["parent"]),
        ("audit.json", context["parent"]),
        ("anatomia.blend", scene["hash"]),
        ("anatomia.glb", exports["anatomia.glb"]["hash"]),
        ("base.glb", exports["base.glb"]["hash"]),
    ):
        if verify_sidecar(out / path) != expected:
            raise ValueError("Study archive changed")
    if (
        scene["has_collisions"]
        or not scene["topology_verified"]
        or not scene["motion_map_verified"]
    ):
        raise ValueError("Blender integrity issue")
    for name in ("viewer.html", "cuts.txt", "portrait.png"):
        verify_sidecar(out / name)
    title = escape(guide["title"])
    url = "../" + out.name + "/"

    def link(name, text):
        return f'<a href="{url}{name}">{text}</a>'

    def locate(k):
        return link("viewer.html#" + k, escape(guide["parts"][k]["label"]))

    pieces = audit["parts"]
    changed = [k for k, r in pieces.items() if r["decision"] != "unchanged"]
    if set(changed) != set(scene["changed_parts"]):
        raise ValueError("Blender motion mismatch")
    n = sum(v["action"] != "keep" for v in review["parts"].values())
    count = len(load("cards"))
    labels = (
        " · ".join(escape(guide["parts"][k]["label"]) for k in changed)
        or "First pass retained in full"
    )
    card = f'''<article><a class="image" href="{url}viewer.html"><img alt="Pass 2 surface render" src="{url}portrait.png">
    <span>{scene["parts"]} parts</span></a>
    <div class="pad"><p class="tag">{scene["planes"]} of {count} MRI slices linked</p><h2>{title}</h2>
    <p class="labels">{labels}</p><nav><a class="button" href="{url}viewer.html">Compare passes →</a>
    {link("anatomia.blend", "Blender")}</nav></div></article>'''
    sheets = []
    for sid, row in req["sheets"].items():
        sheets.append(
            "<li>"
            + link(row["file"], escape(sid) + " · open sheet ↗")
            + "<br>"
            + escape(review["views"][sid])
            + "</li>"
        )
    motions = []
    choices = []
    extra = []
    profiles = []
    for k, r in pieces.items():
        decision = review["parts"][k]
        why = escape(decision["reason"])
        if decision["action"] == "keep":
            result = "Veto"
        elif k in changed:
            result = "Trial · " + ("hold" if r["decision"] == "hold" else "review")
        elif lock["parts"][k]["trials"]:
            result = "Retained after scoring"
        else:
            result = "Insufficient support"
        choices.append(
            [locate(k), decision["action"], result, '<div class="why">' + why + "</div>"]
        )
        if k in changed:
            dev, ev = [local["sets"][a][k] for a in ("development", "audit")]
            motions.append(
                [
                    locate(k),
                    r["moved"],
                    fmt(r["max_mm"]),
                    dev["profile"]["pairs"],
                    fmt(dev["profile"]["before_mm"]),
                    fmt(dev["profile"]["after_mm"]),
                    ev["eligible_vertices"],
                    ev["paired_vertices"],
                ]
            )
            for sid, ctx in context["views"].items():
                p = ctx["parts"][k]
                if p["pairs"]:
                    extra.append(
                        [
                            locate(k),
                            escape(sid),
                            ctx["role"],
                            p["pairs"],
                            fmt(p["before_mm"]),
                            fmt(p["after_mm"]),
                        ]
                    )
        cells = []
        for sid in audit["validation"]:
            if sid not in r["delta"]:
                cells.append("—")
                continue
            indices = audit["validation"][sid][k]["slices"]
            if any(i % 2 for i in indices):
                raise ValueError("Unexpected development plane")
            suffix = k + "/" + sid + "/" + str(indices[len(indices) // 2])
            cells.append(link("viewer.html#" + suffix, signed(r["delta"][sid][0])))
        profiles.append([locate(k), *cells, fmt(r["worst_margin"])])
    a = [d[0] for r in pieces.values() for d in r["delta"].values()]
    b = [d[0] for r in pieces.values() for d in r["vs_v10"].values()]
    avg = lambda vals: signed(sum(vals) / len(vals)) if vals else "—"
    summary = [title, len(a), avg(a), avg(b), sum(v > 0 for v in a), sum(v < 0 for v in a)]
    moved = ""
    if motions:
        moved = "<h4>Can another slice see the edit?</h4>" + table(
            [
                "Surface",
                "Vertices",
                "Max mm",
                "Fit pairs",
                "Before mm",
                "After mm",
                "Audit eligible",
                "Audit matched",
            ],
            motions,
        )
        moved += "<p>Fit pairs count the same vertex in each qualifying view. Distances are mean absolute offsets to image gradients on that same set of profiles. Audit counts refer to distinct moved vertices. Zero matches mean the audit could not check the local offset.</p>"
    if extra:
        moved += "<h4>Post-freeze checks on other images</h4>" + table(
            ["Surface", "Stack", "Role", "Pairs", "Before mm", "After mm"], extra
        )
        moved += "<p>These comparisons also use the original profile normal. Source images contributed to modelling. Additional stacks may have informed earlier versions. No correction was chosen from these checks.</p>"
    trials = table(["Surface", "Permission", "Result", "Evidence from the reviewer"], choices)
    numeric = table(["Surface", *map(escape, audit["validation"]), "Lowest margin"], profiles)
    details = f"""<details><summary>{title} <span>{len(changed)} of {len(pieces)} targets changed</span></summary>
    <div class="body"><h4>Pause and inspect</h4>
    <p>Reviewers permitted trials on {n} targets. They considered this alternative explanation before authorizing corrections.</p>
    <blockquote>{escape(review["challenge"])}</blockquote>
    <p><b>Check that could rule out the edit</b><br>{escape(review["falsifier"])}</p>
    <ul>{"".join(sheets)}</ul>{moved}<h4>Decisions for each surface</h4>{trials}
    <h4>Reserved slices · change in edge support</h4>{numeric}
    <p>Each number opens one of the matched slices. A column summarizes the center-plane change in percentage points for that stack. The final column gives the lowest absolute margin against displaced controls across stacks and depths. A dash indicates insufficient data.</p>
    <p>{scene["parts"]} surfaces · {exports["anatomia.glb"]["faces"]:,} triangles · {scene["planes"]} linked images. Blender preserved the coordinates and topology on reopening. No triangle crossings were detected at the two endpoints and the midpoint. The checks do not cover all intermediate positions or full containment.</p>
    <nav>{link("base.glb", "Pass 1 GLB")}{link("anatomia.glb", "Pass 2 GLB")}{link("review.json", "Agent review")}{link("pass2.json", "Frozen selection")}{link("audit.json", "Audit")}{link("witness.json", "Local coverage")}{link("context.json", "Extra checks")}{link("reopened.json", "Blender checks")}</nav>
    </div></details>"""
    nums = [
        len(pieces),
        len(changed),
        sum(r["moved"] for r in pieces.values()),
        sum(r["decision"] == "hold" for r in pieces.values()),
        len(sheets),
        scene["parts"],
        count,
        sum(r["paired_vertices"] for r in local["sets"].get("audit", {}).values()),
    ]
    return card, details, summary, nums


def build(index, studies):
    rows = [article(case) for case in studies]
    tokens = {}
    tokens["CARDS"] = "".join(x[0] for x in rows)
    tokens["DETAILS"] = "".join(x[1] for x in rows)
    tokens["TABLE"] = table(
        ["Examination", "Pairs", "P2 vs P1", "P2 vs V10", "Gained vs P1", "Lost vs P1"],
        [x[2] for x in rows],
    )
    targets, changed, vertices, held, sheets, parts, images, matched = [
        sum(z) for z in zip(*(x[3] for x in rows), strict=True)
    ]
    tokens["HEAD"] = f"{len(rows)} MRI models · {images} slices · {parts} surfaces"
    tokens["MAIN"] = (
        f"After checking {sheets} image sheets, the reviewers and geometry checks retained {targets - changed} of {targets} targets unchanged. Pass 2 moved {vertices} vertices across {changed} surfaces. The reserved views provided matching local gradients for {matched} of those vertices. {held} edits remain on hold."
    )
    tokens["EXTRA"] = ""
    if (index / "shadow.json").exists():
        shadow = verified(index / "shadow.json")["rows"]
        verify_sidecar(index / "shadow.html")
        tokens["EXTRA"] = (
            f"""<section><h3>Radiographs as a separate check</h3><p>A small camera shift reversed the direction of the score change in {sum(r["reversal"] for r in shadow)} of {len(shadow)} projections. The assumed camera and detector scale cannot establish a patient-specific alignment. These images did not drive any corrections.</p><a href="shadow.html">Inspect the projection tests →</a></section>"""
        )
    html = (HERE / "report11.html").read_text()
    for key, val in tokens.items():
        html = html.replace("%%" + key + "%%", val)
    target = index / "index.html"
    target.write_text(html)
    write_sidecar(target)
    print(tokens["MAIN"])


if __name__ == "__main__":
    build(folder(sys.argv[1]), [folder(name) for name in sys.argv[2:]])
