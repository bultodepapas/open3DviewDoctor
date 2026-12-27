// The label map on its own grid: which structure is at a point, and where a structure's centre is.
//
// The label map is the canonical result, so it is read here voxel by voxel and never resampled.
// Reading it apart from NiiVue also means that the two can be checked against each other.

import { invertAffine, transform } from './bridge.js';

const TYPES = {
  2: Uint8Array,
  4: Int16Array,
  8: Int32Array,
  256: Int8Array,
  512: Uint16Array,
  768: Uint32Array,
};

async function gunzip(buffer) {
  const head = new Uint8Array(buffer, 0, 2);
  if (head[0] !== 0x1f || head[1] !== 0x8b) return buffer;
  const stream = new Blob([buffer]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Response(stream).arrayBuffer();
}

export class LabelMap {
  /** @param {ArrayBuffer} buffer a NIfTI-1 file, gzipped or not */
  static async read(buffer) {
    return new LabelMap(await gunzip(buffer));
  }

  constructor(raw) {
    const view = new DataView(raw);
    if (view.getInt32(0, true) !== 348) throw new Error('the label map is not a NIfTI-1 file');
    this.shape = [1, 2, 3].map((n) => view.getInt16(40 + 2 * n, true));
    const Type = TYPES[view.getInt16(70, true)];
    if (!Type) throw new Error('the label map does not hold whole numbers');
    if (view.getInt16(254, true) <= 0) throw new Error('the label map has no position record');
    const start = view.getFloat32(108, true);
    const [ni, nj, nk] = this.shape;
    this.data = new Type(raw, start, ni * nj * nk);
    // NIfTI rows are RAS. Negating the x and y rows gives LPS (bridge.js).
    const row = (n, sign) =>
      [0, 1, 2, 3].map((c) => sign * view.getFloat32(280 + 16 * n + 4 * c, true));
    this.toPatient = [row(0, -1), row(1, -1), row(2, 1), [0, 0, 0, 1]];
    this.toIndex = invertAffine(this.toPatient);
    this._measure();
  }

  /** Sums over every voxel, once. */
  _measure() {
    const [ni, nj, nk] = this.shape;
    const found = new Map();
    let n = 0;
    for (let k = 0; k < nk; k++) {
      for (let j = 0; j < nj; j++) {
        for (let i = 0; i < ni; i++, n++) {
          const label = this.data[n];
          if (!label) continue;
          let s = found.get(label);
          if (!s) {
            s = { count: 0, i: 0, j: 0, k: 0, min: [i, j, k], max: [i, j, k] };
            found.set(label, s);
          }
          s.count++;
          s.i += i;
          s.j += j;
          s.k += k;
          if (i < s.min[0]) s.min[0] = i;
          if (i > s.max[0]) s.max[0] = i;
          if (j < s.min[1]) s.min[1] = j;
          if (j > s.max[1]) s.max[1] = j;
          s.max[2] = k;
        }
      }
    }
    this.found = found;
    this.centres = new Map();
  }

  labelAtIndex(i, j, k) {
    const [ni, nj, nk] = this.shape;
    if (i < 0 || j < 0 || k < 0 || i >= ni || j >= nj || k >= nk) return 0;
    return this.data[i + ni * (j + nj * k)];
  }

  /** The label of the voxel that contains a patient point (LPS mm); 0 outside the grid. */
  labelAt(point) {
    return this.labelAtIndex(...transform(this.toIndex, point).map(Math.round));
  }

  /**
   * The centre of a structure in LPS mm: its centre of mass, or, when that lies outside it
   * (a ring, a curved bone), the centre of the nearest voxel that belongs to it.
   */
  centreOf(label) {
    if (this.centres.has(label)) return this.centres.get(label);
    const s = this.found.get(label);
    if (!s) return null;
    let index = [s.i / s.count, s.j / s.count, s.k / s.count];
    if (this.labelAtIndex(...index.map(Math.round)) !== label) index = this._nearest(label, s, index);
    const centre = transform(this.toPatient, index);
    this.centres.set(label, centre);
    return centre;
  }

  _nearest(label, s, target) {
    const size = [0, 1, 2].map((c) => Math.hypot(...[0, 1, 2].map((r) => this.toPatient[r][c])));
    let best = Infinity;
    let at = null;
    for (let k = s.min[2]; k <= s.max[2]; k++) {
      const dk = ((k - target[2]) * size[2]) ** 2;
      if (dk >= best) continue;
      for (let j = s.min[1]; j <= s.max[1]; j++) {
        const dj = dk + ((j - target[1]) * size[1]) ** 2;
        if (dj >= best) continue;
        for (let i = s.min[0]; i <= s.max[0]; i++) {
          const d = dj + ((i - target[0]) * size[0]) ** 2;
          if (d < best && this.labelAtIndex(i, j, k) === label) {
            best = d;
            at = [i, j, k];
          }
        }
      }
    }
    return at;
  }
}
