// A NIfTI-1 file as numbers on a grid with its place in the patient. Nothing is resampled.

const TYPES = {
  2: Uint8Array,
  4: Int16Array,
  8: Int32Array,
  16: Float32Array,
  64: Float64Array,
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

/**
 * @param {ArrayBuffer} buffer a NIfTI-1 file, gzipped or not
 * @returns {Promise<{shape: number[], data: ArrayLike<number>, toPatient: number[][]}>} `toPatient`
 * takes a voxel index to LPS mm
 */
export async function readNifti(buffer) {
  const raw = await gunzip(buffer);
  const view = new DataView(raw);
  if (view.getInt32(0, true) !== 348) throw new Error('not a NIfTI-1 file');
  const shape = [1, 2, 3].map((n) => view.getInt16(40 + 2 * n, true));
  const Type = TYPES[view.getInt16(70, true)];
  if (!Type) throw new Error('the numbers of the file are of an unknown kind');
  if (view.getInt16(254, true) <= 0) throw new Error('the file has no position record');
  const data = new Type(raw, view.getFloat32(108, true), shape[0] * shape[1] * shape[2]);
  // NIfTI rows are RAS. Negating the x and y rows gives LPS (bridge.js).
  const row = (n, sign) => [0, 1, 2, 3].map((c) => sign * view.getFloat32(280 + 16 * n + 4 * c, true));
  return { shape, data, toPatient: [row(0, -1), row(1, -1), row(2, 1), [0, 0, 0, 1]] };
}
