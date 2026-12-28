"use strict";
const $ = id => document.getElementById(id);
const {groups,legend} = JSON.parse($("payload").textContent);
$("payload").remove();
const canvas = document.querySelector("canvas"), ctx = canvas.getContext("2d");
const buttons = [...document.querySelectorAll("[data-view]")];
const border = getComputedStyle(document.body).getPropertyValue("--ui-border-strong");
const clamp=(x,lo,hi)=>Math.max(lo,Math.min(x,hi));
const visible={};
let group,index,view="both",zoom=1,x=0,y=0,images,held=false,pan,request=0,pending=false;
const panels=()=>view==="both" ? ["t1","t2"] : [view];
const fmt=x=>x.toLocaleString("es",{minimumFractionDigits:1,maximumFractionDigits:1});

function describe() {
  const pair=group.pairs[index];
  for(const b of buttons) b.setAttribute("aria-pressed",String(b.dataset.view===view));
  $("names").replaceChildren(...panels().map(k=>{
    const node=document.createElement("span");
    node.textContent=k.toUpperCase()+" · Corte "+(pair[k]+1)+" de "+group[k].scans.length;
    return node;
  }));
  const pose=group.accepted ? "Planos próximos según el registro." :
      "Registro rechazado. Solo inspección independiente, sin fusión. Par aproximado según la cabecera.";
  $("info").classList.toggle("warn",!group.accepted || pair.distant);
  $("info").textContent=pose+" Separación central "+fmt(pair.gap)+" mm · ángulo "+fmt(group.angle)+"°."+
    (pair.distant?" Coincidencia espacial limitada.":"");
  $("counter").textContent="Par "+(index+1)+" de "+group.pairs.length;
  $("frame").setAttribute("aria-valuetext",$("counter").textContent);
  $("prev").disabled=index===0;
  $("next").disabled=index===group.pairs.length-1;
  $("frame").value=index;
  queue();
}

function geometry() {
  const width=canvas.clientWidth/panels().length, height=canvas.clientHeight;
  const maxWidth=Math.max(...panels().map(k=>group[k].width*group[k].spacing[0]));
  const maxHeight=Math.max(...panels().map(k=>group[k].height*group[k].spacing[1]));
  const scale=zoom*Math.min(width/maxWidth,height/maxHeight);
  return {width,height,maxWidth,maxHeight,scale};
}
function queue() {
  if(!pending) requestAnimationFrame(draw);
  pending=true;
}
function draw() {
  pending=false;
  $("zoom").textContent=Math.round(100*zoom)+" %";
  $("minus").disabled=zoom<=1;
  $("plus").disabled=zoom>=12;
  $("amount").textContent=$("opacity").value+" %";
  $("opacity").disabled=$("hide").checked;
  const {width,height,scale}=geometry();
  const pixel=Math.min(devicePixelRatio,3);
  const w=Math.round(canvas.clientWidth*pixel),h=Math.round(height*pixel);
  if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
  ctx.setTransform(pixel,0,0,pixel,0,0);
  ctx.clearRect(0,0,canvas.clientWidth,height);
  if(!images || !w || !h) return;
  panels().forEach((k,i)=>{
    const s=group[k],im=images[k];
    const sx=scale*s.spacing[0]*s.width,sy=scale*s.spacing[1]*s.height;
    const box=[(width-sx)/2-x*scale,(height-sy)/2-y*scale,sx,sy];
    ctx.save();
    ctx.translate(width*i,0);
    ctx.beginPath();ctx.rect(0,0,width,height);ctx.clip();
    ctx.drawImage(im.image,...box);
    if(!held && !$("hide").checked) {
      ctx.imageSmoothingEnabled=false;
      ctx.globalAlpha=$("opacity").valueAsNumber/100;
      for(const [family,layer] of im.layers) if(visible[family]) ctx.drawImage(layer,...box);
      ctx.globalAlpha=1;
    }
    ctx.font="600 12px system-ui";
    ctx.textAlign="center";ctx.textBaseline="middle";
    ctx.strokeStyle="#000";ctx.fillStyle="#fff";ctx.lineWidth=3;
    [[15,height/2],[width-15,height/2],[width/2,14],[width/2,height-14]].forEach(([u,v],j)=>{
      ctx.strokeText(s.sides[j],u,v);ctx.fillText(s.sides[j],u,v);
    });
    if(i){ctx.fillStyle=border;ctx.fillRect(0,0,1,height);}
    ctx.restore();
  });
}

