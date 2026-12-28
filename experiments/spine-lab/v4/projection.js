"use strict";
const $ = id => document.getElementById(id);
const stacks = JSON.parse($("payload").textContent).filter(s => s.scans.length);
$("payload").remove();
const canvas = document.querySelector("canvas"), ctx = canvas.getContext("2d");
const buttons = [...document.querySelectorAll("[data-view]")];
const clamp = (x,lo,hi) => Math.min(hi, Math.max(lo,x));
const border = getComputedStyle(document.body).getPropertyValue("--ui-border-strong");
let series, frame, images, loadId = 0, version = "final";
let view = matchMedia("(max-width:650px)").matches ? "original" : "all";
let x, y, zoom, pan, cursor, held = false, pending = false;
const panels = () => view === "all" ? ["original","model","error"] : [view];

function describe() {
  const v = version === "final" ? "V4" : "V3";
  const labels = {original: "RM original", model: "Proyección · " + v, error: "Diferencia · " + v};
  $("names").replaceChildren(...panels().map(p => {
    const label = document.createElement("span");
    label.textContent = labels[p];
    return label;
  }));
  for (const b of buttons) b.setAttribute("aria-pressed",b.dataset.view === view);
  for (const name of ["prior","final"]) $(name).setAttribute("aria-pressed",version === name);
  $("outline").disabled = !panels().includes("original");
  $("pointer").disabled = view !== "all";
  $("legend").hidden = !panels().includes("error");
  cursor = null;
  queue();
}

function geometry() {
  const width = canvas.clientWidth / panels().length, height = canvas.clientHeight;
  const sx = zoom * Math.min(width / series.width,height / (series.height * series.aspect));
  return {width,height,sx,sy:sx * series.aspect};
}

function queue() {
  if (!pending) requestAnimationFrame(draw);
  pending = true;
}

function draw() {
  pending = false;
  if (!series) return;
  $("zoom").textContent = Math.round(100 * zoom) + " %";
  $("minus").disabled = zoom <= 1;
  $("plus").disabled = zoom >= 12;
  const {width,height,sx,sy} = geometry();
  const ratio = Math.min(devicePixelRatio, 3);
  const w = Math.round(canvas.clientWidth * ratio), h = Math.round(height * ratio);
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  ctx.setTransform(ratio,0,0,ratio,0,0);
  ctx.clearRect(0,0,canvas.clientWidth,height);
  if (!images || !w || !h) return;
  const key = version === "final" ? "Final" : "Prior";
  const fields = {original: "original", model: version, error: "error" + key};
  const left = width/2 - x*sx, top = height/2 - y*sy;
  const box = [left,top,series.width*sx,series.height*sy];
  panels().forEach((panel,i) => {
    ctx.save();
    ctx.translate(i*width,0);
    ctx.beginPath();
    ctx.rect(0,0,width,height);
    ctx.clip();
    ctx.drawImage(images[fields[panel]], ...box);
    if (panel === "original" && $("outline").checked && !held) {
      ctx.drawImage(images["outline" + key], ...box);
    }
    if (cursor && $("pointer").checked && view === "all") {
      const [u,v] = cursor;
      if (u >= left && u <= left+box[2] && v >= top && v <= top+box[3]) {
        ctx.beginPath();
        ctx.moveTo(u-15,v); ctx.lineTo(u-4,v);
        ctx.moveTo(u+4,v); ctx.lineTo(u+15,v);
        ctx.moveTo(u,v-15); ctx.lineTo(u,v-4);
        ctx.moveTo(u,v+4); ctx.lineTo(u,v+15);
        ctx.lineWidth=3; ctx.strokeStyle="#000"; ctx.stroke();
        ctx.lineWidth=1.5; ctx.strokeStyle="#fff"; ctx.stroke();
      }
    }
    ctx.textAlign="center";
    ctx.textBaseline="middle";
    ctx.font="600 12px system-ui";
    ctx.lineWidth=3;
    ctx.strokeStyle="#000";
    ctx.fillStyle="#fff";
    [[14,height/2],[width-14,height/2],[width/2,14],[width/2,height-14]].forEach(([a,b],j) => {
      ctx.strokeText(series.sides[j],a,b); ctx.fillText(series.sides[j],a,b);
    });
    if (i) {ctx.fillStyle=border; ctx.fillRect(0,0,1,height);}
    ctx.restore();
  });
}

function image(png) {
  const img = new Image();
  img.src = "data:image/png;base64," + png;
  return img.decode().then(() => img);
}

