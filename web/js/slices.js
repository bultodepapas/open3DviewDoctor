// The images: NiiVue draws the grey volume, and this module draws everything on top of it.
//
// NiiVue sits behind this small interface so that it can be replaced: goTo, step, tiles, and the
// onMove and onPick callbacks, all in patient LPS millimetres.
//
// Whatever is drawn on top (outlines, tint, crosshair, letters) uses one mapping per plane, from
// screen to patient, asked from NiiVue itself: the same function it uses to place a click.

import { NVImage, Niivue, SHOW_RENDER, SLICE_TYPE } from '../vendor/niivue/niivue.js';
import { invertAffine, lettersOf, rasToLps, transform } from './bridge.js';
import { crossSection } from './section.js';

export const PLANES = ['axial', 'coronal', 'sagittal'];
const TYPE_OF = {
  axial: SLICE_TYPE.AXIAL,
  coronal: SLICE_TYPE.CORONAL,
  sagittal: SLICE_TYPE.SAGITTAL,
  multi: SLICE_TYPE.MULTIPLANAR,
};
/** The RAS voxel axis a plane is stacked along. */
const STACK_AXIS = { axial: 2, coronal: 1, sagittal: 0 };

/**
 * The colour of a structure as a line on a dark image: the same hue, not darker than `least`
 * (OKLab lightness). A dark red artery would otherwise be lost on black.
 */
