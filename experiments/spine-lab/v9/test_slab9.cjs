'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const sandbox = vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(__dirname, 'slab9.js'), 'utf8'),sandbox);
const {drawSlab9} = sandbox;

const id = [[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]];
const im = {size:[100,60],matrix:id,inverse:id,thickness:3};
function orthogonal(x=10,y=16,z=-3,step=5,drift=0) {
  return {
    size:[30,8],thickness:4,
    matrix:[[1,0,drift,x],[0,0,-step,y],[0,1,0,z],[0,0,0,1]],
    inverse:[[1,drift/step,0,-x-y*drift/step],[0,0,1,-z],[0,-1/step,0,y/step],[0,0,0,1]]
  };
}
function capture() {
  return {
    saves:0,restores:0,strokes:[],
    save(){++this.saves}, restore(){++this.restores}, beginPath(){this.nodes=[]},
    moveTo(x,y){this.nodes.push([x,y])}, lineTo(x,y){this.nodes.push([x,y])},
    closePath(){}, clip(){this.clipPath=this.nodes}, fill(){this.polygon=this.nodes},
    setLineDash(ds){this.dashed=ds.length>0},
    stroke(){this.strokes.push({nodes:this.nodes,dashed:this.dashed})},
  };
}
function close(v,w) {assert.ok(Math.abs(v-w)<1e-7, v+' vs '+w)}
function bounds(poly, expected) {
  const x = poly.map(p=>p[0]), y = poly.map(p=>p[1]);
  [Math.min(...x),Math.max(...x),Math.min(...y),Math.max(...y)].forEach((v,i)=>close(v,expected[i]));
}
function skip(first,other) {
  const ctx = capture();
  assert.equal(drawSlab9(ctx,first,other,0,0,1,1),false);
  assert.equal(ctx.saves,0);
  assert.equal(ctx.polygon,undefined);
  assert.equal(ctx.strokes.length,0);
}
test('voxel-center mapping, nominal thickness, signed spacing and gantry drift',()=>{
  for(const other of [orthogonal(),orthogonal(10,16,-3,-7),orthogonal(10,16,-3,8,2)]) {
    const ctx = capture();
    assert.equal(drawSlab9(ctx,im,other,3,5,2,3),true);
    bounds(ctx.polygon,[23,83,48.5,60.5]);
    bounds(ctx.clipPath,[23,83,5,185]);
    assert.deepEqual(ctx.strokes.map(s=>s.dashed),[true,true,false]);
    const ys = ctx.strokes.map(s=>s.nodes[0][1]).sort((a,b)=>a-b);
    [48.5,54.5,60.5].forEach((v,i)=>close(ys[i],v));
    bounds(ctx.strokes[2].nodes,[23,83,54.5,54.5]);
    assert.equal(ctx.saves,1);
    assert.equal(ctx.restores,1);
  }
});
test('partial overlap across the current plane without an in-frame center line',()=>{
  const ctx = capture();
  assert.ok(drawSlab9(ctx,im,orthogonal(-5,-1),0,0,1,1));
  bounds(ctx.polygon,[0,25,0,1.5]);
  assert.equal(ctx.strokes.length,1);
  assert.equal(ctx.strokes[0].dashed,true);
});
test('oblique trace clips at the exact diagonal and both offsets',()=>{
  const c = Math.SQRT1_2;
  const other = {size:[200,8],thickness:2,
    matrix:[[c,0,c,0],[c,0,-c,0],[0,1,0,-3],[0,0,0,1]],
    inverse:[[c,c,0,0],[0,0,1,3],[c,-c,0,0],[0,0,0,1]]};
  const ctx = capture();
  assert.ok(drawSlab9(ctx,im,other,0,0,1,1));
  assert.equal(ctx.strokes.length,3);
  // The other image starts half a pixel before its origin, along its rotated u axis.
  const start = .5 - Math.SQRT1_2/2;
  bounds(ctx.strokes[2].nodes,[start,60,start,60]);
  for(const [x,y] of ctx.polygon) {
    assert.ok(x>=-1e-7 && x<=100 && y>=-1e-7 && y<=60);
    assert.ok((x+y)/2>=start-1e-7 && Math.abs(c*(x-y))<=1+1e-7);
  }
  for (const [x,y] of ctx.strokes[0].nodes) close(c*(x-y),-1);
  for (const [x,y] of ctx.strokes[1].nodes) close(c*(x-y),1);
});
test('in-plane spacing and translation are applied before display scaling',()=>{
  const first = {...im,matrix:[[2,0,0,1],[0,.5,0,5],id[2],id[3]],
     inverse:[[.5,0,0,-.5],[0,2,0,-10],id[2],id[3]]};
  const ctx=capture();
  assert.ok(drawSlab9(ctx,first,orthogonal(),0,0,1,1));
  bounds(ctx.polygon,[4.75,19.75,18.5,26.5]);
});
test('parallel, antiparallel, nearly parallel and degenerate planes do nothing',()=>{
  skip(im,im);
  for(const angle of [Math.PI,.01]) {
    const c=Math.cos(angle),s=Math.sin(angle);
    skip(im,{...im,matrix:[id[0],[0,c,-s,0],[0,s,c,0],id[3]],
      inverse:[id[0],[0,c,s,0],[0,-s,c,0],id[3]]});
  }
  skip(im,undefined);
  skip(im,{...orthogonal(),thickness:0});
  skip(im,{...orthogonal(),size:[0,3]});
  skip(im,{...orthogonal(),inverse:[id[0],id[0],id[2],id[3]]});
  skip(im,{...orthogonal(),matrix:[id[0],id[1],[0,0,NaN,0],id[3]]});
});
test('disjoint, tangential and out-of-footprint planes do nothing',()=>{
  for(const other of [orthogonal(100),orthogonal(101),orthogonal(3,80),
      orthogonal(3,61.5),orthogonal(3,15,1)]) skip(im,other);
});
