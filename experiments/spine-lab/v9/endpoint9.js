// The two measured arrays are endpoints. Never exaggerate geometry for the comparison.
const redrawBoth=()=>panels.forEach(f=>f.draw());
function changeLayer(name){
  if(!['v7','v9'].includes(name))return;
  layer=name;
  $('#contourLabel').textContent=label9()+' contours';
  $('.dot').style.background=layer==='v9'?'#d7acff':'#61ffda';
  for(const m of meshes){
    const g=m.geometry;
    g.attributes.position.array.set(m.userData[layer]);
    g.attributes.position.needsUpdate=true;
    g.computeVertexNormals();g.computeBoundingBox();g.computeBoundingSphere();
  }
  for(const el of document.querySelectorAll('[data-layer]'))el.setAttribute('aria-pressed',String(layer===el.dataset.layer));
  if(indexed!==null && target)vertex(target,indexed);
  else{
    if(target)$('#meshName').textContent=label9()+' · '+target.userData.label;
    redrawBoth();paint();
  }
}
for(const el of document.querySelectorAll('[data-layer]'))el.onclick=()=>changeLayer(el.dataset.layer);
$('#slab').onchange=redrawBoth;
function wire(){
  for(const m of meshes){
    for(const mat of [m.userData.material,m.userData.paint])mat.wireframe=$('#wire').checked;
  }
  paint();
}
$('#wire').onchange=wire;
$('#peak9').onclick=()=>{
  const m=target || meshFor(pick.value);
  if(!m?.userData.peaks.whole)return;
  vertex(m,m.userData.peaks.whole.vertex);
};
