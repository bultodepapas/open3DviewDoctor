// Where a slice of one series lies in the picture of another: plain geometry, without a page.
//
// A slice of a scan is not a plane. It averages a slab as thick as the scanner says, and the
// distance from slice to slice is another number: slabs can leave a gap or overlap. So what is
// drawn in another view is the slab, cut by that view's plane, and nothing here takes the one
// number for the other. All points are patient LPS mm; places in a picture are pixels, whole
// numbers at the centres.

import { invertAffine, transform } from './bridge.js';

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [
  a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0],
];
const plus = (p, ...moves) => p.map((v, r) => moves.reduce((sum, [d, by]) => sum + d[r] * by, v));
const columnOf = (m, c) => [m[0][c], m[1][c], m[2][c]];

/** Rounding of coordinates: a hair outside still counts as inside. In pixels and in mm. */
const HAIR = 1e-6;
/** Two planes closer to parallel than this have no band: it would fill the picture. */
const PARALLEL = Math.sin(Math.PI / 180);

/**
 * A stack of slices. `axis` is the index axis the slices are stacked along; `across` and `down` are
 * the other two, in the order a picture has them. `from` says where the thickness comes from:
 * 'header', or 'spacing' if the scan does not state one, or 'voxel' for a plane that is put
 * together from the voxels of other slices.
 */
export function stackOf({ toPatient, shape, axis, thickness = null, from = 'header', across, down }) {
  const [a, d] = across === undefined ? [0, 1, 2].filter((n) => n !== axis) : [across, down];
  const [right, below, step] = [a, d, axis].map((c) => columnOf(toPatient, c));
  const n = cross(right, below);
  const long = Math.hypot(...n);
  let normal = n.map((v) => v / long);
  if (dot(normal, step) < 0) normal = normal.map((v) => -v);
  const spacing = dot(step, normal);
  const known = thickness > 0;
  return {
    toPatient, shape, axis, across: a, down: d, right, below, step, normal, spacing,
    origin: columnOf(toPatient, 3), count: shape[axis], size: [shape[a], shape[d]],
    thickness: known ? thickness : spacing, from: known ? from : 'spacing',
  };
}

/** One slice of a stack as a flat picture with a thickness. */
export function frameOf(stack, slice) {
  const { right, below, normal, size, thickness, from } = stack;
  return { origin: plus(stack.origin, [stack.step, slice]), right, below, normal, size, thickness, from };
}

/** Patient point of a place on a slice: column, row, and mm along the normal. */
export const pointOn = (frame, column, row, off = 0) =>
  plus(frame.origin, [frame.right, column], [frame.below, row], [frame.normal, off]);

/** Takes a patient point to column, row and mm off the plane. */
function intoFrame({ origin, right, below, normal }) {
  return invertAffine([
    ...[0, 1, 2].map((r) => [right[r], below[r], normal[r], origin[r]]), [0, 0, 0, 1],
  ]);
}

/**
 * The slice of a stack nearest to a point, and where the point lies on it. `off` is the distance
 * from the middle of the slice in mm, with a sign. `where`: 'slice' if the slab of that slice
 * holds the point, 'gap' if no slab does although slices lie around it, 'outside' if the series
 * does not cover it.
 */
export function placeIn(stack, point) {
  const height = dot(plus(point, [stack.origin, -1]), stack.normal) / stack.spacing;
  const slice = Math.min(stack.count - 1, Math.max(0, Math.round(height)));
  const [column, row, off] = transform(intoFrame(frameOf(stack, slice)), point);
  const far = Math.abs(off);
  const beside = [column, row].some((v, n) => v < -0.5 - HAIR || v > stack.size[n] - 0.5 + HAIR);
  const beyond = far > Math.max(stack.thickness, stack.spacing) / 2 + HAIR;
  const where = beside || beyond ? 'outside' : far <= stack.thickness / 2 + HAIR ? 'slice' : 'gap';
  return { slice, column, row, off, where };
}

/** The part of a convex polygon where `value` is not negative. */
function keep(polygon, value) {
  const out = [];
  polygon.forEach((p, n) => {
    const q = polygon[(n + 1) % polygon.length];
    const [a, b] = [value(p), value(q)];
    if (a >= 0) out.push(p);
    if (a * b < 0) out.push(p.map((v, c) => v + ((q[c] - v) * a) / (a - b)));
  });
  return out;
}

/** The ends of the line `value` = 0 within a convex polygon, or null. */
function lineIn(polygon, value) {
  const on = [];
  polygon.forEach((p, n) => {
    const q = polygon[(n + 1) % polygon.length];
    const [a, b] = [value(p), value(q)];
    if (Math.abs(a) < HAIR) on.push(p);
    else if (a * b < 0 && Math.abs(b) >= HAIR) on.push(p.map((v, c) => v + ((q[c] - v) * a) / (a - b)));
  });
  let best = null;
  let long = HAIR;
  for (const p of on) {
    for (const q of on) {
      const d = Math.hypot(p[0] - q[0], p[1] - q[1]);
      if (d > long) [best, long] = [[p, q], d];
    }
  }
  return best;
}

/**
 * The slab of one slice, `there`, cut by the picture of another, `here`. In pixels of `here`:
 * `area` is the outline of the band, `middle` the line where the centre of the slice passes and
 * `edges` its two faces, each null where it is not in the picture. The band ends where the images
 * of the other slice end. Null if the two do not meet or are parallel.
 */
export function bandOf(here, there) {
  if (Math.hypot(...cross(here.normal, there.normal)) < PARALLEL) return null;
  const m = intoFrame(there);
  // Each coordinate of `there` is a linear function of the place in the picture.
  const linear = m.slice(0, 3).map((row) => {
    const [x, y] = [dot(row, here.right), dot(row, here.below)];
    const start = dot(row, here.origin) + row[3];
    return ([c, r]) => start + c * x + r * y;
  });
  const [w, h] = here.size;
  let shared = [[-0.5, -0.5], [w - 0.5, -0.5], [w - 0.5, h - 0.5], [-0.5, h - 0.5]];
  there.size.forEach((size, n) => {
    shared = keep(shared, (p) => linear[n](p) + 0.5);
    shared = keep(shared, (p) => size - 0.5 - linear[n](p));
  });
  const [off, half] = [linear[2], there.thickness / 2];
  const area = keep(keep(shared, (p) => half - off(p)), (p) => half + off(p));
  const twice = area.reduce((sum, p, n) => {
    const q = area[(n + 1) % area.length];
    return sum + p[0] * q[1] - q[0] * p[1];
  }, 0);
  if (area.length < 3 || Math.abs(twice) < HAIR) return null;
  return {
    area, middle: lineIn(shared, off),
    edges: [-half, half].map((level) => lineIn(shared, (p) => off(p) - level)),
  };
}
