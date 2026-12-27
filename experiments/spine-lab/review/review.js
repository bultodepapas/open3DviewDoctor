"use strict";

const $ = id => document.getElementById(id);
const stacks = JSON.parse($("payload").textContent);
$("payload").remove();
const canvas = document.querySelector("canvas"), ctx = canvas.getContext("2d");
const checks = [...document.querySelectorAll("[data-layer]")];
const labels = ["Referencia", "Versión 2", "Versión 3"];
const theme = getComputedStyle(document.body);
const colors = ["--ref", "--v2", "--v3"].map(key => theme.getPropertyValue(key));
const bounded = (x, lo, hi) => Math.max(lo, Math.min(x, hi));
let split = !matchMedia("(max-width:860px)").matches;
let series, frame, img, paths, pan, held = false;
let x, y, zoom = 1;

function partName(key) {
  if (key.startsWith("vertebrae_")) return "Vértebra " + key.slice(10);
  if (key.startsWith("intervertebral_disc_")) return "Disco " + key.split("_").slice(2).join("–");
  return {spinal_canal: "Canal vertebral", spinal_cord: "Médula espinal", sacrum: "Sacro"}[key];
}

function decode(lines) {
  const bytes = Uint8Array.from(atob(lines), c => c.charCodeAt(0));
  const v = new DataView(bytes.buffer), path = new Path2D();
  // Index (0,0) denotes the centre of the first pixel, not its upper-left corner.
  for (let i = 0; i < v.byteLength; i += 16) {
    path.moveTo(v.getFloat32(i, true) + .5, v.getFloat32(i + 4, true) + .5);
    path.lineTo(v.getFloat32(i + 8, true) + .5, v.getFloat32(i + 12, true) + .5);
  }
  return path;
}

function geometry() {
  const width = canvas.clientWidth / (split ? 2 : 1), height = canvas.clientHeight;
  const scale = zoom * Math.min(width / series.width, height / (series.height * series.aspect));
  return {width, height, sx: scale, sy: scale * series.aspect};
}

function panels() {
  if (held || $("hide").checked || !$("opacity").valueAsNumber) return split ? [[], []] : [[]];
  const selected = Number($("left").value);
  if (split) return [selected < 0 ? [] : [selected], [2]];
  return [checks.filter(c => c.checked).map(c => Number(c.dataset.layer))];
}

function describe() {
  $("names").replaceChildren();
  const selected = $("part").value;
  const present = paths.map(p => selected ? !!p[selected] : !!Object.keys(p).length);
  for (const group of panels()) {
    const span = document.createElement("span");
    if (!group.length) span.textContent = "Imagen sin líneas";
    for (const [idx, n] of group.entries()) {
      if (idx) span.append("　");
      const swatch = document.createElement("i");
      swatch.style.setProperty("--stroke", colors[n]);
      span.append(swatch, labels[n]);
    }
    $("names").append(span);
  }
  const missing = labels.filter((_, n) => !present[n]);
  $("partInfo").textContent = missing.length ? "Sin contorno en este corte para " + missing.join(", ") + "." : "";
  $("amount").textContent = $("opacity").value + " %";
  $("gain").textContent = $("contrast").value + " %";
  draw();
}

