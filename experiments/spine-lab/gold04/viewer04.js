  const {ref,cards,before,signals,last,bones,discs,posterior}=JSON.parse($('#payload').textContent);
  $('#payload').remove();
  const vec=(...v)=>new THREE.Vector3(...v),scene=new THREE.Scene(),canvas=$('#scene');
  const renderer=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,2));
  const cam=new THREE.OrthographicCamera(-1,1,1,-1,.1,2400);
  cam.up.set(0,0,1);
  const controls=new OrbitControls(cam,canvas),lights=new THREE.Group();
  controls.minZoom=.28;controls.maxZoom=16;
  scene.add(lights,new THREE.HemisphereLight(0xe6f2ff,0xb8a67e,1.55));
  for(const [x,y,z,n] of [[-4,6,6,2.4],[5,2,2,1],[2,-4,-4,2.3]]){
    const l=new THREE.DirectionalLight(0xfff6ed,n);l.position.set(x,y,z);lights.add(l);
  }
  const draw=()=>{lights.quaternion.copy(cam.quaternion);renderer.render(scene,cam)};
  controls.addEventListener('change',draw);
  const parts={},centres={},bounds=new THREE.Box3();
  for(const [key,a] of Object.entries(ref)){
    const b=await unpack(a.buf),g=new THREE.BufferGeometry();
    delete a.buf;
    g.setAttribute('position',new THREE.BufferAttribute(new Float32Array(b,0,a.n*3),3));
    g.setIndex(new THREE.BufferAttribute(new Uint32Array(b,a.n*12,a.f*3),1));
    g.computeVertexNormals();g.computeBoundingBox();
    centres[key]=g.boundingBox.getCenter(vec());
    if(bones.includes(key))bounds.union(g.boundingBox);
    const old=before.includes(key)||key==='earlier',cue=signals.includes(key);
    const color=posterior&&key==='earlier'?0xefd7b4:old?0xff6e88:cue?0xffb541:bones.includes(key)?0xefd7b4:discs.includes(key)?0x45bda9:key==='spinal_canal'?0x65bfe9:0xffc974;
    const mat=new THREE.MeshStandardMaterial({color,roughness:.58,transparent:true,depthWrite:false,wireframe:!posterior&&key==='earlier'});
    if(a.limit||a.proposal){
      const c=new THREE.Color(color),d=new THREE.Color(0x73879c);
      const t=new Float32Array(a.n*3);
      for(let n=0;n<a.n;n++)c.toArray(t,n*3);
      if(a.proposal){
        const ochre=new THREE.Color(0xe5a257);
        for(const n of a.proposal)ochre.toArray(t,n*3)
      }
      for(const n of a.limit||[])d.toArray(t,n*3);
      g.setAttribute('color',new THREE.BufferAttribute(t,3));mat.color.setHex(0xffffff);mat.vertexColors=true;
    }
    if(cue)mat.emissive.setHex(0x703107);
    const m=new THREE.Mesh(g,mat);
    m.renderOrder=cue?6:old?4:bones.includes(key)?1:2;
    parts[key]=m;scene.add(m);
  }
  const marker=new THREE.Mesh(new THREE.SphereGeometry(.9,18,14),new THREE.MeshBasicMaterial({color:0xffffff,transparent:true,depthTest:false}));
  marker.renderOrder=10;scene.add(marker);
  const mr=$('#mr'),ctx=mr.getContext('2d'),series=$('#seq'),slider=$('#slice');
  const names={source:'T2 sagital',t1:'T1 sagital',stir:'STIR sagital',cross:'T2 coronal'};
  for(let i=1;i<=5;i++){
    names['ax'+i]='T2 axial · L'+i;names['fit'+i]='T1 axial · L'+i;
  }
  const stacks={};
  for(const [k,name] of Object.entries(names)){
    stacks[k]=cards.filter(c=>c.stack===k).sort((u,v)=>u.s-v.s);
    if(stacks[k].length)series.add(new Option(name+(stacks[k][0].i?'':' · sin registro'),k))
  }
  const colors={Bone:'#dfa4ff',Disc:'#66efbf',Cord:'#ffcc85',Space:'#66dbff',Prior:'#ff8191',Signal:'#ffbd50',Guides:'#ff8191',Marks:'#f5fa92',Limit:'#829bb7'};
  const presets=[
    ['Columna','source',9,0],['Borde L5–S1','source',8,5],['Ventana L5','ax5',6,5],
    ['Ventana L4','ax4',3,4],['Ventana L3','ax3',5,3],['Canal','ax3',3,3],['Transición superior','cross',11,1]
  ];
  if(posterior)presets.push(['Sacro','cross',posterior.slice,5]);
  const toggle=(k,on)=>$('#'+k).setAttribute('aria-pressed',String(!!on));
  let level=5,preset=1,old=false,ink=true,wide=false,look='side',phot,card,pin,texMap,request=0;
  let sacral=false;
  function mid(){return sacral?vec(...posterior.focus):level?centres[discs[level]].clone():bounds.getCenter(vec())}
  function point(){return pin?.clone()||mid()}
  const matrix=()=>new THREE.Matrix4().set(...card.matrix.flat());
  const linked=()=>look==='match'&&card.i&&!wide;
  const span=()=>level?(card.axis==='axial'?85:60):Math.max(245,bounds.getSize(vec()).z+14);
  function view(reset=true){
    const aspect=canvas.clientWidth/canvas.clientHeight;
    const h=linked()?span()/Math.min(1,aspect):level?Math.max(84,110/aspect):Math.max(span(),132/aspect);
    cam.top=h/2;cam.bottom=-h/2;cam.right=h*aspect/2;cam.left=-cam.right;
    renderer.setSize(canvas.clientWidth,canvas.clientHeight,false);
    if(reset){
      const axis=look==='back'?vec(0,1,0):vec(1,-.47,.12);
      cam.up.set(0,0,1);
      if(look==='match'&&card.i){
        const x=vec().setFromMatrixColumn(matrix(),0).normalize(),y=vec().setFromMatrixColumn(matrix(),1).normalize();
        axis.crossVectors(y,x);cam.up.copy(y).negate();
      }
      controls.target.copy(point());cam.position.copy(controls.target).addScaledVector(axis.normalize(),560);
      cam.zoom=1;cam.lookAt(controls.target);controls.update()
    }
    cam.updateProjectionMatrix();draw()
  }
  const check=k=>$('#'+k).checked;
  const zone=$('#zone');
  for(const [i,k] of signals.entries())zone.add(new Option(String(i+1).padStart(2,'0')+' · L'+k.split('_')[1],k));
  function display(){
    $('#choice').hidden=!check('signal')||!card.i;
    $('#archive').hidden=!old;
    const priorGuides=old&&check('legacy');
    if(check('signal')&&!card.i)zone.selectedIndex=-1;
    for(const [k,o] of Object.entries(parts)){
      const i=bones.indexOf(k),j=discs.indexOf(k);
      let a=0;
      if(posterior&&(k==='sacrum'||k==='earlier')){
        a=((k==='earlier')===old&&(!level||level===5))?Number($('#alpha').value)/100:0;
      }else if(i>=0)a=(!level||i===level||i===level+1)?Number($('#alpha').value)/100:0;
      else if(j>=0)a=check('discs')&&(!level||Math.abs(level-j)<=1)?.91:0;
      else if(signals.includes(k))a=check('signal')&&!!card.i&&zone.value===k?1:0;
      else if(before.includes(k))a=priorGuides&&(!level||k.startsWith('L'+level+'_')||k.startsWith('tail'))?.67:0;
      else if(k==='earlier')a=old&&(!level||level===5)&&check('discs')?.16:0;
      else if(k==='spinal_canal')a=check('space')?.17:0;
      else if(k==='spinal_cord')a=check('space')&&(!level||level===1)?.92:0;
      o.visible=a>0;o.material.opacity=a;o.material.depthWrite=a===1;
    }
    marker.visible=!!pin&&!!card.i;
    if(marker.visible)marker.position.copy(pin);
    for(const id of ['side','back','match'])toggle(id,id===look);
    if(posterior)$('#old').textContent=old?'Volver a GOLD 05':'Comparar con GOLD 04';
    toggle('old',old);toggle('wide',wide);toggle('ink',ink&&card.i);
    for(const [i,b] of [...$('#jump').children].entries())b.setAttribute('aria-pressed',String(preset===i));
    $('#title').textContent=!card.i?'Vista general sin registro':sacral?'Sacro · '+(old?'GOLD 04':'GOLD 05'):level?'Vista local · L'+level:'Columna';
    $('#match').disabled=$('#ink').disabled=!card.i;
    $('#caption').textContent=!card.i?'Registro descartado. Esta imagen se conserva como contexto. No se proyecta sobre el modelo.':
      (ink?'Intersecciones en el plano adquirido. ':'RM sin contornos. ')+(priorGuides?'Guías rosas de GOLD 03 sin respaldo suficiente para identificar raíces. ':posterior&&old?'GOLD 04 en 3D. El rosa discontinuo muestra el sacro previo sobre la RM. ':old?'El rosa compara el contorno previo de L5–S1. ':'')+
      (check('signal')&&zone.value?'3D muestra una región sin identificar. ':'')+
      (ink&&check('marks')&&card.groups.Marks?'Amarillo continuo para contraste repetido y discontinuo para contraste en un corte. ':'')+
      (ink&&check('signal')?(card.groups.Signal?'Ámbar indica contraste local de identidad incierta.':'Este plano no corta regiones de señal seleccionadas.'):'');
    draw()
  }
  function paint(){
    if(!phot||!card)return;
    const w=mr.clientWidth,h=mr.clientHeight,d=Math.min(devicePixelRatio,2);
    mr.width=w*d;mr.height=h*d;ctx.setTransform(d,0,0,d,0,0);
    const sx=vec().setFromMatrixColumn(matrix(),0).length(),sy=vec().setFromMatrixColumn(matrix(),1).length();
    const entire=wide||!card.i;
    const r=entire?Math.min(w/(phot.width*sx),h/(phot.height*sy)):Math.min(w,h)/span();
    const centre=point().applyMatrix4(matrix().invert());
    function clip(n,t,size){return Math.min(Math.max(n,Math.min(t,size/2)),Math.max(size/2,size-t))}
    const x=entire?phot.width/2:clip(centre.x+.5,w/(2*sx*r),phot.width);
    const y=entire?phot.height/2:clip(centre.y+.5,h/(2*sy*r),phot.height);
    const rx=r*sx,ry=r*sy;
    texMap=(u,v)=>[(u-w/2)/rx+x-.5,(v-h/2)/ry+y-.5];
    ctx.translate(w/2,h/2);ctx.scale(rx,ry);ctx.translate(-x,-y);ctx.drawImage(phot,0,0);
    if(!ink||!card.i)return;
    ctx.translate(.5,.5);
    for(const [key,parts] of Object.entries(card.groups)){
      if((key==='Space'||key==='Cord')&&!check('space')||key==='Signal'&&!check('signal')||key==='Marks'&&!check('marks')||
        (key==='Prior'||key==='Guides')&&!old||key==='Guides'&&!check('legacy')||(key==='Disc'||(!posterior&&key==='Prior'))&&!check('discs')||posterior&&key==='Prior'&&$('#alpha').value==='0'||key==='Bone'&&$('#alpha').value==='0')continue;
      ctx.strokeStyle=colors[key];
      ctx.lineWidth=(key==='Bone'?1:1.85)/rx;
      ctx.setLineDash(key==='Prior'?[4/rx,3/rx]:[]);
      for(const [name,lines] of Object.entries(parts))for(const l of lines){
        if(key==='Marks')ctx.setLineDash(name==='local'?[2/rx,1.8/rx]:[]);
        if(key==='Limit'){
          if(name==='spinal_cord'||name==='spinal_canal'){if(!check('space'))continue}
          else if($('#alpha').value==='0')continue;
          ctx.lineWidth=2.7/rx;
        }
        ctx.beginPath();for(let i=0;i<l.length;i+=2)ctx.lineTo(l[i],l[i+1]);
        if(key!=='Limit')ctx.closePath();
        if(key==='Marks'){
          ctx.save();ctx.setLineDash([]);ctx.strokeStyle='rgba(11,17,24,.8)';ctx.lineWidth=3.5/rx;ctx.stroke();ctx.restore();
        }
        ctx.stroke();
      }
    }
    if(pin){
      const q=pin.clone().applyMatrix4(matrix().invert());
      ctx.setLineDash([]);ctx.strokeStyle='#fff';ctx.lineWidth=1.4/rx;
      ctx.beginPath();ctx.arc(q.x,q.y,7/rx,0,2*Math.PI);ctx.stroke()
    }
  }
  function caption(){
    $('#companion').hidden=!card.i;
    if(!card.i)return;
    const active=$('#cm').value==='0'&&$('#cs').value!=='0';
    const g=card.groups,mark=Number($('#ck').value),layers=[];
    if(active){
      if(g.Disc)layers.push('verde agua = disco estimado');
      if(g.Bone&&!(posterior&&$('#cs').value==='2'))layers.push('lila = hueso estimado');
      if(g.Space)layers.push('azul = espacio central aproximado');
      if(g.Cord)layers.push('salmón = médula parcial');
      if(g.Limit)layers.push('gris azulado = límite de cobertura');
      if(g.Prior&&$('#cs').value==='2')layers.push(posterior?'rosa = sacro de GOLD 04':'rosa = borde de GOLD 03');
      if(g.Signal&&$('#cg').value==='1')layers.push('ámbar = señal sin identificar');
      if(g.Marks?.repeat&&mark)layers.push('cian = contraste repetido');
      if(g.Marks?.local&&mark===2)layers.push('turquesa claro = contraste local');
    }
    $('#renderCaption').textContent=(posterior?'GOLD 05 · ':'GOLD 04 · ')+$('#stamp').textContent+' · '+(layers.length?layers.join(' · '):'RM limpia')+'. Cobertura parcial. Los trazos y las manchas no identifican raíces ni demuestran contacto.';
  }
  for(const id of ['cm','cs','ck','cg'])$('#'+id).onchange=caption;
  async function open(k,n){
    const token=++request,c=stacks[k][n-1],img=new Image();
    img.src='data:image/png;base64,'+c.pic;await img.decode();if(token!==request)return;
    card=c;phot=img;pin=null;
    const choices=Object.keys(c.groups.Signal||{});
    const atLevel=signals.filter(k=>!level||Number(k.split('_')[1])===level);
    zone.value=choices.find(k=>atLevel.includes(k))||atLevel[0]||choices[0]||'';
    if(!c.i){level=0;look='side';sacral=false}
    series.value=k;slider.max=stacks[k].length;slider.value=n;
    $('#count').textContent=n+' / '+slider.max;
    $('#id').textContent=c.i?'MR '+String(c.i).padStart(3,'0'):'Sin registro';
    $('#stamp').textContent=names[c.stack]+'  ·  '+c.stack+' / '+c.s+'  ·  '+$('#id').textContent;
    $('#prev').disabled=n===1;$('#next').disabled=n===stacks[k].length;
    caption();display();view();paint();document.body.dataset.ready=k+'-'+n;
  }
  function jump(i){
    const [,k,s,l]=presets[i];
    level=l;preset=i;wide=false;look=l?'match':'side';ink=true;
    $('#signal').checked=[2,3,4].includes(i);$('#space').checked=i>=5;$('#marks').checked=i===5;
    $('#alpha').value=[2,3,4,5].includes(i)?30:70;
    sacral=!!posterior&&i===presets.length-1;
    if(sacral){look='back';$('#alpha').value=100;$('#space').checked=false}
    return open(k,s)
  }
  for(const [i,r] of presets.entries()){
    const b=document.createElement('button');b.textContent=r[0];b.onclick=()=>jump(i);$('#jump').append(b)
  }
  zone.onchange=async()=>{
    const k=zone.value;
    if(!k)return;
    const n=Number(k.split('_')[1]);
    const matches=cards.filter(c=>c.i&&c.groups.Signal?.[k]);
    const c=matches.find(c=>c.stack===card.stack&&c.s===card.s)||matches.find(c=>c.stack===card.stack)||matches.find(c=>c.stack==='ax'+n)||matches[0];
    if(!c)return;
    sacral=false;level=n;preset=-1;ink=true;wide=false;look='match';
    await open(c.stack,c.s);
    if(c!==card)return;
    zone.value=k;
    const q=centres[k].clone().applyMatrix4(matrix().invert());q.z=0;
    pin=q.applyMatrix4(matrix());display();view();paint()
  };
  $('#old').onclick=()=>{old=!old;$('#legacy').checked=false;display();paint()};
  $('#ink').onclick=()=>{ink=!ink;display();paint()};
  $('#wide').onclick=()=>{wide=!wide;display();view();paint()};
  for(const id of ['alpha','marks','space','signal','discs','legacy'])$('#'+id).oninput=()=>{display();paint()};
  for(const id of ['side','back','match','home'])$('#'+id).onclick=()=>{look=id==='home'?'side':id;if(id==='home')pin=null;display();view();paint()};
  controls.addEventListener('start',()=>{look='free';for(const id of ['match','side','back'])toggle(id,false)});
  mr.onclick=e=>{
    if(!card.i)return;
    const [x,y]=texMap(e.offsetX,e.offsetY);
    if(x<0||y<0||x>=phot.width||y>=phot.height)return;
    pin=vec(x,y,0).applyMatrix4(matrix());display();view();paint()
  };
  series.onchange=()=>{preset=-1;const k=series.value;if(/^(ax|fit)/.test(k)){level=Number(k.at(-1));sacral=false}
    open(k,Math.min(stacks[k].length,card.axis===stacks[k][0].axis?card.s:Math.ceil(stacks[k].length/2)))};
  slider.oninput=()=>{preset=-1;open(series.value,Number(slider.value))};
  $('#prev').onclick=()=>{slider.stepDown();slider.oninput()};$('#next').onclick=()=>{slider.stepUp();slider.oninput()};
  await jump(posterior?presets.length-1:1);
  new ResizeObserver(()=>view(false)).observe(canvas);new ResizeObserver(paint).observe(mr);
  status.hidden=true;
}
start().catch(e=>{console.error(e);status.textContent='Se necesita WebGL 2 y descompresión local para abrir el visor.'});