async function decode(png,stack) {
  const im=new Image();
  im.src="data:image/png;base64,"+png;
  await im.decode();
  if(im.naturalWidth!==stack.width || im.naturalHeight!==stack.height) throw Error("Grid mismatch");
  return im;
}
async function chooseFrame(i) {
  const token=++request;
  index=clamp(i,0,group.pairs.length-1);
  const pair=group.pairs[index];
  images=null;
  $("message").textContent="Preparando imágenes…";
  describe();
  try {
    const rows=await Promise.all(["t1","t2"].map(async k=>{
      const stack=group[k],scan=stack.scans[pair[k]];
      const layers=await Promise.all(Object.entries(scan.layers).map(async ([family,img])=>
        [family,await decode(img,stack)]));
      return [k,{layers,image:await decode(scan.image,stack)}];
    }));
    if(token!==request) return;
    images=Object.fromEntries(rows);
    $("message").textContent="";
    queue();
  }catch{
    if(token===request) $("message").textContent="No se pudo leer este par. Prueba con otro.";
  }
}

function reset(){x=0;y=0;zoom=1;pan=null;queue();}
function chooseSeries() {
  group=groups[$("series").selectedIndex];
  $("frame").max=group.pairs.length-1;
  $("frame").disabled=group.pairs.length===1;
  reset();chooseFrame(Math.floor(group.pairs.length/2));
}
function move(u,v) {
  const {maxWidth,maxHeight}=geometry();
  x=clamp(u,-maxWidth/2,maxWidth/2);y=clamp(v,-maxHeight/2,maxHeight/2);
  queue();
}
function magnify(factor,e) {
  const old=geometry();
  zoom=clamp(zoom*factor,1,12);
  if(zoom===1) reset();
  else if(e&&old.scale) {
    const delta=1/old.scale-1/geometry().scale;
    move(x+(e.offsetX%old.width-old.width/2)*delta,y+(e.offsetY-old.height/2)*delta);
  }
  queue();
}

for(const [family,[title,color]] of Object.entries(legend)) {
  const label=document.createElement("label"),check=document.createElement("input"),swatch=document.createElement("i");
  check.type="checkbox";check.checked=visible[family]=true;
  check.onchange=()=>{visible[family]=check.checked;queue();};
  swatch.style.background=color;
  label.append(check,swatch,title);$("legend").append(label);
}
if(!Object.keys(legend).length) $("legend").textContent="Sin etiquetas musculares en estas pilas.";
for(const b of buttons) b.onclick=()=>{view=b.dataset.view;describe();};
$("plus").onclick=()=>magnify(1.3);
$("minus").onclick=()=>magnify(1/1.3);
$("reset").onclick=reset;
$("opacity").oninput=queue;
$("hide").onchange=queue;
$("series").onchange=chooseSeries;
$("prev").onclick=()=>chooseFrame(index-1);
$("next").onclick=()=>chooseFrame(index+1);
$("frame").oninput=()=>chooseFrame($("frame").valueAsNumber);
canvas.addEventListener("wheel",e=>{
  e.preventDefault();magnify(e.deltaY<0 ? 1.15 : 1/1.15,e);
},{passive:false});
canvas.ondblclick=e=>magnify(zoom>1 ? 1/zoom : 2,e);
canvas.onpointerdown=e=>{
  if(!e.isPrimary)return;
  canvas.setPointerCapture(e.pointerId);pan={x,y,cx:e.clientX,cy:e.clientY};
};
canvas.onpointermove=e=>{
  if(!pan || !e.isPrimary || zoom<=1)return;
  const {scale}=geometry();
  move(pan.x-(e.clientX-pan.cx)/scale,pan.y-(e.clientY-pan.cy)/scale);
};
canvas.onlostpointercapture=()=>{pan=null;};
window.onkeydown=e=>{
  if(e.altKey || e.ctrlKey || e.metaKey || e.target.matches("input,select"))return;
  if(e.key==="ArrowLeft")chooseFrame(index-1);
  else if(e.key==="ArrowRight")chooseFrame(index+1);
  else if(e.key==="+")magnify(1.3);
  else if(e.key==="-")magnify(1/1.3);
  else if(e.code==="Space"&&!e.target.matches("button")){held=true;queue();}
  else return;
  e.preventDefault();
};
window.onkeyup=e=>{if(e.code==="Space"){held=false;queue();}};
window.onblur=()=>{held=false;pan=null;queue();};
groups.forEach(g=>$("series").add(new Option("Grupo "+g.number)));
$("series").selectedIndex=Math.max(0,groups.findIndex(g=>g.accepted));
chooseSeries();
new ResizeObserver(queue).observe(canvas);
