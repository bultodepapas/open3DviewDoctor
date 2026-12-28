"use strict";
const $ = id => document.getElementById(id);
const stacks = JSON.parse($("payload").textContent);
$("payload").remove();
$("slab").parentElement.hidden=!stacks.some(s=>s.thickness);
const clamp = (x,a,b) => Math.min(Math.max(x,a),b);
const styles = getComputedStyle(document.body);
const colors = ["--v4","--v5"].map(k => styles.getPropertyValue(k));
const discs = [...new Set(stacks.flatMap(s => Object.keys(s.levels)))];
const rank = name => "CTLS".indexOf(name[0])*100 + parseInt(name.slice(1),10);
discs.sort((a,b) => rank(a)-rank(b));
discs.forEach(d => $("disc").add(new Option(d)));
const modes = document.querySelectorAll("[data-mode]");
let level, views, available, split=false, selected=0, reversed=false, mode="both";
// Start on a caudal disc where a transverse image is available. Respect an explicit choice.
const withAxial = discs.filter(d => stacks.some(s => s.name.startsWith("ax") && s.levels[d]?.central));
const desired = new URLSearchParams(location.search).get("nivel");
$("disc").value = discs.find(d => d.replace("–","-") === desired) ||
  withAxial[Math.floor(withAxial.length/2)] || discs[0];
