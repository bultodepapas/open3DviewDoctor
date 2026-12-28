// Keep the vendored modules intact apart from the paths between them. Object URLs work on file://.
const $ = selector => document.querySelector(selector);
const status = $('#progress');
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
  const meta=JSON.parse($('#meta').textContent);
  $('#meta').remove();
  async function read(id) {
    const node=$('#'+id),raw=node.textContent;
    node.remove();
    return JSON.parse(text.decode(await unpack(raw)));
  }
  const fields={v7:await read('v7')},images=await read('images');
  const v=new THREE.Vector3(), camera=new THREE.OrthographicCamera(-1,1,1,-1,.1,4500);
  const scene=new THREE.Scene(), meshes=[], canvas=$('#mesh'), pin=$('#pin');
  const renderer=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,2));
  camera.up.set(0,0,1);camera.position.set(700,-800,220);
  const controls=new OrbitControls(camera,canvas);
  controls.minZoom=.3;controls.maxZoom=25;
  const rig=new THREE.Group();
  scene.add(new THREE.HemisphereLight(0xf4fcff,0xe0b7a7,1.1),rig);
  for(const [x,y,z,power] of [[-4,6,3,2.3],[6,2,4,.55],[1,3,-5,2.15]]){
    const light=new THREE.DirectionalLight(0xfff7eb,power);
    light.position.set(x,y,z);rig.add(light);
  }
  const regular={bone:'#e5ceae',cartilage:'#71c6c4',nervous:'#f8b566',muscle:'#bd685c',vein:'#6999d1',artery:'#d6524d'};
  const col=hex=>new THREE.Color(hex),ramp=['#516575','#48dbbf','#ffca71'].map(col);
  const palette=['#8494a6','#85b4fc','#53dabd','#fc9665','#474f57'].map(col);
  const support=['Insufficient edge evidence','Single orientation','Corroborated edge','Conflicting edges','Partial context'];
  const pick=$('#part'),view=$('#view'),bone=$('#bone');
  let mode='material',point=null,target=null,activeRef='';
  for(const u of meta.parts) {
    const buf=await unpack(u.data),n=u.n,m=u.m;
    delete u.data;
    const pos=new Float32Array(buf,0,3*n),ids=new Uint32Array(buf,12*n,3*m);
    for(let i=1;i<ids.length;i++)ids[i]+=ids[i-1];
    const offset=12*(n+m);
    u.motion=new Float32Array(buf,offset,n);u.evidence=new Uint8Array(buf,offset+4*n,n);
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.BufferAttribute(pos,3));
    g.setIndex(new THREE.BufferAttribute(ids,1));g.computeVertexNormals();g.computeBoundingBox();
    u.material=new THREE.MeshStandardMaterial({color:regular[u.kind],roughness:.53,side:THREE.DoubleSide,transparent:u.key==='spinal_canal',opacity:u.key==='spinal_canal'?.38:1});
    u.paint=new THREE.MeshBasicMaterial({vertexColors:true,side:THREE.DoubleSide});
    const surface=new THREE.Mesh(g,u.material);
    surface.userData=u;meshes.push(surface);scene.add(surface);
    pick.add(new Option(u.label,u.key));
    if(u.peaks.front)bone.add(new Option(u.label.replace('Vertebra ',''),u.key));
  }
  const meshFor=key=>meshes.find(m=>m.userData.key===key);
  const square=()=>{const el=canvas.parentElement;return [el.clientWidth,el.clientHeight]};
  function paint() {
    rig.quaternion.copy(camera.quaternion);
    renderer.render(scene,camera);
    pin.hidden=true;
    if(!point)return;
    v.fromArray(point).project(camera);
    if(Math.max(Math.abs(v.x),Math.abs(v.y))>1)return;
    pin.style.left=(v.x+1)*50+'%';
    pin.style.top=(1-v.y)*50+'%';pin.hidden=false;
  }
  function fit() {
    const [w,h]=square();
    renderer.setSize(w,h,false);
    const dirs={oblique:[.87,-1,.24],front:[0,-1,0],back:[0,1,0],side:[1,0,0],top:[0,-.001,1]};
    const dir=view.value==='free'?camera.position.clone().sub(controls.target):new THREE.Vector3(...dirs[view.value]);
    const box=new THREE.Box3();
    for(const m of meshes)if(m.visible)box.union(m.geometry.boundingBox);
    box.getCenter(controls.target);
    camera.position.copy(controls.target).addScaledVector(dir.normalize(),1000);
    camera.zoom=1;controls.update();camera.updateMatrixWorld();
    const b=new THREE.Box3();
    for(const m of meshes)if(m.visible)b.union(m.geometry.boundingBox.clone().applyMatrix4(camera.matrixWorldInverse));
    const a=w/Math.max(h,1);
    const r=Math.max(1,-b.min.y,b.max.y,-b.min.x/a,b.max.x/a)*1.08;
    camera.top=r;camera.bottom=-r;camera.left=-r*a;camera.right=r*a;
    camera.updateProjectionMatrix();paint();
  }
  function show() {
    for(const m of meshes) {
      const u=m.userData;
      m.visible=pick.value?u.key===pick.value: u.kind==='nervous'?$('#canal').checked:
        ['bone','cartilage'].includes(u.kind)||$('#anatomy').checked;
      m.material=mode==='material'?u.material:u.paint;
      if(mode==='material')continue;
      const colors=new Float32Array(u.n*3),c=col('#ffffff');
      for(let i=0;i<u.n;i++){
        const t=Math.min(u.motion[i]*20,2);
        if(mode==='motion')c.lerpColors(ramp[t<=1?0:1],ramp[t<=1?1:2],t<=1?t:t-1);
        else c.copy(palette[u.evidence[i]]);
        c.toArray(colors,3*i);
      }
      m.geometry.setAttribute('color',new THREE.BufferAttribute(colors,3));
    }
    $('#legend').innerHTML=mode==='material'?'Drag to rotate · Scroll to zoom':mode==='motion'?'0 mm <i></i> 0.10 mm':'Grey · weak &nbsp; Blue · single &nbsp; Mint · paired &nbsp; Orange · conflict';
    paint();
  }
  const apply=(matrix,p)=>matrix.slice(0,3).map(r=>r[0]*p[0]+r[1]*p[1]+r[2]*p[2]+r[3]);
  const norm=(a,j)=>Math.hypot(a[0][j],a[1][j],a[2][j]);
  const names={source:'Sagittal T2',cross:'Coronal T2',ax:'Axial T2',stir:'Sagittal STIR'};
  images.forEach((im,i)=>{
    im.i=i;
    im.family=im.key.startsWith('ax')?'ax':im.key;
    im.pitch=[0,1,2].map(j=>norm(im.matrix,j));
  });
  const inside=(p,im)=>im.size.every((s,i)=>p[i]>=-.5&&p[i]<s-.5);
  const bitmaps=new Map();
  async function bitmap(im){
    if(bitmaps.has(im.i))return bitmaps.get(im.i);
    const a=new Uint8Array(await unpack(im.pixels)),[w,h]=im.size;
    const raw=new ImageData(w,h);
    for(let j=0;j<a.length;j++){
      const p=j*4;
      raw.data[p]=raw.data[p+1]=raw.data[p+2]=a[j];raw.data[p+3]=255;
    }
    const bmp=await createImageBitmap(raw);
    if(bitmaps.size>9)bitmaps.delete(bitmaps.keys().next().value);
    bitmaps.set(im.i,bmp);
    return bmp;
  }
  function panel(initial){
    const el=$('#panel').content.firstElementChild.cloneNode(true);
    $('main').append(el);
    const find=q=>el.querySelector(q), family=find('select'), range=find('input'), c=find('canvas');
    const ctx=c.getContext('2d'),prev=find('.prev'),next=find('.next');
    for(const k of Object.keys(names))family.add(new Option(names[k],k));
    family.value=initial;
    let list=[],im=null,drawId=0,where=null;
    function sync(){
      list=images.filter(z=>z.family===family.value);
      range.max=list.length-1;
      const options=list.map(item=>{
        const xy=apply(item.inverse,point);
        return {item,valid:inside(xy,item),distance:Math.abs(xy[2])*item.pitch[2]};
      }).sort((a,b)=>Number(b.valid)-Number(a.valid)||a.distance-b.distance);
      im=options[0].item;
      range.value=list.indexOf(im);
      draw();
    }
    async function draw(){
      if(!im||!point)return;
      const id=++drawId;
      const img=await bitmap(im);
      if(id!==drawId)return;
      const w=c.clientWidth,h=c.clientHeight,ratio=Math.min(devicePixelRatio,2);
      c.width=Math.round(w*ratio);c.height=Math.round(h*ratio);
      ctx.setTransform(ratio,0,0,ratio,0,0);
      const [W,H]=im.size,xy=apply(im.inverse,point),off=Math.abs(xy[2])*im.pitch[2];
      const covered=inside(xy,im)&&off<=im.thickness/2+.00001;
      const zoom=Number($('#zoom').value)||1;
      const scale=Math.min(w/(W*im.pitch[0]),h/(H*im.pitch[1]))*zoom;
      const a=scale*im.pitch[0],b=scale*im.pitch[1];
      function centre(size,total,t){
        return total<=size?(size-total)/2:Math.min(0,Math.max(size-total,size/2-t));
      }
      const x=centre(w,a*W,(xy[0]+.5)*a),y=centre(h,b*H,(xy[1]+.5)*b);
      where={x,y,a,b};
      ctx.drawImage(img,x,y,W*a,H*b);
      ctx.save();ctx.beginPath();ctx.rect(x,y,W*a,H*b);ctx.clip();
      function outline(tag){
        const other=tag!=='v7';
        ctx.strokeStyle=other?'#ffbf6f':'#61ffda';
        ctx.lineWidth=other?1.65:1.2;
        ctx.setLineDash(other?[5,4]:[]);
        ctx.globalAlpha=other?.98:.88;
        ctx.beginPath();
        for(const [,path] of fields[tag][im.i]){
          for(let j=0;j<path.length;j+=2){
            const u=x+(path[j]+.5)*a,v=y+(path[j+1]+.5)*b;
            if(j===0)ctx.moveTo(u,v);else ctx.lineTo(u,v);
          }
        }
        ctx.stroke();
      }
      if($('#show').checked)outline('v7');
      if(activeRef)outline(activeRef);
      ctx.restore();
      if(covered){
        const X=x+(xy[0]+.5)*a,Y=y+(xy[1]+.5)*b;
        for(const [width,color] of [[3,'#07131a'],[1.4,'#fff']]){
          ctx.beginPath();ctx.lineWidth=width;ctx.strokeStyle=color;
          for(const s of [-1,1]){
            ctx.moveTo(X+5*s,Y);ctx.lineTo(X+19*s,Y);
            ctx.moveTo(X,Y+5*s);ctx.lineTo(X,Y+19*s);
          }
          ctx.stroke();
        }
      }
      const span=[50,20,10,5,2].find(d=>d*scale<w*.22)||1;
      ctx.fillStyle='white';ctx.fillRect(15,h-17,span*scale,1.5);
      ctx.font='12px system-ui';ctx.fillText(span+' mm',15,h-24);
      const msg=!inside(xy,im)?'Outside field of view':covered?'Point in slab':'Point outside slab';
      find('.location').textContent=msg+' · '+off.toFixed(2)+' mm from centre';
      find('.frame').textContent=(im.family==='ax'?im.key.toUpperCase()+' · ':'')+'Plane '+(im.i+1);
      prev.disabled=+range.value===0;next.disabled=+range.value===list.length-1;
    }
    function move(){im=list[+range.value];draw()}
    prev.onclick=()=>{range.stepDown();move()};next.onclick=()=>{range.stepUp();move()};
    range.oninput=move;family.onchange=sync;
    c.onkeydown=e=>{if(e.key==='ArrowLeft')prev.click();if(e.key==='ArrowRight')next.click()};
    c.onclick=e=>{
      if(!where)return;
      const p=[(e.offsetX-where.x)/where.a-.5,(e.offsetY-where.y)/where.b-.5,0];
      if(inside(p,im))locate(apply(im.matrix,p),null,im.name+' · plane '+(im.i+1), 'Pixel '+p[0].toFixed(1)+', '+p[1].toFixed(1)+' · centre plane');
    };
    return {sync,draw};
  }
  const panels=[panel('source'),panel('ax')];
  function locate(p,which,name,note){
    point=p;target=which;
    $('#spot').textContent=name;
    $('#where').textContent='LPS  '+p.map(z=>z.toFixed(2)).join('  /  ')+' mm';
    $('#meshName').textContent=which?'V7 · '+which.userData.label:'MRI reference point';
    $('#observation').textContent=note;
    panels.forEach(f=>f.sync());paint();
  }
  function vertex(m,i){
    const u=m.userData;
    const p=new THREE.Vector3().fromBufferAttribute(m.geometry.attributes.position,i);
    if(u.peaks.front)bone.value=u.key;
    locate(p.toArray(),m,u.label+' · vertex '+i,support[u.evidence[i]]+' · '+u.motion[i].toFixed(4)+' mm indexed motion');
  }
  function focus(){
    const m=meshFor(meta.focus[0]);
    if(!m.visible){pick.value='';show();fit()}
    vertex(m,meta.focus[1]);
  }
  for(const side of ['front','posterior'])$('#'+side).onclick=()=>{
    const m=meshFor(bone.value);
    if(!m.visible){pick.value=bone.value;show();fit()}
    vertex(m,m.userData.peaks[side].vertex);
  };
  bone.onchange=()=>$('#front').click();
  $('#focus').onclick=()=>{panels[0].sync();focus()};
  $('#zoom').onchange=$('#show').onchange=()=>panels.forEach(z=>z.draw());
  $('#overlay').onchange=async e=>{
    const tag=e.target.value;
    if(tag&&!fields[tag]){
      e.target.disabled=true;
      try{fields[tag]=await read(tag)}finally{e.target.disabled=false}
    }
    activeRef=tag;
    panels.forEach(f=>f.draw());
  };
  controls.addEventListener('change',paint);controls.addEventListener('start',()=>{view.value='free'});
  pick.onchange=()=>{
    show();fit();
    if(pick.value){
      const m=meshFor(pick.value);
      vertex(m,m.userData.peaks.whole?.vertex||0);
    }
  };
  view.onchange=fit;
  for(const item of [$('#canal'),$('#anatomy')])item.onchange=()=>{
    pick.value='';show();fit();if(target&&!target.visible)focus();
  };
  for(const b of document.querySelectorAll('[data-mode]'))b.onclick=()=>{
    mode=b.dataset.mode;
    document.querySelectorAll('[data-mode]').forEach(z=>z.setAttribute('aria-pressed',String(z===b)));
    show();
  };
  $('#reset').onclick=()=>{
    view.value='oblique';pick.value='';$('#canal').checked=$('#anatomy').checked=false;
    $('#overlay').value='';activeRef='';$('#show').checked=true;$('#zoom').value='fit';
    document.querySelectorAll('.family').forEach((select,i)=>{select.value=i?'ax':'source'});
    $('[data-mode=material]').click();fit();focus();
  };
  let down;
  canvas.addEventListener('pointerdown',e=>{down=[e.clientX,e.clientY]});
  canvas.addEventListener('pointerup',e=>{
    if(!down||Math.hypot(e.clientX-down[0],e.clientY-down[1])>5)return;
    const rect=canvas.getBoundingClientRect(),ray=new THREE.Raycaster();
    ray.setFromCamera({x:(e.clientX-rect.left)/rect.width*2-1,y:1-(e.clientY-rect.top)/rect.height*2},camera);
    const hit=ray.intersectObjects(meshes.filter(m=>m.visible),false)[0];
    if(!hit)return;
    const m=hit.object,p=m.geometry.attributes.position;
    const near=i=>v.fromBufferAttribute(p,i).distanceToSquared(hit.point);
    vertex(m,[hit.face.a,hit.face.b,hit.face.c].sort((a,b)=>near(a)-near(b))[0]);
  });
  canvas.onkeydown=e=>{
    const steps={ArrowUp:[0,-.09],ArrowDown:[0,.09],ArrowLeft:[-.09,0],ArrowRight:[.09,0]};
    if(!steps[e.key])return;
    e.preventDefault();
    const v=camera.position.clone().sub(controls.target);
    const turn=new THREE.Vector3(0,0,1),right=turn.clone().cross(v).normalize();
    v.applyAxisAngle(turn,steps[e.key][0]).applyAxisAngle(right,steps[e.key][1]);
    camera.position.copy(controls.target).add(v);controls.update();view.value='free';
  };
  show();fit();focus();
  new ResizeObserver(()=>{fit();panels.forEach(f=>f.draw())}).observe(canvas.parentElement);
  status.hidden=true;
}
start().catch(e=>{status.textContent='The local review could not load. Open the complete HTML file in a WebGL 2 browser. '+e.message;console.error(e)});
