// Distances use the corresponding vertices in LPS millimetres. No exaggeration.
const motion = $('#motion');
const changes = new Map();
for (const mesh of scenes[1].meshes) {
  const ordinary = mesh.material;
  const map = new THREE.MeshBasicMaterial({vertexColors:true});
  const u = mesh.geometry.attributes.position;
  const rgb = new Float32Array(u.count*3);
  if (isSpine(mesh.name)) {
    const previous = scenes[0].meshes.find(m => m.name === mesh.name);
    const v = previous.geometry.attributes.position;
    if (v.count !== u.count) throw Error("Cambio de topología");
    const point = new THREE.Vector3(), base = new THREE.Vector3();
    const col = new THREE.Color(), a = new THREE.Color(0x314454),
          b = new THREE.Color(0x1ec5bc), c = new THREE.Color(0xffcf61);
    for (let i=0;i<u.count;i++) {
      const distance = point.fromBufferAttribute(u,i).distanceTo(base.fromBufferAttribute(v,i));
      const t = Math.min(2,distance/.11);
      if(t<=1) col.lerpColors(a,b,t); else col.lerpColors(b,c,t-1);
      col.toArray(rgb,3*i);
    }
  } else {
    const flat = new THREE.Color(0x314454);
    for(let i=0;i<u.count;i++) flat.toArray(rgb,3*i);
  }
  mesh.geometry.setAttribute('color',new THREE.BufferAttribute(rgb,3));
  changes.set(mesh,{ordinary,map});
}
motion.onclick = () => {
  const enabled = motion.getAttribute('aria-pressed') !== 'true';
  motion.setAttribute('aria-pressed',String(enabled));
  $('#scale').hidden=!enabled;
  for(const [mesh,pair] of changes) mesh.material = enabled ? pair.map : pair.ordinary;
  if (enabled && !isolated && !selected && !onlySpine()) $('#spine').click();
  refresh();
};