let peek=false, zoom=1, full=false, focus=null;
const panels = [0,1].map(i => {
  const root = $("panel").content.firstElementChild.cloneNode(true);
  document.querySelector("main").append(root);
  root.setAttribute("aria-label","Vista "+(i+1));
  const find = s => root.querySelector(s);
  const canvas = find("canvas");
  return {root,canvas,ctx:canvas.getContext("2d"),series:find("select"),compare:find(".compare"),
    title:find("strong"),range:find("input"),prev:find(".prev"),next:find(".next"),
    count:find("output"),message:find("p"),badge:find(".badge"),flag:find(".flag")};
});
const shown = i => views[split ? selected : i];
const plane = s => s.name.startsWith("ax") ? "ax" : s.name==="cross" ? "cor" : "sag";
const order = s => s.levels[level].central ? ["sag","ax","cor"].indexOf(plane(s)) : 3;
const axes = () => new Set(available.map(plane));
function choices(i) {
  if(split) return available;
  const first = axes().values().next().value;
  return available.filter(s => (plane(s)===first)===(i===0));
}
function frameState(stack) {
  const frames = stack.frames.filter(f => level in f.discs);
  const bounds = stack.levels[level];
  const pos = frames.findIndex(f => f.k===bounds.start);
  return {stack,frames,bounds,pos,pan:[0,0]};
}
function selectLevel() {
  level = $("disc").value;
  available = stacks.filter(s => level in s.levels);
  available.sort((a,b) => order(a)-order(b) ||
    (plane(a)==="ax" ? b.levels[level].field-a.levels[level].field : 0));
  $("up").disabled = $("disc").selectedIndex===0;
  $("down").disabled = $("disc").selectedIndex===discs.length-1;
  $("planes").disabled = axes().size<2;
  if($("planes").disabled) split=true;
  const old = views;
  views = [0,1].map(i => {
    const items = choices(i);
    const last = old?.[i]?.stack;
    const previous = last && plane(last)==="ax" ? items.find(s => plane(s)==="ax" && s.levels[level].central)
      : items.find(s => s===last);
    return frameState(previous || items[0]);
  });
  full=false;
  refresh();
}
function setLayout(compare, active=selected) {
  selected=active;
  split=compare;
  reversed=false;
  $("only").checked=false;
  if(!split) {
    const current = views[selected];
    const others = views.filter(v => v!==current);
    views = [0,1].map(i => {
      const items = choices(i);
      return [current,...others].find(v => items.includes(v.stack)) || frameState(items[0]);
    });
    selected=views.indexOf(current);
  }
  refresh();
}
function versions(i) {
  if(peek || (split ? $("only").checked : mode==="rm")) return [];
  if(split) return [reversed ? 1-i : i];
  return mode==="both" ? [0,1] : [mode==="4" ? 0 : 1];
}
function overlays() {
  modes.forEach(b => b.setAttribute("aria-pressed",!peek && mode===b.dataset.mode));
  $("scope").hidden = !$("arc").checked;
  $("slabNote").hidden = !$("slab").checked || !versions(0).length;
  panels.forEach((p,i) => {
    const {frames,pos,stack} = shown(i), paths=frames[pos].discs[level];
    const layers = versions(i);
    p.badge.textContent = level+" · "+(layers.length ? layers.map(j => "V"+(j+4)).join(" + ") : "Solo RM");
    p.badge.style.color = layers.length===1 ? colors[layers[0]] : "";
    const missing = layers.filter(j => !paths[j]);
    const slabOnly = layers.filter(j => paths[j]?.shadow && !paths[j].line);
    const absent = layers.filter(j => paths[j]?.line && !paths[j].arc);
    const flags = [];
    const shade=layers.at(-1);
    if($("slab").checked && layers.length && paths[shade]) {
      flags.push(paths[shade].shadow ? "Sombra V"+(4+shade)+" · "+stack.thickness.toLocaleString("es")+" mm" :
        "Sin ocupación visible");
    }
    const labels = ids => ids.map(j => "V"+(j+4)).join(" y ");
    if(slabOnly.length) {
      flags.push("Sin sección central en "+labels(slabOnly));
      if(!slabOnly.includes(shade)) flags.push("Elige "+labels(slabOnly));
      if(!$("slab").checked) flags.push("Activa «Grosor del corte»");
    }
    if(missing.length) flags.push("Sin contorno en "+labels(missing));
    if($("arc").checked && absent.length) flags.push("Sin sección del canal en "+labels(absent));
    p.flag.textContent = flags.join(" · ");
    p.flag.hidden = !flags.length;
    p.canvas.setAttribute("aria-label",p.badge.textContent+", "+stack.title+", "+p.count.textContent+
      ". Usa las flechas para cambiar de corte.");
  });
  draw();
}
function refresh() {
  focus=null;
  $("planes").setAttribute("aria-pressed",!split);
  $("versions").setAttribute("aria-pressed",split);
  $("linked").hidden=$("raw").hidden=!split;
  $("model").hidden=$("guide").parentElement.hidden=split;
  panels.forEach((p,i) => {
    const items=choices(i);
    const {stack,pos,frames}=shown(i);
    const frame=frames[pos];
    p.series.replaceChildren(...items.map(s => new Option(
      s.levels[level].central ? s.title : "Axial G"+s.name.slice(2)+" · Solo grosor"
    )));
    p.series.selectedIndex=items.indexOf(stack);
    p.series.setAttribute("aria-label","Serie de la vista "+(i+1));
    p.series.disabled=items.length<2;
    p.compare.hidden=split;
    p.title.hidden=!split;
    if(split) p.title.textContent="V"+(4+(reversed?1-i:i));
    p.range.max=frames.length-1;
    p.range.value=pos;
    p.range.disabled=frames.length===1;
    p.prev.disabled=pos===0;
    p.next.disabled=pos===frames.length-1;
    p.count.textContent="Corte "+(frame.k+1)+" de "+stack.shape[2];
    p.range.setAttribute("aria-valuetext",p.count.textContent);
    p.range.setAttribute("aria-label","Cortes que atraviesan "+level+" en "+stack.title);
    if(p.frame!==frame) {
      p.frame=frame;
      p.image=null;
      p.message.hidden=false;
      p.message.textContent="Preparando el corte…";
      const image=new Image();
      image.src="data:image/png;base64,"+frame.png;
      image.decode().then(() => {
        if(p.frame!==frame) return;
        if(image.naturalWidth!==stack.shape[0]||image.naturalHeight!==stack.shape[1]) throw Error();
        p.image=image;
        p.message.hidden=true;
        draw();
      }).catch(() => {
        if(p.frame===frame) p.message.textContent="No se pudo abrir la imagen. Prueba otro corte.";
      });
    }
  });
  overlays();
}

