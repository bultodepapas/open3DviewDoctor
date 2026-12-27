// The 3D scene: one mesh per structure, drawn in glTF metres exactly as the file gives them.
// Nothing here moves, scales or mirrors a structure. Only the camera moves. A lighter version of
// the model stores its points as 16-bit steps; they become metres as its file says, see metres().

import * as THREE from '../vendor/three/three.module.js';
import { GLTFLoader } from '../vendor/three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from '../vendor/three/addons/controls/OrbitControls.js';
import { DIRECTIONS, gltfToLps, lpsDirectionToGltf, lpsToGltf } from './bridge.js';
import { hullMaterial, maskMaterial, setGrid, surfaceMaterial } from './surface.js';
import { Watermark } from './watermark.js';

const FIELD_OF_VIEW = 30;

/**
 * Leaves a structure's points in metres with no transform on its node. The only transform
 * accepted is the one of src/trasluz/export/glb.py: one positive scale and a translation. Any
 * other would turn, stretch or mirror the patient, so the file is refused.
 */
function metres(node, key) {
  node.updateMatrixWorld();
  const { position, quaternion, scale } = node;
  const plain = node.matrixWorld.equals(new THREE.Matrix4());
  if (plain) return;
  const turned = !quaternion.equals(new THREE.Quaternion());
  if (turned || !(scale.x > 0) || scale.y !== scale.x || scale.z !== scale.x) {
    throw new Error(`${key}: the file moves this structure`);
  }
  const steps = node.geometry.attributes.position;
  const points = new Float32Array(steps.count * 3);
  for (let n = 0; n < steps.count; n++) {
    points[3 * n] = position.x + steps.getX(n) * scale.x;
    points[3 * n + 1] = position.y + steps.getY(n) * scale.x;
    points[3 * n + 2] = position.z + steps.getZ(n) * scale.x;
  }
  node.geometry.setAttribute('position', new THREE.BufferAttribute(points, 3));
  // The loader measured both in steps. A wrong sphere makes three.js skip the structure.
  node.geometry.computeBoundingBox();
  node.geometry.computeBoundingSphere();
}

