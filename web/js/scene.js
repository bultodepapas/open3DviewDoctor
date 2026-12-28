// The 3D scene: one mesh per structure, drawn in glTF metres exactly as the file gives them.
// Nothing here moves, scales or mirrors a structure. Only the camera moves. A lighter version of
// the model stores its points as 16-bit steps; they become metres as its file says, see metres().

import * as THREE from '../vendor/three/three.module.js';
import { GLTFLoader } from '../vendor/three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from '../vendor/three/addons/controls/OrbitControls.js';
import { DIRECTIONS, gltfToLps, lpsDirectionToGltf, lpsToGltf } from './bridge.js';
import { Picture } from './picture.js';
import { isInferred } from './study.js';
import { setGrid, studio, surfaceMaterial } from './surface.js';

const FIELD_OF_VIEW = 26;
/** The empty border around a model that was fitted to the picture, as a share of it. */
const MARGIN = 0.04;
/** The first view: from the front, a little from the patient's left and from above. */
const OPENING = [38, 12];
/** The body systems that stay readable beside a chosen structure of one of them. */
const SKELETON = ['bone', 'cartilage', 'nervous'];
/** Slower than this from picture to picture, and a turning model is drawn with fewer pixels. */
const SLOW_MS = 40;

const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const scenePoint = (point) => new THREE.Vector3(...lpsToGltf(point));

/** Rotate about the image's first edge and the perpendicular in its plane. The signed
 * displacement ranges from the cursor to the grid boundary along the NEW normal.
 * Only the clipping equation changes. An oblique cut never borrows a nearby image. */
function sectionPlane({ corners, oblique }) {
  const [a, b, c] = corners.map(scenePoint);
  const plane = new THREE.Plane().setFromCoplanarPoints(a, b, c);
  if (!oblique) return plane;
  const { pivot, bounds, tilt, turn, offset } = oblique;
  const u = b.sub(a).normalize();
  const v = new THREE.Vector3().crossVectors(plane.normal, u).normalize();
  const normal = plane.normal;
  normal.applyAxisAngle(v, THREE.MathUtils.degToRad(turn));
  normal.applyAxisAngle(u, THREE.MathUtils.degToRad(tilt));
  plane.setFromNormalAndCoplanarPoint(normal, scenePoint(pivot));
  const distances = bounds.map((point) => plane.distanceToPoint(scenePoint(point)));
  const limit = offset < 0 ? Math.min(...distances) : Math.max(...distances);
  plane.constant -= limit * Math.abs(offset) / 100;
  return plane;
}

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

/** The surfaces in the files of a model that is not drawn: key to {points, index}, as `surface`. */
export async function surfacesIn(buffers) {
  const found = new Map();
  for (const buffer of buffers) {
    const file = await new GLTFLoader().parseAsync(buffer, '');
    for (const node of file.scene.children) {
      if (!node.isMesh || !node.userData.key) continue;
      metres(node, node.userData.key);
      const { attributes, index } = node.geometry;
      found.set(node.userData.key, { points: attributes.position.array, index: index.array });
    }
  }
  return found;
}

/** Some of the points of a surface, enough to know how far it reaches from any side. */
function sampleOf(geometry) {
  const { array, count } = geometry.attributes.position;
  const step = Math.max(1, Math.floor(count / 800));
  const out = [];
  for (let n = 0; n < count; n += step) out.push(new THREE.Vector3().fromArray(array, 3 * n));
  return out;
}

/**
 * The directions a surface faces, each one averaged with those around it. Only the light uses
 * them: the steps between voxels stay in the shape, its silhouette and its outline on the
 * images, but do not cover the form with ripples. How often is a matter of the triangles' size.
 */
function softNormals(geometry, { soften_mm: wanted, max_rounds: most, max_work: work }) {
  const { array: points } = geometry.attributes.position;
  const index = geometry.index.array;
  const exact = geometry.attributes.normal;
  const triangles = index.length / 3;
  let long = 0;
  const step = 3 * Math.max(1, Math.floor(triangles / 500));
  let seen = 0;
  for (let n = 0; n < index.length; n += step, seen++) {
    const [a, b] = [3 * index[n], 3 * index[n + 1]];
    long += Math.hypot(points[a] - points[b], points[a + 1] - points[b + 1], points[a + 2] - points[b + 2]);
  }
  const edge = Math.max(1000 * long / Math.max(1, seen), 1e-3);
  const rounds = Math.min(most, Math.round((wanted / edge) ** 2), Math.floor(work / triangles));
  if (rounds < 1) return exact;
  let now = new Float32Array(points.length);
  for (let n = 0; n < exact.count; n++) {
    now[3 * n] = exact.getX(n);
    now[3 * n + 1] = exact.getY(n);
    now[3 * n + 2] = exact.getZ(n);
  }
  for (let round = 0; round < rounds; round++) {
    const next = new Float32Array(now.length);
    for (let n = 0; n < index.length; n += 3) {
      const [a, b, c] = [3 * index[n], 3 * index[n + 1], 3 * index[n + 2]];
      for (let k = 0; k < 3; k++) {
        const sum = now[a + k] + now[b + k] + now[c + k];
        next[a + k] += sum;
        next[b + k] += sum;
        next[c + k] += sum;
      }
    }
    for (let n = 0; n < next.length; n += 3) {
      const size = Math.hypot(next[n], next[n + 1], next[n + 2]) || 1;
      next[n] /= size;
      next[n + 1] /= size;
      next[n + 2] /= size;
    }
    now = next;
  }
  return new THREE.BufferAttribute(now, 3);
}

