// Runs within the offline viewer, before the first draw. Topology checked at packaging.
const heat = $('#heat'), blend = $('#blend');
const warm = new THREE.Color('#ffd078'), cold = new THREE.Color('#273e68');
const middle = new THREE.Color('#28b4a6');
for (const [i,m] of scenes[1].meshes.entries()) {
  const g = m.geometry;
  const base = scenes[0].meshes[i];
  if (m.name !== base.name) throw Error('El orden de las estructuras cambió');
  const v = base.geometry.attributes.position.array;
  const w = g.attributes.position.array.slice();
  const colors = new Float32Array(w.length);
  for (let j=0; j<w.length; j+=3) {
    const d = Math.hypot(w[j]-v[j], w[j+1]-v[j+1], w[j+2]-v[j+2]);
    const c = d<0.2 ? cold.clone().lerp(middle,d/0.2)
                   : middle.clone().lerp(warm,Math.min(1,(d-0.2)/0.2));
    c.toArray(colors,j);
  }
  m.userData = {v,w,normal:m.material.color.clone(), support:g.attributes.color,
                delta:new THREE.BufferAttribute(colors,3)};
}
function paint() {
  for(const m of scenes[1].meshes) {
    const cached=m.userData;
    m.geometry.setAttribute('color',heat.checked ? cached.delta : cached.support);
    m.material.color.copy(cached.normal);
    if (heat.checked) m.material.color.set(0xffffff);
  }
  refresh();
}
heat.onchange = () => {
  if (heat.checked) support.checked=false;
  paint();
};
support.onchange = () => {
  if (support.checked) heat.checked=false;
  paint();
};
blend.oninput = () => {
  const t=blend.valueAsNumber/100;
  if (t!==1) support.checked=false;
  support.disabled=t!==1;
  $('#level').textContent=blend.value+' %';
  for (const m of scenes[1].meshes) {
    const {v,w}=m.userData;
    const p=m.geometry.attributes.position;
    for(let j=0; j<w.length; j++) p.array[j]=v[j]+t*(w[j]-v[j]);
    p.needsUpdate=true;
    m.geometry.computeVertexNormals();
    m.geometry.computeBoundingBox();
    m.geometry.computeBoundingSphere();
  }
  paint();
};
