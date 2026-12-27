// The bridge between the 3D scene and the slices: one coordinate rule, in one place.
//
// Patient coordinates are DICOM LPS in millimetres: +x to the patient's left, +y to the back,
// +z to the head. glTF is metres with +Y up. NIfTI files and NiiVue use RAS millimetres.
// Every conversion here is a rotation, with or without a scale. None is a mirror.
// The same rule is in src/trasluz/core/coords.py; tests/web compares the two.

/** @typedef {[number, number, number]} Vec3 */

/** Patient LPS mm -> glTF metres. @param {Vec3} p @returns {Vec3} */
export const lpsToGltf = ([x, y, z]) => [x / 1000, z / 1000, -y / 1000];

/** glTF metres -> patient LPS mm. @param {Vec3} p @returns {Vec3} */
export const gltfToLps = ([x, y, z]) => [x * 1000, -z * 1000, y * 1000];

/** Patient LPS mm -> RAS mm. @param {Vec3} p @returns {Vec3} */
export const lpsToRas = ([x, y, z]) => [-x, -y, z];

/** RAS mm -> patient LPS mm. The same half turn about z. @param {Vec3} p @returns {Vec3} */
export const rasToLps = ([x, y, z]) => [-x, -y, z];

/** Rotates a direction from LPS to glTF axes. No scale. @param {Vec3} d @returns {Vec3} */
export const lpsDirectionToGltf = ([x, y, z]) => [x, z, -y];

/** The six anatomical directions as LPS unit vectors: the source of every letter on screen. */
export const DIRECTIONS = Object.freeze({
  R: [-1, 0, 0],
  L: [1, 0, 0],
  A: [0, -1, 0],
  P: [0, 1, 0],
  S: [0, 0, 1],
  I: [0, 0, -1],
});

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** Below this share (about 20 degrees off) a second direction is not worth a second letter. */
const SECOND_LETTER = Math.sin((20 * Math.PI) / 180);

/**
 * The letters a direction points to, strongest first: "R", or "RA" for an oblique one.
 * @param {Vec3} direction in LPS, any length
 */
export function lettersOf(direction) {
  const length = Math.hypot(...direction);
  if (!length) return '';
  return Object.entries(DIRECTIONS)
    .map(([letter, axis]) => [letter, dot(axis, direction) / length])
    .filter(([, share]) => share > SECOND_LETTER)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 2)
    .map(([letter]) => letter)
    .join('');
}

/** Applies a 4x4 matrix, given as rows, to a point. */
export const transform = (m, [x, y, z]) => [
  m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
  m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
  m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3],
];

/** Determinant of the 3x3 part. Its sign is the handedness, its size the voxel volume. */
export const determinant = (m) =>
  m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) -
  m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) +
  m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);

/** Inverse of an affine 4x4 matrix given as rows. */
export function invertAffine(m) {
  const det = determinant(m);
  if (!Number.isFinite(det) || Math.abs(det) < 1e-12) throw new Error('the matrix has no inverse');
  const c = (r1, c1, r2, c2) => (m[r1][c1] * m[r2][c2] - m[r1][c2] * m[r2][c1]) / det;
  const linear = [
    [c(1, 1, 2, 2), -c(0, 1, 2, 2), c(0, 1, 1, 2)],
    [-c(1, 0, 2, 2), c(0, 0, 2, 2), -c(0, 0, 1, 2)],
    [c(1, 0, 2, 1), -c(0, 0, 2, 1), c(0, 0, 1, 1)],
  ];
  const shift = [m[0][3], m[1][3], m[2][3]];
  return [...linear.map((row) => [...row, -dot(row, shift)]), [0, 0, 0, 1]];
}
