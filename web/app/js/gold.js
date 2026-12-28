// Surface previews in LPS coordinates. Only the public sample has registered image cards.
import * as THREE from '../../vendor/three/three.module.js';
import { OrbitControls } from '../../vendor/three/addons/controls/OrbitControls.js';
import { el } from '../../js/dom.js';
import { t } from './strings.js';

function bytes(s) {
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(s);
  const raw = atob(s);
  const result = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; ++i) result[i] = raw.charCodeAt(i);
  return result;
}
const vector = (...xyz) => new THREE.Vector3(...xyz);
const button = (label, onclick) => el('button', { type: 'button', onclick }, t(label));
const option = (value, text) => el('option', { value }, text);

function label(key) {
  if (key.startsWith('intervertebral_disc_')) return t('demo_disc') + ' ' + key.split('_').slice(-2).join('–');
  if (key.startsWith('vertebrae_')) return key.split('_')[1];
  const name = ({ spinal_cord: 'demo_cord', spinal_canal: 'demo_canal', sacrum: 'demo_sacrum' })[key];
  return name ? t(name) : key.replaceAll('_', ' ');
}

function toggle(key, target, onChange) {
  const control = button(key, () => {
    target.hidden = !target.hidden;
    control.setAttribute('aria-expanded', String(!target.hidden));
    onChange();
  });
  control.setAttribute('aria-expanded', String(!target.hidden));
  control.setAttribute('aria-controls', target.id);
  return control;
}