function draw() {
  $("zoom").textContent = Math.round(zoom * 100) + " %";
  $("minus").disabled = zoom <= 1;
  $("plus").disabled = zoom >= 12;
  const {width, height, sx, sy} = geometry();
  const ratio = devicePixelRatio;
  const w = Math.round(canvas.clientWidth * ratio), h = Math.round(height * ratio);
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, canvas.clientWidth, height);
  if (!img || !img.complete || !img.naturalWidth || !w || !h) return;
  panels().forEach((group, panel) => {
    ctx.save();
    ctx.translate(panel * width, 0);
    ctx.beginPath();
    ctx.rect(0, 0, width, height);
    ctx.clip();
    ctx.save();
    ctx.translate(width / 2 - x * sx, height / 2 - y * sy);
    ctx.scale(sx, sy);
    ctx.beginPath();
    ctx.rect(0, 0, series.width, series.height);
    ctx.clip();
    ctx.filter = "contrast(" + $("contrast").value + "%)";
    ctx.drawImage(img, 0, 0);
    ctx.filter = "none";
    ctx.globalAlpha = $("opacity").valueAsNumber / 100;
    ctx.lineCap = "round";
    group.forEach((n, j) => {
      ctx.strokeStyle = colors[n];
      ctx.lineWidth = (1.45 + .8 * (group.length - j - 1)) / Math.sqrt(sx * sy);
      for (const [key, path] of Object.entries(paths[n])) {
        if (!$("part").value || $("part").value === key) ctx.stroke(path);
      }
    });
    ctx.restore();
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = "600 13px system-ui";
    ctx.lineWidth = 3;
    ctx.strokeStyle = "#000";
    ctx.fillStyle = "#eee";
    [[17,height/2],[width-17,height/2],[width/2,13],[width/2,height-13]].forEach(([a,b],i) => {
      ctx.strokeText(series.sides[i], a, b);
      ctx.fillText(series.sides[i], a, b);
    });
    ctx.restore();
  });
  if (split) {
    ctx.fillStyle = theme.getPropertyValue("--ui-border-strong");
    ctx.fillRect(width, 0, 1, height);
  }
}

function selectFrame(i) {
  frame = bounded(i, 0, series.scans.length - 1);
  const scan = series.scans[frame];
  $("prev").disabled = frame === 0;
  $("next").disabled = frame === series.scans.length - 1;
  $("frame").value = frame;
  $("counter").textContent = "Corte " + scan.index + " de " + series.count;
  $("frame").setAttribute("aria-valuetext", $("counter").textContent);
  $("picked").textContent = "";
  paths = scan.paths.map(parts => Object.fromEntries(
    Object.entries(parts).map(([k, v]) => [k, decode(v)])
  ));
  const pending = new Image();
  img = pending;
  $("message").textContent = "Preparando la imagen…";
  pending.onload = () => {
    if (pending !== img) return;
    $("message").textContent = "";
    draw();
  };
  pending.onerror = () => {
    if (pending === img) $("message").textContent = "No se pudo leer este corte.";
  };
  pending.src = "data:image/png;base64," + scan.png;
  describe();
}

function changes() {
  const candidates = [];
  for (const [i, scan] of series.scans.entries()) {
    const best = Object.entries(scan.delta)
      .filter(([key]) => !$("part").value || $("part").value === key)
      .sort((a,b) => b[1][0] - a[1][0])[0];
    if (best) candidates.push({i, key: best[0], value: best[1]});
  }
  candidates.sort((a,b) => b.value[0] - a.value[0]);
  $("buttons").replaceChildren();
  $("explain").textContent = candidates.length
    ? "Acércate al contorno que más cambió. Solo se comparan estructuras presentes en ambas versiones. La diferencia no indica cuál es más precisa."
    : "Sin cambios medibles en contornos presentes en ambas versiones.";
  for (const {i, key, value} of candidates.slice(0, 3)) {
    const button = document.createElement("button");
    button.textContent = "Corte " + series.scans[i].index;
    button.title = partName(key);
    button.onclick = () => {
      x = value[1] + .5;
      y = value[2] + .5;
      zoom = 3.5;
      $("hide").checked = false;
      $("left").value = "1";
      if (!$("opacity").valueAsNumber) $("opacity").value = "90";
      checks.forEach(c => c.checked = c.dataset.layer !== "0");
      selectFrame(i);
      $("picked").textContent = partName(key) + " · " + button.textContent;
      canvas.focus({preventScroll:true});
      $("stage").scrollIntoView({block:"nearest"});
    };
    $("buttons").append(button);
  }
}

function reset() {
  x = series.width / 2;
  y = series.height / 2;
  zoom = 1;
}