// Intersect two native planes in relative coordinates. Clip to both finite image fields.
function intersection(a,b) {
  const A=a.stack, B=b.stack;
  const m=B.index.map(row => row.map((_,j) => row.reduce((s,c,i) => s+c*A.grid[i][j],0)));
  const z=a.frames[a.pos].k;
  const [u,v,w,r]=m[2], d=u*u+v*v;
  if(d<1e-10) return null;
  const t=(b.frames[b.pos].k-w*z-r)/d;
  const p=[u*t,v*t], q=[-v,u];
  let lo=-Infinity,hi=Infinity;
  function clip(start,step,size) {
    if(Math.abs(step)<1e-10) {
      if(start<-.5 || start>size-.5) hi=-Infinity;
      return;
    }
    const left=(-.5-start)/step, right=(size-.5-start)/step;
    lo=Math.max(lo,Math.min(left,right));
    hi=Math.min(hi,Math.max(left,right));
  }
  for(let j=0;j<2;j++) {
    clip(p[j],q[j],A.shape[j]);
    const [x,y,k,h]=m[j];
    clip(x*p[0]+y*p[1]+k*z+h,x*q[0]+y*q[1],B.shape[j]);
  }
  return lo<hi ? [p[0]+lo*q[0],p[1]+lo*q[1],p[0]+hi*q[0],p[1]+hi*q[1]] : null;
}

function unpack(path,key) {
  if(typeof path[key]==="string") {
    const bytes = Uint8Array.from(atob(path[key]),c=>c.charCodeAt(0));
    path[key]=new Float32Array(bytes.buffer);
  }
  return path[key];
}

function shadow(path,j) {
  if(!path.tint) {
    const [x,y,w,h,alpha]=path.shadow;
    const tile=document.createElement("canvas");
    tile.width=w;tile.height=h;
    const ctx=tile.getContext("2d"), pixels=ctx.createImageData(w,h), bytes=atob(alpha);
    for(let n=0;n<bytes.length;n++) pixels.data[4*n+3]=bytes.charCodeAt(n);
    ctx.putImageData(pixels,0,0);
    ctx.globalCompositeOperation="source-in";
    ctx.fillStyle=colors[j];
    ctx.fillRect(0,0,w,h);
    path.tint={tile,x,y,w,h};
  }
  return path.tint;
}

