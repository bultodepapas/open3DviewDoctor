  const {synthetic,parts,paths,colours}=JSON.parse($('#payload').textContent);
  $('#payload').remove();
  const copy={
    full:['Original','Original'],detail:['Zoom','Ampliar'],prediction:['Predicted','Predicción'],residual:['Error','Error'],
    fullHint:['Paired crops at the two marked crossings.','Recortes de los dos cruces marcados.'],
    detailHint:['Enlarged original pixels around each crossing.','Píxeles originales ampliados alrededor de cada cruce.'],
    predictionHint:['Predicted brightness inside the disk. Each pixel was hidden during its fit.','Brillo previsto dentro del círculo. Cada píxel se ocultó al calcular su predicción.'],
    residualHint:['Brighter pixels show larger absolute errors, magnified four times. The black area outside the disk was excluded.',
       'Más brillo indica mayor error absoluto, ampliado cuatro veces. Se excluyó la zona negra fuera del círculo.'],
    unavailable:['No stable fit','Sin ajuste estable'],
    compatible:['The projected shape fits','La forma proyectada se ajusta'],
    compatibleText:['The proposed angle and slice thickness can explain both patterns. Overlapping signals may still look alike.',
      'El ángulo propuesto y el espesor de corte pueden explicar ambos patrones. Las señales superpuestas pueden parecerse.'],
    widening:['Unexpected directional pattern','Patrón direccional inesperado'],
    wideningText:['The angle and slice thickness leave an unexplained shape in the residuals.','Queda una forma en los errores que el ángulo y el espesor de corte no explican.'],
    mismatch:['The two fits disagree','Los dos ajustes difieren'],
    mismatchText:['The two crops favour different positions relative to the proposed path.','Los recortes favorecen posiciones diferentes respecto al trayecto propuesto.'],
    uncertain:['Shape still uncertain','La forma sigue siendo incierta'],
    uncertainText:['The test cannot separate a single projected signal from possible overlap.','El modelo no logra separar una señal proyectada de una posible superposición.'],
    persistent:['Adjacent pairs cast doubt','Los pares vecinos generan dudas'],
    persistentText:['The local fit passes alone but fails when checked with the previous and next pairs.','El ajuste local pasa por sí solo y falla al comprobarlo con los pares anterior y siguiente.'],
    unresolvedText:['The patches or the proposed direction give too little support for this fit.','Los recortes o la dirección propuesta no bastan para respaldar este ajuste.'],
    comparison:['Compare pixels','Comparar píxeles'],previousTest:['Earlier shape check','Prueba de forma anterior'],
    assembly:['View','Vista'],cord:['Partial spinal cord','Médula espinal parcial'],
    cordMode:['Spine and cord','Columna y médula'],softMode:['Spine and soft tissue','Columna y tejidos blandos'],
    compact:['Both patches look compact','Ambas muestras parecen compactas'],
    compactNote:['A compact shape predicts the hidden pixels best in both crops. Overlapping signals can look the same.',
      'Una forma compacta predice mejor los píxeles ocultos en ambos recortes. Señales superpuestas pueden verse iguales.'],
    unresolved:['No clear match','Sin coincidencia clara'],
    unresolvedNote:['A weak signal, an oblique view or two similar fits can leave the shape unresolved.',
      'Una señal débil, una vista oblicua o dos ajustes similares pueden impedir distinguir la forma.'],
    competing:['Another shape fits better','Otra forma se ajusta mejor'],
    competingNote:['In at least one crop a stripe, an edge or two nearby spots predict the hidden pixels better.',
      'En al menos un recorte, una franja, un borde o dos puntos cercanos predicen mejor los píxeles ocultos.'],
    incomplete:['Limited coverage','Cobertura limitada'],
    incompleteNote:['There are too few pixels around a crossing to compare shapes.','Faltan píxeles alrededor de un cruce para comparar formas.'],
    title:['Nerve exit paths','Trayectos de salida nerviosa'],
    demo:['Synthetic nerve paths','Trayectos nerviosos sintéticos'],
    notice:['Tier D illustration for research only. Local contrast cannot establish nerve identity, diameter or continuity.',
            'Ilustración de nivel D solo para investigación. El contraste local no confirma identidad, diámetro ni continuidad de un nervio.'],
    synthetic:['Synthetic shapes only. The two samples come from separate planes of one simulated volume. No patient images.',
               'Solo formas sintéticas. Las dos muestras provienen de planos distintos de un volumen simulado. Sin imágenes de pacientes.'],
    guide:['Path','Trayecto'], paths:['Proposed paths','Trayectos propuestos'],points:['Matched points','Puntos emparejados'],
    model:['3D model. Rotate with the arrow keys and zoom with plus or minus.','Modelo 3D. Gira con las flechas y acerca o aleja con más o menos.'],
    signal:['Single tube','Un tubo'],merged:['Merged signals','Señales superpuestas'],blurred_pair:['Blurred pair','Par borroso'],
    isolate:['Isolate','Aislar'],restore:['Show layers','Ver capas'],focus:['Fit path','Centrar trayecto'],reset:['Reset view','Vista inicial'],
    layers:['Surrounding tissue','Tejidos cercanos'],opacity:['Opacity','Opacidad'],bone:['Bones','Huesos'],disc:['Discs','Discos'],
    muscle:['Muscle','Músculo'],organ:['Organs','Órganos'],tendon:['Tendon','Tendón'],sheet:['Connective sheet','Lámina de tejido'],vessel:['Vessels','Vasos'],
    samples:['Paired samples','Muestras emparejadas'],marks:['Mark crossings on images','Marcar cruces en las imágenes'],
    pair:['Sample pair','Par de muestras'],prev:['Previous pair','Par anterior'],next:['Next pair','Par siguiente'],plane:['Plane','Plano'],slice:['Slice','Corte'],
    prior:['Starting path retained','Se conservó el trayecto inicial'],refined:['Revised path','Trayecto ajustado'],
    proposed:['Proposal follows the signal','La propuesta sigue la señal'],
    broad_profile:['Starting path retained','Se conservó el trayecto inicial'],
    direction_conflict:['Starting path retained','Se conservó el trayecto inicial'],
    proposedNote:['The signal stays narrow and its shift agrees with the proposed move. These surrounding shapes are separate examples of interpolated tissue.',
                  'La señal sigue estrecha y su dirección coincide con el ajuste. Las formas cercanas son ejemplos independientes de tejido interpolado.'],
    broad_profileNote:['The dark region widens along one axis. Two signals can blend into a single trough, so the solver leaves the path unchanged.',
                       'La zona oscura se ensancha en un eje. Dos señales pueden parecer una sola, así que el modelo conserva el trayecto.'],
    direction_conflictNote:['The proposed move disagrees with the signal’s shift relative to both ends. The model leaves the path unchanged.',
                            'El ajuste no coincide con el desplazamiento de la señal respecto a ambos extremos. El modelo conserva el trayecto.'],
    localNote:['Each mark is a crossing on an acquired image. The two crossings are nearby. They cannot establish what lies between them.',
               'Cada marca indica un cruce en una imagen adquirida. Los dos cruces son cercanos. Se desconoce qué hay entre ellos.'],
    empty:['No path passed both the paired contrast and geometry checks. You can still inspect the surrounding surfaces.',
           'Ningún trayecto superó las pruebas de contraste y geometría. Puedes explorar las superficies cercanas.'],
    amber:['Illustrative path','Trayecto ilustrativo'],sites:['Contrast samples shown through surfaces','Muestras de contraste visibles a través de las superficies'],
    help:['Drag to rotate. Pinch or scroll to zoom. Use the arrow keys to rotate the focused model.',
          'Arrastra para girar. Pellizca o usa la rueda para acercar. Usa las flechas con el modelo enfocado.'],
    truth:['Show known target','Ver trayectoria real simulada'],
    research:['Research use only','Solo para investigación']
  };
  const keys=Object.keys(paths), canvas=$('#model'), vec=(...p)=>new THREE.Vector3(...p);
  const combined=Object.values(parts).some(p=>p.group==='cord');
  let es=false, isolated=false, sites=combined, selected=keys[0], index=0;
  const t=key=>copy[key][Number(es)];
  const scene=new THREE.Scene(), rig=new THREE.Group(), camera=new THREE.OrthographicCamera(-1,1,1,-1,.01,4000);
  const renderer=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,2));
  camera.up.set(0,0,1);
  const controls=new OrbitControls(camera,canvas);
  controls.minZoom=.25; controls.maxZoom=24;
  scene.add(rig,new THREE.HemisphereLight(0xe5f1ff,0xd4c7b9,1.5));
  for(const [x,y,z,s] of [[-3,5,4,2.5],[3,-1,2,1],[-2,3,-4,1.35]]){
    const light=new THREE.DirectionalLight(0xfff6ea,s);
    light.position.set(x,y,z);rig.add(light);
  }
  const meshes=new Map(), layers=new Map(), bounds=new THREE.Box3();
  for(const [key,item] of Object.entries(parts)){
    const {n,group}=item, buf=await unpack(item.buf), geo=new THREE.BufferGeometry();
    delete item.buf;
    geo.setAttribute('position',new THREE.BufferAttribute(new Float32Array(buf,0,n*3),3));
    geo.setIndex(new THREE.BufferAttribute(new Uint32Array(buf,n*12),1));
    geo.computeVertexNormals();geo.computeBoundingBox();
    bounds.union(geo.boundingBox);
    const material=new THREE.MeshStandardMaterial({color:colours[group],roughness:.68,transparent:true,depthWrite:false});
    const mesh=new THREE.Mesh(geo,material);
    meshes.set(key,mesh);scene.add(mesh);
    if(group==='guide'||layers.has(group))continue;
    const label=document.createElement('label'),input=document.createElement('input'),name=document.createElement('span');
    input.type='checkbox';input.checked=true;input.style.accentColor=colours[group];input.onchange=display;
    name.dataset.copy=group;label.append(input,name);$('#layers').append(label);layers.set(group,input);
  }
  // These assemblies have separate contact checks. Never composite them.
  $('#configuration').hidden=!combined;
  $('#assembly').onchange=()=>{isolated=false;display();fit(false)};
  function permitted(group){
    if(!combined||group==='bone'||group==='disc')return true;
    return (group==='cord')===($('#assembly').value==='cord');
  }
  // Screen-space marks stay legible at every zoom. The selected pair has two
  // distinct outlines even if both projected locations coincide.
  const targets=new Map();
  if(synthetic)for(const key of keys){
    const geo=new THREE.BufferGeometry().setFromPoints(paths[key].truth.map(p=>vec(...p)));
    const line=new THREE.Line(geo,new THREE.LineDashedMaterial({
      color:0x95ffb7,transparent:true,depthTest:false,depthWrite:false,dashSize:.6,gapSize:.24
    }));
    line.computeLineDistances();line.renderOrder=8;scene.add(line);targets.set(key,line);
  }
  const marks=[];
  for(let kind=0;kind<2;kind++){
    const stamp=document.createElement('canvas');stamp.width=stamp.height=96;
    const ctx=stamp.getContext('2d');
    if(kind)ctx.rect(18,18,60,60);else ctx.arc(48,48,32,0,Math.PI*2);
    ctx.strokeStyle='#091525';ctx.lineWidth=17;ctx.stroke();
    ctx.strokeStyle=kind?'#f3f7ff':'#91f4ee';ctx.lineWidth=9;ctx.stroke();
    const texture=new THREE.CanvasTexture(stamp);texture.colorSpace=THREE.SRGBColorSpace;
    const material=new THREE.SpriteMaterial({map:texture,transparent:true,depthTest:false,depthWrite:false});
    for(const key of keys)paths[key].pairs.forEach((pair,i)=>{
      const spot=new THREE.Sprite(material);
      spot.position.set(...pair[kind].xyz);spot.renderOrder=10+kind;scene.add(spot);
      marks.push({spot,key,i,kind});
    });
  }
  function draw(){
    const unit=(camera.top-camera.bottom)/(Math.max(1,canvas.clientHeight)*camera.zoom);
    for(const {spot,i,kind} of marks)if(spot.visible)spot.scale.setScalar(unit*(i===index?(kind?20:30):10));
    rig.quaternion.copy(camera.quaternion);renderer.render(scene,camera);
  }
  let frame=bounds, width, height;
  function resize(){
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if(!w||!h)return;
    const aspect=w/h, bottom=Math.min(80,h*.24)/h;
    const span=Math.max(height/(1-bottom),width/aspect,1)*1.14;
    camera.top=span*(1-bottom)/2;camera.right=span*aspect/2;
    camera.bottom=camera.top-span;camera.left=-camera.right;
    renderer.setSize(w,h,false);camera.updateProjectionMatrix();draw();
  }
  function fit(close){
    frame=close&&selected?meshes.get(selected).geometry.boundingBox:bounds;
    controls.target.copy(frame.getCenter(vec()));
    camera.position.copy(controls.target).addScaledVector(vec(.32,1,.26).normalize(),650);
    camera.zoom=1;camera.lookAt(controls.target);controls.update();
    // Use the actual projected extent. A deep tissue can make an axis-aligned
    // patient bounding box much wider than anything visible from this angle.
    const across=vec(1,0,0).applyQuaternion(camera.quaternion);
    const up=vec(0,1,0).applyQuaternion(camera.quaternion);
    const v=vec(), plane=new THREE.Box2(), q=new THREE.Vector2();
    for(const [key,obj] of meshes){
      if(frame!==bounds&&key!==selected)continue;
      if(parts[key].group!=='guide'&&!permitted(parts[key].group))continue;
      const pos=obj.geometry.attributes.position;
      for(let i=0;i<pos.count;i++){
        v.fromBufferAttribute(pos,i).sub(controls.target);
        plane.expandByPoint(q.set(v.dot(across),v.dot(up)));
      }
    }
    plane.getCenter(q);
    const shift=across.multiplyScalar(q.x).addScaledVector(up,q.y);
    controls.target.add(shift);camera.position.add(shift);
    plane.getSize(q);width=q.x;height=q.y;resize();
  }
  controls.addEventListener('change',draw);
  canvas.onkeydown=e=>{
    const steps={ArrowUp:[0,-.1],ArrowDown:[0,.1],ArrowLeft:[-.1,0],ArrowRight:[.1,0]};
    if(steps[e.key]){
      const [h,v]=steps[e.key],arm=camera.position.clone().sub(controls.target);
      arm.applyAxisAngle(camera.up,h).applyAxisAngle(vec(1,0,0).applyQuaternion(camera.quaternion),v);
      camera.position.copy(controls.target).add(arm);
    }else if(['+','=','-'].includes(e.key)){
      camera.zoom=Math.min(24,Math.max(.25,camera.zoom*(e.key==='-'?1/1.2:1.2)));
      camera.updateProjectionMatrix();
    }else return;
    e.preventDefault();controls.update();draw();
  };
  function display(){
    for(const [key,obj] of meshes){
      const group=parts[key].group,guide=group==='guide',current=selected===key;
      obj.visible=guide?!sites&&(!isolated||current):!isolated&&permitted(group)&&layers.get(group).checked&&$('#opacity').value>0;
      obj.material.opacity=guide?(current?1:.38):Math.min(1,$('#opacity').value*(group==='cord'?1.9:1)/100);
      obj.material.emissive.setHex(guide&&current?0x683100:0);
      obj.material.depthWrite=obj.material.opacity===1;
      obj.renderOrder=guide?(current?6:4):1;
    }
    for(const {spot,key,i} of marks)spot.visible=key===selected&&(sites||i===index);
    for(const [group,input] of layers)input.parentElement.hidden=!permitted(group);
    for(const input of [...layers.values(),$('#opacity')])input.disabled=isolated;
    $('#isolate').textContent=t(isolated?'restore':'isolate');
    $('#isolate').setAttribute('aria-pressed',String(isolated));
    $('#paths').setAttribute('aria-pressed',String(!sites));
    $('#points').setAttribute('aria-pressed',String(sites));
    $('#lineLabel').hidden=sites;
    $('#truthLabel').hidden=!synthetic||sites;
    for(const [key,line] of targets)line.visible=key===selected&&!sites&&$('#truth').checked;
    draw();
  }
  let mode='full';
  const modeButtons=document.querySelectorAll('#comparison button');
  for(const el of modeButtons)el.onclick=()=>{mode=el.dataset.mode;updatePair()};
  function updatePair(){
    if(!selected)return;
    const row=paths[selected], count=row.pairs.length;
    $('#prev').disabled=index===0;$('#next').disabled=index===count-1;
    $('#counter').textContent=(index+1)+' / '+count;
    $('#pair').max=count;$('#pair').value=index+1;$('#pair').disabled=count<2;
    $('#statusText').textContent=t(row.status);
    $('#explain').textContent=t(synthetic?row.status+'Note':'localNote');
    const pattern=row.patterns?.[index];
    const projection=row.projections?.[index];
    for(const id of ['comparison','projection','modeHint'])$('#'+id).hidden=!projection;
    if(projection){
      $('#comparison').setAttribute('aria-label',t('comparison'));
      for(const el of modeButtons)el.setAttribute('aria-pressed',String(el.dataset.mode===mode));
      $('#modeHint').textContent=t(mode+'Hint');
      $('#projected').textContent=t(projection);
      $('#projectNote').textContent=t(projection+'Text');
    }
    $('#patterns').hidden=!pattern;
    if(pattern){
      $('#pattern').textContent=projection?t('previousTest')+' · '+t(pattern):t(pattern);
      $('#patternNote').textContent=t(pattern+'Note');
    }
    document.querySelectorAll('figure').forEach((figure,k)=>{
      const hit=row.pairs[index][k], img=figure.querySelector('img'), marker=figure.querySelector('i');
      const photo=figure.querySelector('.photo'), detail=projection&&mode!=='full';
      const derived=detail&&mode!=='detail';
      const src=derived?hit.check?.[mode]:hit.pic;
      figure.classList.toggle('detail',Boolean(detail));
      photo.querySelector('em')?.remove();
      img.hidden=!src;
      img.onload=null;
      marker.hidden=true;
      const label=(synthetic?(k?'B':'A'):(k?'T2':'T1'))+' · '+t(synthetic?'plane':'slice')+' '+hit.slice;
      figure.querySelector('figcaption').textContent=label;
      img.alt=projection?label+' · '+t(mode):label;
      if(!src){
        const note=document.createElement('em');note.textContent=t('unavailable');photo.append(note);
        return;
      }
      img.onload=()=>{
        const [x,y]=hit.pitch,w=img.naturalWidth*x,h=img.naturalHeight*y,scale=100/(detail?9.5:Math.max(w,h));
        const left=detail?50-hit.uv[0]*x*scale:(100-w*scale)/2,top=detail?50-hit.uv[1]*y*scale:(100-h*scale)/2;
        Object.assign(img.style,{left:left+'%',top:top+'%',width:w*scale+'%',height:h*scale+'%'});
        marker.style.left=(left+hit.uv[0]*x*scale)+'%';marker.style.top=(top+hit.uv[1]*y*scale)+'%';
        marker.hidden=!$('#marks').checked;
      };
      img.src='data:image/png;base64,'+src;
    });
    display();
  }
  function language(){
    document.documentElement.lang=es?'es':'en';
    $('#language').textContent=es?'English':'Español';$('#language').lang=es?'en':'es';
    $('#title').textContent=document.title=t(synthetic?'demo':'title');
    $('#notice').textContent=t(synthetic?'synthetic':'notice');
    document.querySelectorAll('[data-copy]').forEach(el=>el.textContent=t(el.dataset.copy));
    for(const id of ['prev','next','pair','model'])$('#'+id).setAttribute('aria-label',t(id));
    $('#modes').setAttribute('aria-label',t('guide'));
    $('#path').replaceChildren(...keys.map(k=>new Option(synthetic?t(k):t('guide')+' '+k.slice(-2),k)));
    if(selected)$('#path').value=selected;
    updatePair();display();
  }
  function select(){
    selected=$('#path').value;index=Math.floor(paths[selected].pairs.length/2);
    if(isolated||frame!==bounds)fit(true);
    updatePair();
  }
  $('#language').onclick=()=>{es=!es;language()};
  $('#path').onchange=select;
  $('#prev').onclick=()=>{index--;updatePair()};
  $('#next').onclick=()=>{index++;updatePair()};
  $('#pair').oninput=e=>{index=Number(e.target.value)-1;updatePair()};
  $('#marks').onchange=()=>document.querySelectorAll('figure i').forEach(el=>el.hidden=!$('#marks').checked||el.parentElement.querySelector('img').hidden);
  $('#opacity').oninput=display;
  $('#truth').onchange=display;
  $('#paths').onclick=()=>{sites=false;display()};
  $('#points').onclick=()=>{sites=true;display()};
  $('#isolate').onclick=()=>{isolated=!isolated;fit(isolated);display()};
  $('#focus').onclick=()=>fit(true);
  $('#reset').onclick=()=>{isolated=false;fit(false);display()};
  $('#review').hidden=false;status.hidden=true;
  if(!selected){
    for(const el of document.querySelectorAll('.controls,.legend,#focus,#isolate,aside>*'))el.hidden=true;
    $('#empty').hidden=false;
  }else index=Math.floor(paths[selected].pairs.length/2);
  language();fit(false);new ResizeObserver(resize).observe(canvas.parentElement);
}
start().catch(e=>{
  $('#review').hidden=true;status.hidden=false;
  status.textContent='Unable to load this model. Open the complete file in a browser with WebGL 2 and gzip support.';
  console.error(e);
});
