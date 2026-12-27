// Keep the vendored modules intact apart from the paths between them. Object URLs work on file://.
const $ = selector => document.querySelector(selector);
const status = $('#status');
const text = new TextDecoder();
async function unpack(data) {
  // A temporary array of millions of boxed numbers would exhaust memory on a phone.
  const binary = atob(data);
  const bytes = new Uint8Array(binary.length);
  for (let i=0; i<bytes.length; i++) bytes[i] = binary.charCodeAt(i);
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Response(stream).arrayBuffer();
}
const source = js => URL.createObjectURL(new Blob([js], {type:'text/javascript'}));

async function start() {
  const [core, library, orbit] = await Promise.all(modules.map(async b => text.decode(await unpack(b))));
  const coreUrl = source(core);
  const url = source(library.replaceAll('./three.core.js',coreUrl));
  const orbitUrl = source(orbit.replaceAll('../../three.module.js',url));
  const THREE = await import(url);
  const {OrbitControls} = await import(orbitUrl);
  for (const u of [coreUrl, url, orbitUrl]) URL.revokeObjectURL(u);
  const data = JSON.parse($('#models').textContent);
  $('#models').remove();
  const canvas = $('canvas');
  const screen = $('#screen');
  const tip = $('#tip');
  const support = $('#support');
  const help = $('#help');
  const preset = $('#view');
  const hint = help.textContent;
  const css = getComputedStyle(document.documentElement);
  const colour = name => css.getPropertyValue('--' + name).trim();
  const renderer = new THREE.WebGLRenderer({canvas, antialias:true});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setClearColor(colour('scene-background'));
  const camera = new THREE.OrthographicCamera(-100,100,100,-100,0.1,5000);
  // LPS millimetres in both models. +Z is superior. Camera only, no geometry transform.
  camera.up.set(0,0,1);
  camera.position.set(0,-1000,0);
  const controls = new OrbitControls(camera,canvas);
  controls.rotateSpeed = 0.75;
  controls.minZoom = 0.3;
  controls.maxZoom = 18;
  const directions = {
    front:[0,-1,0], oblique:[0.7,-0.84,0.21], side:[1,0,0], back:[0,1,0], top:[0,-0.001,1]
  };
  const scenes = data.map(() => {
    const scene = new THREE.Scene();
    scene.add(new THREE.HemisphereLight(0xf5f8ff,0xb3bdcf,1.18));
    const rig = new THREE.Group();
    for (const [x,y,z,power,tint] of [
      [-5,7,4,2.3,0xfff3e6], [6,1,3,0.55,0xdbf0ff], [1,5,-6,2,0xe2edff]
    ]) {
      const light = new THREE.DirectionalLight(tint,power);
      light.position.set(x,y,z);
      rig.add(light);
    }
    scene.add(rig);
    return {scene,rig,meshes:[]};
  });
  const groups = [
    ['Huesos','bone', k => k === 'sacrum' || k.startsWith('vertebrae')],
    ['Discos','cartilage', k => k.startsWith('intervertebral')],
    ['Canal y médula','nervous', k => k.startsWith('spinal')]
  ];
  function name(key) {
    if (key.startsWith('vertebrae_')) return key.split('_')[1];
    if (key.startsWith('intervertebral_')) return key.split('_').slice(-2).join('–');
    return {sacrum:'Sacro',spinal_canal:'Canal vertebral',spinal_cord:'Médula espinal'}[key];
  }
  const title = k => (k.startsWith('vertebrae_') ? 'Vértebra ' :
    k.startsWith('intervertebral_') ? 'Disco ' : '') + name(k);
  const keys = [...new Set(data.flatMap(obj => Object.keys(obj)))];
  const rows = new Map();
  let selected = null;
  const hidden = new Set();
  let isolated = null;
  const visible = k => isolated ? k === isolated : !hidden.has(k);
  function choose(k) {
    if (isolated && isolated !== k) isolated = null;
    if (k) hidden.delete(k);
    selected = k === selected ? null : k;
    refresh();
  }
  function isolate(k) {
    isolated = isolated === k ? null : k;
    selected = null;
    refresh();
    fit();
    if (innerWidth <= 820) $('#stage').scrollIntoView({block:'start'});
  }
  function toggle(k) {
    const wasVisible = visible(k);
    if (isolated) {
      hidden.clear();
      for (const key of keys) if (key !== isolated) hidden.add(key);
      isolated = null;
    }
    if (wasVisible) hidden.add(k); else hidden.delete(k);
    if (selected === k && wasVisible) selected = null;
    refresh();
    if (!wasVisible) fit();
  }
  function restore() {
    hidden.clear();
    isolated = selected = null;
    refresh();
    fit();
  }
  async function build(key, tissue, side) {
    const part = data[side][key];
    if (!part) return;
    const {n,m} = part;
    const raw = await unpack(part.buffer);
    delete part.buffer;
    const array = new Uint8Array(raw);
    const packed = new Uint8Array(12*n);
    for (let j=0; j<4; j++) for (let i=0; i<3*n; i++) {
      packed[4*(3*(i%n) + Math.floor(i/n)) + j] = array[3*j*n+i];
    }
    const faces = new Uint32Array(raw,12*n,3*m);
    for (let i=1; i<faces.length; i++) faces[i] += faces[i-1];
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position',new THREE.BufferAttribute(new Float32Array(packed.buffer),3));
    geometry.setIndex(new THREE.BufferAttribute(faces,1));
    geometry.computeVertexNormals();
    geometry.computeBoundingBox();
    const canal = key === 'spinal_canal';
    const material = new THREE.MeshStandardMaterial({
      color:colour('system-'+tissue),roughness:tissue === 'bone' ? 0.7 : 0.45,
      transparent:canal, opacity:canal ? 0.29 : 1, depthWrite:!canal
    });
    if (part.support) {
      const flags = new Uint8Array(raw,12*n+12*m,n);
      const values = new Uint8Array(n*3);
      for (let i=0; i<n; i++) values.fill([255,92,25][flags[i]],3*i,3*i+3);
      geometry.setAttribute('color',new THREE.BufferAttribute(values,3,true));
    }
    const mesh = new THREE.Mesh(geometry,material);
    mesh.name = key;
    scenes[side].meshes.push(mesh);
    scenes[side].scene.add(mesh);
  }
  const levels = k => k === 'sacrum' ? 1000 :
     ({C:0,T:100,L:200}[name(k)[0]] ?? 400) + (parseInt(name(k).slice(1),10) || 0);
  for (const [label,tissue,inGroup] of groups) {
    const parts = keys.filter(inGroup).sort((a,b) => levels(a)-levels(b));
    if (!parts.length) continue;
    const heading = document.createElement('div');
    heading.className = 'group';
    heading.innerHTML = '<i style="background:var(--system-' + tissue + ')"></i>' + label;
    $('#rows').append(heading);
    for (const key of parts) {
      for (let side=0; side<2; side++) await build(key,tissue,side);
      const row = document.createElement('div');
      row.className = 'row';
      const piece = document.createElement('button');
      piece.textContent = name(key);
      piece.setAttribute('aria-label','Seleccionar ' + title(key));
      piece.onclick = () => {
        choose(key);
        if (innerWidth <= 820) $('#stage').scrollIntoView({block:'start'});
      };
      const solo = document.createElement('button');
      solo.onclick = () => isolate(key);
      const eye = document.createElement('button');
      eye.className = 'icon';
      eye.onclick = () => toggle(key);
      row.append(piece,solo,eye);
      $('#rows').append(row);
      rows.set(key,{row,piece,solo,eye});
    }
  }
  support.parentElement.hidden = !scenes.every(s => s.meshes.every(m => m.geometry.hasAttribute('color')));
  let view = innerWidth <= 680 ? '1' : 'both';
  const active = () => view === 'both' ? scenes : [scenes[Number(view)]];
  let queued = false;
  function draw() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      const shown = active();
      const w = screen.clientWidth/shown.length, h = screen.clientHeight;
      renderer.setScissorTest(true);
      shown.forEach(({scene,rig},i) => {
        rig.quaternion.copy(camera.quaternion);
        renderer.setViewport(i*w,0,w,h);
        renderer.setScissor(i*w,0,w,h);
        renderer.render(scene,camera);
      });
    });
  }
  // Always fit the union, even in a single view, so switching models preserves a common scale.
  function fit(direction) {
    const boxes = scenes.flatMap(s => s.meshes.filter(m => m.visible).map(m => m.geometry.boundingBox));
    if (!boxes.length) return;
    const box = new THREE.Box3();
    boxes.forEach(b => box.union(b));
    const axis = direction ? new THREE.Vector3(...directions[direction]) :
      camera.position.clone().sub(controls.target);
    box.getCenter(controls.target);
    camera.position.copy(controls.target).addScaledVector(axis.normalize(),1000);
    camera.zoom = 1;
    controls.update();
    camera.updateMatrixWorld();
    const frame = new THREE.Box3();
    for (const b of boxes) frame.union(b.clone().applyMatrix4(camera.matrixWorldInverse));
    const aspect = screen.clientWidth / active().length / Math.max(screen.clientHeight,1);
    const extent = Math.max(1,frame.max.y,-frame.min.y,frame.max.x/aspect,-frame.min.x/aspect)*1.055;
    camera.top = extent;
    camera.bottom = -extent;
    camera.right = extent*aspect;
    camera.left = -camera.right;
    camera.updateProjectionMatrix();
    draw();
  }
  function layout() {
    [...$('#titles').children].forEach((e,i) => e.hidden = view !== 'both' && i !== Number(view));
    screen.classList.toggle('split',view === 'both');
    for (const b of document.querySelectorAll('[data-view]')) {
      b.setAttribute('aria-pressed',String(b.dataset.view === view));
    }
    renderer.setSize(screen.clientWidth,screen.clientHeight,false);
    fit();
  }
  function refresh() {
    const count = keys.filter(visible).length;
    status.hidden = count > 0;
    status.textContent = count ? '' : 'Todas las estructuras están ocultas. Pulsa «Mostrar todo».';
    $('#all').disabled = count === keys.length && !selected && !isolated;
    [...$('#titles').children].forEach((heading,i) => {
      const key = isolated || selected;
      heading.textContent = (i ? 'Experimental' : 'Referencia') +
        (key && !data[i][key] ? ' · Pieza no incluida' : '');
    });
    for (const [k,{row,piece,solo,eye}] of rows) {
      row.classList.toggle('off',!visible(k));
      row.classList.toggle('chosen',selected === k || isolated === k);
      piece.setAttribute('aria-pressed',String(selected === k));
      solo.textContent = isolated === k ? 'Volver' : 'Aislar';
      solo.setAttribute('aria-label',isolated === k ? 'Salir del aislamiento' : 'Aislar ' + title(k));
      eye.title = (visible(k) ? 'Ocultar ' : 'Mostrar ') + title(k);
      eye.setAttribute('aria-label',eye.title);
      eye.innerHTML = visible(k) ?
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M2 12Q12 0 22 12Q12 24 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>' :
        '<svg><use href="#state-not-reliable"/></svg>';
    }
    for (const {meshes} of scenes) for (const m of meshes) {
      m.visible = visible(m.name);
      const faded = selected && m.name !== selected;
      const canal = m.name === 'spinal_canal';
      const mat = m.material;
      mat.opacity = faded ? 0.13 : canal && !isolated ? 0.29 : 1;
      mat.transparent = mat.opacity < 1;
      mat.depthWrite = !mat.transparent;
      if (mat.vertexColors !== support.checked) {
        mat.vertexColors = support.checked;
        mat.needsUpdate = true;
      }
    }
    help.textContent = support.checked ?
      'Claro · cerca de un corte sagital. Tenue · entre cortes. Oscuro · límite del campo o exterior.' :
      selected ? title(selected) + ' · Selección compartida' :
      isolated ? title(isolated) + ' · Pieza aislada' : hint;
    draw();
  }
  let lastDirection = camera.quaternion.clone();
  controls.addEventListener('change',() => {
    if (lastDirection.angleTo(camera.quaternion) > 0.001) preset.value = 'free';
    draw();
  });
  function changePreset(value) {
    fit(value);
    lastDirection.copy(camera.quaternion);
    preset.value = value;
  }
  preset.onchange = () => changePreset(preset.value);
  function zoom(factor) {
    camera.zoom = THREE.MathUtils.clamp(camera.zoom*factor,controls.minZoom,controls.maxZoom);
    camera.updateProjectionMatrix();
    draw();
  }
  $('#all').onclick = restore;
  $('#frame').onclick = () => fit();
  $('#minus').onclick = () => zoom(0.8);
  $('#plus').onclick = () => zoom(1.25);
  support.onchange = refresh;
  for (const b of document.querySelectorAll('[data-view]')) b.onclick = () => {
    const changedLayout = (view === 'both') !== (b.dataset.view === 'both');
    const wasFit = camera.zoom === 1;
    view = b.dataset.view;
    const oldHeight = camera.top / camera.zoom;
    const target = controls.target.clone();
    layout();
    if (changedLayout && wasFit) return;
    camera.position.add(target.clone().sub(controls.target));
    controls.target.copy(target);
    zoom(camera.top / oldHeight);
    controls.update();
  };
  document.addEventListener('keydown',e => { if (e.key === 'Escape') restore(); });
  canvas.addEventListener('keydown',e => {
    const actions = {ArrowLeft:() => controls.rotateLeft(0.13),ArrowRight:() => controls.rotateLeft(-0.13),
      ArrowUp:() => controls.rotateUp(-0.13),ArrowDown:() => controls.rotateUp(0.13),
      '+':() => zoom(1.25),'-':() => zoom(0.8),Home:() => fit()};
    if (Object.hasOwn(actions,e.key)) {
      e.preventDefault();
      actions[e.key]();
      controls.update();
    }
  });
  const ray = new THREE.Raycaster();
  function hit(e) {
    const box = canvas.getBoundingClientRect();
    const shown = active();
    const horizontal = (e.clientX-box.left)*shown.length/box.width;
    const i = Math.min(shown.length-1,Math.max(0,Math.floor(horizontal)));
    ray.setFromCamera({x:2*(horizontal-i)-1,y:1-2*(e.clientY-box.top)/box.height},camera);
    const hits = ray.intersectObjects(shown[i].meshes.filter(m => m.visible),false);
    return (hits.find(h => h.object.name === selected) || hits[0])?.object.name ?? null;
  }
  let down, pending;
  canvas.addEventListener('pointerdown',e => {
    down = e.isPrimary && e.button === 0 ? [e.clientX,e.clientY] : null;
    tip.hidden = true;
    clearTimeout(pending);
  });
  canvas.addEventListener('pointerup',e => {
    if (down && Math.hypot(e.clientX-down[0],e.clientY-down[1]) < 4) {
      choose(hit(e));
      if (selected && innerWidth > 820) rows.get(selected).row.scrollIntoView({block:'nearest'});
    }
    down = null;
  });
  canvas.addEventListener('pointermove',e => {
    clearTimeout(pending);
    tip.hidden = true;
    if (e.buttons || e.pointerType !== 'mouse') return;
    pending = setTimeout(() => {
      const key = hit(e);
      if (!key) return;
      tip.textContent = title(key);
      tip.hidden = false;
      tip.style.left = Math.min(e.offsetX+12,screen.clientWidth-tip.offsetWidth-4)+'px';
      tip.style.top = Math.max(0,e.offsetY-34)+'px';
    },80);
  });
  canvas.addEventListener('pointerleave',() => { clearTimeout(pending); tip.hidden = true; });
  canvas.addEventListener('webglcontextlost',() => {
    status.hidden = false;
    status.textContent = 'Se interrumpió la vista 3D. Vuelve a abrir el archivo.';
  });
  refresh();
  layout();
  changePreset('oblique');
  new ResizeObserver(layout).observe(screen);
}
start().catch(error => {
  console.error(error);
  status.hidden = false;
  status.textContent = 'No se pudo abrir la vista 3D. Prueba con una versión reciente de Chrome o Safari y WebGL 2 activo.';
});
