// From the scene to the picture on screen: the surfaces, soft shade where they come close, the
// background, and the lines around a structure. Every step works on pixels. None moves a vertex.

import * as THREE from '../vendor/three/three.module.js';

const FULL = 'varying vec2 uvAt; void main() { uvAt = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }';

const DEPTH = /* glsl */ `
#include <packing>
uniform sampler2D depthMap;
uniform vec2 clip;   // near, far
float viewZ(vec2 uv) { return perspectiveDepthToViewZ(texture2D(depthMap, uv).r, clip.x, clip.y); }
`;

/** Shade by the share of the near surroundings that is filled (scalable ambient obscurance). */
const SHADE = /* glsl */ `
varying vec2 uvAt;
uniform vec2 slope;   // tangents of half the field of view
uniform vec2 texel;
uniform float reach;  // metres
${DEPTH}
vec3 placeAt(vec2 uv) { float z = viewZ(uv); return vec3((uv * 2.0 - 1.0) * slope * -z, z); }
vec3 smaller(vec3 a, vec3 b) { return abs(a.z) < abs(b.z) ? a : b; }
void main() {
  float raw = texture2D(depthMap, uvAt).r;
  vec3 here = placeAt(uvAt);
  if (raw >= 1.0) { gl_FragColor = vec4(1.0, here.z, 0.0, 1.0); return; }
  vec3 dx = smaller(placeAt(uvAt + vec2(texel.x, 0.0)) - here, here - placeAt(uvAt - vec2(texel.x, 0.0)));
  vec3 dy = smaller(placeAt(uvAt + vec2(0.0, texel.y)) - here, here - placeAt(uvAt - vec2(0.0, texel.y)));
  vec3 n = normalize(cross(dx, dy));
  float size = reach / (-here.z * slope.y * 2.0);  // share of the picture's height
  float spin = 6.2832 * fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
  float sum = 0.0;
  const int COUNT = 16;
  for (int i = 0; i < COUNT; i++) {
    float share = (float(i) + 0.5) / float(COUNT);
    float turn = share * 6.2832 * 7.0 + spin;
    vec2 uv = uvAt + vec2(cos(turn) * texel.x / texel.y, sin(turn)) * size * share;
    vec3 v = (placeAt(uv) - here) / reach;
    float near = max(1.0 - dot(v, v), 0.0);
    sum += near * near * near * max((dot(v, n) - 0.03) / (0.02 + dot(v, v)), 0.0);
  }
  gl_FragColor = vec4(max(0.0, 1.0 - sum * 1.6 / float(COUNT)), here.z, 0.0, 1.0);
}`;

const SOFTEN = /* glsl */ `
varying vec2 uvAt;
uniform sampler2D shade;
uniform vec2 along;
uniform float reach;
void main() {
  vec2 here = texture2D(shade, uvAt).rg;
  float sum = here.r, all = 1.0;
  for (int i = -4; i <= 4; i++) {
    if (i == 0) continue;
    vec2 there = texture2D(shade, uvAt + along * float(i)).rg;
    float w = exp(-0.09 * float(i * i)) * max(0.0, 1.0 - abs(there.g - here.g) / (0.35 * reach));
    sum += w * there.r;
    all += w;
  }
  gl_FragColor = vec4(sum / all, here.g, 0.0, 1.0);
}`;

