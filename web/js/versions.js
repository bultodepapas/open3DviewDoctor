// Two versions of one model on the same images: which two, their surfaces, and where they are
// farthest apart. The distances are the server's. Nothing here says which version is better.

import { surfacesIn } from './scene.js';
import { HERE, askedVersion, fits, getFile, getJson, readAgent, structuresOf, withAgent } from './study.js';

const MODEL = 'model.glb';

/** /view/<exam>/<run>[.<version>[h]]/: the exam and the entry of its history on this page. */
const ADDRESS = /^(.*\/view\/[^/]+\/)(\d+(?:\.\d+h?)?)\//;

/** The second run or version that the address asks for (`?beside=3`, `?beside=2.1`), or null. Only
 * the application has several; `trasluz serve` has one run. */
export function askedBeside({ search, pathname }) {
  const beside = new URLSearchParams(search).get('beside');
  const here = pathname.match(ADDRESS);
  if (!here || !/^\d{1,6}(\.\d{1,6})?$/.test(beside ?? '')) return null;
  return { pick: beside, here: here[2], base: `${here[1]}${beside}/study/` };
}

/** How a side is called: a key of strings.js and what goes into it. */
function nameOf(pick) {
  const [run, version] = pick.replace('h', '').split('.');
  return version ? ['side_version', { run, n: version }] : ['side_run', { run }];
}

/** `structures` as that side shows them; `load` gives key to surface, from the whole files. */
function measuredSide(study, base, name, structures) {
  return {
    name, structures, agent: false,
    load: async () => surfacesIn([await getFile(MODEL, study.files[MODEL], undefined, base)]),
  };
}

function agentSide(manifest, base, name, structures, agent, tokens) {
  return {
    name, agent: true, structures: withAgent(structures, agent.record, tokens),
    // An illustration has no place on an image, so its file is not needed.
    load: async () => {
      const [{ name: file, sha256 }] = agent.files;
      const buffer = await getFile(file, manifest.files[file], undefined, base);
      await fits(buffer, sha256);
      return surfacesIn([buffer]);
    },
  };
}

/**
 * The two versions there are to compare, or null: the measured model and the agent's version of
 * it, or what is on this page and the one that the address asks for.
 */
export async function findVersions(study, address) {
  const { manifest, agent, tokens } = study;
  if (!study.has(MODEL)) return null;
  const beside = askedBeside(address);
  if (!beside) {
    if (!agent) return null;
    return new Versions([
      measuredSide(manifest, HERE, ['side_measured', {}], study.measured),
      agentSide(manifest, HERE, ['side_agent', {}], study.measured, agent, tokens),
    ], '');
  }
  const { base } = beside;
  const theirs = await getJson(`${base}manifest.json`);
  const read = (name) => (name in theirs.files ? getJson(`${base}${name}`) : null);
  const [report, table, version] = await Promise.all([
    read('report.json'), read('structures.json'), beside.pick.includes('.') ? readAgent(theirs, base) : null,
  ]);
  if (!(MODEL in theirs.files) || !report || (beside.pick.includes('.') && !version)) {
    throw new Error('the other version has no model');
  }
  const structures = structuresOf(report, table, tokens);
  const own = nameOf(beside.here);
  const other = nameOf(beside.pick);
  return new Versions([
    askedVersion(address) === 'agent' && agent
      ? agentSide(manifest, HERE, own, study.measured, agent, tokens)
      : measuredSide(manifest, HERE, own, study.measured),
    version ? agentSide(theirs, base, other, structures, version, tokens)
      : measuredSide(theirs, base, other, structures),
  ], `&beside=${beside.pick}`);
}

class Versions {
  constructor(sides, query) {
    this.sides = sides;
    this.query = query;
    this.surfaces = null;
  }

  /** The surfaces of both, once. */
  async load() {
    this.loading ??= Promise.all(this.sides.map((side) => side.load()));
    try {
      this.surfaces = await this.loading;
    } catch (error) {
      this.loading = null;
      throw error;
    }
  }

  /**
   * What both draw on the images: the first with a whole line in the colour of the structure, the
   * second with a broken one over it, in `second.colour`. `shown` says whether to draw a structure.
   */
  outlines({ shown, selected, colourOf, second }) {
    if (!this.surfaces) return [];
    return this.sides.flatMap(({ structures }, n) => structures
      // Tier D rests on no image, so it has no line on one.
      .filter((s) => s.tier !== 'D' && s.state !== 'not_reliable' && this.surfaces[n].has(s.key) && shown(s))
      .map((s) => ({
        key: `${'ab'[n]}/${s.key}`, selected: [s.key, s.part_of].includes(selected),
        ...(n ? second : { colour: colourOf(s), dash: [] }), over: n === 1,
        surface: this.surfaces[n].get(s.key),
      })));
  }

  /** The places of the largest distances of one structure, from the server. */
  places(key) {
    return getJson(`${HERE}changes.json?key=${encodeURIComponent(key)}${this.query}`);
  }
}
