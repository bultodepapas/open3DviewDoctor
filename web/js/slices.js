// The images: NiiVue draws the grey volume, and this module draws everything on top of it.
//
// NiiVue sits behind this small interface so that it can be replaced: goTo, step, tiles, and the
// onMove and onPick callbacks, all in patient LPS millimetres. There is one point, `point`, exactly
// where it was set; each plane shows the slice nearest to it.
//
// Whatever is drawn on top (outlines, tint, crosshair, letters) uses one mapping per plane, from
// screen to patient, asked from NiiVue itself: the same function it uses to place a click.

import { NVImage, Niivue, SHOW_RENDER, SLICE_TYPE } from '../vendor/niivue/niivue.js';
import { invertAffine, lettersOf, rasToLps, transform } from './bridge.js';
import { drawBand, drawCrosshair, drawOutline, nameBands } from './marks.js';
import { crossSection } from './section.js';
import { bandOf, frameOf, placeIn, pointOn, stackOf } from './slab.js';

export const PLANES = ['axial', 'coronal', 'sagittal'];
const TYPE_OF = {
  axial: SLICE_TYPE.AXIAL,
  coronal: SLICE_TYPE.CORONAL,
  sagittal: SLICE_TYPE.SAGITTAL,
  multi: SLICE_TYPE.MULTIPLANAR,
};
/** The RAS voxel axis a plane is stacked along. */
const STACK_AXIS = { axial: 2, coronal: 1, sagittal: 0 };

const minus = (a, b) => a.map((v, n) => v - b[n]);
const largest = (v) => v.reduce((best, x, n) => (Math.abs(x) > Math.abs(v[best]) ? n : best), 0);

export class Slices {
  /**
   * @param {{canvas: HTMLCanvasElement, overlay: HTMLCanvasElement, tokens: object,
   *          onMove: (point: number[]) => void, onPick: (point: number[]) => void,
   *          onLayout: (tiles: object[]) => void, others?: () => object[],
   *          nameOf?: (frame: object) => string}} options
   * `others`: the slices that other views show now, as frames of slab.js. `nameOf`: their names.
   */
  constructor({ canvas, overlay, tokens, onMove, onPick, onLayout, others = () => [], nameOf = () => '' }) {
    this.canvas = canvas;
    this.overlay = overlay;
    this.style = tokens.slice;
    this.onMove = onMove;
    this.onPick = onPick;
    this.onLayout = onLayout;
    this.others = others;
    this.nameOf = nameOf;
    this.zoom = 1;
    this.bare = false; // the images alone, with nothing drawn on them
    this.point = null;
    this.outside = false; // whether this series does not cover the point
    this.outlines = [];
    this.labels = null;
    this.tint = null;
    this.sections = new Map();
    this.nv = new Niivue({
      // Seen from the feet and from the front, as radiologists do: the patient's right is on
      // the left of the screen, as in the 3D front view. The letters are not tied to this
      // setting. They are worked out from the mapping, in `tiles`.
      isRadiologicalConvention: true,
      sagittalNoseLeft: true,
      isOrientationTextVisible: false,
      multiplanarShowRender: SHOW_RENDER.NEVER,
      multiplanarPadPixels: 4,
      // A click lands on a voxel, so the image shown is one that was acquired.
      isForceMouseClickToVoxelCenters: true,
      crosshairWidth: 0,
      dragAndDropEnabled: false,
      viewModeHotKey: '',
      clipPlaneHotKey: '',
      cycleClipPlaneHotKey: '',
      loadingText: '',
      logLevel: 'error',
      backColor: [0, 0, 0, 1],
    });
  }

  /** @param {ArrayBuffer} buffer the volume, a NIfTI file */
  async load(buffer) {
    await this.nv.attachToCanvas(this.canvas);
    const image = await NVImage.loadFromUrl({ url: buffer, name: 'volume.nii.gz' });
    this.nv.addVolume(image);
    // NiiVue has no "after drawing" event, and everything on top must follow each redraw.
    const draw = this.nv.drawScene.bind(this.nv);
    this.nv.drawScene = () => {
      const result = draw();
      this.redraw();
      return result;
    };
    this.nv.onLocationChange = () => this._moved();
    this._measureGrid();
    this._listenForPicks();
    this.setPlanes('multi');
    this.goTo(this.crosshair());
  }

