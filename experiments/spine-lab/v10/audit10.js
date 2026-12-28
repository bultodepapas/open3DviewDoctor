// Open a representative matched section from the frozen audit, without implying a local score.
function reviewLink(){
  const [key,series]=location.hash.slice(1).split('/');
  const m=meshFor(key);
  if(!m)return;
  pick.value=key;
  pick.onchange();
  const rows=m.userData.audit?.[series];
  if(!Array.isArray(rows)||!rows.length)return;
  const slice=rows[Math.floor(rows.length/2)];
  const im=images.find(z=>z.key===series&&z.k===slice);
  if(!im)return;
  const paths=fields.v10[im.i].filter(([name])=>name===key);
  const line=paths.sort((a,b)=>b[1].length-a[1].length)[0]?.[1];
  if(!line?.length)return;
  const center=[0,0,0];
  line.forEach((v,i)=>center[i%2]+=v*2/line.length);
  changeLayer('v10');
  $('#show').checked=true;
  $('#overlay').value=activeRef='v7';
  $('#zoom').value='2';
  pair(im.family,im.family==='ax'?'source':'ax');
  locate(apply(im.matrix,center),m,m.userData.label+' · audit · '+series.toUpperCase()+' #'+slice,
    'Matched slices · '+rows.join(', ')+' · dashed V8');
  redrawBoth();
}
reviewLink();
window.addEventListener('hashchange',reviewLink);
