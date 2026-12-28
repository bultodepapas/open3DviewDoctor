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

  const layers = [
    ['Músculos', ['muscle']],
    ['Vasos', ['artery','vein']],
    ['Huesos', ['bone']],
    ['Discos', ['cartilage']],
    ['Canal y médula', ['nervous']]
  ];
  const keys = Object.keys(data[1]);
  const info = k => data[1][k];
  const title = k => (k.startsWith('vertebrae_') ? 'Vértebra ' :
    k.startsWith('intervertebral_') ? 'Disco ' : '') + info(k).label;
  const isSpine = k => ['bone','cartilage','nervous'].includes(info(k).tissue);
  const extras = keys.filter(k => !isSpine(k));
  const hasMuscle = keys.some(k => info(k).tissue==='muscle');
  const hasVessels = extras.some(k => info(k).tissue!=='muscle');
  const notes = [];
  if (hasMuscle) notes.push('Los músculos son fragmentos de consenso entre dos series axiales. Se conservan los huecos entre grupos de cortes.');
  if (hasVessels) notes.push('Los vasos son parciales.');
  $('#note').textContent = notes.join(' ') || 'Los niveles son estimaciones.';
  $('#spine').hidden = !extras.length;
  const rows = new Map(), controlsByLayer = [];
  let view = '1', selected = null, isolated = null;
  const hidden = new Set();
  const visible = key => isolated ? isolated === key : !hidden.has(key);
  const onlySpine = () => keys.every(k => visible(k) === isSpine(k));
  const returnToView = () => {
    if (innerWidth <= 820) $('#stage').scrollIntoView({block:'start'});
  };
  function choose(key) {
    const reframe = !!isolated || (key && !visible(key));
    if (isolated && isolated !== key) isolated = null;
    if (key) hidden.delete(key);
    selected = key === selected ? null : key;
    refresh();
    if (reframe) fit();
  }
  function isolate(key) {
    isolated = isolated === key ? null : key;
    selected = null;
    refresh();
    fit();
    returnToView();
  }
  function show(parts, state) {
    if (isolated) {
      hidden.clear();
      for (const key of keys) if (key !== isolated) hidden.add(key);
    }
    selected = isolated = null;
    for (const k of parts) state ? hidden.delete(k) : hidden.add(k);
    refresh();
    fit();
  }
  function restore() { show(keys, true); }
  $('#spine').onclick = () => {
    if (onlySpine()) return restore();
    hidden.clear();
    isolated = null;
    show(extras, false);
  };
  async function build(key, tissue, side, part) {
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
      color:colour('system-'+tissue),roughness:tissue === 'muscle' ? 0.72 : 0.56,
      transparent:canal, opacity:canal ? 0.29 : 1, depthWrite:!canal
    });
    const mesh = new THREE.Mesh(geometry,material);
    mesh.name = key;
    scenes[side].meshes.push(mesh);
    scenes[side].scene.add(mesh);
  }

  const element = (tag, parent, style='') => {
    const node = document.createElement(tag);
    node.className = style;
    parent.append(node);
    return node;
  };
  function checkbox(parent, label, action) {
    const node = element('input',element('label',parent,'check'));
    node.type = 'checkbox';
    node.title = label;
    node.setAttribute('aria-label',label);
    node.onchange = () => action(node.checked);
    return node;
  }
  function level(key) {
    if (key === 'sacrum') return 1000;
    const code=info(key).label;
    return ({C:0,T:100,L:200}[code[0]] || 0) + (parseInt(code.slice(1),10) || 0);
  }
  for (const [label,tissues] of layers) {
    const parts = keys.filter(key => tissues.includes(info(key).tissue)).sort((a,b) => level(a)-level(b));
    if (!parts.length) continue;
    const layer = element('div',$('#rows'),'layer');
    const box = checkbox(layer, 'Mostrar u ocultar '+label, on => show(parts,on));
    const disclosure = element('button',layer);
    const panel = element('div',$('#rows'),'pieces');
    panel.id = 'parts-'+tissues[0];
    disclosure.setAttribute('aria-controls',panel.id);
    disclosure.setAttribute('aria-label',label);
    for(const tissue of tissues) {
      if (!parts.some(k => info(k).tissue===tissue)) continue;
      element('i',disclosure).style.background=colour('system-'+tissue);
    }
    disclosure.append(label);
    const count = element('small',disclosure);
    disclosure.insertAdjacentHTML('beforeend','<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="m6 3 5 5-5 5"/></svg>');
    const expand = open => {
      panel.hidden=!open;
      disclosure.setAttribute('aria-expanded',String(open));
    };
    expand(!isSpine(parts[0]) || (!extras.length && tissues[0]==='bone'));
    disclosure.onclick=()=>expand(panel.hidden);
    controlsByLayer.push({parts,box,count});
    for (const key of parts) {
      const {label,tissue}=info(key);
      for (let side=0;side<2;side++) {
        const item=data[side][key];
        if (!item) continue;
        for (const piece of item.pieces) await build(key,tissue,side,piece);
      }
      const row=element('div',panel,'row');
      const toggle=checkbox(row,'Mostrar u ocultar '+title(key),on=>show([key],on));
      const piece=element('button',row,'piece');
      if (tissues.length>1) element('i',piece).style.background=colour('system-'+tissue);
      piece.append(label);
      piece.setAttribute('aria-label','Seleccionar '+title(key));
      piece.onclick=()=>{ choose(key); returnToView(); };
      const solo=element('button',row);
      solo.onclick=()=>isolate(key);
      rows.set(key,{row,piece,solo,toggle,expand});
    }
  }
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
    const total = keys.filter(visible).length;
    status.hidden = total > 0;
    status.textContent = total ? '' : 'Todas las capas están ocultas. Pulsa «Mostrar todo».';
    $('#all').disabled = total === keys.length && !selected && !isolated;
    $('#spine').setAttribute('aria-pressed',String(onlySpine()));
    $('#missing').hidden = view !== 'both' || !total || keys.some(k => visible(k) && data[0][k]);
    for (const {parts,box,count} of controlsByLayer) {
      const n=parts.filter(visible).length;
      box.indeterminate=n>0 && n<parts.length;
      box.checked=n===parts.length;
      count.textContent=n+' / '+parts.length;
    }
    for (const [key,{row,piece,solo,toggle}] of rows) {
      row.classList.toggle('off',!visible(key));
      row.classList.toggle('chosen',selected === key || isolated === key);
      toggle.checked=visible(key);
      piece.setAttribute('aria-pressed',String(selected===key));
      solo.textContent=isolated===key ? 'Volver' : 'Aislar';
      solo.setAttribute('aria-label',isolated===key ? 'Salir del aislamiento' : 'Aislar '+title(key));
    }
    for (const {meshes} of scenes) for (const mesh of meshes) {
      mesh.visible=visible(mesh.name);
      const faded=selected && mesh.name!==selected;
      const mat=mesh.material;
      const canal=mesh.name==='spinal_canal';
      mat.opacity=faded ? 0.11 : canal && !isolated && !selected ? 0.29 : 1;
      if (mat.transparent!==(mat.opacity<1)) {
        mat.transparent=mat.opacity<1;
        mat.depthWrite=!mat.transparent;
        mat.needsUpdate=true;
      }
    }
    const key=isolated || selected;
    const fragments=key && info(key).pieces.length;
    const supplement=key && info(key).tissue==='muscle'
      ? ' · '+fragments+(fragments===1 ? ' fragmento axial' : ' fragmentos axiales') : '';
    const focus=key ? title(key)+supplement : '';
    help.textContent=key ? focus+(isolated ? ' · Esc para volver' : '') : hint;
    const [left,right]=$('#titles').children;
    left.textContent='Versión 3'+(key && !data[0][key] && !isolated ? ' · Sin esta pieza' : '');
    right.textContent=onlySpine() ? 'Versión 4 · Solo columna' : 'Versión 4';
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
  for (const b of document.querySelectorAll('[data-view]')) b.onclick = () => {
    const changedLayout = (view === 'both') !== (b.dataset.view === 'both');
    const wasFit = camera.zoom === 1;
    view = b.dataset.view;
    refresh();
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
      if (selected && innerWidth > 820) {
        const selectedRow=rows.get(selected);
        selectedRow.expand(true);
        selectedRow.row.scrollIntoView({block:'nearest'});
      }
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