export function display(data, stage, tools) {
  if (data.version !== 1) throw new Error('Unknown demo format');
  const lab = !data.cards;
  const canvas = el('canvas', { id: 'gold-model', tabindex: 0, 'aria-label': t('demo_camera') });
  const view = el('div', { class: 'gold-canvas' }, canvas);
  const photo = el('canvas', { role: 'img', 'aria-label': t('demo_mri') });
  const scan = el('aside', { id: 'gold-images', hidden: true });
  const layers = el('div', { id: 'gold-layers', hidden: true });
  stage.append(view, scan);
  stage.after(layers);
  const scene = new THREE.Scene();
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.localClippingEnabled = true;
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 1, 4000);
  camera.up.set(0, 0, 1);
  const orbit = new OrbitControls(camera, canvas);
  orbit.minZoom = 0.25;
  orbit.maxZoom = 18;
  const sun = new THREE.DirectionalLight(0xfff5eb, 2.1);
  sun.position.set(-1, 2, 3);
  camera.add(sun);
  scene.add(camera, new THREE.HemisphereLight(0xf5faff, 0xcdbfae, 1.6));
  const meshes = new Map();
  const bounds = new THREE.Box3();
  for (const part of data.parts) {
    const key = part.key;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(bytes(part.xyz).buffer), 3));
    geometry.setIndex(new THREE.BufferAttribute(new Uint32Array(bytes(part.faces).buffer), 1));
    geometry.computeVertexNormals();
    const color = part.guide ? 0xf4af47 : part.context ? 0xac7773
      : key.startsWith('intervertebral') || key.startsWith('disc_') ? 0x80c5d0
      : key === 'spinal_canal' ? 0x6299c8 : key === 'spinal_cord' ? 0xf2bd68 : 0xeadcbd;
    const opacity = part.context ? 0.15 : key === 'spinal_canal' ? 0.18 : 1;
    const material = new THREE.MeshStandardMaterial({
      color, opacity, roughness: 0.68, side: THREE.DoubleSide, transparent: opacity < 1, depthWrite: opacity === 1,
    });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.userData = { color, opacity, context: part.context };
    meshes.set(key, mesh);
    scene.add(mesh);
    if (!part.context) bounds.expandByObject(mesh);
  }
  const center = bounds.getCenter(vector());
  const size = bounds.getSize(vector());
  const draw = () => renderer.render(scene, camera);
  function resize() {
    const { clientWidth: w, clientHeight: h } = canvas;
    if (!w || !h) return;
    const half = 0.56 * Math.max(size.z, Math.hypot(size.x, size.y) * h / w);
    Object.assign(camera, { top: half, bottom: -half, right: half * w / h, left: -half * w / h });
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
    draw();
  }
  orbit.addEventListener('change', draw);
  canvas.onkeydown = (event) => {
    const angle = Math.PI / 12;
    const v = camera.position.clone().sub(orbit.target);
    if (['+', '=', '-'].includes(event.key)) {
      camera.zoom = THREE.MathUtils.clamp(camera.zoom * (event.key === '-' ? 0.8 : 1.25), orbit.minZoom, orbit.maxZoom);
      camera.updateProjectionMatrix();
    } else if (event.key.startsWith('Arrow')) {
      const axis = ['ArrowLeft', 'ArrowRight'].includes(event.key) ? camera.up : vector(1, 0, 0).applyQuaternion(camera.quaternion);
      v.applyAxisAngle(axis, ['ArrowLeft', 'ArrowUp'].includes(event.key) ? angle : -angle);
      camera.position.copy(orbit.target).add(v);
    } else return;
    event.preventDefault();
    orbit.update();
    draw();
  };
  const select = el('select', { 'aria-label': t('demo_layer') },
    ...[...meshes.keys()].map((key) => option(key, label(key))));
  const context = el('input', { type: 'checkbox' });
  function showContext() {
    for (const opt of select.options) {
      const mesh = meshes.get(opt.value);
      opt.disabled = mesh.userData.context && !context.checked;
      mesh.visible = !opt.disabled && mesh.material.opacity > 0;
    }
    if (select.selectedOptions[0]?.disabled) select.value = select.querySelector('option:enabled').value;
    reflect();
    draw();
  }
  context.onchange = showContext;
  if (data.parts.some((p) => p.context)) layers.append(el('label', {}, context, t('lab_context')));
  const color = el('input', { type: 'color', 'aria-label': t('demo_colour') });
  const opacity = el('input', { type: 'range', min: 0, max: 100, 'aria-label': t('demo_opacity') });
  const chosen = () => meshes.get(select.value);
  function reflect() {
    color.value = '#' + chosen().material.color.getHexString();
    opacity.value = Math.round(chosen().material.opacity * 100);
  }
  function paint(mesh, rgb, alpha) {
    mesh.material.color.set(rgb);
    Object.assign(mesh.material, { opacity: alpha, transparent: alpha < 1, depthWrite: alpha === 1 });
    mesh.material.needsUpdate = true;
    mesh.visible = alpha > 0;
  }
  select.onchange = reflect;
  color.oninput = opacity.oninput = () => {
    paint(chosen(), color.value, opacity.valueAsNumber / 100);
    draw();
  };
  layers.append(select, color, el('label', {}, t('demo_opacity'), opacity));
  const axis = el('select', { 'aria-label': t(lab ? 'lab_cut' : 'demo_axis') },
    option('sag', t('demo_sag')), option('cor', t('demo_cor')),
    ...(lab ? [option('ax', 'Axial')] : [1, 2, 3].map((i) => option('ax' + i, 'Axial ' + i))));
  const slider = el('input', { type: 'range', min: 0, step: 1, 'aria-label': t('demo_slice') });
  const counter = el('output', {});
  const plane = el('input', { type: 'checkbox' });
  const clip = el('input', { type: 'checkbox' });
  let flip = false;
  const reverse = button('demo_flip', () => { flip = !flip; update(); });
  const tilt = el('input', { type: 'range', min: -90, max: 90, value: 0 });
  const angle = el('output', {});
  scan.append(axis, lab ? el('label', {}, t('lab_angle'), tilt, angle) : el('div', { class: 'gold-image' }, photo), el('div', { class: 'actions' }, slider, counter),
    el('div', { class: 'actions' }, !lab && el('label', {}, plane, t('demo_plane')),
      el('label', {}, clip, t('demo_clip')), reverse));
  const texture = new THREE.CanvasTexture(photo);
  texture.colorSpace = THREE.SRGBColorSpace;
  const sheet = new THREE.Mesh(new THREE.PlaneGeometry(), new THREE.MeshBasicMaterial({
    map: texture, side: THREE.DoubleSide, transparent: true, depthWrite: false, opacity: 0.86,
  }));
  sheet.frustumCulled = false;
  scene.add(sheet);
  let cards;
  const section = new THREE.Plane();
  function update() {
    sheet.visible = !scan.hidden && plane.checked;
    reverse.disabled = !clip.checked;
    const cut = !scan.hidden && clip.checked;
    const planes = cut ? [flip ? section.clone().negate() : section] : null;
    for (const mesh of meshes.values()) mesh.material.clippingPlanes = planes;
    draw();
  }
  function showSlice() {
    if (lab) {
      const normals = { sag: vector(1, 0, 0), cor: vector(0, 1, 0), ax: vector(0, 0, 1) };
      const normal = normals[axis.value];
      normal.applyAxisAngle(axis.value === 'ax' ? normals.sag : normals.ax, THREE.MathUtils.degToRad(tilt.valueAsNumber));
      section.setFromNormalAndCoplanarPoint(normal, center);
      const span = Math.abs(normal.x) * size.x + Math.abs(normal.y) * size.y + Math.abs(normal.z) * size.z;
      section.constant -= span * (slider.valueAsNumber / 100 - 0.5);
      counter.textContent = slider.value + '%';
      angle.textContent = tilt.value + '°';
      update();
      return;
    }
    const card = cards[slider.valueAsNumber];
    const { w, h } = card;
    counter.textContent = (slider.valueAsNumber + 1) + ' / ' + cards.length;
    const ctx = photo.getContext('2d');
    photo.width = w;
    photo.height = h;
    const pixels = bytes(card.pixels);
    const image = ctx.createImageData(w, h);
    for (let i = 0; i < pixels.length; i++) image.data.set([pixels[i], pixels[i], pixels[i], 255], 4 * i);
    ctx.putImageData(image, 0, 0);
    ctx.strokeStyle = '#7fffe0';
    ctx.lineWidth = 1;
    for (const line of card.outline) {
      ctx.beginPath();
      for (let i = 0; i < line.length; i += 2) ctx.lineTo(line[i] + 0.5, line[i + 1] + 0.5);
      ctx.stroke();
    }
    texture.needsUpdate = true;
    const origin = vector(...card.origin);
    const [x, y] = card.axes.map((a) => vector(...a));
    section.setFromNormalAndCoplanarPoint(vector().crossVectors(x, y).normalize(), origin);
    const position = sheet.geometry.attributes.position;
    for (let i = 0; i < 4; i++) {
      const v = origin.clone().addScaledVector(x, (i % 2) * w - 0.5).addScaledVector(y, Math.floor(i / 2) * h - 0.5);
      position.setXYZ(i, v.x, v.y, v.z);
    }
    position.needsUpdate = true;
    update();
  }
  function changeAxis() {
    cards = data.cards?.filter((c) => c.plane === axis.value);
    slider.max = lab ? 100 : cards.length - 1;
    slider.value = lab ? 50 : Math.floor(cards.length / 2);
    tilt.value = 0;
    showSlice();
  }
  axis.onchange = changeAxis;
  slider.oninput = tilt.oninput = showSlice;
  plane.onchange = clip.onchange = update;
  function reset() {
    orbit.target.copy(center);
    camera.position.copy(center).add(vector(800, -460, 80));
    camera.zoom = 1;
    orbit.update();
    for (const mesh of meshes.values()) paint(mesh, mesh.userData.color, mesh.userData.opacity);
    context.checked = false;
    showContext();
    flip = false;
    plane.checked = false;
    clip.checked = lab;
    axis.value = 'sag';
    changeAxis();
    resize();
  }
  tools.append(toggle('demo_layers', layers, resize), toggle(lab ? 'lab_cut' : 'demo_mri', scan, () => { resize(); update(); }), button('demo_fit', reset));
  reset();
  const observer = new ResizeObserver(resize);
  observer.observe(view);
  return () => {
    observer.disconnect();
    orbit.dispose();
    for (const mesh of [...meshes.values(), sheet]) {
      mesh.geometry.dispose();
      mesh.material.dispose();
    }
    texture.dispose();
    renderer.dispose();
  };
}
