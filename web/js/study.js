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

/** Where the files of the exam on this page are, seen from its address. */
export const HERE = 'study/';

/** Downloads a file of the study and reports progress as (bytes so far, all bytes). */
export async function getFile(name, size, onProgress = () => {}, base = HERE) {
  const answer = await fetch(`${base}${name}`);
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
  const agent = await readAgent(manifest);
  const structures = structuresOf(report, table, tokens);
  return {
    manifest, tokens, report, wording, structures, has,
    // In an exam of the spine: what is not the spine. The server says which (serve/focus.py).
    around: new Set(manifest.around_the_spine ?? []),
    measured: structures, // what `structures` goes back to after the agent's version
    agent,
    levels: levelsOf(levels, manifest),
    stopReasons: stopReasons(report, manifest),
    sidesUnsure: failed(report).some((g) => g.gate === 2),
  };
}

export const structuresOf = (report, table, tokens) => (report?.structures ?? []).map((s) => {
  const group = table?.structures.find((t) => t.key === s.key)?.group ?? null;
  return { ...s, group, partial: Boolean(s.touches_scan_edge), ...lookOf(s.key, group, tokens) };
});

const AGENT_MODEL = 'agent/model-agent.glb';
const AGENT_ILLUSTRATIONS = 'agent/model-agent-illustrations.glb';
const AGENT_RECORD = 'agent/agent-model.json';

/**
 * The version the address asks for: `?version=agent` or `?version=measured`, or else the version
 * of a run that the application names in the path (/view/<exam>/<run>.<version>/).
 */
export function askedVersion({ search, pathname }) {
  const asked = new URLSearchParams(search).get('version');
  if (['agent', 'measured'].includes(asked)) return asked;
  return /\/view\/[^/]+\/\d+\.\d+h?\//.test(pathname) ? 'agent' : 'measured';
}

/** A part inside the scan that no image confirms, added from a stated basis (decision 34). Its tier
 * is D, like that of an illustration. Takes the record of a part or the extras of a node. */
export const isInferred = (part) => part?.decision === 'inferred';

/** The version an agent worked on, or null. The server offers it only if a change was accepted. */
export async function readAgent(manifest, base = HERE) {
  if (!(AGENT_MODEL in manifest.files)) return null;
  const record = await getJson(`${base}${AGENT_RECORD}`);
  if (!record.changed) return null;
  // What lies past the edge of the scan has a file of its own.
  const files = [{ name: AGENT_MODEL, sha256: record.model_sha256 }];
  if (record.illustrations) {
    files.push({ name: AGENT_ILLUSTRATIONS, sha256: record.illustrations.sha256 });
  }
  return { record, files };
}

/** A file and its record were written together. While the second agent works they change. */
export async function fits(buffer, sha256) {
  const digest = globalThis.crypto?.subtle && await crypto.subtle.digest('SHA-256', buffer);
  if (!digest) return; // only where the page is not from this machine and not over HTTPS
  const found = [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
  if (found !== sha256) throw new Error('the version changed while it was read');
}

/**
 * The structures as the agent's version shows them. Names, sides, sizes and checks stay those of
 * the report; tier and state are what the scripts gave the agent's surface. A part it added is an
 * entry of its own, without a size.
 */
export function withAgent(structures, record, tokens) {
  return structures.flatMap((s) => {
    const parts = record.structures.find((r) => r.key === s.key)?.parts ?? [];
    const own = parts.find((p) => p.node === s.key) ?? null;
    const unused = parts.filter((p) => p.node === null);
    const main = {
      ...s, ...(own && { tier: own.tier, state: own.state }), ai: own, unused, measured: s,
    };
    const added = parts.filter((p) => p.node !== null && p !== own).map((p) => ({
      ...s, key: p.node, part_of: s.key, ai: p, unused: [], tier: p.tier,
      // No image can speak for or against what lies outside the scan.
      state: p.tier === 'D' ? null : p.state,
      label: null, volume_mm3: null, gates: [], reasons: [], partial: false,
      colour: p.tier === 'D' ? tokens.tier.D.surface.colour : s.colour,
    }));
    return [main, ...added];
  });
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
  // A structure that encloses another one has an opacity of its own, so that the inner one shows.
  return { system, colour: own?.colour ?? systems[system]?.colour ?? null, opacity: own?.opacity ?? 1 };
}

/**
 * The structures the simple view starts with: the largest one of each body system, then the
 * second largest of each, up to six. Left and right count as one, and so do the bones of a
 * series, such as the vertebrae: half a pair, or one bone of a spine, looks like something is
 * missing. A rule of size only. It says nothing about importance.
 */
export function firstFew(structures, around = new Set()) {
  const families = new Map();
  for (const s of structures) {
    if (s.state === 'not_reliable' || s.part_of || around.has(s.key)) continue;
    const name = familyOf(s.key);
    const family = families.get(name) ?? { system: s.system, size: 0, keys: [] };
    family.size += s.volume_mm3 ?? 0;
    family.keys.push(s.key);
    families.set(name, family);
  }
  const queues = new Map();
  for (const family of [...families.values()].sort((a, b) => b.size - a.size)) {
    queues.set(family.system, [...(queues.get(family.system) ?? []), family.keys]);
  }
  const chosen = [];
  for (let n = 0; chosen.length < FEW; n++) {
    const round = [...queues.values()].map((q) => q[n]).filter(Boolean);
    if (!round.length) break;
    chosen.push(...round);
  }
  return new Set(chosen.slice(0, FEW).flat());
}

/** The spine is one family with the sacrum, on which it stands. */
function familyOf(key) {
  const words = key.split('_').filter((w) => !['left', 'right'].includes(w));
  if (['vertebrae', 'sacrum'].includes(words[0])) return 'spine';
  return words.filter((w) => !/^[A-Z]?\d+$/.test(w)).join('_');
}
