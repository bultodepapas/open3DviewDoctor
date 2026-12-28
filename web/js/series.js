// Another series of the exam: its own slices as the scanner made them, at the point that every
// view shares. No slice here is put together from others, and none stands in for a missing one.

import { el } from './dom.js';
import { gltfToLps, invertAffine, lettersOf, transform } from './bridge.js';
import { drawBand, drawCrosshair, drawOutline, nameBands } from './marks.js';
import { crossSection } from './section.js';
import { bandOf, frameOf, placeIn, pointOn, stackOf } from './slab.js';

/** Which way a picture lies on the screen, by the patient axis its slices are stacked along: to the
 * right and down, LPS. The same as for the other images: seen from the feet, from the front, and
 * with the face to the left. */
const LAID = [
  { right: [0, 1, 0], down: [0, 0, -1] },
  { right: [1, 0, 0], down: [0, 0, -1] },
  { right: [1, 0, 0], down: [0, 1, 0] },
];
/** Of the voxels of a series, about this many say which grey values are common. */
const SAMPLE = 20_000;

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const unit = (v) => v.map((x) => x / Math.hypot(...v));
const largest = (v) => v.reduce((best, x, n) => (Math.abs(x) > Math.abs(v[best]) ? n : best), 0);

/** The grid of a series from the server's list, laid out as a picture. */
export function stackOfSeries(said) {
  const axis = said.slice_axis ?? largest([0, 1, 2].map((c) =>
    Math.hypot(...[0, 1, 2].map((r) => said.affine_lps[r][c]))));
  const grid = { toPatient: said.affine_lps, shape: said.shape, axis, thickness: said.slice_thickness_mm };
  const plain = stackOf(grid);
  const { right } = LAID[largest(plain.normal)];
  const turned = Math.abs(dot(unit(plain.below), right)) > Math.abs(dot(unit(plain.right), right));
  return turned ? stackOf({ ...grid, across: plain.down, down: plain.across }) : plain;
}

/** The common range of the values: from the 1st to the 99th of a hundred. */
function windowOf(data) {
  const step = Math.max(1, Math.floor(data.length / SAMPLE));
  const some = [];
  for (let n = 0; n < data.length; n += step) some.push(data[n]);
  some.sort((a, b) => a - b);
  const low = some[Math.floor(0.01 * (some.length - 1))];
  const high = some[Math.floor(0.99 * (some.length - 1))];
  return high > low ? { low, high } : { low: some[0], high: some.at(-1) + 1e-6 };
}

export class SeriesView {
  /**
   * @param {object} said the series, from the manifest
   * @param {{tokens: object, onPoint: (point: number[]) => void, onPick: (point: number[]) => void,
   *          onDraw: (view: SeriesView) => void, others: () => object[],
   *          nameOf: (frame: object) => string}} options
   */
  constructor(said, { tokens, onPoint, onPick, onDraw, others, nameOf }) {
    Object.assign(this, { said, style: tokens.slice, onPoint, onPick, onDraw, others, nameOf });
    this.id = said.id;
    this.stack = stackOfSeries(said);
    this.toIndex = invertAffine(said.affine_lps);
    this.outlines = [];
    this.bare = false;
    this.zoom = 1;
    this.point = null;
    this.place = null;
    this.moved = new WeakMap(); // a surface, on the grid of this series
    this.sections = new Map();
    this._layOut();
    this._build();
  }

  /** Whether a picture runs against its columns or rows. */
  _layOut() {
    const { stack } = this;
    const { right, down } = LAID[largest(stack.normal)];
    this.flip = [dot(stack.right, right) < 0, dot(stack.below, down) < 0];
    const way = (v, back) => v.map((x) => (back ? -x : x));
    const [across, below] = [way(stack.right, this.flip[0]), way(stack.below, this.flip[1])];
    this.letters = {
      left: lettersOf(way(across, true)), right: lettersOf(across),
      top: lettersOf(way(below, true)), bottom: lettersOf(below),
    };
  }

