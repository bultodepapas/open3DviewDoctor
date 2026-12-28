"use strict";
const $=id=>document.getElementById(id);
const data=JSON.parse($("payload").textContent);
$("payload").remove();
const levels=data.levels, series=data.series;
const names={source:"Sagital T2",cross:"Coronal T2",t1:"Sagital T1",stir:"Sagital STIR"};
const fmt=n=>n.toLocaleString("es",{minimumFractionDigits:3,maximumFractionDigits:3});
const modes=["Física","Común","Por nivel"];
const levelName=i=>levels[i].replace("_","–");
const clamp=(v,a,b)=>Math.max(a,Math.min(v,b));
const canvas=Array.from(document.querySelectorAll("canvas"));
const make=()=>document.createElement("canvas");
const buffer=canvas.map(make);
let key="source",n=10,level=levels.length-1,version=0,trial=false;
let loaded=null,crop=null,cursor=null,delta=0,base=0;
for(let i=3;i<=5;i++){
 names["ax"+i]="Axial T2 · "+levelName(i);
 names["fit"+i]="Axial T1 · "+levelName(i);
}
for(const [k,v] of Object.entries(names)){
 if(!series[k])continue;
 $("series").add(new Option(v,k));
 const row=$("table").insertRow();
 const stats=series[k].scores.discs;
 if(!stats)continue;
 const values=stats.mae;
 for(const item of [v,...values.map(fmt),modes[values.indexOf(Math.min(...values))]]){
   row.insertCell().textContent=item;
 }
 const worst=series[k].worst;
 if(worst){
   const button=document.createElement("button");
   button.textContent="Ver corte "+worst.slice;
   button.onclick=async()=>{
     $("mode").value="2";$("focus").value="full";
     $("region").value="all";$("wipe").checked=false;
     await load(k,worst.slice);window.scrollTo(0,0);
   };
   row.insertCell().append(button);
 }
}
levels.forEach((k,i)=>$("level").add(new Option(levelName(i),i)));
$("pulse").hidden=!data.pulses.length;
const pressed=(id,v)=>$(id).setAttribute("aria-pressed",String(v));
const mode=()=>Number($("mode").value);
function chart(){
 const area=$("region").value;
 const stat=series[key].scores[area==="level"?levels[level]:area];
 $("metric").textContent="Error en cortes pares";
 $("bars").replaceChildren();
 if(!stat){
   $("chartNote").textContent="Sin cobertura evaluable para esta selección.";
   return;
 }
 stat.mae.forEach((v,i)=>{
   const row=document.createElement("div");
   row.className="tracks"+(mode()===i&&!trial?" chosen":"");
   const name=document.createElement("span"),track=document.createElement("div");
   const fill=document.createElement("div"),value=document.createElement("span");
   name.textContent=modes[i];value.textContent=fmt(v);value.className="mono";
   track.className="track";fill.className="fill";fill.style.width=(100*v/Math.max(.001,...stat.mae))+"%";
   track.append(fill);row.append(name,track,value);$("bars").append(row);
 });
 $("chartNote").textContent="Menor es mejor. Error absoluto medio sobre "+stat.n.toLocaleString("es")+" píxeles. Los ajustes manuales y el ensayo quedan fuera del gráfico.";
}
function controls(){
 base=series[key].coeff[mode()][level];delta=0;
 $("signal").value=Math.round(base*1000);
 $("which").textContent=levelName(level);
 $("amp").textContent=trial?"—":fmt(base);
 $("mode").disabled=trial;
 $("restore").disabled=trial;
 $("wipe").disabled=trial;
 $("split").disabled=trial||!$("wipe").checked;
 $("qualifier").textContent=trial?"Dos T2 hipotéticos con la misma geometría y el mismo ruido. El valor en ms es una entrada de prueba. Ninguno mide el T2 del examen.":"Prueba otra amplitud central del disco en la simulación. La escala de brillo es relativa y cambia entre series.";
 $("simTitle").textContent=trial?"T2 hipotético":"RM del modelo";
 $("method").textContent=trial?data.pulses[0].ms+" ms":$("mode").selectedOptions[0].text;
 $("diffTitle").textContent=trial?"T2 hipotético":"Diferencia";
 $("sign").textContent=trial?data.pulses[1].ms+" ms":"Modelo − original";
 $("cold").textContent=trial?"Geometría fija":"Más oscuro";
 $("warm").textContent=trial?"":"Más claro";
 $("legend").hidden=trial;
 $("modelHint").textContent=trial?"Sin ajuste al examen":"Trama · sin modelo";
 $("level").disabled=trial;
 $("series").value=key;$("level").value=level;
 for(const [id,k] of [["sag","source"],["ax","ax"],["cor","cross"]]){
   pressed(id,!trial&&(k==="ax"?key.startsWith(k):key===k));
 }
 pressed("pulse",trial);
 chart();
}
async function decode(s){
 const img=new Image();img.src="data:image/png;base64,"+s;await img.decode();
 const el=make();el.width=img.width;el.height=img.height;
 const ctx=el.getContext("2d");ctx.drawImage(img,0,0);
 return {pixels:ctx.getImageData(0,0,img.width,img.height).data,w:img.width,h:img.height};
}
async function load(k,s,pulse=false){
 const id=++version;key=k;trial=pulse;
 const stack=series[key],size=stack.frames.length;
 n=clamp(s,1,size);
 if(trial)level=levels.length-1;
 if(/^(ax|fit)/.test(key))level=Number(key.at(-1));
 loaded=null;cursor=null;controls();
 $("slice").max=size;$("slice").value=n;
 $("counter").textContent=n+" / "+size;
 $("role").textContent=trial?"Ensayo libre":n%2?"Ajuste":"Evaluación";
 $("next").disabled=n===size;$("previous").disabled=n===1;
 $("signal").disabled=true;
 const f=stack.frames[n-1],t=stack.timing;
 $("ref").textContent="Blender · "+String(f.id).padStart(3,"0");
 $("timing").textContent=[t.field_T+" T","TR "+Math.round(t.tr_ms)+" ms","TE "+t.te_ms+" ms",...(t.inversion_ms.length?["TI "+t.inversion_ms[0]+" ms"]:[]),"Grosor "+t.thickness_mm+" mm","Paso "+t.spacing[2].toFixed(1)+" mm"].join("   ·   ");
 $("error").textContent="";
 $("download").disabled=true;
 try{
   const files=trial?[...f.png,...data.pulses.map(p=>p.png[n-1])]:f.png;
   const images=await Promise.all(files.map(decode));if(id!==version)return;
   const {w,h}=images[0];
   if(images.some(i=>i.w!==w||i.h!==h))throw Error("grid");
   loaded={w,h,maps:images.map(i=>i.pixels)};
   for(const el of buffer){el.width=w;el.height=h;}
   $("download").disabled=false;
   build();
 }catch(e){
   if(id!==version)return;
   $("error").textContent="No se pudo verificar el plano. Reabre el archivo local.";
   throw e;
 }
}
function build(){
 if(!loaded)return;
 const {w,h,maps:[orig,sim,mask,low,high]}=loaded;
 const rasters=buffer.map(b=>b.getContext("2d").createImageData(w,h));
 const [left,mid,right]=rasters.map(r=>r.data);
 const outline=$("edge").getAttribute("aria-pressed")==="true";
 const inside=i=>(mask[i+1]>>5)===level+1&&(mask[i+1]&31)>=16;
 const variant=mode();
 let minX=w,maxX=0,minY=h,maxY=0,core=false;
 for(let i=0,p=0;i<orig.length;i+=4,p++){
   const x=p%w,y=Math.floor(p/w),belongs=mask[i+1]>>5===level+1;
   const weight=belongs?mask[i+2]:0;
   if(weight>0)core=true;
   const a=orig[i],b=trial?low[i]:clamp(Math.round(sim[i+variant]+weight*delta),0,255);
   const stripe=(x+y)%12<2?24:14;
   const visible=mask[i]!==0,valid=mask[i]===255;
   const diff=b-a,amount=Math.min(1,Math.abs(diff)/76.5);
   const rgb=diff<0?[73,197,251]:[255,144,88];
   const center=inside(i);
   if(center){
     minX=Math.min(minX,x);maxX=Math.max(maxX,x);
     minY=Math.min(minY,y);maxY=Math.max(maxY,y);
   }
   const line=outline&&center&&(!inside(i-4)||!inside(i+4)||!inside(i-4*w)||!inside(i+4*w));
   for(let j=0;j<3;j++){
     const tint=stripe+j*5;
     left[i+j]=a;mid[i+j]=visible?(valid||stripe===14?b:.8*b+.2*tint):tint;
     right[i+j]=trial?(visible?high[i]:tint):valid?(12+amount*(rgb[j]-12)):tint;
     if(line)left[i+j]=mid[i+j]=right[i+j]=[95,239,194][j];
   }
   left[i+3]=mid[i+3]=right[i+3]=255;
 }
 $("signal").disabled=trial||!core;
 const focus=$("focus").value;
 const found=minX<=maxX;
 const centerX=found?(minX+maxX+1)/2:w/2;
 const centerY=found?(minY+maxY+1)/2:h/2;
 const side=focus==="full"||!found?Math.max(w,h):focus==="lumbar"?Math.round(.78*Math.min(w,h)):Math.min(w,h,Math.ceil(Math.max(150,(maxX-minX)*2.22,(maxY-minY)*1.85)));
 crop={x:Math.round(clamp(centerX-side/2,0,Math.max(0,w-side))),y:Math.round(clamp(centerY-side/2,0,Math.max(0,h-side))),side};
 $("scale").textContent=found?levelName(level)+" · "+(focus==="full"?"corte completo":"vista ampliada"):"Disco fuera del plano";
 rasters.forEach((r,i)=>buffer[i].getContext("2d").putImageData(r,0,0));
 draw();
}
function draw(){
 if(!loaded)return;
 const {x,y,side}=crop;
 const size=Math.min(1260,Math.max(740,side));
 const wipe=$("wipe").checked&&!trial;
 const split=+$("split").value/100;
 canvas.forEach((c,i)=>{
   c.width=c.height=size;
   const ctx=c.getContext("2d");
   ctx.drawImage(buffer[i],x,y,side,side,0,0,size,size);
   if(i===1&&wipe){
     ctx.save();ctx.beginPath();ctx.rect(0,0,size*split,size);ctx.clip();
     ctx.drawImage(buffer[0],x,y,side,side,0,0,size,size);ctx.restore();
     ctx.fillStyle="#6de0d0";ctx.fillRect(size*split-2,0,3,size);
   }
   if(cursor){
     const px=(cursor.x+.5-x)*size/side,py=(cursor.y+.5-y)*size/side;
     ctx.beginPath();ctx.moveTo(px,0);ctx.lineTo(px,py-8);ctx.moveTo(px,py+8);ctx.lineTo(px,size);
     ctx.moveTo(0,py);ctx.lineTo(px-8,py);ctx.moveTo(px+8,py);ctx.lineTo(size,py);
     ctx.strokeStyle="#82ead7cc";ctx.lineWidth=1.7;ctx.stroke();
   }
 });
 if(cursor){
   const [a,b,m,l,h]=loaded.maps;
   const i=(cursor.x+cursor.y*loaded.w)*4;
   const sample=trial?l[i]:clamp(Math.round(b[i+mode()]+((m[i+1]>>5)===level+1?m[i+2]*delta:0)),0,255);
   $("a").textContent=fmt(a[i]/255);
   $("b").textContent=m[i]?fmt(sample/255):"—";
   $("c").textContent=trial?(m[i]?fmt(h[i]/255):"—"):m[i]===255?fmt((sample-a[i])/255):"—";
   $("position").textContent=!m[i]?"Sin cobertura":m[i]!==255?"Cobertura parcial · sin puntuación":"Señal visible · escala de 0 a 1";
 }else{
   for(const id of ["a","b","c"])$(id).textContent="";
   $("position").textContent="Mueve el cursor para comparar el mismo punto.";
 }
}
canvas.forEach(c=>{
 c.onpointermove=c.onpointerdown=e=>{
   if(!loaded)return;
   const box=c.getBoundingClientRect();
   cursor={x:clamp(Math.floor((e.clientX-box.left)*crop.side/box.width+crop.x),0,loaded.w-1),
           y:clamp(Math.floor((e.clientY-box.top)*crop.side/box.height+crop.y),0,loaded.h-1)};
   draw();
 };
 c.onpointerleave=()=>{cursor=null;draw();};
});
$("sag").onclick=()=>load("source",10);
$("cor").onclick=()=>load("cross",8);
$("ax").onclick=()=>load("ax"+Math.max(level,3),level===5?4:2);
$("pulse").onclick=()=>load("source",10,!trial);
$("series").onchange=e=>load(e.target.value,Math.ceil(series[e.target.value].frames.length/2));
$("slice").oninput=e=>load(key,+e.target.value,trial);
$("previous").onclick=()=>load(key,n-1,trial);
$("next").onclick=()=>load(key,n+1,trial);
document.onkeydown=e=>{
 if(["SELECT","INPUT"].includes(e.target.tagName))return;
 if(e.key==="ArrowLeft")$("previous").click();
 if(e.key==="ArrowRight")$("next").click();
};
$("level").onchange=e=>{
 level=+e.target.value;
 if(/^(ax|fit)/.test(key)){
   if(level<3)load("source",10);
   else load(key.replace(/[0-9]$/,String(level)),level===5?4:2);
 }else{controls();build();}
};
$("edge").onclick=()=>{pressed("edge",$("edge").getAttribute("aria-pressed")!=="true");build();};
$("focus").onchange=build;
$("region").onchange=chart;
$("mode").onchange=$("restore").onclick=()=>{controls();build();};
$("signal").oninput=e=>{
 const v=+e.target.value/1000;
 delta=v-base;$("amp").textContent=fmt(v);$("method").textContent="Hipótesis manual";build();
};
$("wipe").onchange=()=>{$("split").disabled=!$("wipe").checked;draw();};
$("split").oninput=draw;
$("download").onclick=()=>{
 if(!loaded)return;
 cursor=null;draw();
 const c=make();c.width=2260;c.height=918;
 const g=c.getContext("2d");
 g.fillStyle="#0b1117";g.fillRect(0,0,c.width,c.height);
 g.font="bold 32px system-ui";g.fillStyle="#6de0d0";
 g.fillText("GOLD 02    /    "+names[key]+"    ·    Corte "+n+"    ·    "+levelName(level)+"    /    Simulación experimental",26,52);
 g.fillStyle="#e3edf5";g.font="26px system-ui";
 const titles=["RM original","Modelo · "+$("method").textContent+(delta?" "+fmt(base+delta):"")+($("wipe").checked&&!trial?"  /  superposición":""),trial?"Modelo · "+$("sign").textContent:"Diferencia · modelo − original"];
 canvas.forEach((el,i)=>{g.fillText(titles[i],24+i*744,103);g.drawImage(el,24+i*744,121,726,726);});
 g.font="22px system-ui";
 g.fillText("Imagen privada  ·  Brillo relativo  ·  Sin interpretación clínica  ·  Trama fuera de cobertura"+(trial?"  ·  T2 hipotéticos":"  ·  Azul más oscuro  /  Naranja más claro"),24,891);
 const a=document.createElement("a");a.href=c.toDataURL();a.download="comparacion-"+key+"-"+n+".png";a.click();
};
load(key,n);
