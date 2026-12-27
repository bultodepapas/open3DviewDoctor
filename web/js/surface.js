// How a structure looks in 3D. Tier changes its surface, state changes its silhouette, and a cut
// by the edge of the scan changes the cut face. Numbers come from design/tokens.json.

import * as THREE from '../vendor/three/three.module.js';

const PATTERNS = { none: 0, slice_lines: 1, stipple: 2, diagonal_hatch: 3, cross_hatch: 4 };

const MARKS = /* glsl */ `
uniform mat4 gltfToIndex;
uniform vec3 gridShape;
uniform int sliceAxis;
uniform int pattern;
uniform bool isPartial;
uniform float ratio;
uniform vec4 lines;    // width px, smallest spacing px, lightness shift, opacity
uniform vec4 screenPattern;  // width px, pitch px, lightness shift, opacity
uniform vec4 cutPattern;     // width px, pitch px, lightness shift, opacity
uniform vec4 cutFace;  // lightness shift, chroma scale, tolerance voxels, cosine of tolerance
uniform float chroma;
uniform bool unlit;
varying vec3 vPlace;

vec3 shiftLightness(vec3 c, float by) {
  float l = pow(max(dot(c, vec3(0.2126, 0.7152, 0.0722)), 1e-4), 1.0 / 3.0);
  return c * pow(max(l + by, 0.0) / l, 3.0);
}
vec3 scaleChroma(vec3 c, float by) {
  return mix(vec3(dot(c, vec3(0.2126, 0.7152, 0.0722))), c, by);
}
float stripes(float along, float pitch, float width) {
  float d = abs(fract(along / pitch) - 0.5) * pitch;
  return 1.0 - smoothstep(width * 0.5 - 0.5, width * 0.5 + 0.5, d);
}
float axisOf(vec3 v) { return sliceAxis == 0 ? v.x : sliceAxis == 1 ? v.y : v.z; }

// One line where each source slice cuts the surface; every 2nd, 4th, 8th when they crowd.
float sliceLines(vec3 at) {
  float n = axisOf(at);
  float perPixel = max(fwidth(n) * ratio, 1e-6);
  float every = exp2(max(0.0, ceil(log2(lines.y * perPixel))));
  float d = abs(fract(n / every + 0.5) - 0.5) * every / perPixel;
  return 1.0 - smoothstep(lines.x * 0.5 - 0.5, lines.x * 0.5 + 0.5, d);
}
float dots(vec2 p) {
  vec2 cell = (fract(p / screenPattern.y) - 0.5) * screenPattern.y;
  return 1.0 - smoothstep(screenPattern.x * 0.5 - 0.5, screenPattern.x * 0.5 + 0.5, length(cell));
}
bool onCutFace(vec3 at) {
  if (!isPartial || gridShape.x < 1.0) return false;
  vec3 low = abs(at + 0.5);
  vec3 high = abs(gridShape - 0.5 - at);
  // How fast each index changes along the surface: none on a face parallel to the edge.
  vec3 dx = dFdx(at), dy = dFdy(at);
  vec3 n = abs(normalize(cross(dx, dy)));
  vec3 near = step(min(low, high), vec3(cutFace.z));
  return any(greaterThan(near * n, vec3(cutFace.w)));
}
`;

const COLOUR = /* glsl */ `
vec3 atIndex = (gltfToIndex * vec4(vPlace, 1.0)).xyz;
vec2 pixel = gl_FragCoord.xy / ratio;
bool cut = onCutFace(atIndex);
diffuseColor.rgb = scaleChroma(diffuseColor.rgb, chroma);
if (cut) {
  diffuseColor.rgb = shiftLightness(scaleChroma(diffuseColor.rgb, cutFace.y), cutFace.x);
  float s = stripes((pixel.x + pixel.y) * 0.7071, cutPattern.y, cutPattern.x);
  diffuseColor.rgb = mix(diffuseColor.rgb, shiftLightness(diffuseColor.rgb, cutPattern.z), s * cutPattern.w);
} else if (pattern == 1 && sliceAxis >= 0) {
  float s = sliceLines(atIndex);
  diffuseColor.rgb = mix(diffuseColor.rgb, shiftLightness(diffuseColor.rgb, lines.z), s * lines.w);
} else if (pattern > 0) {
  float s = pattern < 3 ? dots(pixel)
    : stripes((pixel.x - pixel.y) * 0.7071, screenPattern.y, screenPattern.x);
  if (pattern == 4) s = max(s, stripes((pixel.x + pixel.y) * 0.7071, screenPattern.y, screenPattern.x));
  diffuseColor.rgb = mix(diffuseColor.rgb, shiftLightness(diffuseColor.rgb, screenPattern.z), s * screenPattern.w);
}
`;

const four = (p, a, b) => new THREE.Vector4(p[a], p[b], p.lightness_shift, p.opacity);

