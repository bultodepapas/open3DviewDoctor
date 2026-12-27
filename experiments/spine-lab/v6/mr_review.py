"""Manual Blender sidebar for a frozen, offline MR Review file. No file or network I/O."""

bl_info = {
    "name": "MR Review",
    "author": "Spine Lab",
    "version": (1, 0, 0),
    "blender": (4, 3, 0),
    "location": "View3D > Sidebar > MR Review",
    "category": "3D View",
}
import hashlib

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

LABELS = ("Insufficient", "Single view", "Corroborated", "Conflict")
VIEWS = {"source": "Sagittal T2", "cross": "Coronal T2", "stir": "Sagittal STIR", "ax": "Axial T2"}
MARK = "MR_review_build"


def fingerprint(ob):
    """Include coordinates, topology and transform so a stale pick cannot look current."""
    mesh = ob.data
    points = np.empty(len(mesh.vertices) * 3, "f")
    mesh.vertices.foreach_get("co", points)
    ids = np.empty(len(mesh.loops), "i")
    mesh.loops.foreach_get("vertex_index", ids)
    h = hashlib.sha256(points.tobytes())
    h.update(ids.tobytes())
    h.update(np.asarray(ob.matrix_world, dtype="f").tobytes())
    return h.hexdigest()


def clean(sc, ob):
    return (
        ob is not None
        and "MR_signature" in ob
        and ob.mode == "OBJECT"
        and not ob.modifiers
        and not ob.data.shape_keys
        and sc.unit_settings.system == "METRIC"
        and sc.unit_settings.scale_length == 1
        and ob.get("MR_signature") == fingerprint(ob)
    )


def edit_audit(sc, ob):
    """Measure an edited copy against stored V5 positions. Never accept altered topology."""
    if not ob or "MR_piece" not in ob or ob.mode != "OBJECT" or ob.modifiers or ob.data.shape_keys:
        raise ValueError("Use an original review mesh in Object Mode without modifiers")
    if sc.unit_settings.system != "METRIC" or sc.unit_settings.scale_length != 1.0:
        raise ValueError("Scene scale changed")
    mesh = ob.data
    attr = mesh.attributes.get("MR_reference_m")
    if attr is None or len(mesh.loops) != 3 * len(mesh.polygons):
        raise ValueError("Missing reference or changed topology")
    ref = np.empty((len(mesh.vertices), 3), "f")
    attr.data.foreach_get("vector", ref.ravel())
    ids = np.empty((len(mesh.polygons), 3), "i")
    mesh.loops.foreach_get("vertex_index", ids.ravel())
    if hashlib.sha256(ref.tobytes() + ids.tobytes()).hexdigest() != ob.get("MR_base_hash"):
        raise ValueError("Topology or reference changed. Use the separate triangle distance tool")
    pts = np.empty_like(ref)
    mesh.vertices.foreach_get("co", pts.ravel())
    m = np.array(ob.matrix_world, dtype=np.float64)
    now = (pts @ m[:3, :3].T + m[:3, 3]) * 1000.0
    before = ref.astype(float) * 1000.0
    delta = np.linalg.norm(now - before, axis=1)
    if not np.isfinite(delta).all():
        raise ValueError("Invalid position")

    def areas(v):
        x, y, z = v[ids].transpose(1, 0, 2)
        return np.cross(y - x, z - x)

    bad = int(((areas(now) * areas(before)).sum(1) <= 0).sum())
    tree = BVHTree.FromPolygons(now.tolist(), ids.tolist(), all_triangles=True)
    hits = sum(1 for i, j in tree.overlap(tree) if i < j and not set(ids[i]).intersection(ids[j]))
    # Require a single edit so that all neighbours are from the same frozen snapshot.
    lower, upper = now.min(0), now.max(0)
    overlaps = 0
    count = 0
    for other in sc.objects:
        if other == ob or "MR_piece" not in other:
            continue
        if not clean(sc, other):
            raise ValueError("A neighbour changed. Use the batch checker")
        count += 1
        corners = np.array(other.bound_box) * 1000
        if (corners.max(0) < lower).any() or (corners.min(0) > upper).any():
            continue
        v = np.empty((len(other.data.vertices), 3), "f")
        f = np.empty((len(other.data.polygons), 3), "i")
        other.data.vertices.foreach_get("co", v.ravel())
        other.data.loops.foreach_get("vertex_index", f.ravel())
        reference = BVHTree.FromPolygons((v * 1000).tolist(), f.tolist(), all_triangles=True)
        overlaps += len(tree.overlap(reference))
    if count + 1 != sc["MR_piece_count"]:
        raise ValueError("Missing or duplicated mesh")
    sc["MR_checked"] = ob.name
    sc["MR_audit_hash"] = fingerprint(ob)
    sc["MR_edit_mm"] = float(delta.max())
    sc["MR_p95_mm"] = float(np.percentile(delta, 95))
    sc["MR_flips"] = bad
    sc["MR_crossings"] = hits + overlaps
    sc["MR_edit_vertex"] = int(delta.argmax())
    sc.cursor.location = Vector(now[delta.argmax()] / 1000)
    return sc["MR_edit_mm"]