export class Scene3D {
  /**
   * @param {{canvas: HTMLCanvasElement, compass: HTMLCanvasElement, tokens: object,
   *          onPick: (key: string | null, point: number[] | null) => void,
   *          onHover?: (key: string | null, x: number, y: number) => void}} options
   */
  constructor({ canvas, compass, tokens, onPick, onHover = () => {} }) {
    this.canvas = canvas;
    this.compass = compass;
    this.tokens = tokens;
    this.onHover = onHover;
    this.structures = new Map();
    this.selected = null;
    this.hovered = null;
    this.fade = true;
    this.contextOpacity = tokens.scene.context_opacity;
    this.marks = false;
    this.glass = false;
    this.pulse = 1;
    // The surfaces are drawn and smoothed in a target of their own: see picture.js.
    this.renderer = new THREE.WebGLRenderer({
      canvas, antialias: false, depth: false, stencil: false, powerPreference: 'high-performance',
    });
    this.scene = new THREE.Scene();
    this.names = new THREE.Scene(); // every structure in a colour of its own, to find it again
    this.mask = new THREE.Scene(); // what has a line around it
    this.camera = new THREE.PerspectiveCamera(FIELD_OF_VIEW, 1, 0.001, 10);
    this.picture = new Picture(this.renderer, tokens);
    this.renderer.localClippingEnabled = true; // for the cut, see setCut
    this._light();
    this._makeMask();
    this._makeCut();
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.rotateSpeed = 0.9;
    this.controls.zoomSpeed = 0.8;
    this.controls.zoomToCursor = true;
    this.controls.addEventListener('change', () => this.draw());
    this.controls.addEventListener('start', () => {
      this._stop();
      // Until the person moves the camera, a change of size keeps everything in the frame.
      this.framed = false;
      this.moving = true;
      this._hover(null);
    });
    this.controls.addEventListener('end', () => {
      this.moving = false;
      this._sharpness();
      this.draw();
    });
    this.cursor = this._makeCursor();
    this._listenForPicks(onPick);
    this._listenToCompass();
    new ResizeObserver(() => this.resize()).observe(canvas.parentElement);
    this.resize();
  }

  /** Three lamps and a studio. All of it moves with the camera: no side of the patient is dark. */
  _light() {
    const { light } = this.tokens.scene;
    this.scene.environment = studio(this.renderer);
    this.scene.environmentIntensity = light.studio;
    for (const name of ['key', 'fill', 'rim']) {
      const lamp = new THREE.DirectionalLight(0xffffff, light[name] * light.exposure);
      lamp.position.set(...light[`${name}_direction_camera`]);
      this.camera.add(lamp, lamp.target);
    }
    this.scene.add(this.camera);
  }