function render(p,i,scale) {
  const {canvas,ctx:g,image}=p;
  const {stack,pan,bounds,frames,pos}=shown(i);
  const [nx,ny]=stack.shape, [sx,sy]=stack.spacing;
  const w=canvas.clientWidth, h=canvas.clientHeight, pixelRatio=Math.min(devicePixelRatio,3);
  if(!w||!h) return;
  if(canvas.width!==Math.round(w*pixelRatio)) canvas.width=Math.round(w*pixelRatio);
  if(canvas.height!==Math.round(h*pixelRatio)) canvas.height=Math.round(h*pixelRatio);
  g.setTransform(pixelRatio,0,0,pixelRatio,0,0);
  g.clearRect(0,0,w,h);
  if(!image) return;
  const cx=(full ? nx/2 : bounds.center[0]+.5)*sx-pan[0];
  const cy=(full ? ny/2 : bounds.center[1]+.5)*sy-pan[1];
  p.scale=scale;
  const paths=frames[pos].discs[level];
  function paint(factor=1,px=0,py=0) {
    const ax=scale*factor*sx, ay=scale*factor*sy;
    const left=(w/2-cx*scale-px)*factor+px, top=(h/2-cy*scale-py)*factor+py;
    g.drawImage(image,left,top,nx*ax,ny*ay);
    function stroke(lines,color,width,dashed=false) {
      if(!lines) return;
      g.beginPath();
      for(let n=0;n<lines.length;n+=4) {
        g.moveTo(left+(lines[n]+.5)*ax,top+(lines[n+1]+.5)*ay);
        g.lineTo(left+(lines[n+2]+.5)*ax,top+(lines[n+3]+.5)*ay);
      }
      g.lineCap="round";g.strokeStyle=color;g.lineWidth=width;
      if(dashed) g.setLineDash([6,6]);
      g.stroke();
      g.setLineDash([]);
    }
    const layers=versions(i);
    const shade=layers.at(-1);
    if($("slab").checked && layers.length && paths[shade]?.shadow) {
      const {tile,x,y,w,h}=shadow(paths[shade],shade);
      g.save();
      g.globalAlpha=.42;
      g.drawImage(tile,left+x*ax,top+y*ay,w*ax,h*ay);
      g.restore();
    }
    if(layers.length && !split && $("guide").checked) {
      stroke(intersection(shown(i),shown(1-i)),"#ffe7b0",1.35,true);
    }
    // The wider V4 trace remains visible beneath V5 where both coincide.
    for(const j of layers) {
      if(!paths[j]?.line) continue;
      const wide=layers.length===2 && j===0;
      stroke(unpack(paths[j],"line"),colors[j],wide?4:1.75);
      if($("arc").checked) stroke(unpack(paths[j],"arc"),colors[j],wide?7:4);
    }
  }
  paint();
  if(focus && (split || focus.i===i) && $("lens").checked) {
    const x=focus.x*w, y=focus.y*h, radius=Math.min(w/4,h/3,110);
    g.save();
    g.beginPath();g.arc(x,y,radius,0,2*Math.PI);g.clip();
    g.fillStyle="#000";g.fillRect(0,0,w,h);
    paint(3,x,y);
    g.restore();
    g.beginPath();g.arc(x,y,radius,0,2*Math.PI);
    g.lineWidth=4;g.strokeStyle="#000b";g.stroke();
    g.lineWidth=1.5;g.strokeStyle="#fff";g.stroke();
  }
  g.font="600 12px system-ui";
  g.textAlign="center";g.textBaseline="middle";g.lineWidth=3;
  g.strokeStyle="#000";g.fillStyle="#fff";
  const text=(s,x,y)=>{g.strokeText(s,x,y);g.fillText(s,x,y);};
  [[15,h/2],[w-15,h/2],[w/2,15],[w/2,h-15]].forEach(([x,y],j) => text(stack.sides[j],x,y));
  const mm=[50,20,10,5,2,1,.5].find(n=>n*scale<w*.23);
  if(mm) {
    const x=18+mm*scale, y=h-15;
    g.beginPath();g.moveTo(18,y-4);g.lineTo(18,y);g.lineTo(x,y);g.lineTo(x,y-4);
    g.stroke();g.lineWidth=1.2;g.strokeStyle="#fff";g.stroke();g.lineWidth=3;g.strokeStyle="#000";
    text(mm.toLocaleString("es")+" mm",(18+x)/2,y-14);
  }
}
function draw() {
  if(!views) return;
  $("zoom").textContent=Math.round(100*zoom)+" %";
  $("minus").disabled=zoom<=.35;
  $("plus").disabled=zoom>=8;
  const scale=Math.min(...panels.map(({canvas:c},i)=>{
    const {stack,bounds}=shown(i);
    const [w,h]=[c.clientWidth,c.clientHeight];
    if(full) return Math.min(w/(stack.shape[0]*stack.spacing[0]),h/(stack.shape[1]*stack.spacing[1]));
    return Math.min(w,h)/Math.max(42,bounds.span*1.6);
  }))*zoom;
  panels.forEach((p,i)=>render(p,i,scale));
}
function magnify(factor) {
  zoom=clamp(zoom*factor,.35,8);
  draw();
}
function step(i,n) {
  const v=shown(i);
  const next=clamp(n,0,v.frames.length-1);
  if(next===v.pos) return;
  v.pos=next;
  refresh();
}
function home(all) {
  full=all;zoom=1;
  views.forEach(v=>v.pan=[0,0]);
  draw();
}
panels.forEach((p,i)=>{
  p.compare.onclick=()=>setLayout(true,i);
  p.series.onchange=()=>{
    views[split ? selected : i]=frameState(choices(i)[p.series.selectedIndex]);
    refresh();
  };
  p.prev.onclick=()=>step(i,shown(i).pos-1);
  p.next.onclick=()=>step(i,shown(i).pos+1);
  p.range.oninput=()=>step(i,p.range.valueAsNumber);
  const c=p.canvas;
  let drag;
  function lens(e) {
    focus={i,x:e.offsetX/c.clientWidth,y:e.offsetY/c.clientHeight};
    draw();
  }
  c.onpointerdown=e=>{
    if(!e.isPrimary || e.button!==0 || !p.image) return;
    c.focus({preventScroll:true});
    c.setPointerCapture(e.pointerId);
    if($("lens").checked) return lens(e);
    drag={x:e.clientX,y:e.clientY,pan:shown(i).pan.slice()};
  };
  c.onpointermove=e=>{
    if(!e.isPrimary) return;
    if($("lens").checked) return lens(e);
    if(!drag || !c.hasPointerCapture(e.pointerId)) return;
    const view=shown(i);
    view.pan=[drag.pan[0]+(e.clientX-drag.x)/p.scale,drag.pan[1]+(e.clientY-drag.y)/p.scale];
    draw();
  };
  c.onlostpointercapture=()=>{drag=null;};
  c.onpointerleave=()=>{if(focus){focus=null;draw();}};
  c.addEventListener("wheel",e=>{
    if(e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    magnify(e.deltaY<0?1.15:1/1.15);
  },{passive:false});
  c.onkeydown=e=>{
    if(e.key==="ArrowLeft"||e.key==="ArrowRight") {
      e.preventDefault();
      step(i,shown(i).pos+(e.key==="ArrowRight"?1:-1));
    }
  };
  new ResizeObserver(draw).observe(c);
});
$("disc").onchange=selectLevel;
$("up").onclick=()=>{$("disc").selectedIndex--;selectLevel();};
$("down").onclick=()=>{$("disc").selectedIndex++;selectLevel();};
$("planes").onclick=()=>setLayout(false);
$("versions").onclick=()=>setLayout(true);
$("slab").onchange=$("guide").onchange=$("arc").onchange=$("only").onchange=overlays;
$("lens").onchange=()=>{
  document.body.classList.toggle("magnify",$("lens").checked);
  focus=null;draw();
};
$("minus").onclick=()=>magnify(1/1.3);
$("plus").onclick=()=>magnify(1.3);
$("reset").onclick=()=>home(false);
$("fit").onclick=()=>home(true);
modes.forEach(b=>b.onclick=()=>{mode=b.dataset.mode;overlays();});
window.addEventListener("keydown",e=>{
  if(e.altKey||e.metaKey||e.ctrlKey) return;
  if(e.key.toLowerCase()==="v") {
    if(e.repeat) return;
    if(split) {reversed=!reversed;refresh();}
    else {mode=mode==="5"?"4":"5";overlays();}
  } else if(e.code==="Space" && !e.target.matches("button:focus-visible,select,input[type=checkbox]")) {
    if(!peek) {peek=true;overlays();}
  } else if(e.key==="+" || e.key==="-") magnify(e.key==="+"?1.3:1/1.3);
  else return;
  e.preventDefault();
});
function release() {
  if(peek) {peek=false;overlays();}
}
window.addEventListener("keyup",e=>{if(e.code==="Space") release();});
window.addEventListener("blur",release);
selectLevel();