const COMPOSE = /* glsl */ `
varying vec2 uvAt;
uniform sampler2D colourMap;
uniform sampler2D shade;
uniform sampler2D mask;     // red: selected
uniform sampler2D names;    // a number for each structure; blue: to be checked with care
uniform bool withMask;
uniform bool withNames;
uniform float strength;
uniform float reach;
uniform float ratio;
uniform vec2 size;          // device pixels
uniform vec3 middle;
uniform vec3 corner;
uniform vec3 ink;
uniform vec3 line;
uniform vec3 casing;
uniform vec2 selection;     // line and casing, CSS pixels
uniform sampler2D chosenMap;  // red: the chosen structure, spread softly around it
uniform vec3 haloColour;
uniform float halo;         // how much light around it, 0 for none
uniform bool paper;         // on a light background light cannot be added: it takes the colour
uniform vec3 care;          // width, dash, gap
${DEPTH}

float shadeAt(vec2 uv) {
  // Shade is made at half size: near an edge only the samples of the same surface count.
  vec2 cells = vec2(textureSize(shade, 0));
  vec2 at = uv * cells - 0.5;
  vec2 low = floor(at), part = at - low;
  float z = viewZ(uv), sum = 0.0, all = 1e-4;
  for (int i = 0; i < 4; i++) {
    vec2 step2 = vec2(i & 1, i >> 1);
    vec2 s = texelFetch(shade, ivec2(clamp(low + step2, vec2(0.0), cells - 1.0)), 0).rg;
    vec2 b = mix(1.0 - part, part, step2);
    float w = (b.x * b.y + 0.02) * max(1e-3, 1.0 - abs(s.g - z) / (0.3 * reach));
    sum += w * s.r;
    all += w;
  }
  return sum / all;
}

/** The most the mask reaches within some CSS pixels of here. */
float around(float r) {
  float most = 0.0;
  for (int i = 0; i < 16; i++) {
    float a = 6.2832 * float(i) / 16.0;
    most = max(most, texture2D(mask, uvAt + vec2(cos(a), sin(a)) * r * ratio / size).r);
  }
  return most;
}

/** A dashed line where one structure ends, if it or its neighbour there is to be checked. */
float dashes() {
  vec4 here = texture2D(names, uvAt);
  vec2 way = vec2(0.0);
  float hits = 0.0;
  for (int i = 0; i < 12; i++) {
    float a = 6.2832 * float(i) / 12.0;
    vec2 d = vec2(cos(a), sin(a));
    vec4 there = texture2D(names, uvAt + d * care.x * 0.5 * ratio / size);
    if (distance(here.rg, there.rg) > 1e-3 && max(here.b, there.b) > 0.5) { way += d; hits += 1.0; }
  }
  if (hits < 1.0) return 0.0;
  vec2 p = gl_FragCoord.xy / ratio;
  float s = abs(way.x) > abs(way.y) ? p.y : p.x;
  return mod(s, care.y + care.z) < care.y ? smoothstep(0.0, 3.0, hits) : 0.0;
}

vec3 toLight(vec3 c) { return mix(pow((c + 0.055) / 1.055, vec3(2.4)), c / 12.92, step(c, vec3(0.04045))); }
vec3 toScreen(vec3 c) { return mix(1.055 * pow(max(c, 0.0), vec3(1.0 / 2.4)) - 0.055, c * 12.92, step(c, vec3(0.0031308))); }

/** Khronos PBR neutral: keeps a colour as it is and only rolls off what would be too bright. */
vec3 neutral(vec3 c) {
  float x = min(c.r, min(c.g, c.b));
  c -= x < 0.08 ? x - 6.25 * x * x : 0.04;
  float peak = max(c.r, max(c.g, c.b));
  if (peak < 0.76) return c;
  float top = 1.0 - 0.0576 / (peak + 0.24 - 0.76);
  c *= top / peak;
  return mix(c, vec3(top), 1.0 - 1.0 / (0.15 * (peak - top) + 1.0));
}

void main() {
  vec4 c = texture2D(colourMap, uvAt);
  vec2 off = (uvAt - vec2(0.5, 0.54)) * vec2(size.x / size.y, 1.0);
  vec3 back = mix(middle, corner, smoothstep(0.1, 1.0, length(off)));
  vec3 rgb = back;
  if (c.a > 0.0) {
    vec3 own = c.rgb / c.a;
    float open = mix(1.0, shadeAt(uvAt), strength);
    // Light that comes out of a hollow has met its walls: it is darker and more of their colour.
    vec3 wall = clamp(own, 0.0, 1.0) * 0.75;
    vec3 dim = max(vec3(open), ((open * (2.0404 * wall - 0.3324) + (-4.7951 * wall + 0.6417)) * open + (2.7552 * wall + 0.6903)) * open);
    rgb = mix(toLight(back), neutral(own * dim), min(c.a, 1.0));
    rgb = toScreen(rgb);
  }
  if (withNames) rgb = mix(rgb, ink, dashes());
  if (withMask) {
    float outside = 1.0 - texture2D(mask, uvAt).r;
    float spread = texture2D(chosenMap, uvAt).r;
    float light = halo * spread * outside;
    rgb = paper ? mix(rgb, haloColour, min(light, 0.8)) : rgb + (1.0 - rgb) * haloColour * light;
    rgb = mix(rgb, casing, 0.8 * around(selection.x + selection.y) * outside);
    rgb = mix(rgb, line, max(around(selection.x), around(selection.x * 0.5)) * outside);
  }
  // Less than one step of the screen's own scale, so that the background shows no bands.
  rgb += (fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) - 0.5) / 255.0;
  gl_FragColor = vec4(rgb, 1.0);
}`;