def sample(sc, ob, maximum, explicit=False):
    if not clean(sc, ob) or "MR_gap_mm" not in ob.data.attributes:
        raise ValueError("Select an unchanged spine mesh in Object Mode")
    attrs = ob.data.attributes
    pts = np.empty((len(ob.data.vertices), 3), "f")
    ob.data.vertices.foreach_get("co", pts.ravel())
    m = np.array(ob.matrix_world, dtype=np.float64)
    coords = pts @ m[:3, :3].T + m[:3, 3]
    cursor = np.array(sc.cursor.location)
    lengths = np.linalg.norm(coords - cursor, axis=1)
    gap = np.empty(len(pts), "f")
    attrs["MR_gap_mm"].data.foreach_get("value", gap)
    idx = int(gap.argmax() if maximum else lengths.argmin())
    if explicit:
        idx = sc["MR_lookup"]
        if not 0 <= idx < len(pts):
            raise ValueError("No such vertex on selected mesh")
    category = attrs["MR_evidence"].data[idx].value
    sc.cursor.location = Vector(coords[idx])
    sc["MR_readout_plane"] = -1
    sc["MR_last"] = ob.name
    sc["MR_vertex"] = idx
    sc["MR_hit"] = LABELS[category]
    sc["MR_distance"] = float(gap[idx])
    sc["MR_offset"] = 0.0 if maximum or explicit else float(lengths[idx] * 1000)
    sc["MR_point_mm"] = (coords[idx] * 1000).tolist()
    return idx


def nearest(sc, family, point_mm):
    choices = []
    for ob in sc.objects:
        if "MR_index" not in ob:
            continue
        if ob["MR_series"] != family and not (family == "ax" and ob["MR_series"].startswith("ax")):
            continue
        a = np.array(ob["MR_matrix"]).reshape(4, 4)
        u, v, k = np.linalg.solve(a[:3, :3], np.asarray(point_mm) - a[:3, 3])
        w, h = ob["MR_size"]
        if not (-0.5 <= u < w - 0.5 and -0.5 <= v < h - 0.5):
            continue
        d = abs(k) * np.linalg.norm(a[:3, 2])
        choices.append((float(d), ob["MR_index"], ob, float(u), float(v)))
    if not choices:
        raise ValueError("Outside this field of view")
    d, _i, ob, u, v = min(choices)
    if d > ob["MR_thickness"] / 2 + 1.0e-5:
        raise ValueError(f"Outside acquired slabs. Closest centre {d:.3f} mm away")
    if not clean(sc, ob):
        raise ValueError("Card moved or edited")
    return ob, d, u, v


def update(sc):
    sc.update_tag()
    bpy.context.view_layer.update()