function selectSeries() {
  series = stacks[$("series").selectedIndex];
  const keys = new Set(series.scans.flatMap(s => s.paths.flatMap(Object.keys)));
  $("part").replaceChildren(new Option("Todas", ""));
  for (const key of [...keys].sort((a,b) => a.localeCompare(b, "es", {numeric:true}))) {
    $("part").add(new Option(partName(key), key));
  }
  $("frame").max = series.scans.length - 1;
  $("frame").disabled = series.scans.length === 1;
  reset();
  selectFrame(Math.floor(series.scans.length / 2));
  changes();
}

function compare(separate) {
  split = separate;
  $("split").setAttribute("aria-pressed", split);
  $("overlay").setAttribute("aria-pressed", !split);
  $("separate").hidden = !split;
  $("joined").hidden = split;
  describe();
}

function magnify(factor, event) {
  const old = geometry();
  zoom = bounded(zoom * factor, 1, 12);
  const next = geometry();
  if (zoom === 1) reset();
  else if (event && old.sx) {
    const dx = event.offsetX % old.width - old.width / 2;
    const dy = event.offsetY - old.height / 2;
    x = bounded(x + dx * (1 / old.sx - 1 / next.sx), 0, series.width);
    y = bounded(y + dy * (1 / old.sy - 1 / next.sy), 0, series.height);
  }
  draw();
}

$("minus").onclick = () => magnify(1/1.3);
$("plus").onclick = () => magnify(1.3);
$("reset").onclick = () => {reset(); draw();};
$("split").onclick = () => compare(true);
$("overlay").onclick = () => compare(false);
$("series").onchange = selectSeries;
$("frame").oninput = () => selectFrame($("frame").valueAsNumber);
$("next").onclick = () => selectFrame(frame + 1);
$("prev").onclick = () => selectFrame(frame - 1);
$("part").onchange = () => {
  const key = $("part").value;
  const valid = series.scans.map((s,i) => i).filter(i => !key || series.scans[i].paths.some(p => p[key]));
  const nearest = valid.sort((a,b) => Math.abs(a-frame) - Math.abs(b-frame))[0];
  reset();
  selectFrame(nearest);
  changes();
};
for (const control of [...checks, $("left"), $("hide"), $("opacity"), $("contrast")]) {
  control.oninput = describe;
}
canvas.addEventListener("wheel", e => {
  e.preventDefault();
  magnify(e.deltaY < 0 ? 1.12 : 1/1.12, e);
}, {passive:false});
canvas.ondblclick = e => magnify(zoom > 1 ? 1/zoom : 2, e);
canvas.onpointerdown = e => {
  if (!e.isPrimary) return;
  canvas.setPointerCapture(e.pointerId);
  pan = {x,y,cx:e.clientX,cy:e.clientY};
};
canvas.onpointermove = e => {
  if (!pan || !e.isPrimary || zoom === 1) return;
  const {sx,sy} = geometry();
  x = bounded(pan.x - (e.clientX - pan.cx) / sx, 0, series.width);
  y = bounded(pan.y - (e.clientY - pan.cy) / sy, 0, series.height);
  draw();
};
canvas.onlostpointercapture = () => {pan = null;};
window.onkeydown = e => {
  if (e.altKey || e.ctrlKey || e.metaKey || e.target.matches("input, select")) return;
  if (e.key === "ArrowLeft") selectFrame(frame - 1);
  else if (e.key === "ArrowRight") selectFrame(frame + 1);
  else if (e.key === "+") magnify(1.3);
  else if (e.key === "-") magnify(1/1.3);
  else if (e.code === "Space" && !e.target.matches("button")) {
    if (!held) {held = true; describe();}
  } else return;
  e.preventDefault();
};
function release() {if (held) {held = false; describe();}}
window.onkeyup = e => {if (e.code === "Space") release();};
window.onblur = release;

stacks.forEach(s => $("series").add(new Option(s.title)));
selectSeries();
compare(split);
new ResizeObserver(draw).observe($("pic"));