/** The material of one structure. `facts` are the node's extras in the GLB. */
export function surfaceMaterial(colour, facts, tokens) {
  const look = tokens.tier[facts.tier]?.surface ?? tokens.tier.C.surface;
  const { pattern, partial, scene } = tokens;
  // Until the slice positions are known, slice lines fall back to dots that suggest no slices.
  const onScreen = look.pattern === 'slice_lines' ? 'stipple' : look.pattern;
  const flat = pattern[onScreen] ?? pattern.stipple;
  const uniforms = {
    gltfToIndex: { value: new THREE.Matrix4() },
    gridShape: { value: new THREE.Vector3() },
    sliceAxis: { value: -1 },
    pattern: { value: PATTERNS[look.pattern] ?? PATTERNS.stipple },
    isPartial: { value: Boolean(facts.partial) },
    ratio: { value: 1 },
    lines: { value: four(pattern.slice_lines, 'width_px', 'min_spacing_px') },
    screenPattern: { value: four(flat, flat.dot_px ? 'dot_px' : 'width_px', 'pitch_px') },
    cutPattern: { value: four(pattern.cut_hatch, 'width_px', 'pitch_px') },
    cutFace: {
      value: new THREE.Vector4(
        partial.cut_face.lightness_shift,
        partial.cut_face.chroma_scale,
        partial.tolerance_voxels,
        Math.cos(THREE.MathUtils.degToRad(partial.tolerance_deg)),
      ),
    },
    chroma: { value: look.chroma_scale ?? 1 },
    unlit: { value: look.shading === 'unlit' },
  };
  const material = new THREE.MeshStandardMaterial({
    color: colour,
    metalness: scene.material.metallic,
    roughness: scene.material.roughness,
  });
  material.userData.uniforms = uniforms;
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vPlace;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvPlace = position;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>\n${MARKS}`)
      .replace('#include <color_fragment>', `#include <color_fragment>\n${COLOUR}`)
      // A cut face is where the images end, not a surface of the body: it takes no light. Nor
      // does an illustration, which is no surface of this body either.
      .replace(
        '#include <opaque_fragment>',
        'if (cut || unlit) outgoingLight = diffuseColor.rgb;\n#include <opaque_fragment>',
      );
  };
  return material;
}

/** Tells a material where the voxels are. `toIndex` takes LPS mm to voxel numbers (rows). */
export function setGrid(material, toIndex, shape, sliceAxis) {
  const { uniforms } = material.userData;
  // glTF metres -> LPS mm, as in bridge.js, then to voxel numbers.
  const m = toIndex;
  uniforms.gltfToIndex.value.set(
    ...[0, 1, 2].flatMap((r) => [m[r][0] * 1000, m[r][2] * 1000, -m[r][1] * 1000, m[r][3]]),
    0, 0, 0, 1,
  );
  uniforms.gridShape.value.set(...shape);
  uniforms.sliceAxis.value = Number.isInteger(sliceAxis) ? sliceAxis : -1;
}

const HULL_VERTEX = /* glsl */ `
uniform vec2 size;
uniform float ratio;
uniform float width;
varying vec2 vOut;
void main() {
  vec4 at = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  vec3 facing = normalize(normalMatrix * normal);
  vec2 out2d = (projectionMatrix * vec4(facing, 0.0)).xy * size;
  vOut = length(out2d) > 0.0 ? normalize(out2d) : vec2(0.0);
  // A point that faces the viewer has no outward direction on screen, so it stays. Moving it
  // would turn triangles over and leave specks on the surface.
  float reach = width * smoothstep(0.0, 0.4, length(facing.xy));
  at.xy += vOut * reach * ratio * 2.0 / size * at.w;
  gl_Position = at;
}`;

const HULL_FRAGMENT = /* glsl */ `
uniform vec3 colour;
uniform vec2 dash;
uniform float ratio;
varying vec2 vOut;
void main() {
  if (dash.x > 0.0) {
    // Measured along the edge, which runs across the outward direction.
    float along = (abs(vOut.x) > abs(vOut.y) ? gl_FragCoord.y : gl_FragCoord.x) / ratio;
    if (mod(along, dash.x + dash.y) > dash.x) discard;
  }
  gl_FragColor = vec4(colour, 1.0);
  #include <colorspace_fragment>
}`;

/**
 * A copy of the surface pushed outwards by some pixels, seen only around the edge.
 * `over` draws it on top of everything, outside the silhouette that maskMaterial marked.
 */
export function hullMaterial({ width, colour = '#000000', dash = null, over = false }) {
  const material = new THREE.ShaderMaterial({
    uniforms: {
      size: { value: new THREE.Vector2(1, 1) },
      ratio: { value: 1 },
      width: { value: width },
      colour: { value: new THREE.Color(colour) },
      dash: { value: new THREE.Vector2(...(dash ?? [0, 0])) },
    },
    vertexShader: HULL_VERTEX,
    fragmentShader: HULL_FRAGMENT,
    side: over ? THREE.DoubleSide : THREE.BackSide,
  });
  if (over) {
    material.transparent = true; // drawn after everything else
    material.depthTest = false;
    material.depthWrite = false;
    material.stencilWrite = true;
    material.stencilRef = 1;
    material.stencilFunc = THREE.NotEqualStencilFunc;
  } else {
    // Slightly behind the surface it belongs to.
    material.polygonOffset = true;
    material.polygonOffsetFactor = 2;
    material.polygonOffsetUnits = 2;
  }
  return material;
}

/** Marks the silhouette of a structure without drawing it. */
export function maskMaterial() {
  return new THREE.MeshBasicMaterial({
    transparent: true,
    colorWrite: false,
    depthTest: false,
    depthWrite: false,
    side: THREE.DoubleSide,
    stencilWrite: true,
    stencilRef: 1,
    stencilZPass: THREE.ReplaceStencilOp,
  });
}

