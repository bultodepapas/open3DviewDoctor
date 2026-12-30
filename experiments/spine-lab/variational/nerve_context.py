"""Select registered V14 context without changing the locked surfaces or guide tubes."""

from inputs import CORE, document, exported_precision, sealed
from reference import check, surfaces

# isort: split
from contacts14 import audit, review_depths

from trasluz.core.structures import State, Structure, StructureTable
from trasluz.mesh import TriangleMesh

KINDS = {
    "muscle": {"muscle"},
    "organ": {"organ", "bowel"},
    "vessel": {"artery", "vein"},
}


def select(
    manifest, gold, core, guides
) -> tuple[dict[str, TriangleMesh], dict[str, Structure], dict]:
    """Use the sealed V14 stage in a previously verified GOLD 03 package."""
    if (
        sealed(manifest) != sealed(gold / "parent.json")
        or document(manifest)["edition"] != "V14"
        or not document(gold / "contacts.json")["passed"]
    ):
        raise ValueError("Unmatched or unchecked V14 context")
    guide = check(gold)
    parts = guide["parts"]
    original = surfaces(gold / "assembly.npz")
    if (
        original.keys() != parts.keys()
        or not set(CORE) <= core.keys()
        or guides.keys() & (core.keys() | original.keys())
    ):
        raise ValueError("Incompatible context inventory")
    table = StructureTable.model_validate(document(gold / "structures.json"))
    rows = {s.key: s for s in table.structures}
    skipped = {}
    candidates = {}
    for key in sorted(parts.keys() - core.keys()):
        item = parts[key]
        if key not in rows or item["origin"] not in ("main", "display_repair"):
            skipped[key] = "No primary source structure"
        elif item["kind"] not in KINDS.get(rows[key].group, ()):
            skipped[key] = "Outside approved soft tissue classes"
        elif item["open"] or State(item["state"]) == State.NOT_RELIABLE:
            skipped[key] = "Open or blocked source"
        else:
            candidates[key] = exported_precision(original[key])

    # Test all pairs once at the same precision Blender will receive. Locked
    # parts take precedence, then context in stable key order.
    fixed = {k: exported_precision(m) for k, m in (core | guides).items()}
    meshes = fixed | candidates
    report = review_depths(meshes, audit(meshes, set()))
    accepted = {}
    for key, mesh in candidates.items():
        facts = report["parts"][key]
        conflicts = {k for pair in report["pairs"] if key in pair for k in pair if k != key}
        blocked = sorted(conflicts & (fixed.keys() | accepted.keys()))
        if not facts["valid"] or facts["self_crossings"]:
            skipped[key] = "Invalid topology or self-crossing at export precision"
        elif blocked:
            skipped[key] = "Conflicts with " + ", ".join(blocked)
        else:
            accepted[key] = mesh
    if not report["passed"]:
        visible = fixed | accepted
        report = review_depths(visible, audit(visible, set()))
        if not report["passed"]:
            raise ValueError("Unresolved contacts in locked scene")
    return (
        accepted,
        {k: rows[k] for k in accepted},
        {
            "assembly": guide["assembly"],
            "accepted": {
                k: {name: parts[k][name] for name in ("kind", "clipped", "origin")}
                for k in accepted
            },
            "skipped": skipped,
            "method": report["method"],
            "passed": report["passed"],
        },
    )