  /** Matrices between LPS mm and NiiVue's 0-to-1 volume coordinates, from NiiVue itself. */
  _measureGrid() {
    const at = (f) => rasToLps([...this.nv.frac2mm(f, 0, true)].slice(0, 3));
    const zero = at([0, 0, 0]);
    const ends = [at([1, 0, 0]), at([0, 1, 0]), at([0, 0, 1])].map((p) => minus(p, zero));
    this.fractionToPatient = [
      ...[0, 1, 2].map((r) => [ends[0][r], ends[1][r], ends[2][r], zero[r]]),
      [0, 0, 0, 1],
    ];
    this.patientToFraction = invertAffine(this.fractionToPatient);
    this.shape = [...this.nv.volumes[0].dimsRAS].slice(1, 4);
    this.setSeries({});
  }

  /**
   * What the record says of the series: the direction its slices were stacked in, LPS, and how
   * thick they are in mm. In that direction a slice is as thick as the scanner says; the other two
   * planes are put together, one voxel thick.
   */
  setSeries({ direction = null, thickness = null }) {
    const m = this.fractionToPatient;
    const grid = [0, 1, 2].map((r) => {
      const steps = [0, 1, 2].map((c) => m[r][c] / this.shape[c]);
      return [...steps, m[r][3] + (steps[0] + steps[1] + steps[2]) / 2]; // centre of the first voxel
    });
    const along = (c) => {
      const step = [0, 1, 2].map((r) => m[r][c]);
      return Math.abs(step.reduce((sum, v, r) => sum + v * direction[r], 0)) / Math.hypot(...step);
    };
    this.acquired = direction && largest([0, 1, 2].map(along));
    this.grid = [...grid, [0, 0, 0, 1]];
    this.thickness = thickness;
    this.stacks = Object.fromEntries(PLANES.map((plane) => [plane, this._stack(plane)]));
  }

  _stack(plane, order = {}) {
    const axis = STACK_AXIS[plane];
    const own = this.acquired === null || axis === this.acquired;
    const voxel = Math.hypot(...[0, 1, 2].map((r) => this.grid[r][axis]));
    return stackOf({
      toPatient: this.grid, shape: this.shape, axis, ...order,
      thickness: own ? this.thickness : voxel, from: own ? 'header' : 'voxel',
    });
  }

  get ready() {
    return Boolean(this.fractionToPatient);
  }

  /** The point the planes cross in, LPS mm: the centre of the voxel that holds `point`. */
  crosshair() {
    return rasToLps([...this.nv.frac2mm(this.nv.scene.crosshairPos, 0, true)].slice(0, 3));
  }

  /** NiiVue moved the planes, from voxel to voxel. It also calls when nothing moved. */
  _moved() {
    // A redraw of the previous voxel cannot bring an out-of-coverage point back into the scan.
    if (this.at && [...this.nv.scene.crosshairPos].every((f, n) => Math.abs(f - this.at[n]) < 1e-6)) return;
    this.at = [...this.nv.scene.crosshairPos];
    this.outside = false;
    this.point = this.crosshair();
    this.onMove(this.point);
  }

  /** Moves every plane to the slice nearest to a point. One that the series does not cover moves
   * nothing: `outside` is then true, and no slice stands for it. */
  goTo(point) {
    if (!this.ready) return;
    this.point = [...point];
    this.outside = PLANES.some((p) => placeIn(this.stacks[p], point).where === 'outside');
    if (!this.outside) {
      const fraction = transform(this.patientToFraction, point);
      this.at = fraction.map((f, n) => {
        const voxel = Math.min(this.shape[n] - 1, Math.max(0, Math.floor(f * this.shape[n])));
        return (voxel + 0.5) / this.shape[n];
      });
      this.nv.scene.crosshairPos = [...this.at];
      this._centre();
    }
    this.nv.drawScene();
    this.onMove(this.point);
  }

  /** Moves one plane by whole images. The point goes with it, to the middle of the new slice. */
  step(plane, by) {
    if (this.outside) return;
    const stack = this.stacks[plane];
    const { at } = this.imageAt(plane);
    const to = Math.min(stack.count - 1, Math.max(0, at + by));
    const { column, row } = placeIn(stack, this.point);
    if (to !== at) this.goTo(pointOn(frameOf(stack, to), column, row));
  }

