// The line in which a closed triangle surface crosses a plane.

/** Vertex pairs become one whole number; exact up to 134 million vertices. */
const EDGE = 2 ** 26;

/**
 * @param {ArrayLike<number>} points x, y, z of every vertex
 * @param {ArrayLike<number>} index three vertex numbers per triangle
 * @param {number} through the axis (0, 1, 2) the plane is perpendicular to
 * @param {number} level where the plane lies on that axis
 * @param {number} across the axis written first in the result
 * @param {number} down the axis written second
 * @returns {Float32Array[]} polylines as a, d, a, d...; a closed one ends where it starts
 */
export function crossSection(points, index, through, level, across, down) {
  // Every crossed edge gives one point. Neighbouring triangles share the edge, so the points
  // link up into loops with no search by distance.
  const numbers = new Map();
  const spots = [];
  const links = [];
  const spotOn = (a, b) => {
    const [p, q] = a < b ? [a, b] : [b, a];
    const id = p * EDGE + q;
    let n = numbers.get(id);
    if (n === undefined) {
      n = links.length;
      numbers.set(id, n);
      const from = points[3 * p + through];
      const t = (level - from) / (points[3 * q + through] - from);
      for (const axis of [across, down]) {
        spots.push(points[3 * p + axis] + t * (points[3 * q + axis] - points[3 * p + axis]));
      }
      links.push([]);
    }
    return n;
  };
  for (let n = 0; n < index.length; n += 3) {
    const a = index[n];
    const b = index[n + 1];
    const c = index[n + 2];
    const upA = points[3 * a + through] >= level;
    const upB = points[3 * b + through] >= level;
    const upC = points[3 * c + through] >= level;
    if (upA === upB && upB === upC) continue;
    // The vertex that is alone on its side: the plane crosses the two edges that meet there.
    const [alone, e, f] = upB === upC ? [a, b, c] : upA === upC ? [b, c, a] : [c, a, b];
    const s = spotOn(alone, e);
    const t = spotOn(alone, f);
    links[s].push(t);
    links[t].push(s);
  }
  return chain(spots, links);
}

function chain(spots, links) {
  const loops = [];
  for (let start = 0; start < links.length; start++) {
    while (links[start].length) {
      const line = [spots[2 * start], spots[2 * start + 1]];
      let at = start;
      while (links[at].length) {
        const next = links[at].pop();
        links[next].splice(links[next].indexOf(at), 1);
        line.push(spots[2 * next], spots[2 * next + 1]);
        at = next;
      }
      loops.push(Float32Array.from(line));
    }
  }
  return loops;
}
