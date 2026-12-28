// Words drawn into the 3D picture while an illustration is visible (docs/design.md, "Tier D").

import * as THREE from '../vendor/three/three.module.js';

const FRAGMENT = /* glsl */ `
uniform sampler2D words;
uniform vec2 tile;    // CSS pixels between two instances
uniform vec2 anchor;  // where the middle of one instance lies
uniform float angle;
uniform float ratio;
uniform float strength;
void main() {
  vec2 p = gl_FragCoord.xy / ratio - anchor;
  p = vec2(cos(angle) * p.x + sin(angle) * p.y, cos(angle) * p.y - sin(angle) * p.x);
  vec4 ink = texture2D(words, fract(p / tile + 0.5));
  gl_FragColor = vec4(ink.rgb, ink.a * strength);
  #include <colorspace_fragment>
}`;

export class Watermark {
  /** @param {object} look the entry "watermark" of design/tokens.json */
  constructor(look) {
    this.look = look;
    this.text = '';
    this.made = '';
    this.scene = new THREE.Scene();
    this.camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    this.material = new THREE.ShaderMaterial({
      uniforms: {
        words: { value: null },
        tile: { value: new THREE.Vector2(1, 1) },
        anchor: { value: new THREE.Vector2() },
        angle: { value: THREE.MathUtils.degToRad(look.angle_deg) },
        ratio: { value: 1 },
        strength: { value: look.opacity },
      },
      vertexShader: 'void main() { gl_Position = vec4(position.xy, 0.0, 1.0); }',
      fragmentShader: FRAGMENT,
      transparent: true,
      depthTest: false,
      depthWrite: false,
    });
    const sheet = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.material);
    sheet.frustumCulled = false;
    this.scene.add(sheet);
  }

  /** `at`: the middle of the illustration, in CSS pixels from the bottom left. */
  draw(renderer, { width, height, ratio, at }) {
    const { uniforms } = this.material;
    const now = [this.text, width, height, ratio].join('|');
    if (now !== this.made) {
      this._write(width, height, ratio);
      this.made = now;
    }
    // One instance lies whole over the picture, even if the illustration is at its edge.
    const inside = (v, size, half) => Math.min(Math.max(v, Math.min(half, size / 2)), Math.max(size - half, size / 2));
    uniforms.anchor.value.set(
      inside(at[0], width, this.reach[0]), inside(at[1], height, this.reach[1]),
    );
    uniforms.ratio.value = ratio;
    renderer.autoClear = false;
    renderer.render(this.scene, this.camera);
    renderer.autoClear = true;
  }

  _write(width, height, ratio) {
    const { font_size_short_side: share, min_font_px: least, pitch_short_side: apart, casing_px: casing } = this.look;
    const short = Math.min(width, height);
    const font = Math.max(least, share * short);
    const canvas = document.createElement('canvas');
    const g = canvas.getContext('2d');
    const face = `650 ${font}px system-ui, sans-serif`;
    g.font = face;
    // At the comma: one line would be wider than a phone.
    const lines = this.text.split(/(?<=,) /);
    const wide = Math.max(...lines.map((line) => g.measureText(line).width)) + 2 * casing;
    const high = lines.length * font * 1.25;
    const tile = [Math.max(wide * 1.15, apart * short), Math.max(high * 1.6, apart * short)];
    canvas.width = Math.ceil(tile[0] * ratio);
    canvas.height = Math.ceil(tile[1] * ratio);
    g.setTransform(canvas.width / tile[0], 0, 0, canvas.height / tile[1], canvas.width / 2, canvas.height / 2);
    g.font = face;
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    g.lineJoin = 'round';
    g.lineWidth = 2 * casing;
    g.strokeStyle = this.look.casing;
    g.fillStyle = this.look.ink;
    lines.forEach((line, n) => {
      const y = (n - (lines.length - 1) / 2) * font * 1.25;
      g.strokeText(line, 0, y);
      g.fillText(line, 0, y);
    });
    const words = new THREE.CanvasTexture(canvas);
    words.colorSpace = THREE.SRGBColorSpace;
    words.minFilter = THREE.LinearFilter;
    words.generateMipmaps = false;
    this.material.uniforms.words.value?.dispose();
    this.material.uniforms.words.value = words;
    this.material.uniforms.tile.value.set(...tile);
    const { angle } = this.material.uniforms;
    const [c, s] = [Math.abs(Math.cos(angle.value)), Math.abs(Math.sin(angle.value))];
    this.reach = [(wide * c + high * s) / 2, (wide * s + high * c) / 2];
  }
}
