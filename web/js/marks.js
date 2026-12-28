// What is drawn on an image, whichever view it is in: outlines, the bands of other slices and the
// crosshair. Each function gets the canvas and a mapping to its CSS pixels, and knows nothing else.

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

/**
 * The line of a surface on an image, with a dark casing.
 * @param {{colour: string, dash: number[], over?: boolean, selected: boolean}} item
 * @param {Float32Array[]} loops pairs of numbers
 * @param {(a: number, d: number) => number[]} toScreen
 */
export function drawOutline(g, item, loops, toScreen, style) {
  const look = item.selected ? style.outline_selected : style.outline;
  const path = new Path2D();
  for (const loop of loops) {
    for (let n = 0; n < loop.length; n += 2) {
      path[n === 0 ? 'moveTo' : 'lineTo'](...toScreen(loop[n], loop[n + 1]));
    }
  }
  g.lineJoin = 'round';
  // The casing of a line drawn over another one is broken too, so that the other shows in the gaps.
  g.setLineDash(item.over ? item.dash : []);
  g.strokeStyle = look.casing;
  g.lineWidth = look.width_px + 2 * look.casing_px;
  g.globalAlpha = 0.6;
  g.stroke(path);
  g.globalAlpha = 1;
  g.setLineDash(item.dash);
  g.strokeStyle = lineColour(item.colour, style.outline_lightness);
  g.lineWidth = look.width_px;
  g.stroke(path);
  g.setLineDash([]);
}

/** A slab thinner than this on the screen is drawn as the line it looks like. */
const THIN_PX = 3;

/**
 * The slab of another view's slice: its two faces broken, its middle thin, the band between them
 * faintly filled. In the colour of the crosshair, because both say where one stands. Gives the
 * outline of the band on the screen if it is wide enough to have a name (see `nameBands`).
 * @param {{area: number[][], middle: number[][] | null, edges: (number[][] | null)[]}} band
 */
export function drawBand(g, band, toScreen, style) {
  const { colour, width_px: width } = style.crosshair;
  const line = (ends) => {
    if (!ends) return;
    g.beginPath();
    g.moveTo(...toScreen(...ends[0]));
    g.lineTo(...toScreen(...ends[1]));
    g.stroke();
  };
  const points = band.area.map((p) => toScreen(...p));
  g.save();
  g.strokeStyle = g.fillStyle = colour;
  g.lineWidth = width;
  const wide = thickness(points) >= THIN_PX;
  if (wide) {
    g.beginPath();
    points.forEach((p, n) => g[n ? 'lineTo' : 'moveTo'](...p));
    g.closePath();
    g.globalAlpha = 0.14;
    g.fill();
    g.globalAlpha = 0.75;
    g.setLineDash([4, 4]);
    band.edges.forEach(line);
    g.setLineDash([]);
  }
  g.globalAlpha = 0.4;
  line(band.middle);
  g.restore();
  return wide ? points : null;
}

/** Of a band, a long thin polygon: twice its area over its perimeter is close to its thickness. */
function thickness(points) {
  let [twice, round] = [0, 0];
  points.forEach(([x, y], n) => {
    const [u, v] = points[(n + 1) % points.length];
    twice += x * v - u * y;
    round += Math.hypot(u - x, v - y);
  });
  return round ? Math.abs(twice) / round : 0;
}

/**
 * Which slice each band is, written beside it where nothing else stands: not another name, nor the
 * letters, the title and the buttons that lie over a picture. A name without a free place is left
 * out; what is under the picture says it too.
 * @param {{name: string, points: number[][]}[]} bands
 * @param {{x: number, y: number, w: number, h: number}} box the picture
 */
export function nameBands(g, bands, box, style) {
  const [high, gap] = [14, 4];
  const [midX, midY] = [box.x + box.w / 2, box.y + box.h / 2];
  const taken = [
    [box.x, box.y, 110, 22], [midX - 14, box.y, 28, 58], [midX - 14, box.y + box.h - 26, 28, 26],
    [box.x, midY - 12, 26, 24], [box.x + box.w - 26, midY - 12, 26, 24],
    [box.x + box.w - 84, box.y + box.h - 84, 84, 84],
  ];
  const free = ([x, y, w, h]) => x >= box.x && y >= box.y && x + w <= box.x + box.w && y + h <= box.y + box.h &&
    taken.every(([u, v, a, b]) => x + w < u || u + a < x || y + h < v || v + b < y);
  g.save();
  g.font = '11px system-ui, sans-serif';
  g.textBaseline = 'top';
  g.lineWidth = 3;
  g.strokeStyle = style.background;
  g.fillStyle = style.text;
  for (const { name, points } of bands) {
    const wide = g.measureText(name).width;
    const [xs, ys] = [0, 1].map((c) => points.map((p) => p[c]));
    const [left, top] = [Math.max(box.x, Math.min(...xs)), Math.max(box.y, Math.min(...ys))];
    const [right, bottom] = [Math.min(box.x + box.w, Math.max(...xs)), Math.min(box.y + box.h, Math.max(...ys))];
    const upright = bottom - top > right - left;
    const places = [0.06, 0.14, 0.22, 0.3, 0.7, 0.78, 0.86, 0.94].flatMap((share) => {
      // The two faces of the band there, on the screen.
      const at = upright ? top + share * (bottom - top) : left + share * (right - left);
      const across = crossings(points, upright ? 1 : 0, at);
      const [low, up] = [Math.min(...across), Math.max(...across)];
      return upright ? [[up + gap, at], [low - gap - wide, at]] : [[at, low - gap - high], [at, up + gap]];
    });
    const place = places.map(([x, y]) => [x, y, wide, high]).find(free);
    if (!place) continue;
    taken.push(place);
    g.strokeText(name, place[0], place[1]);
    g.fillText(name, place[0], place[1]);
  }
  g.restore();
}

/** Where the outline of a polygon has the value `at` on one axis: its values on the other. */
function crossings(points, axis, at) {
  return points.flatMap((p, n) => {
    const q = points[(n + 1) % points.length];
    const [a, b] = [p[axis] - at, q[axis] - at];
    return a * b < 0 || a === 0 ? [p[1 - axis] + (a === 0 ? 0 : ((q[1 - axis] - p[1 - axis]) * a) / (a - b))] : [];
  });
}

/** The crosshair at a place, over a box {x, y, w, h}. */
export function drawCrosshair(g, x, y, box, style) {
  const { width_px: width, gap_px: gap, colour, opacity } = style.crosshair;
  g.strokeStyle = colour;
  g.lineWidth = width;
  g.globalAlpha = opacity;
  g.beginPath();
  for (const [x1, y1, x2, y2] of [
    [box.x, y, x - gap, y],
    [x + gap, y, box.x + box.w, y],
    [x, box.y, x, y - gap],
    [x, y + gap, x, box.y + box.h],
  ]) {
    if (x2 > x1 || y2 > y1) {
      g.moveTo(x1, y1);
      g.lineTo(x2, y2);
    }
  }
  g.stroke();
  g.globalAlpha = 1;
}