  /** @param {'multi' | 'axial' | 'coronal' | 'sagittal'} planes */
  setPlanes(planes) {
    this.planes = planes;
    if (PLANES.includes(planes)) this.cutAxis = planes;
    this.nv.setSliceType(TYPE_OF[planes]);
  }

  get contrast() {
    const { cal_min: low, cal_max: high, robust_min: robustLow, robust_max: robustHigh } =
      this.nv.volumes[0];
    return { low, high, robustLow, robustHigh };
  }

  setContrast(low, high) {
    Object.assign(this.nv.volumes[0], { cal_min: low, cal_max: high });
    this.nv.updateGLVolume();
  }

  /** @param {import('./labelmap.js').LabelMap | null} labels */
  setLabels(labels) {
    this.labels = labels;
    this.redraw();
  }

  setBare(bare) {
    this.bare = bare;
    this.redraw();
  }

  /** 1 is the whole image. Larger: that much closer, with the point in the middle. */
  setZoom(zoom) {
    if (zoom === this.zoom || !this.ready) return;
    this.zoom = zoom;
    if (!this.outside) this._centre();
    this.nv.drawScene();
  }

  /** NiiVue draws a place p where zoom * p + pan would be in the whole image. In mm along the
   * edges of the images, not of the patient: they differ if the scan was tilted. */
  _centre() {
    const [middle, at] = [[0.5, 0.5, 0.5], transform(this.patientToFraction, this.point)].map((f) => [...this.nv.frac2mm(f, 0, false)].slice(0, 3));
    const pan = middle.map((v, n) => (this.zoom > 1 ? v - this.zoom * at[n] : 0));
    this.nv.scene.pan2Dxyzmm = [...pan, this.zoom];
  }

  /**
   * What to draw on the images.
   * @param {{key: string, colour: string, dash: number[], over?: boolean, selected: boolean,
   *          surface: {points: Float32Array, index: Uint32Array}}[]} outlines
   * @param {{label: number, colour: string} | null} tint the label-map area to tint
   */
  setOverlay(outlines, tint) {
    this.outlines = outlines;
    this.tint = tint;
    this.redraw();
  }

  /**
   * One entry per plane on screen. `toPatient` maps CSS pixels of the canvas to LPS mm.
   * The mapping is linear, so three points of it are enough to know all of it.
   */
  tiles() {
    if (!this.ready) return [];
    const ratio = this.nv.uiData.dpr || 1;
    const tiles = [];
    this.nv.screenSlices.forEach((slice, n) => {
      const plane = PLANES[slice.axCorSag];
      if (!plane || !Number.isFinite(slice.sliceFrac)) return;
      const [x, y, w, h] = slice.leftTopWidthHeight.map((v) => v / ratio);
      if (!(w > 1 && h > 1)) return;
      const fraction = (fx, fy) => [
        ...this.nv.screenXY2TextureFrac((x + fx * w) * ratio, (y + fy * h) * ratio, n, false),
      ];
      const [a, b, c] = [fraction(0.1, 0.1), fraction(0.9, 0.1), fraction(0.1, 0.9)];
      const perX = minus(b, a).map((v) => v / (0.8 * w));
      const perY = minus(c, a).map((v) => v / (0.8 * h));
      const origin = a.map((v, i) => v - perX[i] * 0.1 * w - perY[i] * 0.1 * h);
      const toFraction = (px, py) =>
        origin.map((v, i) => v + perX[i] * (px - x) + perY[i] * (py - y));
      const linear = (d) =>
        [0, 1, 2].map((r) => d.reduce((sum, v, i) => sum + this.fractionToPatient[r][i] * v, 0));
      const [across, down] = [linear(perX), linear(perY)];
      const back = (v) => v.map((s) => -s);
      const [column, row] = [largest(perX), largest(perY)];
      const stack = this._stack(plane, { across: column, down: row });
      const image = Math.floor(slice.sliceFrac * this.shape[stack.axis]);
      tiles.push({
        stack, outside: this.outside, place: this.point && placeIn(stack, this.point),
        frame: { ...frameOf(stack, image), id: plane, plane, image: image + 1 },
        // From a place in the picture, in voxels, to CSS pixels.
        toScreen: (c, r) => [
          x + ((c + 0.5) / this.shape[column] - origin[column]) / perX[column],
          y + ((r + 0.5) / this.shape[row] - origin[row]) / perY[row],
        ],
        plane, x, y, w, h, perX, perY, origin, toFraction,
        toPatient: (px, py) => transform(this.fractionToPatient, toFraction(px, py)),
        letters: {
          left: lettersOf(back(across)),
          right: lettersOf(across),
          top: lettersOf(back(down)),
          bottom: lettersOf(down),
        },
        image: image + 1,
        images: this.shape[stack.axis],
      });
    });
    return tiles;
  }