def align(ctx, family):
    sc = ctx.scene
    if not clean(sc, sc.objects.get(sc.get("MR_last", ""))):
        raise ValueError("Inspect a vertex first")
    point = np.array(sc["MR_point_mm"])
    card, d, u, v = nearest(sc, family, point)
    for ob in sc.objects:
        if "MR_piece" not in ob:
            continue
        if "MR_before" not in ob:
            ob["MR_before"] = ob.hide_get()
        ob.hide_set(True)
    sc["MR_plane"] = card["MR_index"]
    sc["MR_outlines"] = True
    sc["MR_readout"] = f"Pixel {u:.2f}, {v:.2f} · plane offset {d:.3f} mm"
    sc["MR_readout_plane"] = sc["MR_plane"]
    update(sc)
    # Image columns point right and image rows point down.
    a = np.array(card["MR_matrix"]).reshape(4, 4)
    x, y = (Vector(a[:3, i]).normalized() for i in range(2))
    rot = Matrix((x, -y, x.cross(-y))).transposed().to_quaternion()
    for area in ctx.screen.areas:
        if area.type != "VIEW_3D" or (ctx.area and ctx.area.type == "VIEW_3D" and ctx.area != area):
            continue
        s = area.spaces.active
        s.shading.type = "SOLID"
        s.shading.color_type = "TEXTURE"
        rv = s.region_3d
        rv.view_rotation = rot
        rv.view_perspective = "ORTHO"
        rv.view_location = Vector(point / 1000)
        rv.view_distance = 0.092
        s.overlay.show_overlays = True
        s.overlay.show_cursor = True
        s.overlay.show_floor = False
        s.overlay.show_axis_x = False
        s.overlay.show_axis_y = False
        s.overlay.show_axis_z = False
        s.overlay.show_extras = False
    return card


def reset_scene(ctx):
    sc = ctx.scene
    sc["MR_plane"] = 0
    sc["MR_outlines"] = False
    sc["MR_markers"] = False
    for ob in sc.objects:
        if "MR_before" in ob:
            ob.hide_set(bool(ob["MR_before"]))
            del ob["MR_before"]
    for area in ctx.screen.areas:
        if area.type != "VIEW_3D":
            continue
        s = area.spaces.active
        s.overlay.show_overlays = False
        s.shading.type = "SOLID"
        s.shading.color_type = "MATERIAL"
        rv = s.region_3d
        rv.view_rotation = sc.camera.matrix_world.to_quaternion()
        rv.view_distance = sc.camera.data.ortho_scale * 1.25
        rv.view_location = Vector(sc["MR_home"])
        rv.view_perspective = "ORTHO"
    obj = sc.objects.get(sc.get("MR_last", ""))
    if obj and obj.visible_get():
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
    sc["MR_style"] = "Materials"
    update(sc)


def paint(ctx, attribute):
    sc = ctx.scene
    items = [o for o in sc.objects if "MR_piece" in o]
    if not all(clean(sc, o) for o in items):
        raise ValueError("Scene changed. Recompute evidence on the edited copy")
    reset_scene(ctx)
    for o in items:
        if attribute not in o.data.color_attributes:
            o["MR_before"] = o.hide_get()
            o.hide_set(True)
            continue
        layer = o.data.color_attributes[attribute]
        o.data.color_attributes.active_color = layer
    for area in ctx.screen.areas:
        if area.type == "VIEW_3D":
            s = area.spaces.active
            s.shading.type = "SOLID"
            s.shading.color_type = "VERTEX"
    sc["MR_style"] = attribute
    update(sc)