async function selectFrame(i) {
  const id = ++loadId;
  frame = clamp(i,0,series.scans.length-1);
  const scan = series.scans[frame];
  $("prev").disabled = frame === 0;
  $("next").disabled = frame === series.scans.length-1;
  $("frame").value = frame;
  $("counter").textContent = "Corte " + scan.index;
  $("frame").setAttribute("aria-valuetext",$("counter").textContent);
  images = null;
  $("message").textContent = "Preparando imágenes…";
  queue();
  try {
    const fields = ["original","prior","final","outlinePrior","outlineFinal","errorPrior","errorFinal"];
    const decoded = await Promise.all(fields.map(k => image(scan[k])));
    if (id !== loadId) return;
    if (decoded.some(im => im.naturalWidth !== series.width || im.naturalHeight !== series.height)) {
      throw Error("Grid mismatch");
    }
    images = Object.fromEntries(fields.map((name,j) => [name,decoded[j]]));
    $("message").textContent = "";
    queue();
  } catch {
    if (id === loadId) $("message").textContent = "No se pudo leer este corte. Prueba con otro.";
  }
}

function reset() {
  x=series.width/2; y=series.height/2; zoom=1; cursor=null;
  queue();
}

function selectSeries() {
  series=stacks[$("series").selectedIndex];
  $("frame").max=series.scans.length-1;
  $("frame").disabled=series.scans.length===1;
  reset();
  selectFrame(Math.floor(series.scans.length/2));
}

function magnify(multiplier,event) {
  const old=geometry();
  zoom=clamp(zoom*multiplier,1,12);
  const next=geometry();
  if (zoom===1) reset();
  else if (event && old.sx) {
    const dx=event.offsetX%old.width-old.width/2, dy=event.offsetY-old.height/2;
    x=clamp(x+dx*(1/old.sx-1/next.sx),0,series.width);
    y=clamp(y+dy*(1/old.sy-1/next.sy),0,series.height);
  }
  queue();
}

function start() {
  stacks.forEach(s => $("series").add(new Option(s.title)));
  $("series").onchange=selectSeries;
  $("prev").onclick=() => selectFrame(frame-1);
  $("next").onclick=() => selectFrame(frame+1);
  $("frame").oninput=() => selectFrame($("frame").valueAsNumber);
  $("plus").onclick=() => magnify(1.3);
  $("minus").onclick=() => magnify(1/1.3);
  $("reset").onclick=reset;
  $("outline").onchange=queue;
  $("pointer").onchange=queue;
  for (const b of buttons) b.onclick=() => {view=b.dataset.view; describe();};
  for (const name of ["prior","final"]) $(name).onclick=() => {version=name; describe();};

  canvas.addEventListener("wheel", e => {
    e.preventDefault();
    magnify(e.deltaY<0 ? 1.15 : 1/1.15,e);
  }, {passive:false});
  canvas.ondblclick=e => magnify(zoom>1 ? 1/zoom : 2,e);
  canvas.onpointerdown=e => {
    if (!e.isPrimary) return;
    canvas.setPointerCapture(e.pointerId);
    pan={x,y,cx:e.clientX,cy:e.clientY};
  };
  canvas.onpointermove=e => {
    if (!e.isPrimary) return;
    const {width,sx,sy}=geometry();
    cursor=[e.offsetX%width,e.offsetY];
    if (pan && zoom>1) {
      x=clamp(pan.x-(e.clientX-pan.cx)/sx,0,series.width);
      y=clamp(pan.y-(e.clientY-pan.cy)/sy,0,series.height);
    }
    queue();
  };
  canvas.onpointerleave=() => {cursor=null; queue();};
  canvas.onlostpointercapture=() => {pan=null;};
  window.onkeydown=e => {
    if (e.ctrlKey || e.altKey || e.metaKey || e.target.matches("input,select")) return;
    if (e.key==="ArrowLeft") selectFrame(frame-1);
    else if (e.key==="ArrowRight") selectFrame(frame+1);
    else if (e.key==="+") magnify(1.3);
    else if (e.key==="-") magnify(1/1.3);
    else if (e.code==="KeyV") {
      if (!e.repeat) {version=version==="prior" ? "final" : "prior"; describe();}
    } else if (e.code==="Space" && !e.target.matches("button")) {
      held=true; queue();
    } else return;
    e.preventDefault();
  };
  window.onkeyup=e => {if(e.code==="Space"){held=false; queue();}};
  window.onblur=() => {held=false; pan=null; cursor=null; queue();};
  selectSeries();
  describe();
  new ResizeObserver(queue).observe(canvas);
}
if (stacks.length) start();
else {
  $("message").textContent="Sin cortes disponibles. Revisa las series seleccionadas.";
  document.querySelectorAll("button,input,select").forEach(el => el.disabled=true);
}