const target = (options) => new THREE.WebGLRenderTarget(1, 1, {
  minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: false, ...options,
});

export class Picture {
  /** @param {THREE.WebGLRenderer} renderer @param {object} tokens design/tokens.json */
  constructor(renderer, tokens) {
    this.renderer = renderer;
    const { scene, state } = tokens;
    this.reach = scene.occlusion.radius_mm / 1000;
    this.colour = target({ type: THREE.HalfFloatType, samples: 4, depthBuffer: true });
    this.colour.depthTexture = new THREE.DepthTexture(1, 1, THREE.UnsignedIntType);
    this.shades = [0, 1].map(() => target({ type: THREE.HalfFloatType }));
    this.mask = target({ samples: 4 });
    // The chosen structure and how far away it is, small and soft: for the light around it and
    // for the openings in what stands in front of it.
    this.spread = [0, 1].map(() => target({ type: THREE.HalfFloatType }));
    this.chosen = {
      chosenMap: { value: this.spread[0].texture }, chosenSize: { value: new THREE.Vector2(1, 1) },
    };
    this.names = target({
      minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: true,
    });
    this.spreadPass = new THREE.ShaderMaterial({
      vertexShader: FULL, depthTest: false, depthWrite: false,
      uniforms: { from: { value: null }, along: { value: new THREE.Vector2() } },
      fragmentShader: `varying vec2 uvAt; uniform sampler2D from; uniform vec2 along;
        void main() {
          vec4 sum = vec4(0.0); float all = 0.0;
          for (int i = -6; i <= 6; i++) {
            float w = exp(-0.055 * float(i * i));
            sum += w * texture2D(from, uvAt + along * float(i)); all += w;
          }
          gl_FragColor = sum / all;
        }`,
    });
    this.haloPx = scene.focus.halo_px;
    const shared = {
      depthMap: { value: this.colour.depthTexture },
      clip: { value: new THREE.Vector2() },
      reach: { value: this.reach },
    };
    this.shared = shared;
    const pass = (fragmentShader, uniforms) => new THREE.ShaderMaterial({
      vertexShader: FULL, fragmentShader, uniforms: { ...shared, ...uniforms },
      depthTest: false, depthWrite: false,
    });
    this.shadePass = pass(SHADE, {
      slope: { value: new THREE.Vector2() }, texel: { value: new THREE.Vector2() },
    });
    this.softenPass = pass(SOFTEN, { shade: { value: null }, along: { value: new THREE.Vector2() } });
    const { selection } = scene;
    const { width_px: width, dash_px: dash } = state.check_with_care.silhouette;
    const colours = ['middle', 'corner', 'ink', 'line', 'casing'];
    this.composePass = pass(COMPOSE, {
      colourMap: { value: this.colour.texture },
      shade: { value: this.shades[0].texture },
      mask: { value: this.mask.texture },
      names: { value: this.names.texture },
      withMask: { value: false }, withNames: { value: false },
      strength: { value: scene.occlusion.strength },
      ratio: { value: 1 }, size: { value: new THREE.Vector2() },
      selection: { value: new THREE.Vector2(selection.width_px, selection.casing_px) },
      care: { value: new THREE.Vector3(width, ...dash) },
      chosenMap: this.chosen.chosenMap,
      haloColour: { value: new THREE.Vector3() }, halo: { value: 0 }, paper: { value: false },
      ...Object.fromEntries(colours.map((c) => [c, { value: new THREE.Vector3() }])),
    });
    this.sheet = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.shadePass);
    this.sheet.frustumCulled = false;
    this.flat = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  }

  /** Colours as they are on screen, by name: middle, corner, ink, line, casing. */
  setColours(colours) {
    for (const [name, value] of Object.entries(colours)) {
      const c = new THREE.Color(value).getRGB({}, THREE.SRGBColorSpace);
      this.composePass.uniforms[name].value.set(c.r, c.g, c.b);
    }
  }

  setSize(width, height, ratio) {
    const [w, h] = [Math.floor(width * ratio), Math.floor(height * ratio)];
    for (const t of [this.colour, this.mask, this.names]) t.setSize(w, h);
    const half = [Math.max(1, Math.round(width * ratio / 2)), Math.max(1, Math.round(height * ratio / 2))];
    for (const t of this.shades) t.setSize(...half);
    const small = [Math.max(1, Math.round(width / 3)), Math.max(1, Math.round(height / 3))];
    for (const t of this.spread) t.setSize(...small);
    this.chosen.chosenSize.value.set(w, h);
    this.shadePass.uniforms.texel.value.set(1 / half[0], 1 / half[1]);
    this.composePass.uniforms.size.value.set(w, h);
    this.composePass.uniforms.ratio.value = ratio;
  }

  _run(material, to) {
    this.sheet.material = material;
    this.renderer.setRenderTarget(to);
    this.renderer.render(this.sheet, this.flat);
  }

  /** The light around the chosen structure: a CSS colour, and how strong. */
  setHalo(colour, strength, paper) {
    const c = new THREE.Color(colour).getRGB({}, THREE.SRGBColorSpace);
    const { haloColour, halo, paper: onPaper } = this.composePass.uniforms;
    haloColour.value.set(c.r, c.g, c.b);
    halo.value = strength;
    onPaper.value = paper;
  }

  /** Draws where the chosen structure is, and spreads it over `halo_px` around it. */
  _spread(depthMask, camera) {
    const { renderer, spread } = this;
    renderer.setRenderTarget(spread[0]);
    renderer.render(depthMask, camera);
    const { from, along } = this.spreadPass.uniforms;
    const { width, height } = spread[0];
    const step = this.haloPx / 3 / 6; // in pixels of the small picture
    for (const [a, b, x, y] of [[0, 1, step / width, 0], [1, 0, 0, step / height]]) {
      from.value = spread[a].texture;
      along.value.set(x, y);
      this._run(this.spreadPass, spread[b]);
    }
  }

  /**
   * `mask`, `names`: scenes with what to draw a line around, or null. `depthMask`: the shape of
   * the mask with its distance from the camera, see scene.js.
   */
  draw(scene, camera, { mask = null, names = null, depthMask = null }) {
    const { renderer, shared } = this;
    renderer.setClearColor(0x000000, 0);
    if (depthMask) this._spread(depthMask, camera);
    renderer.setRenderTarget(this.colour);
    renderer.render(scene, camera);
    if (mask) {
      renderer.setRenderTarget(this.mask);
      renderer.render(mask, camera);
    }
    if (names) {
      renderer.setRenderTarget(this.names);
      renderer.render(names, camera);
    }
    shared.clip.value.set(camera.near, camera.far);
    const up = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    this.shadePass.uniforms.slope.value.set(up * camera.aspect, up);
    this._run(this.shadePass, this.shades[0]);
    const { shade, along } = this.softenPass.uniforms;
    for (const [from, to, x, y] of [[0, 1, 1, 0], [1, 0, 0, 1]]) {
      shade.value = this.shades[from].texture;
      along.value.set(x / this.shades[0].width, y / this.shades[0].height);
      this._run(this.softenPass, this.shades[to]);
    }
    this.composePass.uniforms.withMask.value = Boolean(mask);
    this.composePass.uniforms.withNames.value = Boolean(names);
    this._run(this.composePass, null);
  }
}
