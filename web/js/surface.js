// How a structure looks in 3D: a finish for its body system, and what says that it was not
// measured. The marks of state, slice positions and cuts (docs/design.md, "How trust is shown")
// are drawn when the person asks for them. Numbers come from design/tokens.json.

import * as THREE from '../vendor/three/three.module.js';
import { isInferred } from './study.js';

const PATTERNS = { none: 0, slice_lines: 1, stipple: 2, diagonal_hatch: 3, cross_hatch: 4, dots: 5 };

const MARKS = /* glsl */ `
uniform mat4 gltfToIndex;
uniform vec3 gridShape;
uniform int sliceAxis;
uniform int pattern;
uniform bool marks;     // the person asked for the marks of slices and cuts
uniform bool isPartial;
uniform float ratio;
uniform vec4 lines;    // width px, smallest spacing px, lightness shift, opacity
uniform vec4 screenPattern;  // width px, pitch px, lightness shift, opacity
uniform vec4 cutPattern;     // width px, pitch px, lightness shift, opacity
uniform vec4 cutFace;  // lightness shift, chroma scale, tolerance voxels, cosine of tolerance
uniform vec4 dotLook;        // of what was inferred: dot px, pitch px, cover between dots, at the edge
uniform vec4 dotTone;        // grey, and how much the dots cover
uniform float chroma;
uniform bool unlit;
uniform bool glass;    // not measured: seen through where it faces the viewer, firm at its edge
uniform bool ghost;    // faded, so that something else can be seen
uniform float lift;    // under the pointer
uniform float glow;    // chosen: its own light, 0 to 1 (a little more for a moment)
uniform vec4 glowLook; // share of its own light, light at its edge, power of the edge, unused
uniform bool quiet;    // beside the chosen one: readable, but not in its way
uniform vec2 quietLook;  // chroma, light
uniform bool shell;    // seen through where it faces the viewer: glass, or a wall around something
uniform vec3 shellLook;  // cover facing the viewer, cover at the edge, power
uniform float shellLight; // on a light background a pale shell is lost: there it is darker
uniform bool opens;    // what is chosen may lie behind this: it opens there
uniform float openLook;  // how much is left of it in the opening
uniform sampler2D chosenMap;  // red: where the chosen one is, softly; green: how far away, times red
uniform vec2 chosenSize;      // device pixels of the picture
varying vec3 vPlace;
varying float vRests;  // 0 seen, 1 between, 2 inferred; 0 where the file does not say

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
/** Dots in rows, every second row moved by half a step. */
float dotted(vec2 p) {
  vec2 cell = p / dotLook.y;
  cell.x += 0.5 * mod(floor(cell.y), 2.0);
  return 1.0 - smoothstep(dotLook.x * 0.5 - 0.5, dotLook.x * 0.5 + 0.5, length(fract(cell) - 0.5) * dotLook.y);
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
// A part that no image confirms, or a point of an agent's surface that no image speaks for.
// An illustration rests on nothing either, but it is another thing: it keeps its own look.
bool inferred = pattern == 5 || (pattern != 4 && vRests > 1.5);
vec3 atIndex = (gltfToIndex * vec4(vPlace, 1.0)).xyz;
vec2 pixel = gl_FragCoord.xy / ratio;
bool cut = onCutFace(atIndex);
diffuseColor.rgb = scaleChroma(diffuseColor.rgb, chroma);
if (inferred) diffuseColor.rgb = dotTone.rgb * mix(1.6, 1.0, dotted(pixel));
else if (cut) {
  // The images end here, not the body: paler and flat, like a cut in an atlas.
  vec3 flatOne = shiftLightness(scaleChroma(diffuseColor.rgb, cutFace.y), cutFace.x);
  diffuseColor.rgb = mix(diffuseColor.rgb, flatOne, marks ? 1.0 : 0.5);
  if (marks) {
    float s = stripes((pixel.x + pixel.y) * 0.7071, cutPattern.y, cutPattern.x);
    diffuseColor.rgb = mix(diffuseColor.rgb, shiftLightness(diffuseColor.rgb, cutPattern.z), s * cutPattern.w);
  }
} else if (pattern == 1) {
  if (marks) {
    float s = sliceAxis >= 0 ? sliceLines(atIndex) : dots(pixel);
    vec4 look = sliceAxis >= 0 ? lines : screenPattern;
    diffuseColor.rgb = mix(diffuseColor.rgb, shiftLightness(diffuseColor.rgb, look.z), s * look.w);
  }
} else if (pattern > 1) {
  float s = pattern == 2 ? dots(pixel)
    : stripes((pixel.x - pixel.y) * 0.7071, screenPattern.y, screenPattern.x);
  if (pattern == 4) s = max(s, stripes((pixel.x + pixel.y) * 0.7071, screenPattern.y, screenPattern.x));
  diffuseColor.rgb = mix(diffuseColor.rgb, shiftLightness(diffuseColor.rgb, screenPattern.z), s * screenPattern.w);
}
`;

