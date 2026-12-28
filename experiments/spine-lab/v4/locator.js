"use strict";
const $=id=>document.getElementById(id);
const [sag,cor,...groups]=JSON.parse($("payload").textContent);
$("payload").remove();
const sections=[...document.querySelectorAll("section")],canvases=sections.map(s=>s.querySelector("canvas"));
const buttons=[...document.querySelectorAll("[data-view]")];
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const apply=(m,p)=>m.map(row=>row[0]*p[0]+row[1]*p[1]+row[2]*p[2]+row[3]);
const fmt=x=>x.toLocaleString("es",{minimumFractionDigits:2,maximumFractionDigits:2});
let point,items,zoom=1,active=0,token=0,view=matchMedia("(max-width:670px)").matches?"2":"all";
function projection(stack) {
  const [x,y,z]=apply(stack.index,point);
  const [w,h,n]=stack.shape;
  const k=clamp(Math.round(z),0,n-1);
  const distance=Math.abs(z-k)*stack.step;
  const dx=(x-clamp(x,-.5,w-.5))*stack.spacing[0],dy=(y-clamp(y,-.5,h-.5))*stack.spacing[1];
  const gap=distance>stack.thickness/2+1e-5;
  const inside=dx===0&&dy===0;
  const warning=!inside || (gap&&(z<0||z>n-1)) ? "Fuera de campo" : gap ? "Entre cortes" : "";
  return {stack,x,y,z,k,distance,inside,warning,score:Math.hypot(dx,dy,distance)};
}
function render(i) {
  const canvas=canvases[i],ctx=canvas.getContext("2d");
  const w=canvas.clientWidth,h=canvas.clientHeight,r=Math.min(devicePixelRatio,3);
  if(!w||!h||!items)return;
  canvas.width=Math.round(w*r);canvas.height=Math.round(h*r);
  const d=items[i],s=d.stack;
  if(!d.img)return;
  const [a,b]=s.spacing,[nx,ny]=s.shape;
  const scale=Math.min(w/(nx*a),h/(ny*b))*zoom,sx=a*scale,sy=b*scale;
  const cx=clamp(d.x+.5,0,nx),cy=clamp(d.y+.5,0,ny);
  function origin(mid,size,span) {
    if(size<=span)return (span-size)/2;
    return clamp(span/2-mid,span-size,0);
  }
  const left=origin(cx*sx,nx*sx,w),top=origin(cy*sy,ny*sy,h);
  d.box={left,top,sx,sy};
  ctx.setTransform(r,0,0,r,0,0);
  ctx.drawImage(d.img,left,top,nx*sx,ny*sy);
  if(d.inside) {
    const u=left+cx*sx,v=top+cy*sy;
    ctx.beginPath();
    ctx.moveTo(0,v);ctx.lineTo(u-5,v);ctx.moveTo(u+5,v);ctx.lineTo(w,v);
    ctx.moveTo(u,0);ctx.lineTo(u,v-5);ctx.moveTo(u,v+5);ctx.lineTo(u,h);
    if(d.warning)ctx.setLineDash([5,4]);
    ctx.strokeStyle="#0009";ctx.lineWidth=3;ctx.stroke();
    ctx.strokeStyle=d.warning?"#ffc06d":"#62efd9";ctx.lineWidth=1.25;ctx.stroke();
    ctx.setLineDash([]);
  }
  ctx.textAlign="center";ctx.textBaseline="middle";ctx.font="600 12px system-ui";
  ctx.strokeStyle="#000";ctx.lineWidth=3;ctx.fillStyle="#fff";
  [[14,h/2],[w-14,h/2],[w/2,15],[w/2,h-15]].forEach(([u,v],j)=>{
    ctx.strokeText(s.sides[j],u,v);ctx.fillText(s.sides[j],u,v);
  });
}
function redraw(){
  $("zoom").textContent=Math.round(zoom*100)+" %";
  $("minus").disabled=zoom<=1;$("plus").disabled=zoom>=10;
  canvases.forEach((_,i)=>render(i));
}
function layout() {
  buttons.forEach(b=>b.setAttribute("aria-pressed",b.dataset.view===view));
  sections.forEach((s,i)=>s.hidden=view!=="all"&&Number(view)!==i);
  redraw();
}
async function locate(p,lock=null,mode="Punto elegido en la imagen") {
  point=p;
  if(lock===null) {
    const candidates=groups.map(projection);
    active=candidates.reduce((best,d,i)=>d.score<candidates[best].score ? i:best,0);
  } else active=lock;
  const s=groups[active],id=++token;
  items=[sag,cor,s].map(projection);
  const k=items[2].k,n=s.scans.length;
  $("series").selectedIndex=active;
  $("frame").max=n-1;$("frame").value=k;$("frame").disabled=n===1;
  $("counter").textContent="Axial "+(k+1)+" de "+n;
  $("frame").setAttribute("aria-valuetext",$("counter").textContent);
  $("prev").disabled=k===0;$("next").disabled=k===n-1;
  $("centre").textContent=s.seeds[k]?"Centrar en el canal":"Centrar en el campo";
  $("status").textContent=mode;
  $("message").hidden=false;$("message").textContent="Preparando imágenes…";
  redraw();
  try {
    await Promise.all(items.map(async(d,i)=>{
      const head=["Sagital","Coronal","Axial · G"+s.number][i];
      sections[i].querySelector("h2").textContent=head+" · "+(d.k+1)+" de "+d.stack.scans.length;
      const el=sections[i].querySelector(".distance");
      el.classList.toggle("warn",!!d.warning);
      el.textContent=(d.warning?d.warning+" · ":"")+fmt(d.distance)+" mm";
      const image=new Image();
      image.src="data:image/png;base64,"+d.stack.scans[d.k];
      await image.decode();
      if(image.naturalWidth!==d.stack.shape[0]||image.naturalHeight!==d.stack.shape[1])throw Error("Dimensions");
      d.img=image;
    }));
    if(token!==id)return;
    $("message").hidden=true;redraw();
  } catch {
    if(id===token)$("message").textContent="No se pudo abrir este corte. Selecciona otro.";
  }
}
function centre(g,k) {
  const s=groups[g];
  k=k??Math.floor(s.shape[2]/2);
  const xy=s.seeds[k]||s.shape.slice(0,2).map(n=>(n-1)/2);
  locate(apply(s.grid,[...xy,k]),g,s.seeds[k]?"Centro estimado del canal":"Centro del campo axial");
}
function step(k) {
  const d=items[2];
  k=clamp(k,0,d.stack.scans.length-1);
  if(!d.inside)return centre(active,k);
  locate(apply(d.stack.grid,[d.x,d.y,k]),active,"Posición conservada en el plano axial");
}
function magnify(factor){zoom=clamp(zoom*factor,1,10);redraw();}
canvases.forEach((c,i)=>{
  c.onclick=e=>{
    const d=items[i];if(!d.box)return;
    const {left,top,sx,sy}=d.box;
    const x=(e.offsetX-left)/sx-.5,y=(e.offsetY-top)/sy-.5;
    if(x<-.5||y<-.5||x>=d.stack.shape[0]-.5||y>=d.stack.shape[1]-.5)return;
    locate(apply(d.stack.grid,[x,y,d.k]),i===2?active:null);
  };
  c.addEventListener("wheel",e=>{e.preventDefault();magnify(e.deltaY<0?1.16:1/1.16);},{passive:false});
  new ResizeObserver(()=>render(i)).observe(c);
});
for(const b of buttons)b.onclick=()=>{view=b.dataset.view;layout();};
$("centre").onclick=()=>centre(active,items[2].k);
$("prev").onclick=()=>step(items[2].k-1);
$("next").onclick=()=>step(items[2].k+1);
$("frame").oninput=()=>step($("frame").valueAsNumber);
$("plus").onclick=()=>magnify(1.3);
$("minus").onclick=()=>magnify(1/1.3);
$("reset").onclick=()=>{zoom=1;redraw();};
$("series").onchange=()=>centre($("series").selectedIndex);
groups.forEach(s=>$("series").add(new Option("Grupo "+s.number)));
window.onkeydown=e=>{
  if(e.altKey||e.ctrlKey||e.metaKey||e.target.matches("input,select"))return;
  if(e.key==="ArrowRight")step(items[2].k+1);
  else if(e.key==="ArrowLeft")step(items[2].k-1);
  else if(e.key==="+")magnify(1.3);
  else if(e.key==="-")magnify(1/1.3);
  else return;
  e.preventDefault();
};
layout();centre(0);