export function lineColour(hex, least) {
  const [r, g, b] = [1, 3, 5].map((n) => {
    const v = parseInt(hex.slice(n, n + 2), 16) / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const up = Math.max(0, least - (0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s));
  const [x, y, z] = [l + up, m + up, s + up].map((v) => v ** 3);
  const out = [
    4.0767416621 * x - 3.3077115913 * y + 0.2309699292 * z,
    -1.2684380046 * x + 2.6097574011 * y - 0.3413193965 * z,
    -0.0041960863 * x - 0.7034186147 * y + 1.707614701 * z,
  ].map((v) => Math.min(1, Math.max(0, v <= 0.0031308 ? v * 12.92 : 1.055 * v ** (1 / 2.4) - 0.055)));
  return `rgb(${out.map((v) => Math.round(255 * v)).join(' ')})`;
}

const minus = (a, b) => a.map((v, n) => v - b[n]);
const largest = (v) => v.reduce((best, x, n) => (Math.abs(x) > Math.abs(v[best]) ? n : best), 0);

export class Slices {
  /**
   * @param {{canvas: HTMLCanvasElement, overlay: HTMLCanvasElement, tokens: object,
   *          onMove: (point: number[]) => void, onPick: (point: number[]) => void,
   *          onLayout: (tiles: object[]) => void}} options
   */
  constructor({ canvas, overlay, tokens, onMove, onPick, onLayout }) {
    this.canvas = canvas;
    this.overlay = overlay;
    this.style = tokens.slice;
    this.onMove = onMove;
    this.onPick = onPick;
    this.onLayout = onLayout;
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
    this.nv.onLocationChange = () => this.onMove(this.crosshair());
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
  }

  get ready() {
    return Boolean(this.fractionToPatient);
  }

  /** The point the planes cross in, LPS mm. */
  crosshair() {
    return rasToLps([...this.nv.frac2mm(this.nv.scene.crosshairPos, 0, true)].slice(0, 3));
  }

  /** Moves every plane to a point, on the centre of the voxel that holds it. */
  goTo(point) {
    if (!this.ready) return;
    const fraction = transform(this.patientToFraction, point);
    this.nv.scene.crosshairPos = fraction.map((f, n) => {
      const voxel = Math.min(this.shape[n] - 1, Math.max(0, Math.floor(f * this.shape[n])));
      return (voxel + 0.5) / this.shape[n];
    });
    this.nv.drawScene();
    this.onMove(this.crosshair());
  }

  /** Moves one plane by whole images. */
  step(plane, by) {
    const move = [0, 0, 0];
    move[STACK_AXIS[plane]] = by;
    this.nv.moveCrosshairInVox(...move);
  }

  /** @param {'multi' | 'axial' | 'coronal' | 'sagittal'} planes */
  setPlanes(planes) {
    this.planes = planes;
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

  /**
   * What to draw on the images.
   * @param {{key: string, colour: string, dashed: boolean, selected: boolean,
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
      tiles.push({
        plane, x, y, w, h, perX, perY, origin, toFraction,
        toPatient: (px, py) => transform(this.fractionToPatient, toFraction(px, py)),
        letters: {
          left: lettersOf(back(across)),
          right: lettersOf(across),
          top: lettersOf(back(down)),
          bottom: lettersOf(down),
        },
        image: Math.floor(slice.sliceFrac * this.shape[STACK_AXIS[plane]]) + 1,
        images: this.shape[STACK_AXIS[plane]],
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
      if (!start || Math.hypot(e.clientX - start[0], e.clientY - start[1]) > 5) return;
      const box = this.canvas.getBoundingClientRect();
      const [x, y] = [e.clientX - box.left, e.clientY - box.top];
      const tile = this.tiles().find(
        (t) => x >= t.x && y >= t.y && x < t.x + t.w && y < t.y + t.h,
      );
      if (tile) this.onPick(tile.toPatient(x, y));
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
    for (const tile of tiles) {
      g.setTransform(1, 0, 0, 1, 0, 0);
      if (this.tint && this.labels) this._drawTint(g, tile, ratio);
      g.setTransform(ratio, 0, 0, ratio, 0, 0);
      g.save();
      g.beginPath();
      g.rect(tile.x, tile.y, tile.w, tile.h);
      g.clip();
      this._drawOutlines(g, tile);
      this._drawCrosshair(g, tile);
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
    const toScreen = (loop, n) => [
      tile.x + (loop[n] - tile.origin[across]) / tile.perX[across],
      tile.y + (loop[n + 1] - tile.origin[down]) / tile.perY[down],
    ];
    const { outline, outline_selected: strong, outline_check_with_care: care } = this.style;
    g.lineJoin = 'round';
    for (const item of [...this.outlines].sort((a, b) => a.selected - b.selected)) {
      const look = item.selected ? strong : outline;
      const path = new Path2D();
      for (const loop of this._section(item, through, level, across, down)) {
        for (let n = 0; n < loop.length; n += 2) {
          if (n === 0) path.moveTo(...toScreen(loop, n));
          else path.lineTo(...toScreen(loop, n));
        }
      }
      g.setLineDash([]);
      g.strokeStyle = look.casing;
      g.lineWidth = look.width_px + 2 * look.casing_px;
      g.globalAlpha = 0.6;
      g.stroke(path);
      g.globalAlpha = 1;
      g.setLineDash(item.dashed ? care.dash_px : []);
      g.strokeStyle = lineColour(item.colour, this.style.outline_lightness);
      g.lineWidth = look.width_px;
      g.stroke(path);
    }
    g.setLineDash([]);
  }

  /** Where the final 3D surface crosses a plane, kept until the plane moves. */
  _section(item, through, level, across, down) {
    const id = `${item.key}/${through}`;
    const kept = this.sections.get(id);
    if (kept?.level === level) return kept.loops;
    item.surface.fraction ??= this._toFractions(item.surface.points);
    const loops = crossSection(item.surface.fraction, item.surface.index, through, level, across, down);
    this.sections.set(id, { level, loops });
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

  /** The plane whose image goes into the 3D view: the chosen one, or the one the scan was made in,
   * where the voxels are longest. */
  get cutPlane() {
    if (PLANES.includes(this.planes)) return this.planes;
    const m = this.fractionToPatient;
    const long = [0, 1, 2].map((a) => Math.hypot(m[0][a], m[1][a], m[2][a]) / this.shape[a]);
    return PLANES.find((p) => STACK_AXIS[p] === largest(long));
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
  cut(faces, dimmed) {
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
    const wide = Math.hypot(...minus(corners[1], corners[0]));
    const high = Math.hypot(...minus(corners[2], corners[0]));
    const image = this._image(through, across, down, this.imageAt(plane).at);
    const perMm = 1024 / Math.max(wide, high);
    const sheet = () => {
      const canvas = document.createElement('canvas');
      Object.assign(canvas, { width: Math.round(wide * perMm), height: Math.round(high * perMm) });
      return canvas;
    };
    const around = sheet();
    const inside = sheet();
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
    const canvas = document.createElement('canvas');
    Object.assign(canvas, { width: this.shape[across], height: this.shape[down] });
    const g = canvas.getContext('2d');
    const out = g.createImageData(canvas.width, canvas.height);
    const [volume] = this.nv.volumes;
    const { low, high } = this.contrast;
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
    g.putImageData(out, 0, 0);
    return canvas;
  }

  _drawCrosshair(g, tile) {
    const at = [...this.nv.scene.crosshairPos];
    const [across, down] = [largest(tile.perX), largest(tile.perY)];
    const x = tile.x + (at[across] - tile.origin[across]) / tile.perX[across];
    const y = tile.y + (at[down] - tile.origin[down]) / tile.perY[down];
    const { width_px: width, gap_px: gap, colour, opacity } = this.style.crosshair;
    g.strokeStyle = colour;
    g.lineWidth = width;
    g.globalAlpha = opacity;
    g.beginPath();
    for (const [x1, y1, x2, y2] of [
      [tile.x, y, x - gap, y],
      [x + gap, y, tile.x + tile.w, y],
      [x, tile.y, x, y - gap],
      [x, y + gap, x, tile.y + tile.h],
    ]) {
      if (x2 > x1 || y2 > y1) {
        g.moveTo(x1, y1);
        g.lineTo(x2, y2);
      }
    }
    g.stroke();
    g.globalAlpha = 1;
  }
}