class MR_OT_action(bpy.types.Operator):
    bl_idname = "mr_review.action"
    bl_label = "MR Review"
    bl_description = "Inspect the stored baseline or change the review display"
    bl_options = {"REGISTER", "UNDO"}  # noqa: RUF012
    action: bpy.props.StringProperty()

    def execute(self, context):
        sc = context.scene
        try:
            if sc.get(MARK) != 6:
                raise ValueError("Open the V6 review file first")
            if self.action == "reset":
                reset_scene(context)
            elif self.action == "audit":
                edit_audit(sc, context.active_object)
                self.report(
                    {"INFO"},
                    f"Edit max {sc['MR_edit_mm']:.4f} mm · {sc['MR_crossings']} crossing pairs",
                )
            elif self.action in {"peak", "cursor", "lookup"}:
                sample(sc, context.active_object, self.action == "peak", self.action == "lookup")
                self.report(
                    {"INFO"},
                    f"Vertex {sc['MR_vertex']} · {sc['MR_hit']} · {sc['MR_distance']:.3f} mm to V4",
                )
            elif self.action in VIEWS:
                align(context, self.action)
            elif self.action in {"Edge evidence", "Surface change"}:
                paint(context, self.action)
            else:
                raise ValueError("Unsupported action")
        except ValueError as e:
            self.report({"WARNING"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


class MR_PT_panel(bpy.types.Panel):
    bl_label = "MR Review"
    bl_idname = "MR_PT_review"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MR Review"

    def draw(self, ctx):
        l = self.layout
        sc = ctx.scene
        if sc.get(MARK) != 6:
            l.label(text="Open a V6 review file.")
            return

        def button(box, key, name):
            box.operator("mr_review.action", text=name).action = key

        button(l, "reset", "Restore 3D materials")
        button(l, "Edge evidence", "Edge evidence")
        button(l, "Surface change", "Distance to V4")
        l.label(text="Grey · insufficient   Blue · one view")
        l.label(text="Teal · repeated   Orange · conflict")
        l.label(text=f"Dark 0 to gold {sc['MR_scale']:.2f} mm")
        b = l.box()
        b.label(text="Check one edited mesh")
        button(b, "audit", "Measure edit against V5")
        if "MR_checked" in sc:
            b.label(text="Last check · " + sc["MR_checked"])
            b.label(text=f"Max {sc['MR_edit_mm']:.4f} mm · P95 {sc['MR_p95_mm']:.4f}")
            b.label(text=f"Crossings {sc['MR_crossings']} · Turns ≥90° {sc['MR_flips']}")
            if sc["MR_edit_mm"] > 0.18 or sc["MR_crossings"] or sc["MR_flips"]:
                b.label(text="Outside edit controls", icon="ERROR")
            b.label(text="Geometry only · recheck after edits")
        a = l.box()
        a.label(text="Inspect a frozen spine mesh")
        button(a, "peak", "Find largest vertex gap")
        button(a, "cursor", "Nearest vertex to 3D cursor")
        a.prop(sc, '["MR_lookup"]', text="Vertex ID")
        button(a, "lookup", "Locate web vertex ID")
        if "MR_last" in sc:
            a.label(text=sc["MR_last"])
            a.label(text=f"Vertex {sc['MR_vertex']} · {sc['MR_hit']}")
            a.label(text=f"Gap to V4 surface {sc['MR_distance']:.3f} mm")
            a.label(text=f"Cursor snap {sc['MR_offset']:.3f} mm")
            a.label(text="Last pick · LPS mm")
            a.label(text=", ".join(f"{v:.2f}" for v in sc["MR_point_mm"]))
            a.label(text="Go to a covering slice")
            for k, name in VIEWS.items():
                button(a, k, name)
        l.prop(sc, '["MR_plane"]', text="MRI plane")
        l.prop(sc, '["MR_outlines"]', text="V5 outlines")
        l.prop(sc, '["MR_markers"]', text="Unlabelled T2 points")
        if sc["MR_plane"]:
            card = next((o for o in sc.objects if o.get("MR_index") == sc["MR_plane"]), None)
            if card:
                l.label(text=card.name)
            if sc.get("MR_readout_plane") == sc["MR_plane"]:
                l.label(text=sc["MR_readout"])
        l.label(text="Frozen evidence · no diagnoses")


CLASSES = (MR_OT_action, MR_PT_panel)


def register():
    for cls in CLASSES:
        prior = getattr(bpy.types, cls.__name__, None)
        if prior is not None:
            bpy.utils.unregister_class(prior)
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