export class Scene3D {
  /**
   * @param {{canvas: HTMLCanvasElement, compass: HTMLCanvasElement, tokens: object,
   *          onPick: (key: string | null) => void}} options
   */
  constructor({ canvas, compass, tokens, onPick }) {
    this.canvas = canvas;
    this.compass = compass;
    this.tokens = tokens;
    this.structures = new Map();
    this.selected = null;
    this.fade = true;
    // stencil: the selection's outline is drawn around its silhouette only.
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, stencil: true });
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(FIELD_OF_VIEW, 1, 0.001, 10);
    this._light();
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.addEventListener('change', () => this.draw());
    // Until the person moves the camera, a change of size keeps everything in the frame.
    this.controls.addEventListener('start', () => (this.framed = false));
    this.cursor = this._makeCursor();
    this.watermark = new Watermark(tokens.watermark);
    this._listenForPicks(onPick);
    new ResizeObserver(() => this.resize()).observe(canvas.parentElement);
    this.resize();
  }

  _light() {
    const { ambient, key, key_direction_camera: direction } = this.tokens.scene.light;
    // Scaled so that a surface facing the light shows its token colour and never more.
    const scale = Math.PI / (ambient + key);
    this.scene.add(new THREE.AmbientLight(0xffffff, ambient * scale));
    const lamp = new THREE.DirectionalLight(0xffffff, key * scale);
    lamp.position.set(...direction);
    // The light moves with the camera, so that no side of the patient is in the dark.
    this.camera.add(lamp, lamp.target);
    this.scene.add(this.camera);
  }

  /** A dot at the point the slices cross in. It is drawn over everything: it is not anatomy. */
  _makeCursor() {
    const material = new THREE.PointsMaterial({ size: 9, sizeAttenuation: false, depthTest: false });
    material.transparent = true;
    material.onBeforeCompile = (shader) => {
      shader.fragmentShader = shader.fragmentShader.replace(
        '#include <clipping_planes_fragment>',
        'if (length(gl_PointCoord - 0.5) > 0.5) discard;',
      );
    };
    const geometry = new THREE.BufferGeometry().setAttribute(
      'position',
      new THREE.Float32BufferAttribute([0, 0, 0], 3),
    );
    const dot = new THREE.Points(geometry, material);
    dot.renderOrder = 20;
    dot.visible = false;
    this.scene.add(dot);
    return dot;
  }

  /**
   * Reads the GLB files of one level of detail. A structure that is already drawn gets the new
   * surface in place, all in one step. `fresh`: the files are another model, which takes the
   * place of the one drawn, and may hold illustrations. The camera stays. Returns what the first
   * file says about itself.
   */
  async load(buffers, colourOf, { fresh = false } = {}) {
    const files = [];
    for (const buffer of buffers) files.push(await new GLTFLoader().parseAsync(buffer, ''));
    // Tier D is not this person's anatomy. It is only expected in the version an agent worked on,
    // where the page keeps it hidden until someone turns it on.
    const nodes = files.flatMap((file) => [...file.scene.children]).filter((node) =>
      node.isMesh && node.userData.key && (node.userData.tier !== 'D' || fresh));
    for (const node of nodes) metres(node, node.userData.key); // before anything is taken away
    const first = this.structures.size === 0;
    if (fresh) this._clear();
    for (const node of nodes) {
      const facts = node.userData;
      if (this.structures.has(facts.key)) this._replace(node, facts);
      else this._add(node, facts, colourOf(facts));
    }
    if (first) this.view('front');
    this._refresh();
    return files[0].asset.extras ?? {};
  }

  _clear() {
    for (const s of this.structures.values()) {
      s.mesh.geometry.dispose();
      for (const part of [s.mesh, s.care, ...s.outline]) {
        if (!part) continue;
        part.material.dispose();
        this.scene.remove(part);
      }
    }
    this.structures.clear();
  }

  _replace(node, facts) {
    const s = this.structures.get(facts.key);
    const { geometry } = node;
    geometry.computeBoundingBox();
    s.mesh.geometry.dispose();
    for (const part of [s.mesh, s.care, ...s.outline]) if (part) part.geometry = geometry;
    s.triangles = geometry.index.count / 3;
  }

  _add(node, facts, colour) {
    const { geometry } = node;
    const own = new THREE.Color(node.material.color);
    if (colour) own.set(colour);
    const mesh = new THREE.Mesh(geometry, surfaceMaterial(own, facts, this.tokens));
    mesh.userData = { key: facts.key };
    const parts = { mesh, care: null, outline: [] };
    const base = this.tokens.tier[facts.tier]?.surface.opacity ?? 1;
    const look = this.tokens.state[facts.state]?.silhouette;
    if (look) {
      parts.care = new THREE.Mesh(geometry, hullMaterial({
        width: look.width_px, dash: look.dash_px, colour: this.ink ?? '#000000',
      }));
    }
    const { width_px: line, casing_px: casing, line: ink, casing: edge } = this.tokens.scene.selection;
    parts.outline = [
      new THREE.Mesh(geometry, maskMaterial()),
      new THREE.Mesh(geometry, hullMaterial({ width: line + 2 * casing, colour: edge, over: true })),
      new THREE.Mesh(geometry, hullMaterial({ width: line + casing, colour: ink, over: true })),
      new THREE.Mesh(geometry, hullMaterial({ width: casing, colour: edge, over: true })),
    ];
    parts.outline.forEach((part, n) => {
      part.renderOrder = 10 + n;
      part.visible = false;
    });
    this.scene.add(mesh, ...parts.outline, ...(parts.care ? [parts.care] : []));
    geometry.computeBoundingBox();
    this.structures.set(facts.key, {
      ...parts,
      facts,
      colour: `#${own.getHexString()}`,
      triangles: geometry.index.count / 3,
      visible: true,
      base, // of its tier; the person's own choice is multiplied with it
      opacity: 1,
    });
  }

  /** The grid of the scan, for the marks that depend on it: slice lines and cut faces. */
  setGrid(toIndex, shape, sliceAxis) {
    for (const s of this.structures.values()) setGrid(s.mesh.material, toIndex, shape, sliceAxis);
    this.draw();
  }

  setVisible(key, visible) {
    const s = this.structures.get(key);
    if (s) s.visible = visible;
    this._refresh();
  }

  setOpacity(key, opacity) {
    const s = this.structures.get(key);
    if (s) s.opacity = opacity;
    this._refresh();
  }

  select(key) {
    this.selected = this.structures.has(key) ? key : null;
    this._refresh();
  }

  setFade(on) {
    this.fade = on;
    this._refresh();
  }

  _refresh() {
    const focus = this.structures.get(this.selected)?.visible ? this.selected : null;
    for (const [key, s] of this.structures) {
      const faded = this.fade && focus !== null && key !== focus;
      const wanted = s.opacity * s.base;
      const opacity = faded ? Math.min(wanted, this.tokens.scene.context_opacity) : wanted;
      const { mesh } = s;
      mesh.visible = s.visible;
      const see = opacity < 1;
      if (mesh.material.transparent !== see) {
        mesh.material.transparent = see;
        mesh.material.needsUpdate = true;
      }
      mesh.material.opacity = opacity;
      mesh.material.depthWrite = !faded;
      if (s.care) s.care.visible = s.visible && !faded;
      for (const part of s.outline) part.visible = s.visible && key === focus;
    }
    this.draw();
  }

  get visibleTriangles() {
    let total = 0;
    for (const s of this.structures.values()) if (s.visible) total += s.triangles;
    return total;
  }

  /** The surface of a structure as stored: glTF metres and vertex numbers. */
  surface(key) {
    const geometry = this.structures.get(key)?.mesh.geometry;
    return geometry && { points: geometry.attributes.position.array, index: geometry.index.array };
  }

  colourOf(key) {
    return this.structures.get(key)?.colour ?? null;
  }

  /** Centre of a structure's box in LPS mm. Only used when there is no label map. */
  centreOf(key) {
    const box = this.structures.get(key)?.mesh.geometry.boundingBox;
    return box ? gltfToLps(box.getCenter(new THREE.Vector3()).toArray()) : null;
  }

  setCursor(point) {
    this.cursor.visible = Boolean(point);
    if (point) this.cursor.position.set(...lpsToGltf(point));
    this.draw();
  }

  _bounds() {
    const box = new THREE.Box3();
    for (const s of this.structures.values()) {
      if (s.visible) box.union(s.mesh.geometry.boundingBox);
    }
    if (box.isEmpty()) {
      for (const s of this.structures.values()) box.union(s.mesh.geometry.boundingBox);
    }
    return box.getBoundingSphere(new THREE.Sphere());
  }

  /** Looks at the patient from a side: the camera stands on that side of the patient. */
  view(name) {
    const letter = { front: 'A', back: 'P', left: 'L', right: 'R', top: 'S', bottom: 'I' }[name];
    const from = new THREE.Vector3(...lpsDirectionToGltf(DIRECTIONS[letter]));
    // Straight above, "up" has no direction. A hair towards the front fixes the front side.
    if (letter === 'S' || letter === 'I') {
      from.addScaledVector(new THREE.Vector3(...lpsDirectionToGltf(DIRECTIONS.A)), 1e-3);
    }
    this._place(from);
  }

  /** Same direction, everything visible in the frame. */
  fit() {
    this._place(this.camera.position.clone().sub(this.controls.target));
  }

  _place(direction) {
    const { center, radius } = this._bounds();
    if (!(radius > 0)) return;
    const half = THREE.MathUtils.degToRad(FIELD_OF_VIEW / 2);
    const narrow = Math.min(half, Math.atan(Math.tan(half) * this.camera.aspect));
    const distance = (1.08 * radius) / Math.sin(narrow);
    this.controls.target.copy(center);
    this.camera.position.copy(center).addScaledVector(direction.normalize(), distance);
    this.camera.near = distance / 100;
    this.camera.far = distance * 10;
    this.camera.updateProjectionMatrix();
    this.controls.update();
    this.framed = true;
    this.draw();
  }

  /** Turns the camera around the patient by degrees. */
  turn(sideways, up) {
    const offset = this.camera.position.clone().sub(this.controls.target);
    const s = new THREE.Spherical().setFromVector3(offset);
    s.theta += THREE.MathUtils.degToRad(sideways);
    s.phi = THREE.MathUtils.clamp(s.phi - THREE.MathUtils.degToRad(up), 0.001, Math.PI - 0.001);
    this.camera.position.copy(this.controls.target).add(offset.setFromSpherical(s));
    this.controls.update();
    this.draw();
  }

  zoom(factor) {
    const offset = this.camera.position.clone().sub(this.controls.target);
    this.camera.position.copy(this.controls.target).addScaledVector(offset, factor);
    this.framed = false;
    this.controls.update();
    this.draw();
  }

  /** A click, not the end of a drag, selects what is under it. */
  _listenForPicks(onPick) {
    let start = null;
    this.canvas.addEventListener('pointerdown', (e) => {
      start = e.isPrimary && e.button === 0 ? [e.clientX, e.clientY] : null;
    });
    this.canvas.addEventListener('pointerup', (e) => {
      if (!start || Math.hypot(e.clientX - start[0], e.clientY - start[1]) > 5) return;
      const box = this.canvas.getBoundingClientRect();
      onPick(this.pick(e.clientX - box.left, e.clientY - box.top));
    });
  }

  /** The structure drawn at a point of the canvas (CSS pixels), or null. */
  pick(x, y) {
    const at = new THREE.Vector2((x / this.width) * 2 - 1, 1 - (y / this.height) * 2);
    const ray = new THREE.Raycaster();
    ray.setFromCamera(at, this.camera);
    const meshes = [...this.structures.values()].filter((s) => s.visible).map((s) => s.mesh);
    return ray.intersectObjects(meshes, false)[0]?.object.userData.key ?? null;
  }

  resize() {
    const box = this.canvas.parentElement.getBoundingClientRect();
    if (!box.width || !box.height) return;
    this.width = box.width;
    this.height = box.height;
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.renderer.setSize(box.width, box.height, false);
    this.camera.aspect = box.width / box.height;
    this.camera.updateProjectionMatrix();
    if (this.framed) this.fit();
    this.draw();
  }

  /** Takes the colours of the current theme from the page. */
  setTheme(css) {
    this.scene.background = new THREE.Color(css('--scene-background'));
    this.ink = css('--scene-ink');
    this.cursor.material.color.set(this.ink);
    for (const s of this.structures.values()) s.care?.material.uniforms.colour.value.set(this.ink);
    this.draw();
  }

  /** What stands across the picture while an illustration is visible. */
  setWatermark(text) {
    this.watermark.text = text;
    this.draw();
  }

  /** Draws on the next frame. Nothing is drawn while nothing changes. */
  draw() {
    if (this.pending) return;
    this.pending = requestAnimationFrame(() => {
      this.pending = 0;
      this.drawNow();
    });
  }

  drawNow() {
    if (!this.width) return;
    const ratio = this.renderer.getPixelRatio();
    const size = [this.width * ratio, this.height * ratio];
    for (const s of this.structures.values()) {
      for (const part of [s.care, ...s.outline]) {
        const { uniforms } = part?.material ?? {};
        if (uniforms?.size) {
          uniforms.size.value.set(...size);
          uniforms.ratio.value = ratio;
        }
      }
      s.mesh.material.userData.uniforms.ratio.value = ratio;
    }
    this.renderer.render(this.scene, this.camera);
    this._drawWatermark(ratio);
    this._drawCompass();
  }

  /** The words over an illustration are part of the picture, so a screenshot has them too. */
  _drawWatermark(ratio) {
    const box = new THREE.Box3();
    for (const s of this.structures.values()) {
      if (s.visible && s.facts.tier === 'D') box.union(s.mesh.geometry.boundingBox);
    }
    if (box.isEmpty()) return;
    const at = box.getCenter(new THREE.Vector3()).project(this.camera);
    this.watermark.draw(this.renderer, {
      width: this.width, height: this.height, ratio,
      at: [(at.x + 1) / 2 * this.width, (at.y + 1) / 2 * this.height],
    });
  }

  /**
   * Letters for the patient's directions as the camera sees them now.
   *
   * They come from the patient directions and the camera's position alone. They do not follow
   * the drawn meshes, so if a mesh were drawn mirrored the letters would disagree with it.
   */
  directionsOnScreen() {
    const right = new THREE.Vector3();
    const up = new THREE.Vector3();
    const towards = new THREE.Vector3();
    this.camera.matrixWorld.extractBasis(right, up, towards);
    return Object.entries(DIRECTIONS).map(([letter, axis]) => {
      const d = new THREE.Vector3(...lpsDirectionToGltf(axis));
      return { letter, x: d.dot(right), y: -d.dot(up), towards: d.dot(towards) };
    });
  }

  _drawCompass() {
    const size = this.compass.clientWidth;
    if (!size) return;
    const ratio = Math.min(devicePixelRatio, 2);
    this.compass.width = this.compass.height = Math.round(size * ratio);
    const g = this.compass.getContext('2d');
    g.setTransform(ratio, 0, 0, ratio, size / 2 * ratio, size / 2 * ratio);
    g.clearRect(-size, -size, 2 * size, 2 * size);
    const reach = size / 2 - 11;
    g.strokeStyle = g.fillStyle = this.ink;
    g.font = `650 ${this.tokens.scene.side_marker.font_px}px system-ui, sans-serif`;
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    for (const d of this.directionsOnScreen().sort((a, b) => a.towards - b.towards)) {
      const [x, y] = [d.x * reach, d.y * reach];
      const long = Math.hypot(d.x, d.y);
      // Pointing at the viewer or away: a letter there would cover the centre.
      if (long < 0.3) continue;
      g.globalAlpha = d.towards < -0.3 ? 0.55 : 1;
      g.beginPath();
      g.moveTo(0, 0);
      g.lineTo(x * (1 - 11 / (long * reach)), y * (1 - 11 / (long * reach)));
      g.stroke();
      g.fillText(d.letter, x, y + 1);
    }
    g.globalAlpha = 1;
  }
}