  _build() {
    const step = (by, sign) => el('button', {
      type: 'button', 'data-step': by, onclick: () => this.step(Number(by)),
    }, sign);
    this.canvas = el('canvas');
    this.message = el('p', { class: 'missed', hidden: true });
    this.stage = el('div', { class: 'series-stage' }, this.canvas,
      ['left', 'right', 'top', 'bottom'].map((side) => el('span', { class: `letter ${side}` })),
      this.message, el('div', { class: 'tile-tools' }, step('-1', '−'), step('1', '+')));
    this.words = el('figcaption', { class: 'note' });
    this.node = el('figure', { class: 'series-view', 'data-series': this.id }, this.stage, this.words);
    let start = null;
    this.canvas.addEventListener('pointerdown', (e) => {
      start = e.isPrimary && e.button === 0 ? [e.clientX, e.clientY] : null;
    });
    this.canvas.addEventListener('pointerup', (e) => {
      if (!start || Math.hypot(e.clientX - start[0], e.clientY - start[1]) > 5) return;
      const box = this.canvas.getBoundingClientRect();
      const point = this.pointAt(e.clientX - box.left, e.clientY - box.top);
      if (!point) return;
      this.onPoint(point);
      this.onPick(point);
    });
    this.watch = new ResizeObserver(() => this.redraw());
    this.watch.observe(this.stage);
  }

  /** @param {{shape: number[], data: ArrayLike<number>}} volume from readNifti */
  setVolume({ shape, data }) {
    if (shape.some((n, a) => n !== this.said.shape[a])) throw new Error('the series has another grid');
    this.data = data;
    this.window = windowOf(data);
    this.redraw();
  }

  goTo(point) {
    this.point = point;
    this.place = point && placeIn(this.stack, point);
    this.redraw();
  }

  get outside() {
    return this.place?.where === 'outside';
  }

  /** Moves by whole slices. The point goes with it, to the middle of the new slice. */
  step(by) {
    if (!this.place || this.outside) return;
    const { slice, column, row } = this.place;
    const to = Math.min(this.stack.count - 1, Math.max(0, slice + by));
    if (to !== slice) this.onPoint(pointOn(frameOf(this.stack, to), column, row));
  }

  /** The slice on the screen, for the other views; null if there is none. */
  frame() {
    if (!this.data || !this.place || this.outside) return null;
    return { ...frameOf(this.stack, this.place.slice), id: this.id, image: this.place.slice + 1 };
  }

  setOverlay(outlines) {
    this.outlines = outlines;
    this.redraw();
  }

  /** 1 is the whole image. Larger: that much closer, with the point in the middle. */
  setZoom(zoom) {
    if (zoom === this.zoom) return;
    this.zoom = zoom;
    this.redraw();
  }

  setBare(bare) {
    this.bare = bare;
    this.redraw();
  }

  redraw() {
    this.pending ??= requestAnimationFrame(() => {
      this.pending = null;
      this._draw();
    });
  }

  close() {
    cancelAnimationFrame(this.pending);
    this.watch.disconnect();
    this.node.remove();
  }

  /** The picture as large as it fits, or closer, a millimetre as long across as down. */
  _fit() {
    const { stack, stage } = this;
    const [w, h] = [stage.clientWidth, stage.clientHeight];
    const pitch = [stack.right, stack.below].map((v) => Math.hypot(...v));
    const scale = Math.min(w / (stack.size[0] * pitch[0]), h / (stack.size[1] * pitch[1]));
    const size = stack.size.map((n, a) => n * pitch[a] * scale);
    const whole = { x: (w - size[0]) / 2, y: (h - size[1]) / 2, w: size[0], h: size[1] };
    if (this.zoom === 1 || !this.place) return whole;
    const box = { x: 0, y: 0, w: size[0] * this.zoom, h: size[1] * this.zoom };
    const [x, y] = this.toScreen(this.place.column, this.place.row, box);
    return { ...box, x: w / 2 - x, y: h / 2 - y };
  }

  /** A place on the slice, in pixels of the scan, to CSS pixels of the canvas, and back. */
  toScreen(column, row, box = this.box) {
    const at = [column, row].map((v, a) => {
      const share = (v + 0.5) / this.stack.size[a];
      return this.flip[a] ? 1 - share : share;
    });
    return [box.x + at[0] * box.w, box.y + at[1] * box.h];
  }

