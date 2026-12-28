"""Build a standalone Spanish comparison page from verified local DX previews."""

import json
import math
import re
import sys
from pathlib import Path

from PIL import Image

from trasluz.core.hashing import sidecar_path, verify_sidecar, write_sidecar

_VIEWS = {"AP", "PA", "LL", "RL", "LAT", "RLD", "LLD", "RAO", "LAO", "RPO", "LPO", "OBL"}


def _check(path):
    for item in (path, sidecar_path(path)):
        if item.is_symlink() or not item.is_file():
            raise ValueError("Expected a regular file with a SHA-256 sidecar")
    verify_sidecar(path)


def _load(folder):
    results = folder / "results.json"
    _check(results)
    rows = json.loads(results.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected at least one projection")
    views = []
    for row in rows:
        # Copy only display fields. No original digests or arbitrary DICOM strings.
        size = row["size"]
        if (
            not isinstance(size, list)
            or len(size) != 2
            or any(type(x) is not int or x <= 0 for x in size)
        ):
            raise ValueError("Invalid preview dimensions")
        pct = float(row["edge_pct"])
        if not math.isfinite(pct) or not 0 <= pct <= 100:
            raise ValueError("Invalid edge fraction")
        view = row.get("view")
        entry = {"size": size, "edge_pct": pct, "view": view if view in _VIEWS else ""}
        match = re.fullmatch(r"(view-[0-9]{3,})\.png", row["file"])
        if not match:
            raise ValueError("Unexpected preview name")
        for key, suffix in [("file", ""), ("detail", "-detail"), ("edges", "-edges")]:
            name = match[1] + suffix + ".png"
            if row[key] != name:
                raise ValueError("Mismatched preview set")
            path = folder / name
            _check(path)
            with Image.open(path) as image:
                if image.format != "PNG" or image.mode != "L" or list(image.size) != size:
                    raise ValueError("Preview does not match the recorded grayscale grid")
                image.verify()
            entry[key] = name
        views.append(entry)
    return views


_PAGE = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Comparar radiografías · Trasluz</title>
<style>
:root{color-scheme:dark;--bg:#0b1015;--panel:#111920;--border:#29363f;--ink:#f1f6fa;
 --sub:#a3b6c3;--teal:#55edcf;--active:#193e3d;font:14px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);height:100vh;height:100dvh;
 display:grid;grid-template-rows:auto minmax(300px,1fr) auto;gap:12px;padding:12px clamp(10px,1.5vw,26px)}
header,.bar,.controls,footer,button,a,.modes,.zoom,.readout,.opacity{display:flex;align-items:center}
header,footer,.bar,.controls{justify-content:space-between;gap:12px}
header{padding:2px 0}h1{font-size:clamp(16px,1.45vw,22px);letter-spacing:-.025em;margin:0 auto 0 0;font-weight:600}
button,a,select{font:inherit;color:var(--ink);background:transparent;cursor:pointer;border:1px solid var(--border);
 border-radius:8px;min-height:34px;padding:0 11px;white-space:nowrap;gap:7px;text-decoration:none}
button:hover,a:hover,select:hover{background:#23303b;border-color:#536371}
button:focus-visible,a:focus-visible,select:focus-visible,input:focus-visible,.stage:focus-visible{
 outline:2px solid var(--teal);outline-offset:-2px}
button,a,select,.readout{font-size:13px;font-weight:500}select{max-width:100%;min-width:0;padding:0 7px;background:#17222b}
svg{width:17px;height:17px;flex:none;fill:none;stroke:currentColor;stroke-linecap:round;stroke-linejoin:round;stroke-width:1.7}
.defs{width:0;height:0;position:absolute}
.tag{font-size:11px;color:var(--teal);border:1px solid #30635b;border-radius:5px;padding:2px 6px;letter-spacing:.07em}
main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));grid-template-rows:minmax(0,1fr);gap:12px}
article{display:grid;grid-template-rows:auto minmax(0,1fr) auto;min-width:0;min-height:0;
 border:1px solid var(--border);border-radius:14px;overflow:hidden;background:var(--panel)}
.bar,.controls{padding:10px 12px;gap:8px}.letter{color:var(--teal);font-weight:650;margin:0 2px}
.modes{margin-left:auto;border:1px solid var(--border);padding:2px;background:var(--bg);border-radius:9px}
.modes button{color:var(--sub);border:0;min-height:30px;border-radius:6px;padding:0 10px}
.modes button[aria-pressed=true]{color:var(--teal);background:var(--active)}
.stage{position:relative;background:#030507;overflow:hidden;isolation:isolate;touch-action:none;
 user-select:none;-webkit-user-select:none;outline:none;border-block:1px solid var(--border)}
.stage.large{cursor:grab}.stage.drag{cursor:grabbing}
.picture{position:absolute;left:0;top:0;transform-origin:0 0;pointer-events:none}
.picture img{position:absolute;inset:0;width:100%;height:100%;display:block}
.picture .mask{filter:url(#tint)}[hidden]{display:none!important}
.status,.pct{position:absolute;left:12px;bottom:12px;background:#091016ef;border:1px solid var(--border);
 border-radius:7px;padding:5px 9px;color:var(--sub);font-size:12px;pointer-events:none}
.pct{color:var(--teal)}.status{color:#ffd7af}
.controls{padding-block:8px;min-height:50px}
.readout,.opacity,.pct{font-variant-numeric:tabular-nums}
.readout,.opacity{min-width:0;color:var(--sub);font-size:12px}
.opacity{gap:8px;flex:1}.opacity input{min-width:42px;width:clamp(50px,7vw,125px);accent-color:var(--teal);cursor:pointer}
.opacity output{min-width:34px;color:var(--ink)}.zoom{gap:4px;margin-left:auto}
.zoom button{padding:0 8px;min-height:32px}.zoom .fit{margin-left:5px}.scale{text-align:center;min-width:57px;font-size:12px;font-variant-numeric:tabular-nums}
footer{color:var(--sub);font-size:12px;gap:20px}footer p{margin:0}footer strong{color:var(--teal);font-weight:500}
.hint{text-align:right;max-width:33%}
@media(max-width:1000px){
 .modes button{padding:0 7px;font-size:12px}.bar,.controls{padding:7px;gap:5px}
 .fit span,.opacity span,.hint{display:none}.opacity input{flex:1;max-width:105px}
 .opacity::before{content:"Opacidad"}.zoom .fit{margin-left:0}
}
@media(max-width:800px) and (orientation:portrait){
 body{grid-template-rows:auto minmax(480px,1fr) auto;padding:7px;gap:7px}
 main{grid-template-columns:minmax(0,1fr);grid-template-rows:repeat(2,minmax(0,1fr));gap:7px}
}
@media(max-width:650px),(max-height:530px){
 body{gap:6px;padding:6px;grid-template-rows:auto minmax(210px,1fr) auto}
 header{gap:7px}.tag,header .reset span{display:none}header button,header a{padding:0 8px}
 .bar,.controls{padding:4px 6px}.controls{min-height:40px}footer{font-size:11px}
 .modes button{padding:0 6px;font-size:11px}select{font-size:12px;padding:0 3px}
 .zoom{gap:2px}.zoom button{padding:0 7px}.scale{min-width:49px}
 .opacity{gap:4px}.opacity::before{color:var(--teal);font-size:11px}.opacity output{min-width:28px}
 .pct{padding:2px 6px;bottom:5px;left:5px}main{gap:6px}
}
@media(max-width:650px) and (orientation:portrait){body{grid-template-rows:auto minmax(410px,1fr) auto}}
@media(max-width:355px),(max-width:705px) and (orientation:landscape){
 .letter{display:none}.bar{gap:3px}.modes button{padding:0 4px}.opacity::before{display:none}
 .fullscreen{display:none}
}
</style>
</head>
<body>
<svg class="defs" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">
 <defs>
  <filter id="tint" color-interpolation-filters="sRGB" x="0" y="0" width="100%" height="100%">
   <feColorMatrix type="matrix" values="0 0 0 0 .21  0 0 0 0 1  0 0 0 0 .83  1 0 0 0 0"/>
  </filter>
  <symbol id="reset" viewBox="0 0 24 24"><path d="M3 5v6h6M3.5 10A9 9 0 1 1 5 18"/></symbol>
  <symbol id="fit" viewBox="0 0 24 24"><path d="M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5"/></symbol>
 </defs>
</svg>
<header>
 <a href="../transfer10/index.html"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M20 12H4m7-7-7 7 7 7"/></svg>Inicio</a>
 <span class="tag">2D</span><h1>Comparar radiografías</h1>
 <button class="fullscreen" hidden aria-label="Pantalla completa" title="Pantalla completa"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5M4 4l5 5m11-5-5 5M4 20l5-5m11 5-5-5"/></svg></button>
 <button class="reset" aria-label="Restablecer ambos paneles" title="Restablecer ambos paneles"><svg aria-hidden="true"><use href="#reset"/></svg><span>Restablecer</span></button>
</header>
<main aria-label="Dos paneles independientes"></main>
<footer>
 <p>Proyecciones independientes, sin posición 3D ni escala del paciente. El modo Detalle realza el contraste local.
 <strong>Los bordes en turquesa</strong> indican cambios de contraste presentes a dos escalas. No identifican estructuras.</p>
 <p class="hint">Arrastra para mover. Usa la rueda o dos dedos para ampliar. Doble clic para ajustar.</p>
</footer>
<template id="pane">
 <article>
  <div class="bar">
   <span class="letter"></span><select></select>
   <div class="modes" role="group" aria-label="Visualización">
    <button data-mode="file" title="Proyección presentada en escala de grises">Presentada</button>
    <button data-mode="detail" title="Contraste local realzado">Detalle</button>
    <button data-mode="edges" title="Bordes persistentes sobre la imagen presentada">Bordes</button>
   </div>
  </div>
  <div class="stage" tabindex="0" role="group">
   <div class="picture"><img class="base" alt=""><img class="mask" alt="" hidden></div>
   <span class="pct" hidden></span><span class="status" role="status" hidden></span>
  </div>
  <div class="controls">
   <span class="readout"></span>
   <label class="opacity" hidden><span>Opacidad</span><input type="range" min="0" max="100" value="78" aria-label="Opacidad de bordes"><output>78 %</output></label>
   <div class="zoom">
    <button class="less" aria-label="Alejar" title="Alejar"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 12h14"/></svg></button>
    <output class="scale" aria-label="Ampliación relativa al encuadre"></output>
    <button class="more" aria-label="Acercar" title="Acercar"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 12h14m-7-7v14"/></svg></button>
    <button class="fit" aria-label="Ajustar al panel" title="Ajustar al panel"><svg aria-hidden="true"><use href="#fit"/></svg><span>Ajustar</span></button>
   </div>
  </div>
 </article>
</template>
<script>
"use strict";
const views = __VIEWS__;
const clamp = (v,a,b) => Math.max(a, Math.min(b,v));
function panel(letter, initial, startingMode) {
 const box = document.querySelector('#pane').content.firstElementChild.cloneNode(true);
 const get = selector => box.querySelector(selector);
 const stage=get('.stage'), picture=get('.picture'), select=get('select');
 const base=get('.base'), mask=get('.mask'), slider=get('input'), modes=box.querySelectorAll('[data-mode]');
 const status=get('.status'), pct=get('.pct'), pointers=new Map();
 box.setAttribute('aria-label','Panel '+letter);
 select.setAttribute('aria-label','Proyección del panel '+letter);
 stage.setAttribute('aria-label','Imagen '+letter+'. Más y menos para ampliar o reducir, flechas para desplazar, cero para ajustar.');
 get('.letter').textContent=letter;
 views.forEach((v,i)=>select.add(new Option('Imagen '+String(i+1).padStart(2,'0')+(v.view?' · '+v.view:''),i)));
 document.querySelector('main').append(box);
 let view, mode, z=1, x=0, y=0;
 function draw(){
  const [w,h]=view.size, cw=stage.clientWidth, ch=stage.clientHeight;
  const scale=Math.min(cw/w,ch/h)*z, dw=w*scale, dh=h*scale;
  const mx=Math.max(0,(dw-cw)/2), my=Math.max(0,(dh-ch)/2);
  x=clamp(x,-mx,mx); y=clamp(y,-my,my);
  picture.style.transform='translate('+((cw-dw)/2+x)+'px,'+((ch-dh)/2+y)+'px) scale('+scale+')';
  stage.classList.toggle('large',z>1);
  get('.scale').textContent=Math.round(100*z)+' %';
 }
 function fit(){z=1;x=y=0;draw()}
 function opacity(){
  mask.style.opacity=slider.value/100;
  get('.opacity output').textContent=slider.value+' %';
 }
 function reveal(){
  if(base.complete && base.naturalWidth && (mask.hidden || (mask.complete && mask.naturalWidth))) {
   picture.style.visibility='visible';
  }
 }
 function show(next){
  mode=next;
  const edges=mode==='edges';
  modes.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));
  status.hidden=true;
  base.alt=select.selectedOptions[0].text+' · '+get('[aria-pressed=true]').textContent;
  // Do not briefly superimpose the previous projection's mask on a new image.
  picture.style.visibility='hidden';
  const source=mode==='detail'?view.detail:view.file;
  if(base.getAttribute('src')!==source) base.src=source;
  if(edges && mask.getAttribute('src')!==view.edges) mask.src=view.edges;
  mask.hidden=pct.hidden=get('.opacity').hidden=!edges;
  get('.readout').hidden=edges;
  opacity();reveal();
 }
 function change(){
  view=views[select.selectedIndex];
  const [w,h]=view.size;
  picture.style.width=w+'px'; picture.style.height=h+'px';
  get('.readout').textContent=w+' × '+h+' px';
  pct.textContent=view.edge_pct.toLocaleString('es',{maximumFractionDigits:2})+' % de píxeles válidos';
  show(mode); fit();
 }
 function reset(){
  select.selectedIndex=initial; mode=startingMode; slider.value=78; change();
 }
 function zoom(factor,from=[0,0],to=from){
  const next=clamp(z*factor,1,24);
  x=(x-from[0])*next/z+to[0]; y=(y-from[1])*next/z+to[1];
  z=next;draw();
 }
 function point(e){
  const rect=stage.getBoundingClientRect();
  return [e.clientX-rect.left-rect.width/2,e.clientY-rect.top-rect.height/2];
 }
 function gesture(){
  const [a,b]=pointers.values();
  if(!b) return [a,1];
  return [[(a[0]+b[0])/2,(a[1]+b[1])/2], Math.max(1,Math.hypot(a[0]-b[0],a[1]-b[1]))];
 }
 stage.addEventListener('pointerdown',e=>{
  if(e.button!==0 || pointers.size>=2) return;
  stage.setPointerCapture(e.pointerId); pointers.set(e.pointerId,point(e)); stage.classList.add('drag');
 });
 stage.addEventListener('pointermove',e=>{
  if(!pointers.has(e.pointerId)) return;
  const [old,d]=gesture(); pointers.set(e.pointerId,point(e));
  const [now,d2]=gesture(); zoom(d2/d,old,now);
 });
 function release(e){
  pointers.delete(e.pointerId);
  if(!pointers.size) stage.classList.remove('drag');
 }
 for(const event of ['lostpointercapture','pointerup','pointercancel']) stage.addEventListener(event,release);
 stage.addEventListener('wheel',e=>{
  e.preventDefault();
  const delta=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?stage.clientHeight:1);
  zoom(Math.exp(clamp(-delta*.002,-.7,.7)),point(e));
 },{passive:false});
 stage.addEventListener('dblclick',fit);
 stage.addEventListener('keydown',e=>{
  const actions={'+':()=>zoom(1.25),'=':()=>zoom(1.25),'-':()=>zoom(.8),'0':fit,
    ArrowRight:()=>x-=35,ArrowLeft:()=>x+=35,ArrowUp:()=>y+=35,ArrowDown:()=>y-=35};
  if(!e.metaKey && !e.ctrlKey && Object.hasOwn(actions,e.key)){e.preventDefault();actions[e.key]();draw()}
 });
 for(const img of [base,mask]){
  img.onload=reveal;
  img.onerror=()=>{
   if(img.hidden) return;
   status.textContent='No se pudo abrir una imagen local.';status.hidden=false;
  };
 }
 select.onchange=change; slider.oninput=opacity;
 get('.more').onclick=()=>zoom(1.25); get('.less').onclick=()=>zoom(.8); get('.fit').onclick=fit;
 modes.forEach(b=>b.onclick=()=>show(b.dataset.mode));
 reset();
 new ResizeObserver(draw).observe(stage);
 return reset;
}
const resets=[panel('A',0,'file'),panel('B',views.length>1?1:0,views.length>1?'file':'detail')];
document.querySelector('.reset').onclick=()=>resets.forEach(fn=>fn());
const fullscreen=document.querySelector('.fullscreen');
if(document.fullscreenEnabled){
 fullscreen.hidden=false;
 fullscreen.onclick=async()=>{
  try{
   if(document.fullscreenElement) await document.exitFullscreen();
   else await document.documentElement.requestFullscreen();
  }catch{fullscreen.hidden=true}
 };
 document.addEventListener('fullscreenchange',()=>{
  fullscreen.title=document.fullscreenElement?'Salir de pantalla completa':'Pantalla completa';
  fullscreen.setAttribute('aria-label',fullscreen.title);
 });
}
</script>
</body>
</html>
"""


def build(folder: Path) -> Path:
    views = _load(folder)
    page = _PAGE.replace("__VIEWS__", json.dumps(views, allow_nan=False))
    target = folder / "viewer.html"
    if sidecar_path(target).exists() or sidecar_path(target).is_symlink():
        raise FileExistsError("Viewer sidecar already exists")
    with target.open("x", encoding="utf-8") as stream:
        stream.write(page)
    write_sidecar(target)
    return target


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python dx_view.py DIR")
    build(Path(sys.argv[1]))
