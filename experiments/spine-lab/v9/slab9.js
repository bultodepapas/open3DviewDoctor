// Intersect the current image plane with the other acquisition's finite slab.
// Coordinates are pixel centers. Only the normal distance is in millimeters.
function drawSlab9(ctx, im, other, x, y, a, b) {
  const dot = (u, v) => u[0]*v[0] + u[1]*v[1] + u[2]*v[2];
  function normal(frame) {
    if (frame?.size?.length !== 2 || !frame.size.every(n => Number.isInteger(n) && n > 0)) return;
    for (const m of [frame.matrix, frame.inverse]) {
      if (m?.length !== 4 || !m.every(row => row?.length === 4 && row.every(Number.isFinite))) return;
      const [p,q,r] = m;
      const cross = [p[1]*q[2]-p[2]*q[1], p[2]*q[0]-p[0]*q[2], p[0]*q[1]-p[1]*q[0]];
      if (Math.abs(dot(cross,r)) <= 1e-12) return;
    }
    const row = frame.inverse[2];
    return row.map(t => t / Math.sqrt(dot(row,row)));
  }
  const here = normal(im), there = normal(other);
  // Almost parallel planes yield unstable, very wide bands. Skip angles up to one degree.
  if (!here || !there || Math.abs(dot(here,there)) >= Math.cos(Math.PI / 180)) return false;
  if (![x,y,a,b,other.thickness].every(Number.isFinite) || a <= 0 || b <= 0 || other.thickness <= 0) return false;

  // Compose affine rows with the origin and in-plane basis of the displayed image.
  const coeff = row => [0,1,3].map(j =>
    row[0]*im.matrix[0][j] + row[1]*im.matrix[1][j] + row[2]*im.matrix[2][j] + (j === 3 ? row[3] : 0));
  const at = (f, p) => f[0]*p[0] + f[1]*p[1] + f[2];
  const meet = (p,q,d,e) => [p[0] + (q[0]-p[0])*d/(d-e), p[1] + (q[1]-p[1])*d/(d-e)];
  function cut(poly, f, limit, sign) {
    const result = [];
    for (let i=0; i<poly.length; ++i) {
      const p = poly[i], q = poly[(i+1)%poly.length];
      const d = sign*(at(f,p)-limit), e = sign*(at(f,q)-limit);
      if (d >= 0) result.push(p);
      if (d*e < 0) result.push(meet(p,q,d,e));
    }
    return result;
  }
  const band = (poly, f, lo, hi) => cut(cut(poly,f,lo,1),f,hi,-1);
  const [w,h] = im.size, half = other.thickness/2, distance = coeff(there);
  let shared = [[-.5,-.5],[w-.5,-.5],[w-.5,h-.5],[-.5,h-.5]];
  for (let j=0; j<2; ++j) {
    // Orthogonal projection also handles a slice step with an in-plane component.
    const row = other.inverse[j], tilt = dot(row,there);
    const projected = row.map((v,k) => v - tilt*there[k]);
    shared = band(shared,coeff(projected),-.5,other.size[j]-.5);
  }
  const slab = band(shared,distance,-half,half);
  const area2 = slab.reduce((sum,p,i) => {
    const q = slab[(i+1)%slab.length];
    return sum + p[0]*q[1] - q[0]*p[1];
  },0);
  if (slab.length < 3 || !Number.isFinite(area2) || Math.abs(area2) < 1e-8) return false;

  const canvasPoint = p => [x+(p[0]+.5)*a, y+(p[1]+.5)*b];
  function path(poly) {
    ctx.beginPath();
    ctx.moveTo(...canvasPoint(poly[0]));
    for (const p of poly.slice(1)) ctx.lineTo(...canvasPoint(p));
    ctx.closePath();
  }
  function stroke(level) {
    const nodes = [];
    for (let i=0; i<shared.length; ++i) {
      const p = shared[i], q = shared[(i+1)%shared.length];
      const d = at(distance,p)-level, e = at(distance,q)-level;
      if (Math.abs(d) < 1e-9) nodes.push(p);
      if (d*e < 0) nodes.push(meet(p,q,d,e));
    }
    if (nodes.length < 2) return;
    nodes.sort((p,q) => (p[0]-q[0])*distance[1] - (p[1]-q[1])*distance[0]);
    const start = canvasPoint(nodes[0]), end = canvasPoint(nodes[nodes.length-1]);
    if (Math.hypot(start[0]-end[0],start[1]-end[1]) < 1e-8) return;
    ctx.beginPath();
    ctx.moveTo(...start);
    ctx.lineTo(...end);
    ctx.stroke();
  }
  ctx.save();
  try {
    // Keep the stroke width and dash ends inside the common footprint as well.
    path(shared);
    ctx.clip();
    path(slab);
    ctx.globalAlpha = 1;
    ctx.fillStyle = 'rgba(164,126,255,.16)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(211,185,255,.82)';
    ctx.lineWidth = 1;
    ctx.setLineDash([4,4]);
    stroke(-half);
    stroke(half);
    ctx.strokeStyle = 'rgba(235,224,255,.74)';
    ctx.setLineDash([]);
    stroke(0);
  } finally {
    ctx.restore();
  }
  return true;
}