const FINISH = /* glsl */ `
if (unlit || inferred) outgoingLight = diffuseColor.rgb;
else if (cut) outgoingLight = mix(outgoingLight, diffuseColor.rgb, marks ? 1.0 : 0.4);
float turned = 1.0 - abs(dot(normalize(vViewPosition), normal));
outgoingLight = mix(outgoingLight, outgoingLight * 1.12 + 0.05 + 0.5 * turned * turned * turned, lift);
if (quiet) outgoingLight = scaleChroma(outgoingLight, quietLook.x) * mix(quietLook.y, 1.0, 0.5 * lift);
if (glow > 0.0) {
  // In its own colour: a colour says which body system it is, also when it glows.
  outgoingLight = mix(outgoingLight, diffuseColor.rgb * 1.15, glowLook.x * glow);
  outgoingLight += scaleChroma(diffuseColor.rgb, 0.6) * glowLook.y * glow * pow(turned, glowLook.z);
}
if (inferred) {
  // No surface, only dots: nothing in the images says that there is one.
  float cover = mix(dotLook.z, dotLook.w, smoothstep(0.35, 0.95, turned));
  diffuseColor.a *= max(cover, dotTone.a * dotted(gl_FragCoord.xy / ratio));
  if (ghost) diffuseColor.a *= 2.0;
} else if (ghost) diffuseColor.a *= 0.35 + 2.6 * turned * turned;
else if (shell && !glass) {
  outgoingLight *= shellLight;
  diffuseColor.a *= mix(shellLook.x, shellLook.y, pow(turned, shellLook.z));
}
else if (glass) diffuseColor.a *= mix(0.62, 1.08, smoothstep(0.1, 0.8, turned));
diffuseColor.a = min(diffuseColor.a, 1.0);
if (opens) {
  vec2 there = texture2D(chosenMap, gl_FragCoord.xy / chosenSize).rg;
  if (there.r > 0.01 && vViewPosition.z < there.g / there.r) {
    diffuseColor.a *= mix(1.0, openLook, smoothstep(0.08, 0.6, there.r));
  }
}
#include <opaque_fragment>
`;

const four = (p, a, b) => new THREE.Vector4(p[a], p[b], p.lightness_shift, p.opacity);

/**
 * The material of one structure. `facts` are the node's extras in the GLB, `chosen` the shared
 * uniforms that say where the chosen structure is on screen (picture.js).
 */
export function surfaceMaterial(colour, facts, tokens, system, chosen) {
  const inferred = tokens.inferred.surface;
  // A tier or a kind that is not known here is never drawn as measured.
  const look = isInferred(facts) ? inferred : tokens.tier[facts.tier]?.surface ?? tokens.tier.C.surface;
  const { dots } = tokens.pattern;
  const { pattern, partial, scene } = tokens;
  const { focus } = scene;
  // Until the slice positions are known, slice lines fall back to dots that suggest no slices.
  const onScreen = look.pattern === 'slice_lines' ? 'stipple' : look.pattern;
  const flat = pattern[onScreen] ?? pattern.stipple;
  const uniforms = {
    gltfToIndex: { value: new THREE.Matrix4() },
    gridShape: { value: new THREE.Vector3() },
    sliceAxis: { value: -1 },
    pattern: { value: PATTERNS[look.pattern] ?? PATTERNS.stipple },
    marks: { value: false },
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
    dotLook: { value: new THREE.Vector4(dots.dot_px, dots.pitch_px, inferred.face, inferred.rim) },
    dotTone: { value: new THREE.Vector4(...new THREE.Color(inferred.colour).toArray(), dots.opacity) },
    chroma: { value: look.chroma_scale ?? 1 },
    unlit: { value: look.shading === 'unlit' },
    glass: { value: Boolean(look.glass) || look === inferred },
    ghost: { value: false },
    lift: { value: 0 },
    glow: { value: 0 },
    glowLook: { value: new THREE.Vector4(focus.own_light, focus.edge, focus.edge_power, 0) },
    quiet: { value: false },
    quietLook: { value: new THREE.Vector2(focus.near.chroma, focus.near.light_dark) },
    shell: { value: false },
    shellLook: { value: new THREE.Vector3() },
    shellLight: { value: 1 },
    opens: { value: false },
    openLook: { value: focus.open },
    ...chosen,
  };
  const material = new THREE.MeshStandardMaterial({
    color: colour,
    metalness: scene.material.metallic,
    roughness: (scene.finish[system] ?? scene.material).roughness,
  });
  material.userData.uniforms = uniforms;
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      // An attribute that a file does not have reads as 0: seen.
      .replace('#include <common>', `#include <common>
varying vec3 vPlace;
varying float vRests;
attribute float _evidence;`)
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvPlace = position;\nvRests = _evidence;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>\n${MARKS}`)
      .replace('#include <color_fragment>', `#include <color_fragment>\n${COLOUR}`)
      .replace('#include <opaque_fragment>', FINISH);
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

/**
 * Soft panels around the patient, as in a photographer's studio. What they give is shape: a
 * surface is lighter above than below, and a smooth one shows a soft shine.
 */
export function studio(renderer) {
  const room = new THREE.Scene();
  const panel = (value, size, at) => {
    const colour = new THREE.Color().setScalar(value);
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(...size),
      new THREE.MeshBasicMaterial({ color: colour, side: THREE.DoubleSide }));
    mesh.position.set(...at);
    mesh.lookAt(0, 0, 0);
    room.add(mesh);
  };
  room.background = new THREE.Color().setScalar(0.42);
  panel(3.2, [7, 5], [-2, 6, 2.5]); // above, a little to the left and in front
  panel(1.5, [4, 7], [-6, 1, 3]);
  panel(1.1, [2.5, 7], [6.5, 1, 0]);
  panel(0.12, [12, 12], [0, -6, 0]); // the floor
  const maker = new THREE.PMREMGenerator(renderer);
  const { texture } = maker.fromScene(room, 0.03);
  maker.dispose();
  for (const mesh of room.children) {
    mesh.geometry.dispose();
    mesh.material.dispose();
  }
  return texture;
}
