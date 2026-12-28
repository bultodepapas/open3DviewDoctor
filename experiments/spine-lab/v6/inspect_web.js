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
  const canvas=$('canvas'), screen=$('#screen'), pick=$('#part'), view=$('#view');
  const renderer=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,2));
  const camera=new THREE.OrthographicCamera(-1,1,1,-1,.1,5000);
  camera.up.set(0,0,1);
  camera.position.set(0,-1000,0);
  const controls=new OrbitControls(camera,canvas);
  controls.minZoom=.25;controls.maxZoom=28;
  const scene=new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xeeffff,0xcdc3bd,1.18));
  const rig=new THREE.Group();
  for(const [x,y,z,power] of [[-5,7,4,2.3],[6,1,3,.65],[1,5,-6,1.8]]){
    const light=new THREE.DirectionalLight(0xfff6eb,power);
    light.position.set(x,y,z);rig.add(light);
  }
  scene.add(rig);
  const states=['Insufficient','Single orientation','Corroborated','Conflict'];
  const swatches=['#798592','#78abef','#45dcbe','#fa9354'];
  const palette=swatches.map(s=>new THREE.Color(s));
  const materials={Bone:'#e6cdac',Disc:'#70bec4','Canal space':'#ba8768',Cord:'#efb263'};
  const meshes=[];
  const discs=data.some(x=>x.key.startsWith('intervertebral_disc_'));
  $('#discs').hidden=!discs;
  if(discs)pick.add(new Option('All discs','discs'));
  const ramp=['#30455c','#42d4c0','#ffce76'].map(c=>new THREE.Color(c));
  let max=0;
  for(const part of data){
    const {key,label,n,m}=part;
    const raw=await unpack(part.buffer);
    delete part.buffer;
    const pos=new Float32Array(raw,0,3*n);
    const faces=new Uint32Array(raw,12*n,3*m);
    for(let i=1;i<faces.length;i++)faces[i]+=faces[i-1];
    const offset=12*(n+m);
    const dist=new Float32Array(raw,offset,n);
    const shift=new Float32Array(raw,offset+4*n,n);
    const code=new Uint8Array(raw,offset+8*n,n);
    for(const d of dist)max=Math.max(max,d);
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.BufferAttribute(pos,3));
    g.setIndex(new THREE.BufferAttribute(faces,1));
    g.computeVertexNormals();g.computeBoundingBox();
    const tissue=key.startsWith('intervertebral')?'Disc':key==='spinal_canal'?'Canal space':
      key==='spinal_cord'?'Cord':'Bone';
    const regular=new THREE.MeshStandardMaterial({color:materials[tissue],roughness:.56,side:THREE.DoubleSide});
    const map=new THREE.MeshBasicMaterial({vertexColors:true,side:THREE.DoubleSide});
    const mesh=new THREE.Mesh(g,map);
    mesh.userData={...part,tissue,regular,map,dist,shift,code};
    meshes.push(mesh);
    scene.add(mesh);pick.add(new Option(label,key));
  }
  const limit=Math.max(.05,Math.ceil(max*20)/20);
  for(const m of meshes){
    const u=m.userData, col=new THREE.Color();
    const one=new Float32Array(3*u.n),two=new Float32Array(3*u.n);
    for(let i=0;i<u.n;i++){
      palette[u.code[i]].toArray(one,3*i);
      const t=2*u.dist[i]/limit;
      if(t<=1) col.lerpColors(ramp[0],ramp[1],t);
      else col.lerpColors(ramp[1],ramp[2],t-1);
      col.toArray(two,3*i);
    }
    u.evidence=new THREE.BufferAttribute(one,3);
    u.distance=new THREE.BufferAttribute(two,3);
  }
  const pin=$('#pin'),sample=$('#sample');
  let locked=false,point=null;
  function draw(){
    rig.quaternion.copy(camera.quaternion);
    renderer.render(scene,camera);
    pin.hidden=true;
    if(point){
      const p=point.clone().project(camera);
      if(Math.abs(p.x)<=1 && Math.abs(p.y)<=1){
        pin.style.left=(p.x+1)*50+'%';pin.style.top=(1-p.y)*50+'%';pin.hidden=false;
      }
    }
  }
  function clear(){
    point=null;locked=false;pin.hidden=true;
    sample.textContent='Point at a surface or tap it.';
  }
  const visible=()=>meshes.filter(m=>m.visible);
  function fit(preset){
    const directions={oblique:[.8,-1,.24],front:[0,-1,0],back:[0,1,0],side:[1,0,0],top:[0,-.001,1]};
    const axis=preset?new THREE.Vector3(...directions[preset]):camera.position.clone().sub(controls.target);
    const box=new THREE.Box3();
    for(const m of visible())box.union(m.geometry.boundingBox);
    box.getCenter(controls.target);
    camera.position.copy(controls.target).addScaledVector(axis.normalize(),1000);
    camera.zoom=1;controls.update();camera.updateMatrixWorld();
    const bounds=new THREE.Box3();
    for(const m of visible())bounds.union(m.geometry.boundingBox.clone().applyMatrix4(camera.matrixWorldInverse));
    const aspect=screen.clientWidth/Math.max(screen.clientHeight,1);
    const r=Math.max(1,bounds.max.y,-bounds.min.y,bounds.max.x/aspect,-bounds.min.x/aspect)*1.12;
    camera.top=r;camera.bottom=-r;camera.left=-r*aspect;camera.right=r*aspect;
    camera.updateProjectionMatrix();draw();
  }
  function mode(key){
    for(const b of document.querySelectorAll('[data-mode]')){
      b.setAttribute('aria-pressed',String(b.dataset.mode===key));
      if(b.dataset.mode===key)$('#heading').textContent=b.textContent;
    }
    for(const m of meshes){
      const u=m.userData;
      m.material=key==='materials'?u.regular:u.map;
      if(key!=='materials')m.geometry.setAttribute('color',u[key]);
    }
    const legend=$('#legend');
    legend.replaceChildren();
    if(key==='distance'){
      const gradient=document.createElement('div'); gradient.id='scale';
      const ticks=document.createElement('div');ticks.id='ticks';
      for(const x of [0,limit/2,limit]){
        const label=document.createElement('span');label.textContent=+x.toFixed(3)+' mm';ticks.append(label);
      }
      legend.append(gradient,ticks);
    } else {
      const pairs=key==='materials'?Object.entries(materials):states.map((s,i)=>[s,swatches[i]]);
      for(const [label,c] of pairs){
        const row=document.createElement('span'),swatch=document.createElement('i');
        swatch.style.backgroundColor=c;row.append(swatch,label);legend.append(row);
      }
    }
    $('#detail').textContent={
      materials:'Tissue colors are illustrative. The canal represents a space.',
      evidence:'Corroboration requires agreement across orientations. Peaks may still lie away from the model.',
      distance:'Unsigned distance from each V5 vertex to the nearest V4 triangle on the same structure. The scale stays fixed during isolation.'
    }[key];draw();
  }
  function isolate(key){
    clear();pick.value=key;
    for(const m of meshes)m.visible=key==='all'||key===m.userData.key||(key==='discs'&&m.userData.tissue==='Disc');
    $('#counter').textContent=pick.selectedOptions[0].text+' · '+visible().length+' / '+meshes.length;
    $('#discs').setAttribute('aria-pressed',String(key==='discs'));
    fit();
  }
  for(const b of document.querySelectorAll('[data-mode]'))b.onclick=()=>mode(b.dataset.mode);
  pick.onchange=()=>isolate(pick.value);
  $('#all').onclick=()=>isolate('all');$('#discs').onclick=()=>isolate('discs');
  view.onchange=()=>fit(view.value);$('#fit').onclick=()=>fit();
  function zoom(f){camera.zoom=THREE.MathUtils.clamp(camera.zoom*f,.25,28);camera.updateProjectionMatrix();draw();}
  $('#plus').onclick=()=>zoom(1.25);$('#minus').onclick=()=>zoom(.8);
  const ray=new THREE.Raycaster();
  function hit(e){
    const r=canvas.getBoundingClientRect();
    ray.setFromCamera({x:2*(e.clientX-r.left)/r.width-1,y:1-2*(e.clientY-r.top)/r.height},camera);
    return ray.intersectObjects(visible(),false)[0];
  }
  function inspect(e,lock){
    const h=hit(e);
    if(!h){clear();return;}
    const u=h.object.userData;
    const xyz=h.object.geometry.attributes.position;
    const p=new THREE.Vector3();
    let nearest=Infinity,id=0;
    for(const i of [h.face.a,h.face.b,h.face.c]){
      const d=p.fromBufferAttribute(xyz,i).distanceToSquared(h.point);
      if(d<nearest){nearest=d;id=i;}
    }
    locked=lock;point=p.fromBufferAttribute(xyz,id);
    const lines=[u.label+' · vertex '+id,states[u.code[id]],'Change '+u.dist[id].toFixed(3)+' mm'];
    if(u.code[id]===2)lines.push('Normal residual '+u.shift[id].toFixed(3)+' mm');
    if(lock)lines.push('Pinned');
    sample.textContent=lines.join('\n');draw();
  }
  let pending,down;
  canvas.addEventListener('pointermove',e=>{
    clearTimeout(pending);
    if(!locked&&!e.buttons&&e.pointerType==='mouse')pending=setTimeout(()=>inspect(e,false),80);
  });
  canvas.addEventListener('pointerleave',()=>{clearTimeout(pending);if(!locked)clear();});
  canvas.addEventListener('pointerdown',e=>{clearTimeout(pending);down=[e.clientX,e.clientY];});
  canvas.addEventListener('pointerup',e=>{
    if(down&&Math.hypot(e.clientX-down[0],e.clientY-down[1])<4){
      if(locked)clear();else inspect(e,true);
    }
    down=null;
  });
  canvas.addEventListener('dblclick',e=>{const h=hit(e);if(h)isolate(h.object.userData.key);});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')isolate('all');});
  canvas.addEventListener('keydown',e=>{
    const actions={ArrowLeft:()=>controls.rotateLeft(.15),ArrowRight:()=>controls.rotateLeft(-.15),
      ArrowUp:()=>controls.rotateUp(-.15),ArrowDown:()=>controls.rotateUp(.15),
      '+':()=>zoom(1.25),'-':()=>zoom(.8),Home:()=>fit()};
    if(Object.hasOwn(actions,e.key)){e.preventDefault();actions[e.key]();controls.update();}
  });
  controls.addEventListener('change',draw);
  controls.addEventListener('start',()=>{view.value='free';});
  const resize=()=>{renderer.setSize(screen.clientWidth,screen.clientHeight,false);fit();};
  mode('evidence');isolate('all');fit('oblique');resize();
  new ResizeObserver(resize).observe(screen);
  status.hidden=true;
}
start().catch(error=>{
  console.error(error);
  status.textContent='Could not load this preview. Use a current browser with WebGL 2 enabled.';
});