  pointAt(x, y) {
    const { box } = this;
    if (!box || !this.place || this.outside) return null;
    const [column, row] = [(x - box.x) / box.w, (y - box.y) / box.h].map((share, a) =>
      (this.flip[a] ? 1 - share : share) * this.stack.size[a] - 0.5);
    const inside = [column, row].every((v, a) => v >= -0.5 && v <= this.stack.size[a] - 0.5);
    return inside ? pointOn(frameOf(this.stack, this.place.slice), column, row) : null;
  }

  _draw() {
    const ratio = Math.min(devicePixelRatio, 2);
    const [w, h] = [this.stage.clientWidth, this.stage.clientHeight];
    if (!w || !h) return;
    Object.assign(this.canvas, { width: Math.round(w * ratio), height: Math.round(h * ratio) });
    const g = this.canvas.getContext('2d');
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    const shown = Boolean(this.data && this.place && !this.outside);
    this.box = this._fit();
    if (shown) {
      const { box } = this;
      const { slice, column, row } = this.place;
      g.save();
      g.translate(box.x + (this.flip[0] ? box.w : 0), box.y + (this.flip[1] ? box.h : 0));
      g.scale(this.flip[0] ? -1 : 1, this.flip[1] ? -1 : 1);
      g.drawImage(this._image(slice), 0, 0, box.w, box.h);
      g.restore();
      if (!this.bare) {
        g.save();
        g.beginPath();
        g.rect(box.x, box.y, box.w, box.h);
        g.clip();
        const toScreen = (c, r) => this.toScreen(c, r);
        const here = this.frame();
        const bands = this.others().map((there) => {
          const band = there.id !== this.id && bandOf(here, there);
          const points = band && drawBand(g, band, toScreen, this.style);
          return points && { points, name: this.nameOf(there) };
        }).filter(Boolean);
        for (const item of [...this.outlines].sort((a, b) => a.selected - b.selected)) {
          drawOutline(g, item, this._section(item, slice), toScreen, this.style);
        }
        drawCrosshair(g, ...this.toScreen(column, row), box, this.style);
        g.restore();
        nameBands(g, bands, { x: 0, y: 0, w, h }, this.style);
      }
    }
    for (const side of ['left', 'right', 'top', 'bottom']) {
      this.stage.querySelector(`.letter.${side}`).textContent = shown ? this.letters[side] : '';
    }
    for (const button of this.stage.querySelectorAll('button')) {
      const to = (this.place?.slice ?? 0) + Number(button.dataset.step);
      button.disabled = !shown || to < 0 || to >= this.stack.count;
    }
    this.onDraw(this);
  }

  /** One slice in its window, a pixel for each voxel. Nothing is mixed. */
  _image(slice) {
    if (this.kept?.slice === slice) return this.kept.canvas;
    const { stack, data, window: { low, high } } = this;
    const [w, h] = stack.size;
    const canvas = Object.assign(document.createElement('canvas'), { width: w, height: h });
    const g = canvas.getContext('2d');
    const out = g.createImageData(w, h);
    const jump = [1, stack.shape[0], stack.shape[0] * stack.shape[1]];
    let n = 0;
    for (let r = 0; r < h; r++) {
      let at = slice * jump[stack.axis] + r * jump[stack.down];
      for (let c = 0; c < w; c++, at += jump[stack.across]) {
        const v = (255 * (data[at] - low)) / (high - low);
        out.data[n++] = v;
        out.data[n++] = v;
        out.data[n++] = v;
        out.data[n++] = 255;
      }
    }
    g.putImageData(out, 0, 0);
    this.kept = { slice, canvas };
    return canvas;
  }

  /** Where a surface crosses the middle of a slice: an exact cut, on the grid of this series. */
  _section({ key, surface }, slice) {
    const kept = this.sections.get(key);
    if (kept?.slice === slice && kept.surface === surface) return kept.loops;
    if (!this.moved.has(surface)) {
      const out = new Float32Array(surface.points.length);
      for (let n = 0; n < out.length; n += 3) {
        const p = gltfToLps([surface.points[n], surface.points[n + 1], surface.points[n + 2]]);
        out.set(transform(this.toIndex, p), n);
      }
      this.moved.set(surface, out);
    }
    const { axis, across, down } = this.stack;
    const loops = crossSection(this.moved.get(surface), surface.index, axis, slice, across, down);
    this.sections.set(key, { slice, surface, loops });
    return loops;
  }
}