  _listenForPicks() {
    let start = null;
    this.canvas.addEventListener('pointerdown', (e) => {
      start = e.isPrimary && e.button === 0 ? [e.clientX, e.clientY] : null;
    });
    this.canvas.addEventListener('pointerup', (e) => {
      const clicked = start && Math.hypot(e.clientX - start[0], e.clientY - start[1]) <= 5;
      const box = this.canvas.getBoundingClientRect();
      const [x, y] = [e.clientX - box.left, e.clientY - box.top];
      const tile = this.tiles().find(
        (t) => x >= t.x && y >= t.y && x < t.x + t.w && y < t.y + t.h,
      );
      if (clicked && tile) this.onPick(tile.toPatient(x, y));
      // Not while the pointer is down: the image would run away under it.
      if (this.zoom > 1 && start) this.goTo(this.point);
    });
  }

  redraw() {
    if (this.pending || !this.ready) return;
    this.pending = requestAnimationFrame(() => {
      this.pending = 0;
      this._drawOverlay();
    });
  }

  _drawOverlay() {
    const ratio = this.nv.uiData.dpr || 1;
    const { width, height } = this.canvas;
    if (this.overlay.width !== width) this.overlay.width = width;
    if (this.overlay.height !== height) this.overlay.height = height;
    const g = this.overlay.getContext('2d');
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, width, height);
    const tiles = this.tiles();
    const others = this.others();
    for (const tile of tiles) {
      g.setTransform(1, 0, 0, 1, 0, 0);
      if (tile.outside) {
        // No slice of this series holds the point, so none is shown as if it did.
        g.fillStyle = this.style.background;
        g.fillRect(...[tile.x, tile.y, tile.w, tile.h].map((v) => v * ratio));
        continue;
      }
      if (this.bare) continue;
      if (this.tint && this.labels) this._drawTint(g, tile, ratio);
      g.setTransform(ratio, 0, 0, ratio, 0, 0);
      g.save();
      g.beginPath();
      g.rect(tile.x, tile.y, tile.w, tile.h);
      g.clip();
      const bands = [...tiles.map((t) => t.frame), ...others].filter((f) => f.id !== tile.frame.id)
        .map((frame) => this._drawBand(g, tile, frame)).filter(Boolean);
      this._drawOutlines(g, tile);
      if (tile.place) drawCrosshair(g, ...tile.toScreen(tile.place.column, tile.place.row), tile, this.style);
      nameBands(g, bands, tile, this.style);
      g.restore();
    }
    this.onLayout(tiles);
  }

  /** Tints the voxels of one label. Each screen pixel asks the label map: nothing is smoothed. */
  _drawTint(g, tile, ratio) {
    const [left, top] = [Math.round(tile.x * ratio), Math.round(tile.y * ratio)];
    const [w, h] = [Math.round(tile.w * ratio), Math.round(tile.h * ratio)];
    const index = (px, py) => transform(this.labels.toIndex, tile.toPatient(px / ratio, py / ratio));
    const start = index(left + 0.5, top + 0.5);
    const dx = minus(index(left + 1.5, top + 0.5), start);
    const dy = minus(index(left + 0.5, top + 1.5), start);
    const image = g.createImageData(w, h);
    const out = new Uint32Array(image.data.buffer);
    const rgb = parseInt(this.tint.colour.slice(1), 16);
    const alpha = Math.round(255 * this.style.fill_opacity_selected);
    const paint =
      ((alpha << 24) | ((rgb & 255) << 16) | (rgb & 0xff00) | ((rgb >> 16) & 255)) >>> 0;
    for (let y = 0, n = 0; y < h; y++) {
      for (let x = 0; x < w; x++, n++) {
        const at = this.labels.labelAtIndex(
          Math.round(start[0] + x * dx[0] + y * dy[0]),
          Math.round(start[1] + x * dx[1] + y * dy[1]),
          Math.round(start[2] + x * dx[2] + y * dy[2]),
        );
        if (at === this.tint.label) out[n] = paint;
      }
    }
    g.putImageData(image, left, top);
  }

  _drawOutlines(g, tile) {
    const [across, down] = [largest(tile.perX), largest(tile.perY)];
    const through = 3 - across - down;
    const level = tile.origin[through];
    const toScreen = (a, d) => [
      tile.x + (a - tile.origin[across]) / tile.perX[across],
      tile.y + (d - tile.origin[down]) / tile.perY[down],
    ];
    for (const item of [...this.outlines].sort((a, b) => a.selected - b.selected)) {
      drawOutline(g, item, this._section(item, through, level, across, down), toScreen, this.style);
    }
  }

  _drawBand(g, tile, frame) {
    const band = bandOf(tile.frame, frame);
    const points = band && drawBand(g, band, tile.toScreen, this.style);
    return points && { points, name: this.nameOf(frame) };
  }

  /** The slices on the screen, for the other views. None while the series misses the point. */
  frames() {
    return this.outside ? [] : this.tiles().map((t) => t.frame);
  }

  /** Where the final 3D surface crosses a plane, kept until the plane moves. */
  _section(item, through, level, across, down) {
    const id = `${item.key}/${through}`;
    const kept = this.sections.get(id);
    if (kept?.level === level && kept.surface === item.surface) return kept.loops;
    item.surface.fraction ??= this._toFractions(item.surface.points);
    const loops = crossSection(item.surface.fraction, item.surface.index, through, level, across, down);
    this.sections.set(id, { level, surface: item.surface, loops });
    return loops;
  }

  /** Surface points from glTF metres to volume coordinates, through bridge.js's one rule. */
  _toFractions(points) {
    const m = this.patientToFraction;
    const out = new Float32Array(points.length);
    for (let n = 0; n < points.length; n += 3) {
      // gltfToLps written out: this runs for every vertex.
      const x = points[n] * 1000;
      const y = -points[n + 2] * 1000;
      const z = points[n + 1] * 1000;
      for (let r = 0; r < 3; r++) {
        out[n + r] = m[r][0] * x + m[r][1] * y + m[r][2] * z + m[r][3];
      }
    }
    return out;
  }

  /** A mosaic changes the layout, not the last axis chosen for the cut. */
  get cutPlane() {
    if (this.cutAxis) return this.cutAxis;
    if (this.acquired !== null) return PLANES.find((p) => STACK_AXIS[p] === this.acquired);
    const m = this.fractionToPatient;
    const long = [0, 1, 2].map((a) => Math.hypot(m[0][a], m[1][a], m[2][a]) / this.shape[a]);
    return PLANES.find((p) => STACK_AXIS[p] === largest(long));
  }

  get cutCoverage() {
    if (this.outside || !this.point) return 'outside';
    // An orthogonal reformat must not disguise a gap in the original stack.
    const source = PLANES.find((p) => STACK_AXIS[p] === this.acquired);
    return placeIn(this.stacks[source ?? this.cutPlane], this.point).where;
  }

  get cutOrigin() {
    if (this.acquired === null) return 'grid';
    return STACK_AXIS[this.cutPlane] === this.acquired ? 'acquired' : 'reformatted';
  }

  /** The eight corners of the voxel grid, including any tilt of its stack. */
  volumeCorners() {
    return Array.from({ length: 8 }, (_, n) =>
      transform(this.fractionToPatient, [n & 1, (n >> 1) & 1, (n >> 2) & 1]));
  }

  /** Which image of a plane the crosshair stands on, from 0, and how many there are. */
  imageAt(plane) {
    const [through, all] = [STACK_AXIS[plane], this.shape[STACK_AXIS[plane]]];
    return { at: Math.min(all - 1, Math.floor(this.nv.scene.crosshairPos[through] * all)), all };
  }

  /** Moves one plane to an image. */
  goToImage(plane, at) {
    const by = at - this.imageAt(plane).at;
    if (by) this.step(plane, by);
  }

  /**
   * The image under the crosshair, for the 3D view: one image of the scan as it is, never a mixture
   * of two. `faces`: the measured structures {key, colour, surface}. The image is whole on the faces
   * that the plane cuts through them, and in a picture of its own dimmed around them.
   * Returns both pictures and where their corners lie, LPS mm: 0,0 - 1,0 - 0,1 - 1,1.
   */
  cut(faces, dimmed, imageVisible = true) {
    if (this.cutCoverage !== 'slice') return null;
    const plane = this.cutPlane;
    const through = STACK_AXIS[plane];
    const [across, down] = [0, 1, 2].filter((a) => a !== through);
    const level = this.nv.scene.crosshairPos[through];
    const corner = (a, d) => {
      const f = [level, level, level];
      f[across] = a;
      f[down] = d;
      return transform(this.fractionToPatient, f);
    };
    const corners = [[0, 0], [1, 0], [0, 1], [1, 1]].map(([a, d]) => corner(a, d));
    if (!imageVisible) return { corners };
    const wide = Math.hypot(...minus(corners[1], corners[0]));
    const high = Math.hypot(...minus(corners[2], corners[0]));
    const image = this._image(through, across, down, this.imageAt(plane).at);
    const perMm = 1024 / Math.max(wide, high);
    const [around, inside] = this.cutSheets ??= [document.createElement('canvas'), document.createElement('canvas')];
    for (const canvas of [around, inside]) {
      const w = Math.max(1, Math.round(wide * perMm));
      const h = Math.max(1, Math.round(high * perMm));
      if (canvas.width !== w || canvas.height !== h) Object.assign(canvas, { width: w, height: h });
      else canvas.getContext('2d').clearRect(0, 0, w, h);
    }
    const { width, height } = around;
    let g = around.getContext('2d');
    g.globalAlpha = dimmed;
    g.drawImage(image, 0, 0, width, height);
    g = inside.getContext('2d');
    for (const { key, colour, surface } of faces) {
      const path = new Path2D();
      for (const loop of this._section({ key: `${key}/cut`, surface }, through, level, across, down)) {
        for (let n = 0; n < loop.length; n += 2) path[n ? 'lineTo' : 'moveTo'](loop[n] * width, loop[n + 1] * height);
        path.closePath();
      }
      g.save();
      g.clip(path, 'evenodd');
      g.drawImage(image, 0, 0, width, height);
      g.restore();
      g.strokeStyle = colour;
      g.lineWidth = this.style.outline.width_px * 1.5;
      g.stroke(path);
    }
    return { around, inside, corners };
  }

  /** One image of the scan in the present window, a pixel for each voxel. */
  _image(through, across, down, at) {
    const [volume] = this.nv.volumes;
    const { low, high } = this.contrast;
    const previous = this.cutImage;
    // A new outline or colour can reuse the greyscale pixels of this exact slice.
    if (previous?.volume === volume && previous.through === through && previous.at === at &&
        previous.low === low && previous.high === high) return previous.canvas;
    const canvas = previous?.canvas ?? document.createElement('canvas');
    let out = previous?.out;
    if (out?.width !== this.shape[across] || out?.height !== this.shape[down]) {
      Object.assign(canvas, { width: this.shape[across], height: this.shape[down] });
      out = new ImageData(canvas.width, canvas.height);
    }
    const voxel = [at, at, at];
    let n = 0;
    for (voxel[down] = 0; voxel[down] < canvas.height; voxel[down]++) {
      for (voxel[across] = 0; voxel[across] < canvas.width; voxel[across]++) {
        const v = 255 * (volume.getValue(...voxel) - low) / (high - low);
        out.data[n++] = v;
        out.data[n++] = v;
        out.data[n++] = v;
        out.data[n++] = 255;
      }
    }
    canvas.getContext('2d').putImageData(out, 0, 0);
    this.cutImage = { canvas, out, volume, through, at, low, high };
    return canvas;
  }
}
