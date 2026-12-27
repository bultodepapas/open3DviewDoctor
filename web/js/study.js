// Reads one run folder through the server's fixed names, and puts its parts together.

import { Wording } from './wording.js';

export const MB = 1024 * 1024;
/** Above this size a model is not loaded until the person says so. */
export const BIG_FILE_MB = 100;
/** How many structures the simple view starts with. */
const FEW = 6;

export async function getJson(url) {
  const answer = await fetch(url);
  if (!answer.ok) throw new Error(`${url}: ${answer.status}`);
  return answer.json();
}

/** Downloads a file of the study and reports progress as (bytes so far, all bytes). */
export async function getFile(name, size, onProgress) {
  const answer = await fetch(`study/${name}`);
  if (!answer.ok) throw new Error(`${name}: ${answer.status}`);
  const all = Number(answer.headers.get('Content-Length')) || size;
  const data = new Uint8Array(all);
  let got = 0;
  for (const reader = answer.body.getReader(); ; ) {
    const { done, value } = await reader.read();
    if (done) break;
    data.set(value, got); // throws if more arrives than was announced
    got += value.length;
    onProgress(got, all);
  }
  if (got !== all) throw new Error(`${name}: ${got} of ${all} bytes arrived`);
  return data.buffer;
}

export async function openStudy() {
  const [manifest, phrases, tokens] = await Promise.all([
    getJson('study/manifest.json'),
    getJson('phrases.json'),
    getJson('design/tokens.json'),
  ]);
  const has = (name) => name in manifest.files;
  const read = (name) => (has(name) ? getJson(`study/${name}`) : Promise.resolve(null));
  const [report, patient, clinician, table, levels] = await Promise.all([
    read('report.json'),
    read('explanation-patient.json'),
    read('explanation-clinician.json'),
    read('structures.json'),
    read('levels/levels.json'),
  ]);
  const wording = new Wording({ phrases, explanations: { patient, clinician }, report });
  const structures = (report?.structures ?? []).map((s) => {
    const group = table?.structures.find((t) => t.key === s.key)?.group ?? null;
    return { ...s, group, partial: Boolean(s.touches_scan_edge), ...lookOf(s.key, group, tokens) };
  });
  return {
    manifest, tokens, report, wording, structures, has,
    levels: levelsOf(levels, manifest),
    stopReasons: stopReasons(report, manifest),
    sidesUnsure: failed(report).some((g) => g.gate === 2),
  };
}

/**
 * The versions of the model, lightest first: which files to load, how many triangles they hold,
 * and how far their surface is from the full one at most (`bound_mm`, checked by the pipeline).
 */
function levelsOf(index, manifest) {
  const listed = (index?.levels ?? []).map((level) => ({
    name: level.name,
    files: level.files.map((f) => `levels/${f.file}`),
    triangles: level.n_triangles,
    bytes: level.bytes,
    bound_mm: level.bound_mm,
  }));
  if (listed.length) return listed.sort((a, b) => a.triangles - b.triangles);
  const bytes = manifest.files['model.glb'];
  return bytes ? [{ name: 'full', files: ['model.glb'], triangles: null, bytes, bound_mm: 0 }] : [];
}

const failed = (report) =>
  (report?.study_gates ?? []).filter((g) => g.kind === 'hard' && g.outcome === 'fail');

const stopReasons = (report, manifest) => {
  const messages = [...failed(report).map((g) => g.message), ...manifest.stop_reasons];
  return [...new Set(messages)];
};

/** Body system and colour from the design tokens. Left and right look the same. */
export function lookOf(key, group, tokens) {
  const { structures, group_fallback: fallback, systems } = tokens.anatomy;
  const plain = key.split('_').filter((w) => w !== 'left' && w !== 'right').join('_');
  const own = structures[plain];
  const system = own?.system ?? fallback[group] ?? (group === 'phantom' ? 'phantom' : 'other');
  // A test shape keeps the colour of its file.
  return { system, colour: own?.colour ?? systems[system]?.colour ?? null };
}

/**
 * The structures the simple view starts with: the largest one of each body system, then the
 * second largest of each, up to six. A rule of size only. It says nothing about importance.
 */
export function firstFew(structures) {
  const queues = new Map();
  const bySize = [...structures].sort((a, b) => (b.volume_mm3 ?? 0) - (a.volume_mm3 ?? 0));
  for (const s of bySize) {
    if (s.state === 'not_reliable') continue;
    queues.set(s.system, [...(queues.get(s.system) ?? []), s.key]);
  }
  const chosen = [];
  for (let n = 0; chosen.length < FEW; n++) {
    const round = [...queues.values()].map((q) => q[n]).filter(Boolean);
    if (!round.length) break;
    chosen.push(...round);
  }
  return new Set(chosen.slice(0, FEW));
}