  /** The flat shape of the selected structure: the line runs around it. */
  _makeMask() {
    this.shape = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({
      color: 0xff0000, depthTest: false, depthWrite: false, side: THREE.DoubleSide,
    }));
    this.shape.visible = false;
    this.shape.frustumCulled = false;
    this.mask.add(this.shape);
    // The same shape with its distance from the camera.
    this.depthMask = new THREE.Scene();
    this.depthShape = new THREE.Mesh(this.shape.geometry, new THREE.ShaderMaterial({
      vertexShader: `varying float far;
        #include <clipping_planes_pars_vertex>
        void main() {
          vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
          far = -mvPosition.z;
          gl_Position = projectionMatrix * mvPosition;
          #include <clipping_planes_vertex>
        }`,
      fragmentShader: `varying float far;
        #include <clipping_planes_pars_fragment>
        void main() {
          #include <clipping_planes_fragment>
          gl_FragColor = vec4(1.0, far, 0.0, 1.0);
        }`,
      depthTest: false, depthWrite: false, clipping: true,
    }));
    this.depthShape.frustumCulled = false;
    this.depthMask.add(this.depthShape);
  }

  /** Where the cut stands: the image of the scan, whole on the cut faces and dimmed around them. */
  _makeCut() {
    this.cut = null;
    this.cutSign = 1;
    this.sheets = ['around', 'inside'].map((part, n) => {
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array(12), 3));
      // The first row of a picture is its upper end.
      geometry.setAttribute('uv', new THREE.Float32BufferAttribute([0, 1, 1, 1, 0, 0, 1, 0], 2));
      geometry.setIndex([0, 1, 2, 2, 1, 3]);
      const sheet = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({
        transparent: true, side: THREE.DoubleSide, depthWrite: part === 'inside', alphaTest: part === 'inside' ? 0.5 : 0,
      }));
      sheet.visible = false;
      sheet.frustumCulled = false;
      sheet.renderOrder = 10 + n; // after every structure
      this.scene.add(sheet);
      return { part, sheet };
    });
  }

  /** The image and the clipping plane are independent. Sign 0 opens towards the camera.
   * A fixed sign is relative to the grid, so a new slice or texture keeps the same half. */
  setCut(cut, { clip = true, sign = 0 } = {}) {
    this.cut = cut && clip ? sectionPlane(cut) : null;
    this.openMesh = Boolean(this.cut && !cut.inside);
    this.fixedCut = sign !== 0;
    if (this.cut) {
      this.cutSign = sign || (this.cut.distanceToPoint(this.camera.position) > 0 ? -1 : 1);
      if (this.cutSign < 0) this.cut.negate();
    }
    for (const { part, sheet } of this.sheets) {
      const canvas = cut?.[part];
      sheet.visible = Boolean(canvas);
      const old = sheet.material.map;
      // Three.js textures cannot be resized after their first upload.
      if (!canvas || old?.image !== canvas || sheet.userData.width !== canvas.width ||
          sheet.userData.height !== canvas.height) {
        old?.dispose();
        sheet.material.map = null;
        if (!canvas) continue;
        const map = new THREE.CanvasTexture(canvas);
        map.colorSpace = THREE.SRGBColorSpace;
        sheet.material.map = map;
        sheet.material.needsUpdate = true;
        sheet.userData.width = canvas.width;
        sheet.userData.height = canvas.height;
      } else sheet.material.map.needsUpdate = true;
      sheet.geometry.attributes.position.array.set(cut.corners.flatMap(lpsToGltf));
      sheet.geometry.attributes.position.needsUpdate = true;
    }
    this.draw();
  }

  /** Apply exactly the same half to shading, identification, halo and depth. */
  _openCut() {
    if (!this.fixedCut && this.cut?.distanceToPoint(this.camera.position) > 0) {
      this.cut.negate();
      this.cutSign *= -1;
    }
    const planes = this.cut && [this.cut];
    const side = this.openMesh ? THREE.DoubleSide : THREE.FrontSide;
    for (const s of this.structures.values()) {
      for (const m of [s.mesh.material, s.name.material]) {
        m.clippingPlanes = planes;
        if (m.side !== side) {
          m.side = side;
          m.needsUpdate = true;
        }
      }
    }
    this.shape.material.clippingPlanes = this.depthShape.material.clippingPlanes = planes;
  }

  /** A ring at the point the slices cross in. It is drawn over everything: it is not anatomy. */
  _makeCursor() {
    const material = new THREE.PointsMaterial({ size: 15, sizeAttenuation: false, depthTest: false });
    material.transparent = true;
    material.onBeforeCompile = (shader) => {
      shader.fragmentShader = shader.fragmentShader
        .replace('#include <clipping_planes_fragment>', `float far = length(gl_PointCoord - 0.5) * 15.0;
          float ring = 1.0 - smoothstep(0.6, 1.4, abs(far - 4.6));
          float edge = 1.0 - smoothstep(1.4, 2.6, abs(far - 4.6));
          if (edge <= 0.0) discard;`)
        .replace('#include <opaque_fragment>',
          'gl_FragColor = vec4(mix(vec3(0.01), vec3(0.95), ring), max(ring, 0.55 * edge));');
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
   * place of the one drawn, and may hold illustrations. The camera stays. `lookOf` gives the
   * colour and the body system of a structure. Returns what the first file says about itself.
   */
  async load(buffers, lookOf, { fresh = false } = {}) {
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
      else this._add(node, facts, lookOf(facts));
    }
    if (first) this.view('open');
    this._refresh();
    return files[0].asset.extras ?? {};
  }

  _clear() {
    this.hovered = null;
    for (const s of this.structures.values()) {
      s.mesh.geometry.dispose();
      s.mesh.material.dispose();
      s.name.material.dispose();
      this.scene.remove(s.mesh);
      this.names.remove(s.name);
    }
    this.structures.clear();
  }

  _replace(node, facts) {
    const s = this.structures.get(facts.key);
    const { geometry } = node;
    s.mesh.geometry.dispose();
    s.mesh.geometry = s.name.geometry = geometry;
    this._measure(s);
  }

  _measure(s) {
    const { geometry } = s.mesh;
    geometry.computeBoundingBox();
    s.triangles = geometry.index.count / 3;
    s.sample = sampleOf(geometry);
    s.exact = geometry.attributes.normal;
    s.soft = softNormals(geometry, this.tokens.scene.shading);
  }

  _add(node, facts, look) {
    const { geometry } = node;
    const own = new THREE.Color(node.material.color);
    if (look?.colour) own.set(look.colour);
    const mesh = new THREE.Mesh(geometry, 
      surfaceMaterial(own, facts, this.tokens, look?.system, this.picture.chosen));
    mesh.userData = { key: facts.key };
    const n = this.structures.size + 1;
    // Where two structures share a border, the same one of them is always in front.
    Object.assign(mesh.material, { polygonOffset: true, polygonOffsetUnits: 2 * n });
    const care = facts.state === 'check_with_care' ? 1 : 0;
    const name = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({
      color: new THREE.Color().setRGB(((n >> 8) & 255) / 255, (n & 255) / 255, care),
    }));
    this.scene.add(mesh);
    this.names.add(name);
    const s = {
      mesh, name, facts: { ...facts, ai: look?.ai ?? facts.ai },
      number: n,
      system: look?.system ?? 'other',
      // It encloses something: only then has a structure an opacity of its own (study.js).
      encloses: (look?.opacity ?? 1) < 1,
      colour: `#${own.getHexString()}`,
      originalColour: `#${own.getHexString()}`,
      visible: true,
      // Of its tier and of the structure itself; the person's own choice is multiplied with it.
      base: (isInferred(facts) ? 1 : this.tokens.tier[facts.tier]?.surface.opacity ?? 1) * (look?.opacity ?? 1),
      opacity: 1,
      faint: false, // not what the exam is about, see setFaint
      faded: false,
    };
    this._measure(s);
    this.structures.set(facts.key, s);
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

  setContextOpacity(value) {
    this.contextOpacity = value;
    this._refresh();
  }

  /** Only the display material and its halo change. Picking uses an independent ID material. */
  setColours(colourOf) {
    for (const [key, s] of this.structures) {
      s.colour = colourOf(key) ?? s.originalColour;
      s.mesh.material.color.set(s.colour);
    }
    this._shine();
    this.draw();
  }

  select(key) {
    const now = this.structures.has(key) ? key : null;
    const fresh = now !== null && now !== this.selected;
    this.selected = now;
    this._refresh();
    if (fresh) this._pulse();
  }

  /** Every structure as glass: what lies behind and inside shows. The brain and cord stay solid. */
  setGlass(on) {
    this.glass = on;
    this._refresh();
  }

  /** The light of a new choice swells once and then stays. It never blinks. */
  _pulse() {
    cancelAnimationFrame(this.pulsing);
    this.pulse = 1;
    const time = this.tokens.scene.focus.pulse_ms;
    if (still() || !time) return;
    const began = performance.now();
    const step = () => {
      const t = Math.min(1, (performance.now() - began) / time);
      this.pulse = 1 + 0.7 * Math.sin(Math.PI * t) * (1 - t);
      this._shine();
      this.draw();
      if (t < 1) this.pulsing = requestAnimationFrame(step);
    };
    this.pulsing = requestAnimationFrame(step);
  }

  _shine() {
    const s = this.structures.get(this.selected);
    if (!s) return;
    const { halo, halo_light: onPaper } = this.tokens.scene.focus;
    s.mesh.material.userData.uniforms.glow.value = this.pulse;
    this.picture.setHalo(s.colour, (this.paper ? onPaper : halo) * this.pulse, this.paper);
  }

  /** The structures that touch the chosen one, judged on some of the points of each. */
  _beside(key) {
    const one = this.structures.get(key);
    if (one.beside) return one.beside;
    const reach = this.tokens.scene.focus.near.within_mm / 1000;
    const found = new Set();
    for (const [other, s] of this.structures) {
      if (other === key || !SKELETON.includes(s.system) || !SKELETON.includes(one.system)) continue;
      const room = one.mesh.geometry.boundingBox.clone().expandByScalar(reach);
      if (!room.intersectsBox(s.mesh.geometry.boundingBox)) continue;
      const some = s.sample.filter((p) => room.containsPoint(p));
      if (some.some((p) => one.sample.some((q) => p.distanceToSquared(q) < reach * reach))) found.add(other);
    }
    one.beside = found;
    return found;
  }

  /** The structures drawn faintly even when nothing is chosen. One that is chosen is drawn in full. */
  setFaint(keys) {
    for (const [key, s] of this.structures) s.faint = keys.has(key);
    this._refresh();
  }

  setFade(on) {
    this.fade = on;
    this._refresh();
  }

  /** The marks of state, slices and cuts, drawn on the model. */
  setMarks(on) {
    this.marks = on;
    this._refresh();
  }

  _refresh() {
    const focus = this.structures.get(this.selected)?.visible ? this.selected : null;
    const beside = this.fade && focus !== null ? this._beside(focus) : new Set();
    const { glass, membrane } = this.tokens.look.finish;
    for (const [key, s] of this.structures) {
      const chosen = key === focus;
      const near = beside.has(key);
      const faded = !chosen && (s.faint || (this.fade && focus !== null && !near));
      const inner = s.system === 'nervous' && !s.encloses;
      const shell = !faded && (s.encloses || (this.glass && !inner && !chosen));
      // A shell has its cover from its own look. The chosen one is firmer: it is what one looks at.
      const wanted = shell ? s.opacity * (this.tokens.tier[s.facts.tier]?.surface.opacity ?? 1)
        : s.opacity * s.base;
      const opacity = faded ? Math.min(wanted, this.contextOpacity) : wanted;
      const { mesh } = s;
      const { uniforms } = mesh.material.userData;
      mesh.visible = s.visible;
      // The chosen one is drawn after the faded ones, so that none of them lies over it.
      const clear = this.fade && chosen;
      const opens = focus !== null && !chosen && !faded;
      // What may open in front of the chosen one is drawn after it. A shell comes after what is solid.
      mesh.renderOrder = chosen ? (shell ? 7 : 5) : opens ? (shell ? 8 : 6) : shell ? 3 : 0;
      const see = opacity < 1 || uniforms.glass.value || clear || shell || opens;
      if (mesh.material.transparent !== see) {
        mesh.material.transparent = see;
        mesh.material.needsUpdate = true;
      }
      mesh.material.opacity = opacity;
      mesh.material.depthWrite = !faded && !shell;
      // With the marks on, the surface is lit exactly as it is.
      mesh.geometry.setAttribute('normal', this.marks ? s.exact : s.soft);
      uniforms.ghost.value = faded;
      uniforms.marks.value = this.marks && !faded;
      uniforms.lift.value = key === this.hovered && !faded ? 1 : 0;
      uniforms.quiet.value = near;
      uniforms.glow.value = chosen ? this.pulse : 0;
      uniforms.shell.value = shell;
      const cover = s.encloses || s.system === 'cartilage' ? membrane : glass;
      uniforms.shellLook.value.set(chosen ? cover.face + 0.3 : cover.face, cover.rim, cover.power);
      uniforms.shellLight.value = this.paper ? cover.light : cover.light_dark;
      uniforms.quietLook.value.y = this.tokens.scene.focus.near[this.paper ? 'light' : 'light_dark'];
      uniforms.opens.value = opens;
      s.near = near;
      s.faded = faded;
    }
    this.shape.visible = focus !== null;
    if (focus !== null) {
      this.shape.geometry = this.depthShape.geometry = this.structures.get(focus).mesh.geometry;
      this._shine();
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

  /** The visible structures, or all of them when none is. */
  _shown() {
    const all = [...this.structures.values()];
    const shown = all.filter((s) => s.visible);
    return shown.length ? shown : all;
  }

  _bounds() {
    const box = new THREE.Box3();
    for (const s of this._shown()) box.union(s.mesh.geometry.boundingBox);
    return box.getBoundingSphere(new THREE.Sphere());
  }

  /**
   * Looks at the patient from a side: the camera stands on that side of the patient. `open` is
   * the first view of a model. With `glide` the camera moves there, so that nobody gets lost.
   */
  view(name, { glide = false } = {}) {
    const letter = { front: 'A', back: 'P', left: 'L', right: 'R', top: 'S', bottom: 'I' }[name] ?? 'A';
    const from = new THREE.Vector3(...lpsDirectionToGltf(DIRECTIONS[letter]));
    // Straight above, "up" has no direction. A hair towards the front fixes the front side.
    if (letter === 'S' || letter === 'I') {
      from.addScaledVector(new THREE.Vector3(...lpsDirectionToGltf(DIRECTIONS.A)), 1e-3);
    }
    if (name === 'open') {
      const [sideways, up] = OPENING.map(THREE.MathUtils.degToRad);
      from.applyAxisAngle(new THREE.Vector3(...lpsDirectionToGltf(DIRECTIONS.L)), -up);
      from.applyAxisAngle(new THREE.Vector3(...lpsDirectionToGltf(DIRECTIONS.S)), sideways);
    }
    this._place(from, glide);
  }

  /** Same direction, everything visible in the frame. */
  fit({ glide = false } = {}) {
    this._place(this.camera.position.clone().sub(this.controls.target), glide);
  }

  /** The nearest place in a direction from which everything visible is in the frame. */
  _frame(direction) {
    const back = direction.clone().normalize();
    const right = new THREE.Vector3().crossVectors(this.camera.up, back).normalize();
    const up = new THREE.Vector3().crossVectors(back, right);
    const tan = Math.tan(THREE.MathUtils.degToRad(FIELD_OF_VIEW / 2));
    const [wide, high] = [tan * this.camera.aspect * (1 - 2 * MARGIN), tan * (1 - 2 * MARGIN)];
    const sides = [[right, 1, wide], [right, -1, wide], [up, 1, high], [up, -1, high]]
      .map(([axis, sign, slope]) => ({ axis, sign, slope, most: -Infinity }));
    let [near, far] = [-Infinity, Infinity];
    // What is faint is not what the picture is made for: it may reach past the edge.
    const all = this._shown();
    const full = all.filter((s) => !s.faint || s.mesh.userData.key === this.selected);
    for (const s of full.length ? full : all) {
      for (const p of s.sample) {
        const z = p.dot(back);
        near = Math.max(near, z);
        far = Math.min(far, z);
        for (const side of sides) {
          side.most = Math.max(side.most, side.sign * p.dot(side.axis) + z * side.slope);
        }
      }
    }
    if (!Number.isFinite(near)) return null;
    const pairs = [sides.slice(0, 2), sides.slice(2)];
    const eye = Math.max(...pairs.map(([a, b]) => (a.most + b.most) / (a.slope + b.slope)));
    const [x, y] = pairs.map(([a, b]) => (a.most - eye * a.slope - b.most + eye * b.slope) / 2);
    const middle = (near + far) / 2;
    const target = right.multiplyScalar(x).addScaledVector(up, y).addScaledVector(back, middle);
    return { target, back, distance: Math.max(eye - middle, (near - far) * 0.6, 1e-4) };
  }

  _place(direction, glide) {
    this._stop();
    const goal = this._frame(direction);
    if (!goal) return;
    const set = (target, back, distance) => {
      this.controls.target.copy(target);
      this.camera.position.copy(target).addScaledVector(back, distance);
      this.controls.update();
      this.draw();
    };
    this.framed = true;
    const time = parseFloat(this.tokens.ui.motion.camera);
    if (!glide || still()) return set(goal.target, goal.back, goal.distance);
    const start = this.controls.target.clone();
    const away = this.camera.position.clone().sub(start);
    const [was, will] = [away, goal.back].map((v) => new THREE.Spherical().setFromVector3(v));
    let turn = will.theta - was.theta;
    turn -= 2 * Math.PI * Math.round(turn / (2 * Math.PI)); // the short way round
    const began = performance.now();
    const step = () => {
      const t = Math.min(1, (performance.now() - began) / time);
      const e = 1 - (1 - t) ** 3;
      if (t === 1) {
        this.gliding = 0;
        return set(goal.target, goal.back, goal.distance);
      }
      const now = new THREE.Spherical(1, was.phi + (will.phi - was.phi) * e, was.theta + turn * e);
      set(start.clone().lerp(goal.target, e), new THREE.Vector3().setFromSpherical(now),
        was.radius + (goal.distance - was.radius) * e);
      this.gliding = requestAnimationFrame(step);
      return undefined;
    };
    this.gliding = requestAnimationFrame(step);
    return undefined;
  }

  _stop() {
    cancelAnimationFrame(this.gliding);
    this.gliding = 0;
  }

  /** Turns the camera around the patient by degrees. */
  turn(sideways, up) {
    this._stop();
    const offset = this.camera.position.clone().sub(this.controls.target);
    const s = new THREE.Spherical().setFromVector3(offset);
    s.theta += THREE.MathUtils.degToRad(sideways);
    s.phi = THREE.MathUtils.clamp(s.phi - THREE.MathUtils.degToRad(up), 0.001, Math.PI - 0.001);
    this.camera.position.copy(this.controls.target).add(offset.setFromSpherical(s));
    this.controls.update();
    this.draw();
  }

  zoom(factor) {
    this._stop();
    const offset = this.camera.position.clone().sub(this.controls.target);
    this.camera.position.copy(this.controls.target).addScaledVector(offset, factor);
    this.framed = false;
    this.controls.update();
    this.draw();
  }

  /** A click, not the end of a drag, selects what is under it. A mouse also shows its name. */
  _listenForPicks(onPick) {
    let start = null;
    const at = (e) => {
      const box = this.canvas.getBoundingClientRect();
      return [e.clientX - box.left, e.clientY - box.top];
    };
    this.canvas.addEventListener('pointerdown', (e) => {
      start = e.isPrimary && e.button === 0 ? [e.clientX, e.clientY] : null;
    });
    this.canvas.addEventListener('pointerup', (e) => {
      if (!start || Math.hypot(e.clientX - start[0], e.clientY - start[1]) > 5) return;
      const [x, y] = at(e);
      const key = this.pick(x, y);
      onPick(key, key && this.pointOf(key, x, y));
    });
    this.canvas.addEventListener('pointermove', (e) => {
      if (e.pointerType !== 'mouse' || e.buttons) return;
      this.pointer = at(e);
      this.looking ??= requestAnimationFrame(() => {
        this.looking = null;
        if (this.pointer && !this.moving) this._hover(this.pick(...this.pointer), ...this.pointer);
      });
    });
    this.canvas.addEventListener('pointerleave', () => {
      this.pointer = null;
      this._hover(null);
    });
  }

  _hover(key, x = 0, y = 0) {
    this.canvas.style.cursor = key ? 'pointer' : 'grab';
    this.onHover(key, x, y);
    if (key === this.hovered) return;
    this.hovered = key;
    this._refresh();
  }

  /**
   * The structure drawn at a point of the canvas (CSS pixels), or null. One that is faded only
   * counts where nothing else is. The graphics card answers: one pixel, a number per structure.
   */
  pick(x, y) {
    if (!this.width) return null;
    this.point ??= new THREE.WebGLRenderTarget(1, 1);
    this._clip();
    this.camera.setViewOffset(this.width, this.height, x - 0.5, y - 0.5, 1, 1);
    const ask = (wanted) => {
      for (const s of this.structures.values()) s.name.visible = s.visible && wanted(s);
      this.renderer.setClearColor(0x000000, 0);
      this.renderer.setRenderTarget(this.point);
      this.renderer.render(this.names, this.camera);
      const out = new Uint8Array(4);
      this.renderer.readRenderTargetPixels(this.point, 0, 0, 1, 1, out);
      this.renderer.setRenderTarget(null);
      const number = out[0] * 256 + out[1];
      return [...this.structures].find(([, s]) => s.number === number)?.[0] ?? null;
    };
    // What is chosen shows through what stands in front of it, so there a click means it.
    const own = this.structures.get(this.selected);
    if (own?.visible && ask((s) => s === own)) {
      this.camera.clearViewOffset();
      return this.selected;
    }
    const some = [...this.structures.values()].some((s) => s.visible && s.faded);
    const found = ask((s) => !s.faded) ?? (some ? ask((s) => s.faded) : null);
    this.camera.clearViewOffset();
    return found;
  }

  /** Where the line of sight through a point of the canvas first meets a structure, LPS mm. What
   * the cut leaves out is not met. Null if it misses. */
  pointOf(key, x, y) {
    const s = this.structures.get(key);
    if (!s || !this.width) return null;
    this._clip();
    const sight = new THREE.Raycaster();
    sight.setFromCamera(
      new THREE.Vector2((2 * x) / this.width - 1, 1 - (2 * y) / this.height), this.camera,
    );
    const hit = sight.intersectObject(s.mesh, false)
      .find(({ point }) => !this.cut || this.cut.distanceToPoint(point) >= 0);
    return hit ? gltfToLps(hit.point.toArray()) : null;
  }

  resize() {
    const box = this.canvas.parentElement.getBoundingClientRect();
    if (!box.width || !box.height) return;
    this.width = box.width;
    this.height = box.height;
    this.camera.aspect = box.width / box.height;
    this.camera.updateProjectionMatrix();
    this.ratio = 0;
    this._sharpness();
    if (this.framed) this.fit();
    this.draw();
  }

  /** As sharp as the screen, but on a slow device not while the model turns. */
  _sharpness() {
    const ratio = this.slow && this.moving ? 1 : Math.min(devicePixelRatio, 2);
    if (ratio === this.ratio || !this.width) return;
    this.ratio = ratio;
    this.renderer.setPixelRatio(ratio);
    this.renderer.setSize(this.width, this.height, false);
    this.picture.setSize(this.width, this.height, ratio);
  }

  /** Times the pictures while the person turns the model. */
  _time() {
    const now = performance.now();
    if (this.moving && this.last && now - this.last < 500) {
      this.pace = (this.pace ?? 16) * 0.8 + (now - this.last) * 0.2;
      if (this.pace > SLOW_MS && !this.slow) {
        this.slow = true;
        this._sharpness();
      }
    }
    this.last = now;
  }

  /** Takes the colours of the current theme from the page. */
  setTheme(css) {
    this.ink = css('--scene-ink');
    this.halo = css('--scene-background');
    this.paper = new THREE.Color(this.halo).getHSL({}).l > 0.5;
    this.picture.setColours({
      middle: css('--scene-background'), corner: css('--scene-background-edge'), ink: this.ink,
      line: css('--scene-line'), casing: css('--scene-casing'),
    });
    this._refresh();
  }

  /** Draws on the next frame. Nothing is drawn while nothing changes. */
  draw() {
    if (this.pending) return;
    this.pending = requestAnimationFrame(() => {
      this.pending = 0;
      this._time();
      this.drawNow();
    });
  }

  /** The nearest and the farthest that is drawn, close around the model: depth stays exact. */
  _clip() {
    const { center, radius } = this._bounds();
    const away = this.camera.position.distanceTo(center);
    const room = Math.max(1.3 * radius, 1e-3);
    this.camera.near = Math.max(away - room, room / 100);
    this.camera.far = away + room;
    this.camera.updateProjectionMatrix();
    this.camera.updateMatrixWorld();
    this._openCut();
  }

  drawNow() {
    if (!this.width || !this.structures.size) return;
    this._clip();
    const ratio = this.renderer.getPixelRatio();
    let care = false;
    for (const s of this.structures.values()) {
      s.mesh.material.userData.uniforms.ratio.value = ratio;
      s.name.visible = s.visible && !s.faded;
      care ||= s.name.visible && s.facts.state === 'check_with_care';
    }
    this.scene.environmentRotation.setFromQuaternion(this.camera.quaternion);
    this.picture.draw(this.scene, this.camera, {
      mask: this.shape.visible ? this.mask : null,
      depthMask: this.shape.visible ? this.depthMask : null,
      names: this.marks && care ? this.names : null,
    });
    this._drawCompass();
  }

  /** What is on screen as a picture of its own, with the letters. */
  snapshot() {
    this.drawNow();
    const canvas = document.createElement('canvas');
    const [w, h] = [this.canvas.width, this.canvas.height];
    Object.assign(canvas, { width: w, height: h });
    const g = canvas.getContext('2d');
    g.drawImage(this.canvas, 0, 0);
    const size = this.compass.clientWidth * this.renderer.getPixelRatio();
    g.drawImage(this.compass, size * 0.08, h - size * 1.08, size, size);
    return canvas;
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

  /** A letter of the compass is also a button for the mouse: the view from that side. */
  _listenToCompass() {
    this.compass.addEventListener('click', (e) => {
      const box = this.compass.getBoundingClientRect();
      const [x, y] = [e.clientX - box.left - box.width / 2, e.clientY - box.top - box.height / 2];
      const reach = box.width / 2 - 12;
      const near = this.directionsOnScreen()
        .map((d) => [Math.hypot(d.x * reach - x, d.y * reach - y), d.letter])
        .filter(([far]) => far < 16)
        .sort((a, b) => a[0] - b[0])[0];
      const side = { A: 'front', P: 'back', L: 'left', R: 'right', S: 'top', I: 'bottom' };
      if (near) this.view(side[near[1]], { glide: true });
    });
  }

  _drawCompass() {
    const size = this.compass.clientWidth;
    if (!size) return;
    const ratio = Math.min(devicePixelRatio, 2);
    this.compass.width = this.compass.height = Math.round(size * ratio);
    const g = this.compass.getContext('2d');
    g.setTransform(ratio, 0, 0, ratio, size / 2 * ratio, size / 2 * ratio);
    const reach = size / 2 - 12;
    g.strokeStyle = g.fillStyle = this.ink;
    g.lineCap = 'round';
    g.font = `650 ${this.tokens.scene.side_marker.font_px}px system-ui, sans-serif`;
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    for (const d of this.directionsOnScreen().sort((a, b) => a.towards - b.towards)) {
      const [x, y] = [d.x * reach, d.y * reach];
      const long = Math.hypot(d.x, d.y);
      // Pointing at the viewer or away: a letter there would cover the centre.
      if (long < 0.3) continue;
      const near = d.towards >= -0.3;
      const end = Math.max(0, 1 - 11 / (long * reach));
      g.globalAlpha = near ? 0.75 : 0.3;
      g.lineWidth = near ? 1.75 : 1.25;
      g.beginPath();
      g.moveTo(0, 0);
      g.lineTo(x * end, y * end);
      g.stroke();
      g.globalAlpha = 1;
      g.lineWidth = 4;
      g.strokeStyle = this.halo; // the letter stays readable over the model
      g.strokeText(d.letter, x, y + 1);
      g.strokeStyle = this.ink;
      g.globalAlpha = near ? 1 : 0.62;
      g.fillText(d.letter, x, y + 1);
    }
    g.globalAlpha = 1;
    g.beginPath();
    g.arc(0, 0, 2, 0, 2 * Math.PI);
    g.fill();
  }
}
