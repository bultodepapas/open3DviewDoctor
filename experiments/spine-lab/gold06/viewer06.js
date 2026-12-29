  const p=JSON.parse($('#payload').textContent);$('#payload').remove();
  const {parts,cards,series,palette,markers}=p;
  const vec=(...v)=>new THREE.Vector3(...v);
  const chunks={},menu=$('#part'),seq=$('#seq'),spot=$('#spot'),mode=$('#mode'),slider=$('#slice');
  const axes={sagittal:'sagital',coronal:'coronal',axial:'axial'};
  const kind={both:'Ambas máscaras',coronal:'Coronal',sagittal:'Sagital',model:'Solo malla'};
  const bitText=i=>['sagital','coronal','axial'].filter((_,j)=>i&(1<<j)).join(', ')||'ninguna';
  const pop=i=>(i&1)+((i>>1)&1)+((i>>2)&1);
  const pct=n=>(n*100).toFixed(1).replace('.',',')+' %';
  const title=s=>series[s].sequence+' '+axes[series[s].axis]+(series[s].axis==='axial'?' · '+s:'');
  const pressed=(id,on)=>$(id).setAttribute('aria-pressed',String(!!on));
  const btn=(str,fn)=>{const x=document.createElement('button');x.textContent=str;x.onclick=fn;return x};
  const spine=Object.keys(parts).filter(k=>k==='sacrum'||k.startsWith('vertebrae_')||k.startsWith('intervertebral_disc_'));
  const types={bone:'Huesos',disc:'Discos',nervous:'Contexto neural',muscle:'Músculos',skin:'Cubiertas',fat:'Cubiertas',organ:'Órganos',bowel:'Órganos',artery:'Vasos',vein:'Vasos',signal:'Señales sin identificar'};
  for(const name of new Set(Object.values(types))){
    const opt=document.createElement('optgroup');opt.label=name;
    for(const [k,v] of Object.entries(parts))if(types[v.kind]===name)opt.append(new Option(v.title,k));
    menu.append(opt)
  }
  for(const s in series){
    chunks[s]=cards.filter(c=>c.s===s).sort((a,b)=>a.n-b.n);
    seq.add(new Option(title(s)+(series[s].accepted?'':' · sin registro'),s));
  }
  for(const c of cards)if(c.i){
    c.M=new THREE.Matrix4().set(...c.m.flat());c.inv=c.M.clone().invert();
  }
  const sal=vec(...p.focus),pal=palette.map(r=>'#'+r[1]);
  const canvas=$('#scene'),mr=$('#mr'),ctx=mr.getContext('2d');
  const renderer=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,1.6));
  const scene=new THREE.Scene(),camera=new THREE.OrthographicCamera(-1,1,1,-1,.1,3000);
  camera.up.set(0,0,1);
  const controls=new OrbitControls(camera,canvas);
  controls.minZoom=.27;controls.maxZoom=20;
  const lights=new THREE.Group();
  scene.add(lights,new THREE.HemisphereLight(0xebf3fc,0xdfcbc2,1.58));
  for(const [x,y,z,a] of [[4,6,7,2.1],[-4,1,3,1.3],[1,-4,-4,1.8]]){
    const l=new THREE.DirectionalLight(0xfff8ef,a);l.position.set(x,y,z);lights.add(l);
  }
  const pointer=new THREE.Mesh(new THREE.SphereGeometry(.8,20,12),new THREE.MeshBasicMaterial({color:0xffffff,depthTest:false,transparent:true}));
  pointer.renderOrder=50;scene.add(pointer);
  const draw=()=>{lights.quaternion.copy(camera.quaternion);renderer.render(scene,camera)};
  controls.addEventListener('change',draw);
  let key='sacrum',card,photo,masks,point,where,spotID=0,old=false,wide=false,zoomAll=false,solo=false,focus=true,look='back',ticket=0,tex,readout='',loupe=false;
  const baseColors={disc:'#54b9ad',muscle:'#db8375',signal:'#ea9b4e',organ:'#d7927c',nervous:'#92bbd5',vein:'#849ed1',artery:'#d76359',bowel:'#ca927b'};
  const paints=new Map();
  function paint(color){
    if(!paints.has(color))paints.set(color,new THREE.MeshStandardMaterial({color,roughness:.72,side:THREE.DoubleSide}));
    return paints.get(color)
  }
  function model(k){
    const entry=parts[k];
    if(!entry.ready)entry.ready=(async()=>{
      const buf=await unpack(entry.blob);
      const v=new Float32Array(buf,0,entry.nv*3),f=new Uint32Array(buf,entry.nv*12,entry.nf*3);
      const flags=new Uint8Array(buf,(entry.nv+entry.nf)*12,entry.nf*7);
      if(k==='sacrum')entry.previous=new Float32Array(await unpack(p.prior));
      const g=new THREE.BufferGeometry();
      g.setAttribute('position',new THREE.BufferAttribute(v,3));g.setIndex(new THREE.BufferAttribute(f,1));
      g.computeBoundingBox();g.computeVertexNormals();
      const mesh=new THREE.Mesh(g,paint('#e6ceb0'));mesh.visible=false;mesh.name=k;scene.add(mesh);
      Object.assign(entry,{v,f,flags,mesh,g,center:g.boundingBox.getCenter(vec()),size:g.boundingBox.getSize(vec())});
      delete entry.blob;
    })();
    return entry.ready
  }
  function colorize(k){
    const a=parts[k],g=a.g;
    const variant=old?'prior':mode.value;
    const normal=baseColors[a.kind]||'#e8d2b1';
    const colors=pal.map(paint);
    if(variant==='review'){colors[1]=colors[2]=colors[3]=paint(normal)}
    if(variant==='cover'){colors[1]=paint('#e7c078');colors[2]=paint('#5ec7ba');colors[3]=paint('#a0dbff')}
    if(variant==='prior'||variant==='plain')colors[1]=paint(normal);
    const signature=variant+'/'+k;
    if(a.applied===signature)return;
    a.applied=signature;
    const pos=old&&a.previous?a.previous:a.v;
    if(g.attributes.position.array!==pos){
      g.setAttribute('position',new THREE.BufferAttribute(pos,3));g.computeVertexNormals();g.computeBoundingSphere();
    }
    const counts=new Uint32Array(7),codes=new Uint8Array(a.nf);
    for(let j=0;j<a.nf;j++){
      const i=j*7;
      let code=a.flags[i+6];
      if(variant==='edge')code=a.flags[i]?Math.min(3,pop(a.flags[i+2])+1):0;
      if(variant==='cover')code=pop(a.flags[i]);
      if(variant==='plain')code=1;
      if(variant==='prior')code=k==='sacrum'&&a.flags[i+4]?5:1;
      codes[j]=code;counts[code]++;
    }
    const start=new Uint32Array(7),order=new Uint32Array(a.nf),index=new Uint32Array(a.f.length);
    g.clearGroups();
    for(let j=0;j<7;j++){
      if(j)start[j]=start[j-1]+counts[j-1];
      if(counts[j])g.addGroup(start[j]*3,counts[j]*3,j)
    }
    for(let j=0;j<a.nf;j++){
      const n=start[codes[j]]++;
      order[n]=j;index[3*n]=a.f[j*3];index[3*n+1]=a.f[j*3+1];index[3*n+2]=a.f[j*3+2]
    }
    a.order=order;
    if(g.index.array===a.f)g.setIndex(new THREE.BufferAttribute(index,1));
    else{g.index.array.set(index);g.index.needsUpdate=true}
    a.mesh.material=colors
  }
  function legend(){
    const rows=old?[['GOLD 05 · propuesta previa del sacro',palette[5][1]]]:
      mode.value==='all'?palette:mode.value==='edge'?palette.slice(0,4):
      mode.value==='cover'?[palette[0],['Una dirección','e7c078'],['Dos direcciones','5ec7ba'],['Tres direcciones','a0dbff']]:
      mode.value==='plain'?[['Forma estimada · colores por tejido','e8d2b1']]:
      [['Resto de la estimación','e8d2b1'],palette[4],palette[5],palette[6],palette[0]];
    $('#key').replaceChildren(...rows.map(([t,c])=>{const s=document.createElement('span'),i=document.createElement('i');i.style.background='#'+c;s.append(i,t);return s}))
  }
  function span(){
    return zoomAll?342:focus?94:Math.max(38,Math.max(...parts[key].size.toArray())*1.3)
  }
  function view(reset=true){
    if(!card||!where)return;
    const w=canvas.clientWidth,h=canvas.clientHeight,r=w/h;
    const height=span()/Math.min(r,1);
    camera.top=height/2;camera.bottom=-camera.top;camera.right=height*r/2;camera.left=-camera.right;
    renderer.setSize(w,h,false);
    if(reset){
      const axis=look==='back'?vec(0,1,0):vec(.9,-.55,.13);
      camera.up.set(0,0,1);
      if(look==='match'&&card.i){
        const x=vec().setFromMatrixColumn(card.M,0).normalize(),y=vec().setFromMatrixColumn(card.M,1).normalize();
        axis.crossVectors(y,x);camera.up.copy(y).negate();
      }
      camera.zoom=1;controls.target.copy(where);camera.position.copy(where).addScaledVector(axis.normalize(),560);
      camera.lookAt(where);controls.update()
    }
    camera.updateProjectionMatrix();
    pointer.visible=!!point&&!!card.i;
    if(pointer.visible)pointer.position.copy(point);
    for(const id of ['back','match','oblique'])pressed('#'+id,look===id);
    draw()
  }
  function nearest(at,list){
    let best,score=Infinity;
    for(const c of list)if(c.i){
      const q=at.clone().applyMatrix4(c.inv);
      const off=Math.max(0,-q.x,-q.y,q.x-c.size[0]+1,q.y-c.size[1]+1);
      const d=off*4+Math.abs(q.z)*c.pitch[2];if(d<score){best=c;score=d}
    }
    return best
  }
  function bestSlice(k){
    const cnt=parts[k].record.counts;
    return cards.filter(c=>c.i).sort((a,b)=>cnt[b.s][b.n-1][0]-cnt[a.s][a.n-1][0])[0]
  }
  function selectParts(){
    if(solo)return [key];
    if(!spine.includes(key))return [key,...spine];
    if(zoomAll)return spine;
    if(key==='sacrum')return [key,'vertebrae_L5','intervertebral_disc_L5_S1'];
    return spine
  }
  function describe(){
    const a=parts[key],r=a.record,notice=[];
    if(!card.i)notice.push('Imagen sin registro. Se desactivaron la localización y los contornos.');
    if(r.pose_warning)notice.push('La alineación entre series es sensible en esta región. Revisa los planos por separado.');
    if(!a.id)notice.push('Sin dos segmentaciones espinales comparables para esta superficie.');
    if(r.proposal>.99)notice.push('Superficie de referencia inferida o señal sin identificar.');
    if(key==='sacrum')notice.push('La prolongación propuesta y la separación central siguen sin resolverse.');
    if(zoomAll)notice.push('La línea en la imagen corresponde solo a la estructura seleccionada.');
    if(card.i&&key==='sacrum'&&$('#delta').checked)notice.push('Violeta discontinuo · '+(old?'GOLD 06':'GOLD 05')+'.');
    if(card.i&&point){
      const q=point.clone().applyMatrix4(card.inv);
      if(q.x<0||q.y<0||q.x>=card.size[0]||q.y>=card.size[1])notice.push('El punto queda fuera del campo de la imagen.');
      else if(Math.abs(q.z)*card.pitch[2]>card.thickness/2)notice.push('El punto queda fuera del espesor del corte. El círculo discontinuo muestra su proyección.');
    }
    if(spotID)notice.push('Punto '+spotID+' · '+kind[markers[spotID-1].kind]+'. Discrepancia de software, sin interpretación clínica.');
    $('#notice').textContent=notice.join(' ');
    $('#heading').textContent=a.title;
    $('#facts').textContent='GOLD 06 · Área con cobertura en dos o más orientaciones '+pct(r.coverage[2]+r.coverage[3])+' · Bordes en varias orientaciones antes de revisar la alineación '+pct(r.edges[2]+r.edges[3])+(a.id?' · Discrepancia de máscaras o malla '+pct(r.difference):'')+'. Los porcentajes describen la superficie calculada.';
    $('#pick').textContent=readout;
    $('#where').textContent=(old?'GOLD 05':'GOLD 06')+' · '+(zoomAll?'Columna':solo?'Aislado':'Vista local');
    $('#old').textContent=old?'Volver a GOLD 06':'Ver GOLD 05';
    pressed('#old',old);pressed('#alone',solo);pressed('#wide',wide);
    $('#other').textContent=card.s==='source'?'T2 coronal':'T2 sagital';
    $('#match').disabled=$('#locate').disabled=$('#other').disabled=$('#loupe').disabled=!card.i;mode.disabled=old;
    pressed('#loupe',loupe&&card.i);
    $('#stamp').textContent=card.i?'MR '+String(card.i).padStart(3,'0'):'Sin registro'
  }
  function meshLine(previous=old){
    const a=parts[key],pos=previous&&a.previous?a.previous:a.v,f=a.f,e=card.inv.elements;
    const z=new Float64Array(a.nv);
    for(let i=0;i<z.length;i++)z[i]=e[2]*pos[3*i]+e[6]*pos[3*i+1]+e[10]*pos[3*i+2]+e[14]+1.7e-7;
    const result=new Path2D();
    function edge(j,k,first){
      const t=z[j]/(z[j]-z[k]);j*=3;k*=3;
      const x=pos[j]+(pos[k]-pos[j])*t,y=pos[j+1]+(pos[k+1]-pos[j+1])*t,v=pos[j+2]+(pos[k+2]-pos[j+2])*t;
      const u=e[0]*x+e[4]*y+e[8]*v+e[12],w=e[1]*x+e[5]*y+e[9]*v+e[13];
      if(first)result.moveTo(u,w);else result.lineTo(u,w);
    }
    for(let n=0;n<f.length;n+=3){
      const i=f[n],j=f[n+1],k=f[n+2],x=z[i]>0,y=z[j]>0,v=z[k]>0;
      if(x===y&&y===v)continue;
      if(x!==y)edge(i,j,true);
      if(y!==v)edge(j,k,x===y);
      if(v!==x)edge(k,i,false);
    }
    return result
  }
  function rawLine(data,id){
    const path=new Path2D(),[w,h]=card.size;
    for(let j=0;j<data.length;j++){
      if(data[j]!==id)continue;
      const x=j%w,y=(j-x)/w;
      if(x&&data[j-1]!==id){path.moveTo(x-.5,y-.5);path.lineTo(x-.5,y+.5)}
      if(x<w-1&&data[j+1]!==id){path.moveTo(x+.5,y-.5);path.lineTo(x+.5,y+.5)}
      if(y&&data[j-w]!==id){path.moveTo(x-.5,y-.5);path.lineTo(x+.5,y-.5)}
      if(y<h-1&&data[j+w]!==id){path.moveTo(x-.5,y+.5);path.lineTo(x+.5,y+.5)}
    }
    return path
  }
  function image(){
    if(!photo||!card||!where)return;
    const w=mr.clientWidth,h=mr.clientHeight,d=Math.min(devicePixelRatio,2);
    mr.width=w*d;mr.height=h*d;ctx.setTransform(d,0,0,d,0,0);
    const whole=wide||!card.i||(zoomAll&&!loupe);
    const pitch=card.i?card.pitch:[1,1];
    const [sx,sy]=pitch;
    const r=whole?Math.min(w/photo.width/sx,h/photo.height/sy):Math.min(w,h)/Math.min(span()*.82,Math.max(photo.width*sx,photo.height*sy));
    const factor=loupe&&!whole?4:1;
    const rx=r*sx*factor,ry=r*sy*factor;
    const q=card.i?where.clone().applyMatrix4(card.inv):vec();
    const clamp=(x,l,t)=>l<2*t?l/2:Math.min(l-t,Math.max(t,x));
    const x=whole?photo.width/2:clamp(q.x+.5,photo.width,w/(2*rx)),y=whole?photo.height/2:clamp(q.y+.5,photo.height,h/(2*ry));
    tex=(u,v)=>[(u-w/2)/rx+x-.5,(v-h/2)/ry+y-.5];
    ctx.imageSmoothingEnabled=factor===1;
    ctx.translate(w/2,h/2);ctx.scale(rx,ry);ctx.translate(-x,-y);ctx.drawImage(photo,0,0);
    if(!card.i)return;
    ctx.translate(.5,.5);
    function line(path,color,width){
      ctx.lineWidth=width/rx;ctx.strokeStyle=color;ctx.stroke(path)
    }
    if($('#sag').checked&&!$('#sag').disabled)line(rawLine(masks[0],parts[key].id),'#67f7ec',1.4);
    if($('#cor').checked&&!$('#cor').disabled)line(rawLine(masks[1],parts[key].id),'#ff83ae',1.45);
    if($('#cut').checked)line(meshLine(),'#fff3a6',1.6);
    if($('#delta').checked&&!$('#delta').disabled){
      ctx.setLineDash([5/rx,4/rx]);line(meshLine(!old),'#b39bff',1.75);ctx.setLineDash([])
    }
    if(point&&!clean){
      const pos=point.clone().applyMatrix4(card.inv);
      if(Math.abs(pos.z)*card.pitch[2]>card.thickness/2)ctx.setLineDash([3/rx,3/rx]);
      ctx.lineWidth=1.6/rx;ctx.strokeStyle='white';ctx.beginPath();ctx.arc(pos.x,pos.y,8/rx,0,Math.PI*2);ctx.stroke()
    }
  }
  let clean=false,restore=[true,false,false,false];
  const overlays=['cut','sag','cor','delta'].map(s=>$('#'+s));
  async function open(c,reset=true){
    const token=++ticket,keys=selectParts();
    const im=new Image();im.src='data:image/png;base64,'+c.img;
    const jobs=c.i?Promise.all(c.labels.map(async s=>new Uint8Array(await unpack(s)))):Promise.resolve([]);
    const [layers]=await Promise.all([jobs,im.decode(),...keys.map(model)]);
    if(token!==ticket)return;
    card=c;photo=im;masks=layers;
    if(!card.i&&look==='match')look='back';
    if(!where&&zoomAll){
      const extent=new THREE.Box3();
      for(const k of spine)extent.union(parts[k].g.boundingBox);
      where=extent.getCenter(vec());
    }
    if(!where)where=parts[key].center.clone();
    for(const [k,a] of Object.entries(parts))if(a.mesh){
      a.mesh.visible=keys.includes(k);
      if(a.mesh.visible)colorize(k);
    }
    menu.value=key;seq.value=c.s;spot.value=String(spotID);
    slider.max=chunks[c.s].length;slider.value=c.n;
    $('#count').textContent=c.n+' / '+slider.max;
    $('#prev').disabled=c.n===1;$('#next').disabled=+slider.max===c.n;
    $('#sag').disabled=$('#cor').disabled=!card.i||!parts[key].id;
    $('#delta').disabled=!card.i||key!=='sacrum';
    $('#cut').disabled=$('#clean').disabled=!card.i;
    describe();view(reset);image();legend();
    document.body.dataset.ready=c.s+'-'+c.n;
    document.body.dataset.part=key;
    status.hidden=true
  }
  function choose(k,home=false){
    key=k;point=null;where=home?sal.clone():null;focus=home;spotID=0;
    zoomAll=false;solo=!home;look='back';wide=loupe=false;old=false;readout='';
    return open(home?chunks.cross[homeSlice-1]:bestSlice(key))
  }
  const homeSlice=nearest(sal,chunks.cross).n;
  function selectSpot(i,requested){
    if(!i)return choose(key,key==='sacrum');
    const r=markers[i-1];key=r.key;point=vec(...r.at);where=point.clone();spotID=i;
    focus=true;solo=true;zoomAll=wide=old=false;look='match';readout='';
    const s=requested||(r.kind==='sagittal'?'source':'cross');
    loupe=false;
    overlays.forEach((el,j)=>el.checked=j<3);
    clean=false;$('#clean').textContent='RM limpia';
    return open(nearest(point,chunks[s]))
  }
  spot.add(new Option('Puntos de revisión · '+markers.length,'0'));
  for(const r of markers)spot.add(new Option(r.index+' · '+parts[r.key].title+' · '+kind[r.kind],r.index));
  spot.onchange=()=>selectSpot(+spot.value);
  $('#nextSpot').onclick=()=>selectSpot(spotID%markers.length+1);
  for(const [k,a] of Object.entries(parts)){
    const row=$('#rows').insertRow(),r=a.record;
    row.insertCell().append(btn(a.title,()=>{choose(k);window.scrollTo(0,0)}));
    for(const t of [pct(r.coverage[0]),pct(r.coverage[2]+r.coverage[3]),pct(r.edges[2]+r.edges[3]),a.id?pct(r.difference):'—',pct(r.proposal),!a.id?'—':r.pose_warning?'Revisar':'Sin alerta'])row.insertCell().textContent=t;
  }
  menu.onchange=()=>choose(menu.value);
  $('#reset').onclick=()=>{
    mode.value='review';clean=false;$('#clean').textContent='RM limpia';
    overlays.forEach((x,i)=>x.checked=i===0);choose('sacrum',true)
  };
  $('#alone').onclick=()=>{solo=!solo;if(zoomAll)where=null;zoomAll=false;open(card)};
  $('#all').onclick=()=>{
    if(!spine.includes(key))key='sacrum';
    point=null;spotID=0;readout='';where=null;zoomAll=true;focus=solo=loupe=false;look='oblique';
    open(card.i?card:bestSlice(key))
  };
  $('#old').onclick=()=>{old=!old;readout='';open(card,false)};
  mode.onchange=()=>open(card,false);
  $('#wide').onclick=()=>{wide=!wide;loupe=false;describe();image()};
  $('#loupe').onclick=()=>{loupe=!loupe;wide=false;describe();image()};
  $('#clean').onclick=()=>{
    if(clean)overlays.forEach((x,j)=>x.checked=restore[j]);
    else{restore=overlays.map(x=>x.checked);overlays.forEach(x=>x.checked=false)}
    clean=!clean;$('#clean').textContent=clean?'Restaurar':'RM limpia';describe();image()
  };
  for(const x of overlays)x.onchange=()=>{clean=false;$('#clean').textContent='RM limpia';describe();image()};
  seq.onchange=()=>open(nearest(point||where,chunks[seq.value])||chunks[seq.value][0]);
  slider.oninput=()=>open(chunks[card.s][Number(slider.value)-1]);
  $('#prev').onclick=()=>{slider.stepDown();slider.oninput()};
  $('#next').onclick=()=>{slider.stepUp();slider.oninput()};
  for(const id of ['back','oblique','match'])$('#'+id).onclick=()=>{look=id;view()};
  $('#center').onclick=()=>choose(key,key==='sacrum');
  $('#locate').onclick=()=>open(nearest(point||where,chunks[card.s]));
  $('#other').onclick=()=>open(nearest(point||where,chunks[card.s==='source'?'cross':'source']));
  mr.onclick=e=>{
    if(!card.i||!tex)return;
    const [x,y]=tex(e.offsetX,e.offsetY);
    if(x<0||x>=photo.width||y<0||y>=photo.height)return;
    point=vec(x,y,0).applyMatrix4(card.M);where=point.clone();spotID=0;spot.value='0';readout='Punto de la imagen localizado en 3D.';
    describe();view();image()
  };
  let down;
  canvas.addEventListener('pointerdown',e=>down=[e.clientX,e.clientY]);
  canvas.addEventListener('click',e=>{
    if(!down||Math.hypot(e.clientX-down[0],e.clientY-down[1])>4||!card.i)return;
    const ray=new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2(2*e.offsetX/canvas.clientWidth-1,1-2*e.offsetY/canvas.clientHeight),camera);
    const hit=ray.intersectObjects(Object.values(parts).map(a=>a.mesh).filter(o=>o?.visible),false)[0];
    if(!hit)return;
    key=hit.object.name;
    const a=parts[key],at=7*a.order[hit.faceIndex],data=a.flags;
    readout=old?'Consulta GOLD 06 para revisar el mapa local.':'Cara seleccionada · Cobertura '+bitText(data[at])+' · Borde de señal '+bitText(data[at+2])+' · '+palette[data[at+6]][0]+'.';
    spotID=0;point=hit.point.clone();where=point.clone();focus=true;zoomAll=false;solo=true;
    open(nearest(point,cards));
  });
  async function route(){
    const args=new URLSearchParams(location.hash.slice(1)),id=Number(args.get('point'));
    clean=false;$('#clean').textContent='RM limpia';mode.value='review';
    overlays.forEach((el,j)=>el.checked=j===0);
    if(Number.isInteger(id)&&id>0&&id<=markers.length){
      const target=args.get('series');
      return selectSpot(id,['source','cross'].includes(target)?target:null);
    }
    $('#delta').checked=args.has('compare');
    await choose('sacrum',true);
    if(args.has('compare')){look='match';loupe=true;describe();view();image()}
  }
  await route();
  window.addEventListener('hashchange',route);
  new ResizeObserver(()=>view(false)).observe(canvas);
  new ResizeObserver(image).observe(mr);
}
start().catch(e=>{console.error(e);status.hidden=false;status.textContent='Se necesita WebGL 2 y descompresión local. Comprueba que el archivo está completo.'});
