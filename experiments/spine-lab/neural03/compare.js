  const {ref,records,cards,discs,bones}=JSON.parse($('#payload').textContent);
  $('#payload').remove();
  const vec=(...p)=>new THREE.Vector3(...p),scene=new THREE.Scene(),rig=new THREE.Group();
  const cam=new THREE.OrthographicCamera(-1,1,1,-1,.1,3000);
  const canvas=$('#model'),slice=$('#slice'),ctx=slice.getContext('2d');
  const render=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true});
  render.setPixelRatio(Math.min(devicePixelRatio,2));cam.up.set(0,0,1);
  const control=new OrbitControls(cam,canvas);control.minZoom=.25;control.maxZoom=16;
  scene.add(rig,new THREE.HemisphereLight(0xe7f4ff,0xd2cbbf,1.58));
  for(const [a,b,c,n] of [[-4,5,4,2.3],[4,3,1,1.2],[1,-3,-3,2]]){
    const l=new THREE.DirectionalLight(0xfff5e9,n);l.position.set(a,b,c);rig.add(l)
  }
  const draw=()=>{rig.quaternion.copy(cam.quaternion);render.render(scene,cam)};
  control.addEventListener('change',draw);
  const mesh={},gold=0xffba42,gray=0x9bbad4;
  for(const [k,item] of Object.entries(ref)){
    const buf=await unpack(item.buf),geo=new THREE.BufferGeometry(),size=item.n*3;
    delete item.buf;
    geo.setAttribute("position",new THREE.BufferAttribute(new Float32Array(buf,0,size),3));
    geo.setIndex(new THREE.BufferAttribute(new Uint32Array(buf,4*size,item.f*3),1));
    geo.computeVertexNormals();
    const color=records[k]?(records[k].pairs.length?gold:gray):k==="spinal_canal"?0x649bc3:k==="spinal_cord"?0xffdeb1:discs.includes(k)?0x42c8ba:0xf2dcbb;
    const mat=new THREE.MeshStandardMaterial({color,roughness:.6,transparent:true,depthWrite:false});
    mesh[k]=new THREE.Mesh(geo,mat);scene.add(mesh[k]);
  }
  const spot=new THREE.Mesh(new THREE.SphereGeometry(1.15,20,16),new THREE.MeshBasicMaterial({color:0xffffff,transparent:true,opacity:.95,depthTest:false}));
  scene.add(spot);spot.renderOrder=20;
  // Show only the acquired sites that qualified. Never colour an interpolated span as measured.
  const samples=[];
  const dotGeo=new THREE.SphereGeometry(.76,16,12);
  for(const [k,row] of Object.entries(records)){
    for(const [u,v] of row.pairs)for(const [i,color] of [[u,0xffd075],[v,0x8de7df]]){
      const dot=new THREE.Mesh(dotGeo,new THREE.MeshBasicMaterial({color,transparent:true,depthTest:false}));
      dot.position.set(...row.hits.find(h=>h.card===i).xyz);dot.renderOrder=10;
      scene.add(dot);samples.push({k,dot});
    }
  }
  const series=$('#series'),slider=$('#slider');
  const names={source:'T2 sagital',t1:'T1 sagital',cross:'T2 coronal',stir:'STIR sagital'};
  for(let i=3;i<=5;i++){ names['ax'+i]='T2 axial · L'+i;names['fit'+i]='T1 axial · L'+i }
  for(const [k,v] of Object.entries(names))series.add(new Option(v,k));
  let level=4,bank='A',full=false,solo=false,ink=true,photo,card,focus,look='side',ticket=0;
  const key=()=> 'L'+level+'_'+bank, picked=()=>records[key()];
  const toggle=(id,on)=>$('#'+id).setAttribute('aria-pressed',String(on));
  const enabled=k=>$('#filter').value!=='off'&&(['all','sites'].includes($('#filter').value)||records[k].pairs.length);
  function display(){
    const l=level,sites=$('#filter').value==='sites';
    for(const [k,o] of Object.entries(mesh)){
      const r=records[k],i=discs.indexOf(k),j=bones.indexOf(k),m=o.material;
      const selected=!level||k===key();
      let opacity;
      if(r){
        opacity=sites||!enabled(k)?0:selected?1:solo?0:r.level===l?.7:.29;
        m.emissive.setHex(selected?(r.pairs.length?0x623408:0x202b38):0x000000);
      }else if(i>=0)opacity=!solo&&$('#discs').checked&&(!l||Math.abs(i-l)<=1)?.64:0;
      else if(j>=0)opacity=!solo&&(!l||j===l||j===l+1)?$('#opacity').value/100:0;
      else if(k==='spinal_canal')opacity=!solo&&$('#canal').checked?.15:0;
      else opacity=level?0:1;
      o.visible=opacity>0;m.opacity=opacity;m.depthWrite=opacity===1;
      o.renderOrder=r?(selected?8:5):j>=0?1:2
    }
    for(const {k,dot} of samples)dot.visible=sites&&(!level||k===key());
    spot.visible=!!(focus&&level&&enabled(key())&&ink&&(!sites||picked().pairs.flat().includes(card.i)));
    if(spot.visible)spot.position.set(...focus.xyz);
    $('#focus').textContent=level?'Salida L'+level+' · '+bank:'Vista general';
    $('#A').disabled=$('#B').disabled=!level;
    for(const id of ['A','B'])toggle(id,!!level&&bank===id);
    for(const b of $('#levels').children)b.setAttribute('aria-pressed',String(Number(b.dataset.level)===level));
    toggle('isolate',solo);toggle('ink',ink);toggle('wide',full);
    for(const id of ['align','back','side'])toggle(id,id===look);
    const empty=level&&!picked().pairs.length&&['sites','paired'].includes($('#filter').value);
    $('#isolate').disabled=$('#filter').value==='off'||!!empty;
    $('#siteNote').textContent=empty?'Sin pares para esta salida. Elige «Todas las guías» para ver el recorrido esquemático.':sites?'Solo muestras del par. Dorado en T1 y verde en T2. En la RM aparece la sección de la guía en el corte correspondiente.':'';
    draw()
  }
  function uv(world){
    const v=vec(...world).applyMatrix4(new THREE.Matrix4().set(...card.matrix.flat()).invert());
    return [v.x,v.y]
  }
  function target(){
    if(level){
      const row=picked(),p=row.path;
      return vec(...p[Math.round((row.start+p.length-1)/2)]);
    }
    const a=vec(...records.L1_A.path[0]),b=vec(...records.tail_B.path.at(-1));
    return a.lerp(b,.5)
  }
  function camera(reset=true){
    const aspect=canvas.clientWidth/canvas.clientHeight;
    const sync=look==='align'&&focus&&!full;
    const span=sync?48/Math.min(aspect,1):level?Math.max(65,80/aspect):Math.max(235,122/aspect);
    cam.top=span/2;cam.bottom=-cam.top;cam.right=span*aspect/2;cam.left=-cam.right;
    render.setSize(canvas.clientWidth,canvas.clientHeight,false);
    if(reset){
      const axis=look==='back'?vec(0,1,0):vec(bank==='A'?1:-1,-.53,.15);
      cam.up.set(0,0,1);
      if(look==='align'){
        const x=vec(...card.matrix.slice(0,3).map(r=>r[0])).normalize(),y=vec(...card.matrix.slice(0,3).map(r=>r[1])).normalize();
        axis.crossVectors(y,x);cam.up.copy(y).negate();
      }
      control.target.copy(sync?vec(...focus.xyz):target());cam.position.copy(control.target).addScaledVector(axis.normalize(),550);
      cam.zoom=1;cam.lookAt(control.target);control.update();
    }
    cam.updateProjectionMatrix();draw()
  }
  function paint(){
    if(!photo||!card)return;
    const d=Math.min(devicePixelRatio,2),w=slice.clientWidth,h=slice.clientHeight;
    slice.width=w*d;slice.height=h*d;ctx.setTransform(d,0,0,d,0,0);
    const [sx,sy]=card.pitch;
    const span=level?48:250;
    const scale=full?Math.min(w/(photo.width*sx),h/(photo.height*sy)):Math.min(w,h)/span;
    let [x,y]=full?[photo.width/2,photo.height/2]:focus?.uv||uv(target().toArray());
    if(!full){
      const clamp=(a,max,p)=>Math.min(Math.max(a,Math.min(max/2,p)),Math.max(max/2,max-p));
      x=clamp(x,photo.width,w/scale/sx/2);y=clamp(y,photo.height,h/scale/sy/2);
    }
    ctx.translate(w/2,h/2);ctx.scale(sx*scale,sy*scale);ctx.translate(-x,-y);ctx.drawImage(photo,0,0);
    const unit=1/(scale*sx);
    function path(line,c,width){
      ctx.beginPath();ctx.lineWidth=width*unit;ctx.strokeStyle=c;
      for(let i=0;i<line.length;i+=2)ctx.lineTo(line[i]+.5,line[i+1]+.5);
      ctx.closePath();ctx.stroke()
    }
    if(ink){
      if($('#marks').checked)for(const loop of card.loops)path(loop,'#78efff',2);
      for(const [k,loops] of Object.entries(card.cuts)){
        if(!enabled(k)||(solo&&level&&k!==key()))continue;
        if($('#filter').value==='sites'&&((level&&k!==key())||!records[k].pairs.flat().includes(card.i)))continue;
        const selected=!level||k===key();
        for(const points of loops)path(points,records[k].pairs.length?(selected?'#ffcb61':'#ffcb6188'):'#a4c7d9',selected?2.2:1.2);
      }
      if(spot.visible){
        ctx.translate(focus.uv[0]+.5,focus.uv[1]+.5);ctx.scale(unit,unit);
        ctx.strokeStyle='#ffffffd8';ctx.lineWidth=1.5;ctx.beginPath();
        for(let i=0;i<4;i++){ctx.moveTo(23,0);ctx.lineTo(33,0);ctx.rotate(Math.PI/2)}
        ctx.stroke();
      }
    }
  }
  function button(parent,title,fn){
    const b=document.createElement('button');b.textContent=title;b.onclick=fn;parent.append(b);return b;
  }
  function links(){
    const row=picked(),el=$('#pairs');el.replaceChildren();
    if(!level){$('#support').textContent='Selecciona un nivel para abrir sus cortes.';return}
    const paircards=row.pairs.flat();
    $('#support').textContent=paircards.length?row.pairs.length+(row.pairs.length===1?' coincidencia local':' coincidencias locales')+' T1/T2 · sin identificación anatómica':'Sin pares suficientes · guía esquemática';
    const add=(i,title)=>{
      const b=button(el,title,()=>{ink=true;full=false;openCard(i)});
      b.dataset.card=i;b.setAttribute('aria-pressed',String(i===card.i));
    };
    for(const [i,j] of row.pairs){add(i,'T1 · '+cards[i-1].s);add(j,'T2 · '+cards[j-1].s)}
    if(!paircards.length)for(const s of ['t1','source']){
      const a=row.hits.filter(h=>h.series===s);
      if(a.length)add(a[Math.floor(a.length/2)].card,names[s]);
    }
    const axial=cards.filter(c=>c.series==='ax'+level&&c.cuts[key()]);
    for(const c of axial)add(c.i,'Axial T2 · '+c.s)
  }
  async function openCard(i,reset=false){
    const token=++ticket;
    const image=new Image(),c=cards[i-1];
    image.src="data:image/png;base64,"+c.pic;await image.decode();
    if(ticket!==token)return;
    card=c;photo=image;
    focus=level?picked().hits.find(h=>h.card===i):null;
    if(level&&!picked().pairs.length&&['sites','paired'].includes($('#filter').value))solo=false;
    const stack=cards.filter(r=>r.series===c.series);
    series.value=c.series;slider.max=stack.length;slider.value=c.s;
    $('#idx').textContent='MR '+String(i).padStart(3,'0');
    $('#count').textContent=c.s+' / '+stack.length;
    $('#prev').disabled=c.s===1;$('#next').disabled=c.s===stack.length;
    const match=level&&picked().pairs.flat().includes(i);
    $('#note').textContent=!level?'Gira la vista y elige una salida para ampliarla.':!c.cuts[key()]?'El plano no corta la guía seleccionada. Prueba un corte vecino.':match?'Coincidencia de contraste en dos planos sagitales cercanos. Puede corresponder a otros tejidos.':focus?'Cruce del modelo en el corte adquirido. La señal por sí sola no identifica una raíz.':'El plano corta el haz fuera de los puntos de comparación de la salida.';
    $('#shift').textContent=match?'Al desplazar la muestra 1,5 mm en el plano, '+shifts[key()][i]+' de 8 direcciones conservan el contraste del par. Si varias lo conservan, la ubicación es ambigua. Esta prueba no mide precisión anatómica.':'';
    links();display();if(reset||look==='align')camera();paint();document.body.dataset.ready=i
  }
  function choose(n,b){
    level=n;bank=b;full=false;solo=false;
    const r=picked();

    return openCard(!level?cards.find(c=>c.series==='source'&&c.s===9).i:
      r.pairs[Math.floor(r.pairs.length/2)]?.[0]||r.hits.filter(h=>h.series==='t1').at(1)?.card||r.hits[0].card,true)
  }
  for(let i=0;i<=5;i++)button($('#levels'),i?'L'+i+'–'+(i===5?'S1':'L'+(i+1)):'Conjunto',()=>choose(i,bank)).dataset.level=i;
  for(const b of ['A','B'])$('#'+b).onclick=()=>choose(level,b);
  for(const id of ['back','side','align','reset'])$('#'+id).onclick=()=>{look=id==='reset'?'side':id;camera();display()};
  for(const id of ['opacity','discs','canal','marks','filter'])$('#'+id).oninput=()=>{
    if(!level||!enabled(key())||!picked().pairs.length)solo=false;
    display();paint();
  };
  $('#isolate').onclick=()=>{solo=!solo;display();paint()};
  $('#ink').onclick=()=>{ink=!ink;display();paint()};
  $('#wide').onclick=slice.onclick=()=>{full=!full;if(look==='align')camera();display();paint()};
  series.onchange=()=>{
    const s=series.value;
    if(/^(ax|fit)/.test(s))level=Number(s.at(-1));
    const a=cards.filter(c=>c.series===s),r=picked();
    const candidate=level?r.hits.find(h=>h.series===s):null;
    openCard(candidate?.card||a[Math.floor(a.length/2)].i,true)
  };
  slider.oninput=()=>openCard(cards.find(c=>c.series===series.value&&c.s===Number(slider.value)).i);
  for(const id of ['prev','next'])$('#'+id).onclick=()=>{if(id==='prev')slider.stepDown();else slider.stepUp();slider.oninput()};
  control.addEventListener('start',()=>{look='free';for(const id of ['align','back','side'])toggle(id,false)});
  await choose(level,bank);
  new ResizeObserver(()=>camera(false)).observe(canvas);new ResizeObserver(paint).observe(slice);
  status.hidden=true
}
start().catch(e=>{console.error(e);status.textContent="No se pudo abrir la comparación. Se necesita un navegador con WebGL 2 y descompresión local."})
