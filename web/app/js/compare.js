// Two runs of one exam, or two versions that agents made of its model, side by side: what was made
// differently and by how much the results differ. The page never says which one is better.

import { el, icon } from '../../js/dom.js';
import { get } from './api.js';
import { audience } from './mode.js';
import { announce, report } from './parts.js';
import { recipeName } from './recipes.js';
import { addressOf, countWords, machineWords, runName, timeWords, workerWords } from './runs.js';
import { has, number, said, t, when } from './strings.js';
import { titleOf } from './studies.js';

const SORTS = ['distance', 'volume', 'name'];

/** A value of the record: a hash as its beginning, the rest as it was written. */
export function valueWords(v) {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'boolean') return t(v ? 'yes' : 'no');
  if (Array.isArray(v)) return v.map(valueWords).join(', ');
  if (typeof v === 'number') return v.toLocaleString(document.documentElement.lang, { maximumSignificantDigits: 6 });
  return /^[0-9a-f]{40,64}$/.test(v) ? v.slice(0, 12) : v;
}

export const fieldName = (field) => {
  const key = `field_${field.replaceAll('.', '_')}`;
  return has(key) ? t(key) : el('code', {}, field);
};

/** beside: the two models are opened at once, as soon as the two were measured. */
export function comparePage(id, wanted, beside = false) {
  const node = el('div', { class: 'compare' }, el('p', { class: 'note' }, t('loading')));
  const result = el('div', { class: 'compared' });
  const message = el('p', { class: 'problem', role: 'alert' });
  let study = null;
  let runs = [];
  let picks = []; // what may be chosen: {value, run, version, made}
  let chosen = [];
  let found = null;
  let sort = 'distance';
  let side = false; // the two models are open
  let closed = false;
  let asked = 0;

  async function start() {
    try {
      [study, { runs }] = await Promise.all([get(`studies/${id}`), get(`studies/${id}/runs`)]);
    } catch (error) { report(message, error); node.replaceChildren(message); return; }
    if (closed) return;
    const withReport = runs.filter((r) => ['complete', 'stopped'].includes(r.state));
    picks = withReport.flatMap((r) => [{ value: `${r.run}`, run: r, version: null },
      ...r.making.agent_versions.map((v) => ({ value: `${r.run}.${v.version}`, run: r, version: v }))]);
    const known = (value) => picks.some((p) => p.value === value);
    chosen = wanted.every(known) ? wanted : suggestion(withReport);
    draw();
    if (chosen.length === 2) measure();
  }

  /** The last two runs; with one run its last two versions, or its model and the only version. */
  function suggestion(withReport) {
    if (withReport.length > 1) return [`${withReport[1].run}`, `${withReport[0].run}`];
    const [run] = withReport;
    const versions = run?.making.agent_versions ?? [];
    if (versions.length > 1) return [`${run.run}.${versions[1].version}`, `${run.run}.${versions[0].version}`];
    return versions.length ? [`${run.run}`, `${run.run}.${versions[0].version}`] : [];
  }

  async function measure() {
    const turn = ++asked;
    found = null;
    side = beside && turn === 1;
    message.textContent = '';
    history.replaceState(null, '', `#/compare/${id}/${chosen.join('/')}`);
    result.setAttribute('aria-busy', 'true');
    result.replaceChildren(el('label', { class: 'comparing' }, t('comparing'), el('progress', {})));
    try {
      const answer = await get(`studies/${id}/comparison?a=${chosen[0]}&b=${chosen[1]}`);
      if (closed || turn !== asked) return;
      found = answer;
      announce(t('compared'));
    } catch (error) {
      if (closed || turn !== asked) return;
      report(message, error);
    }
    result.removeAttribute('aria-busy');
    drawResult();
  }

  const pickOf = (value) => picks.find((p) => p.value === value);
  const pickName = (p) => (p.version ? t('pick_version', { run: runName(p.run.run), n: p.version.version }) : runName(p.run.run));
  const pickWords = (p) => [pickName(p), recipeName(p.run.recipe), p.version ? p.version.modellers.length > 0 && workerWords(p.version.modellers)
    : p.run.finished && when(p.run.finished)].filter(Boolean).join(' · ');

  function draw() {
    const select = (n) => {
      const box = el('select', { id: `pick-${'ab'[n]}`, onchange: () => { chosen = chosen.with(n, box.value); measure(); } },
        picks.map((p) => el('option', { value: p.value, selected: p.value === chosen[n] }, pickWords(p))));
      return el('div', { class: 'field' }, el('label', { for: box.id }, 'AB'[n]), box);
    };
    node.replaceChildren(
      el('div', {}, el('p', { class: 'note' }, el('a', { href: `#/study/${id}` }, t('back_exam'))),
        el('h1', {}, t('compare_title', { exam: titleOf(study) }))),
      chosen.length === 2 ? el('div', { class: 'picks' }, select(0), select(1)) : el('p', {}, t('compare_too_few')),
      message, result);
    if (found) drawResult();
  }

  // -- what differs ------------------------------------------------------------------------------

  const table = (label, head, rows, options = {}) => el('div', { class: 'scroll' }, el('table', { class: 'differs stacked', 'aria-label': label, ...options },
    el('thead', {}, el('tr', {}, head.map((h) => el('th', { scope: 'col' }, h)))),
    el('tbody', {}, rows.map(([first, ...more]) => el('tr', {}, el('th', { scope: 'row' }, first), more.map((c, n) => el('td', { 'data-label': head[n + 1] }, c ?? '—')))))));

  const mm = (n) => (n === null || n === undefined ? '—' : `${number(Math.round(n * 100) / 100)} mm`);
  const distance = (s, which = 'p95_mm') => (!s ? '—' : s.identical ? t('same_surface') : mm(s[which]));

  function drawResult() {
    if (!found) { result.replaceChildren(); return; }
    const [a, b] = chosen.map(pickOf);
    result.replaceChildren(...[
      el('p', {}, el('strong', {}, t('compare_truth'))),
      sideBySide(a, b),
      a.run !== b.run && howMade(),
      a.version || b.version ? agents(a, b) : null,
      a.run !== b.run && structures(),
    ].filter(Boolean));
  }

  function howMade() {
    const { how_made: how, runs: { a, b } } = found;
    // What a person can tell from the words comes first, the rest is for whoever knows the program.
    const plain = how.differences.filter((d) => has(`field_${d.field.replaceAll('.', '_')}`));
    const rest = how.differences.filter((d) => !plain.includes(d));
    const rows = (all) => all.map((d) => [fieldName(d.field), d.present_in === 'b' ? t('not_recorded') : valueWords(d.a),
      d.present_in === 'a' ? t('not_recorded') : valueWords(d.b)]);
    const total = (r) => { const all = Object.values(r.seconds).reduce((x, y) => x + y, 0); return all ? timeWords(all) : '—'; };
    const facts = [[t('time_taken'), total(a), total(b)],
      [t('machine'), a.machine ? machineWords(a.machine) : t('not_recorded'), b.machine ? machineWords(b.machine) : t('not_recorded')]];
    return el('section', {}, el('h2', {}, t('how_differs')),
      el('p', {}, t(how.taken_from === 'report' ? 'how_from_report' : how.same_recipe ? 'how_same' : plain.length ? 'how_not_same' : 'how_details')),
      table(t('how_differs'), ['', 'A', 'B'], [...rows(plain), ...facts]),
      rest.length > 0 && el('details', {}, el('summary', {}, t('how_rest', { n: rest.length })), table(t('how_rest', { n: rest.length }), ['', 'A', 'B'], rows(rest))));
  }

  const larger = (s) => (s.surfaces ? s.surfaces.p95_mm : -1);
  const ORDER = {
    distance: (x, y) => larger(y) - larger(x),
    volume: (x, y) => Math.abs(y.volume_difference_pct ?? 0) - Math.abs(x.volume_difference_pct ?? 0),
    name: (x, y) => said(x.name).localeCompare(said(y.name)),
  };

  /** One text if both sides say the same, otherwise both. */
  const pair = (kind, s) => {
    const [a, b] = [s.a?.[kind], s.b?.[kind]];
    const mark = (x) => (x ? el('span', { class: 'marked' }, icon(kind === 'state' ? `state-${x.code.replaceAll('_', '-')}` : `tier-${x.code.toLowerCase()}`), said(x.text)) : t('not_there'));
    if (a && b && a.code === b.code) return mark(a);
    return el('span', { class: 'both' }, el('span', {}, 'A: ', mark(a)), el('span', {}, 'B: ', mark(b)));
  };
  const ml = (side) => (side?.volume_mm3 === null || side?.volume_mm3 === undefined ? '—'
    : `${number(Math.round(side.volume_mm3 / 10) / 100)} ml`);
  const percent = (n) => (n === null ? '—' : `${n > 0 ? '+' : ''}${number(Math.round(n * 10) / 10)} %`);

  function structures() {
    const all = found.structures;
    const only = all.filter((s) => !(s.a && s.b));
    // What is in one run only stands first: no distance can say how much that is.
    const rows = [...only, ...all.filter((s) => s.a && s.b).sort(ORDER[sort])];
    const select = el('select', { id: 'compare-sort', onchange: () => { sort = select.value; drawResult(); document.getElementById('compare-sort').focus(); } },
      SORTS.map((s) => el('option', { value: s, selected: s === sort }, t(`compare_by_${s}`))));
    const states = ['a', 'b'].map((n) => ['consistent', 'check_with_care', 'not_reliable']
      .map((code) => ({ code, n: found.runs[n].states[code] ?? 0 })).filter((x) => x.n));
    return el('section', {}, el('h2', {}, t('structures')),
      el('ul', { class: 'tally' }, states.map((counts, n) => el('li', {}, el('strong', {}, `${'AB'[n]}: `),
        counts.length ? counts.map(({ code, n: many }) => el('span', { class: 'marked' }, icon(`state-${code.replaceAll('_', '-')}`), `${many} `,
          said(stateText(code)))) : t('no_structures')))),
      el('p', { class: 'note' }, t(found.same_label_map ? 'same_outlines' : 'other_outlines')),
      all.length > 1 && el('div', { class: 'sorting' }, el('label', { for: 'compare-sort' }, t('sort')), select),
      all.length > 0 && table(t('structures'),
        [t('col_structure'), t('col_state'), t('col_tier'), t('volume_in', { n: 'A' }), t('volume_in', { n: 'B' }), t('differs_by'), t('surfaces_most'), t('surfaces_largest')],
        rows.map((s) => [said(s.name), pair('state', s), pair('tier', s), ml(s.a), ml(s.b), percent(s.volume_difference_pct),
          distance(s.surfaces), distance(s.surfaces, 'max_mm')]), { id: 'structures-table' }),
      el('p', { class: 'note' }, t('distance_help')));
  }

  /** The server's words for a state, taken from a structure that is in it. */
  const stateText = (code) => found.structures.flatMap((s) => [s.a, s.b]).find((x) => x?.state.code === code)?.state.text;

  function agents(a, b) {
    const { parts, same_instructions: same } = found.agents;
    const both = a.version && b.version;
    const name = (p) => `${said(p.name)}${p.part === 'main' ? '' : ` · ${p.part.replaceAll('_', ' ')}`}`;
    const counted = (d) => (d ? t(`part_is_${d}`) : t('not_worked_on'));
    const far = (p) => Math.max(...[p.between, p.from_measured.a, p.from_measured.b].map((s) => s?.p95_mm ?? -1));
    const rows = [...parts].sort((x, y) => far(y) - far(x));
    const only = a.version ? 'a' : 'b';
    return el('section', {}, el('h2', {}, t(both ? 'versions_differ' : 'version_from_measured')),
      el('ul', {}, [a, b].map((p, n) => p.version && el('li', {}, el('strong', {}, `${'AB'[n]}: `),
        [p.version.modellers.length ? t('modelled_by', { who: workerWords(p.version.modellers) }) : t('modelled_unknown'),
          p.version.steps !== null && t('steps_n', { n: p.version.steps, kept: p.version.steps_kept ?? 0 }),
          t('counted_as', { what: countWords(p.version.counts) })].filter(Boolean).join(' · ')))),
      both && same === false && el('p', {}, t('other_instructions')),
      rows.length ? table(t('ai_versions'), both
        ? [t('part'), t('counts_in', { n: 'A' }), t('counts_in', { n: 'B' }), t('from_measured_in', { n: 'A' }), t('from_measured_in', { n: 'B' }), t('a_from_b')]
        : [t('part'), t('counts_as'), t('from_measured')],
      rows.map((p) => (both
        ? [name(p), counted(p.a), counted(p.b), distance(p.from_measured.a), distance(p.from_measured.b), distance(p.between)]
        : [name(p), counted(p[only]), distance(p.from_measured[only])])), { id: 'versions-table' }) : el('p', {}, t('no_parts')),
      el('p', { class: 'note' }, t('distance_help')));
  }

  // -- the two models ------------------------------------------------------------------------------

  function sideBySide(a, b) {
    const can = [a, b].every((p) => p.run.has_3d_model && (!p.version || p.version.changed));
    if (!can) return el('p', { class: 'note' }, t('side_not'));
    const button = el('button', { type: 'button', id: 'side', 'aria-expanded': String(side), onclick: () => { side = !side; drawResult(); document.getElementById('side')?.focus(); } }, t(side ? 'side_close' : 'side_open'));
    // One page with the outlines of both on the images. The page of the first run says which is which.
    const images = el('a', { href: `view/${id}/${a.value}/?audience=clinician&beside=${b.value}`, target: '_blank', rel: 'noopener' }, t('both_on_images'));
    if (!side) return el('p', { class: 'side-choice' }, button, ' ', images);
    return el('section', {}, el('p', { class: 'side-choice' }, button, ' ', images),
      (a.version || b.version) && el('p', { class: 'note' }, t('side_version_help')),
      el('div', { class: 'side-by-side' }, [a, b].map((p, n) => el('figure', {},
        el('figcaption', {}, el('strong', {}, `${'AB'[n]}: `), pickName(p), ' · ', recipeName(p.run.recipe), ' · ',
          el('a', { href: addressOf(id, p.run.run, p.version?.version) }, t('open_alone'))),
        el('iframe', { src: `view/${id}/${p.value}/?audience=${audience()}`, title: `${'AB'[n]}: ${pickName(p)}` })))));
  }

  start();
  return { node, redraw: () => { if (study) draw(); }, close: () => { closed = true; } };
}
