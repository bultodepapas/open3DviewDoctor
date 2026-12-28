# Blender techniques for a reversible surface comparison

These are candidate methods and review checks. Each entry links to an English Blender manual page. The recommendations describe how to adapt that technique to an image-derived mesh. Numerical thresholds and observed outcomes belong in the experiment report.

## B01 · Preserve vertex correspondence

A shape key records positions for the existing vertices. Keep a frozen Basis, compare the ordered triangle arrays and verify that each vertex still has the same index before introducing a new shape. A remeshed alternative needs a separate object. See [Shape key workflow](https://docs.blender.org/manual/en/5.2/animation/shape_keys/workflow.html).

## B02 · Compare two reproducible endpoints

A relative key blends against its reference. Set the frozen shape as reference and offer explicit zero and one controls. Disable other influences during a comparison. Regenerate or switch slice contours with the endpoint. Intermediate values and extrapolation lack the endpoint checks. See [Shape Keys panel](https://docs.blender.org/manual/en/5.0/animation/shape_keys/shape_keys_panel.html).

## B03 · Protect uncertain vertices with a weighted mask

Use a named group with values from zero to one to taper influence away from supported regions. Inspect its weights in Edit Mode. If the candidate already incorporates the weights, keep the group for inspection only. Applying it again would change the tested coordinates. See [Vertex weights](https://docs.blender.org/manual/en/5.0/modeling/meshes/properties/vertex_groups/vertex_weights.html).

## B04 · Test small Laplacian smoothing steps

Use a low factor and a short iteration sweep on a copy. Compare both the volume-preserving and ordinary variants with the baseline. Measure local displacement and check narrow openings, since a small global volume change can hide local flattening. See [Smooth Laplacian modifier](https://docs.blender.org/manual/en/5.1/modeling/modifiers/deform/laplacian_smooth.html).

## B05 · Restrict surface projection

Shrinkwrap projects vertices onto a target surface. Restrict a trial to the matching component and check each shift against its allowed distance and direction. Concave geometry can attract a vertex to a different wall, and sharp corners make inside/outside tests unstable. See [Shrinkwrap modifier](https://docs.blender.org/manual/en/5.0/modeling/modifiers/deform/shrinkwrap.html).

## B06 · Separate smooth shading from shape change

Switch between flat and interpolated normals on the same triangles. Compare the silhouette and section lines under both settings. Smoother lighting alone leaves the physical surface unchanged and should receive no geometric credit. See [Object shading](https://docs.blender.org/manual/en/latest/scene_layout/object/editing/shading.html).

## B07 · Audit mesh edges over solid shading

Use the wireframe overlay on top of a solid view. Raise the edge threshold to one to expose nearly coplanar triangles that a reduced setting can hide. Turn the wireframe off again before checking the unmarked image. See [Viewport overlays](https://docs.blender.org/manual/en/5.0/editors/3dview/display/overlays.html).

## B08 · Isolate a region with its references

Enter Local View with a component, a neighbor and the relevant reference plane selected. Check the small feature without occlusion. Return to the global view to check spatial continuity with the omitted structures. Isolation applies per viewport. See [Local View](https://docs.blender.org/manual/en/4.2/editors/3dview/navigate/local_view.html).

## B09 · Inspect hidden surfaces with temporary clipping

Use Alt-B to define a viewport clipping region and rotate around a recessed margin. Clear it before using snapping or reviewing adjacent surfaces, since geometry outside the region is excluded from those interactions. Keep the acquired image transform as the source of the actual section plane. See [View regions](https://docs.blender.org/manual/en/5.0/editors/3dview/navigate/regions.html).

## B10 · Cross-check distance with snapped endpoints

Use the Measure tool with Ctrl snapping to check known endpoints. Confirm scene scale against a known reference before interpreting millimetres. An accidental edge snap can select a different point from an indexed vertex. Use the deterministic coordinate comparison for recorded displacement. See [Measure tool](https://docs.blender.org/manual/en/latest/editors/3dview/toolbar/measure.html).

## B11 · Check mesh connectivity before interpreting a boundary

In vertex or edge mode, use Select All by Trait → Non Manifold. Separate intentional open ends from broken surfaces and edges with excess incident faces. Compare against the original topology before considering any repair. Automatically filling every opening can erase genuine gaps. See [Select All by Trait](https://docs.blender.org/manual/en/5.2/modeling/meshes/selecting/all_by_trait.html).

## B12 · Screen for intersecting surfaces

Use the Intersections view in Mesh Analysis to flag suspect triangles for inspection. Run explicit geometric checks on the evaluated candidate and its neighbors as well. An unchanged triangle list alone cannot rule out folds or newly overlapping parts. See [Mesh Analysis](https://docs.blender.org/manual/en/3.3/modeling/meshes/mesh_analysis.html).
