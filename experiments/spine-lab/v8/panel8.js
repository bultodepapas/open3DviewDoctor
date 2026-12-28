// These controls share the V7 camera and native-plane transforms. No inference runs on the page.
function readingCue(which) {
  const u=which?.userData;
  const parent=$('#topics');
  parent.replaceChildren();
  $('#cue').textContent=u?u.cue:'Choose a surface to review a compartment.';
  for (const key of u?.guides||['S05','S06','S07','S10']){
    const a=document.createElement('a');
    a.href='guide.html#'+key;
    a.target='_blank';
    a.rel='noreferrer';
    a.title=meta.topics[key];
    a.textContent=key;
    parent.append(a);
  }
}
function signal(find,im,covered,xy){
  const [tr,te,ti]=im.timing;
  const i=Math.round(xy[0])+Math.round(xy[1])*im.size[0];
  const g=covered?' · Gray '+im.gray[i]+'/255':'';
  find('.acq').textContent='TR '+tr+' · TE '+te+(ti?' · TI '+ti:'')+' ms · '+im.thickness+' mm slab'+g;
  const key=target?.userData.key,stats=key&&im.regions[key];
  const detail=find('.relative');
  detail.removeAttribute('title');
  if(!key){detail.textContent='Select a 3D part for its relative signal';return}
  if(!covered){detail.textContent='No matched point in this slab';return}
  if(!stats?.rank){detail.textContent='No reliable interior sample here';return}
  const [lo,med,hi]=stats.rank;
  detail.textContent='Interior · P'+med+' of frame · IQR P'+lo+'–P'+hi;
  detail.title='Selected mesh on this plane · '+stats.n+' pixels retained from '+stats.center+
    ' after in-plane erosion and sections at ±'+im.offset+' mm. Includes all frame pixels in rank reference.';
}
function pair(a,b){
  document.querySelectorAll('.family').forEach((el,i)=>{el.value=i?b:a;panels[i].sync()});
}
for (const btn of document.querySelectorAll('[data-pair]')){
  btn.onclick=()=>pair(...btn.dataset.pair.split(' '));
}
$('#raw').onclick=()=>{
  $('#show').checked=false;
  $('#overlay').value='';
  activeRef='';
  panels.forEach(p=>p.draw());
};
function specimen(key){
  // Jump to a section with a substantial stable interior. Its center is a navigation aid only.
  const m=meshFor(key);
  if(!m)return;
  const lateral=['muscle','artery','vein'].includes(m.userData.kind);
  const best=images.filter(im=>im.family===(lateral?'ax':'source') && im.regions[key]?.rank)
    .sort((a,b)=>b.regions[key].n-a.regions[key].n)[0];
  if(!best){vertex(m,m.userData.peaks.whole?.vertex||0);return}
  const tag=lateral?'soft':'v7';
  const lines=fields[tag][best.i].filter(([k])=>k===key).sort((a,b)=>b[1].length-a[1].length);
  if(!lines.length){vertex(m,0);return}
  const path=lines[0][1];
  const xy=[0,0,0];
  for(let i=0;i<path.length;i++)xy[i%2]+=path[i]*2/path.length;
  if(m.userData.peaks.front)bone.value=key;
  locate(apply(best.matrix,xy),m,m.userData.label+' · section reference','Center of outline samples · position for navigation only');
  if(lateral)pair('fit','ax');else pair('t1','source');
}
