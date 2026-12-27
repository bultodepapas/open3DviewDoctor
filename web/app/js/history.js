// The history of one exam: every run and every AI version, the newest first, each with how it was
// made, by how much it differs from the one before it, and what people wrote about it.
//
// A comparison is shown if it was measured before. The page never says which of two is better.

import { el } from '../../js/dom.js';
import { get, post, put, remove } from './api.js';
import { fieldName, valueWords } from './compare.js';
import { professional } from './mode.js';
import { pairPictures } from './pairs.js';
import { LONGEST, announce, confirmed, report } from './parts.js';
import { addressOf, countWords, isBusy, madeWords, runName, runState, workerWords } from './runs.js';
import { has, number, said, t, when } from './strings.js';
import { countsOf, describe, titleOf } from './studies.js';

const LOOK_EVERY_MS = 4000;
const keyOf = (e) => (e.version ? `${e.run}.${e.version}` : `${e.run}`);
const nameOf = (e) => (e.version ? t('pick_version', { run: runName(e.run), n: e.version }) : runName(e.run));

export function historyPage(id) {
  const node = el('div', { class: 'history' }, el('p', { class: 'note' }, t('loading')));
  const message = el('p', { class: 'problem', role: 'alert' });
  let found = null;
  let closed = false;
  let timer = null;
  const pictures = pairPictures(id, (key) => {
    const [run, version] = key.split('.').map(Number);
    return nameOf({ run, version });
  });
  /** What is being written: 'new 2.1' or the id of a remark, to {text, label}. It stays when the
   * page is drawn again. */
  const drafts = new Map();

  async function look() {
    clearTimeout(timer);
    try {
      const now = await get(`studies/${id}/history`);
      if (closed) return;
      const changed = JSON.stringify(now) !== JSON.stringify(found);
      found = now;
      if (changed) { draw(); pictures.look(); }
      message.textContent = '';
    } catch (error) {
      if (closed) return;
      report(message, error);
      if (!found) { node.replaceChildren(message); return; }
    }
    if (found.entries.some((e) => e.kind === 'run' && isBusy(e))) timer = setTimeout(look, LOOK_EVERY_MS);
  }

  function draw() {
    const { study, entries, unlisted_runs: unlisted } = found;
    const at = node.contains(document.activeElement) ? document.activeElement.id : null;
    node.replaceChildren(...[
      el('div', {}, el('p', { class: 'note' }, el('a', { href: `#/study/${id}` }, t('back_exam'))),
        el('div', { class: 'runs-head' }, el('h1', {}, t('history_title', { exam: titleOf(study) })),
          el('a', { class: 'button', id: 'history-save', href: `api/studies/${id}/history?save=1` }, t('history_save'))),
        el('p', { class: 'note' }, describe(study))),
      el('p', { class: 'note' }, t('history_help')),
      study.note && el('p', { class: 'own' }, `${t('note')}: ${study.note}`),
      unlisted.length > 0 && el('p', { class: 'whose' }, t('history_unlisted', { runs: unlisted.join(', ') })),
      message,
      pictures.node(entries.filter(seen).map(keyOf)),
      el('ol', { class: 'timeline', id: 'timeline' }, entries.map((e) => el('li', {}, entry(e)))),
    ].filter(Boolean));
    if (at) document.getElementById(at)?.focus();
  }

  // -- one entry --------------------------------------------------------------------------------

  function entry(e) {
    const dom = `entry-${keyOf(e).replace('.', '-')}`;
    const own = e.version ? version(e) : run(e);
    return el('article', { class: `card run ${e.kind}`, id: dom, 'aria-labelledby': `${dom}-name` },
      el('div', { class: 'run-head' },
        el('h2', { id: `${dom}-name` }, nameOf(e)),
        !e.version && el('span', { class: `state ${e.state}` }, runState(e)),
        e.at && el('span', { class: 'note' }, when(e.at)),
        !e.version && e.run === found.shown && el('span', { class: 'note' }, t('history_shown'))),
      own, beside(e), actions(e), remarks(e));
  }

  const list = (lines) => el('ul', {}, lines.filter(Boolean).map((l) => el('li', {}, l)));

  function run(e) {
    return [
      e.counts.length > 0 && countsOf({ result: e }),
      e.error && el('p', {}, t(has(`job_${e.error.kind}`) ? `job_${e.error.kind}` : 'job_other')),
      !isBusy(e) && el('div', {}, el('h3', {}, t('how_made')), madeWords(e)),
      settings(e.settings),
    ];
  }

  function version(e) {
    if (!e.readable) return el('p', {}, t('version_unreadable'));
    return el('div', {}, list([
      e.modellers.length ? t('modelled_by', { who: workerWords(e.modellers) }) : t('modelled_unknown'),
      e.auditors.length ? t('audited_by', { who: workerWords(e.auditors) }) : t(e.audit === 'not_audited' ? 'audited_no' : 'audited_unknown'),
      e.steps !== null && t('steps_n', { n: e.steps, kept: e.steps_kept ?? 0 }),
      t('counted_as', { what: countWords(e.counts) }),
      e.handed_in?.taken_away > 0 && t('audit_took', { n: e.handed_in.taken_away }),
      e.same_instructions !== null && t(e.same_instructions ? 'instructions_same' : 'instructions_other'),
    ]), !e.changed && el('p', { class: 'note' }, t('version_unchanged')));
  }

  /** What was made differently than in the run before. What a person can tell from the words comes
   * first, the names of the record behind a click. */
  function settings(how) {
    if (!how) return null;
    const line = (d) => el('li', {}, fieldName(d.field), ': ',
      d.present_in === 'b' ? t('not_recorded') : valueWords(d.a), ' → ',
      d.present_in === 'a' ? t('not_recorded') : valueWords(d.b));
    const plain = how.differences.filter((d) => has(`field_${d.field.replaceAll('.', '_')}`));
    const rest = how.differences.filter((d) => !plain.includes(d));
    return el('div', {}, el('h3', {}, t('changed_since', { run: runName(how.run) })),
      how.taken_from === 'report' && el('p', { class: 'note' }, t('how_from_report')),
      !plain.length && el('p', {}, t(how.same_recipe ? 'how_same' : 'how_details')),
      plain.length > 0 && el('ul', { class: 'changes' }, plain.map(line)),
      rest.length > 0 && el('details', {}, el('summary', {}, t('how_rest', { n: rest.length })), el('ul', { class: 'changes' }, rest.map(line))));
  }

  const mm = (n) => number(Math.round(n * 100) / 100);

  /** The measured comparison with the one before it, if somebody asked for it. */
  function beside(e) {
    if (!e.beside) return null;
    const { measured: m } = e.beside;
    const other = besideName(e);
    if (!m) return el('p', { class: 'note' }, t('beside_not_measured', { other }));
    return el('div', { class: 'measured' }, el('h3', {}, t('beside_measured', { other })), list([
      t('beside_surfaces', { n: m.measured, same: m.identical }),
      // A run or version is on the side it was asked for on: the words name it.
      m.only_a > 0 && t('beside_only', { n: m.only_a, which: sideName(m.a) }),
      m.only_b > 0 && t('beside_only', { n: m.only_b, which: sideName(m.b) }),
      m.largest && t('beside_largest', { name: said(m.largest.name), mm: mm(m.largest.p95_mm), max: mm(m.largest.max_mm) }),
    ]), el('p', { class: 'note' }, t('compare_truth')));
  }

  const sideName = (side) => (side.version ? nameOf(side) : runName(side.run));
  const besideName = (e) => (e.version && !e.beside.version ? t('measured_of', { run: runName(e.run) }) : nameOf(e.beside));

  /** Whether the viewer has something to show for it. */
  const seen = (e) => Boolean(e && (e.version ? e.changed : e.has_3d_model));

  function actions(e) {
    const open = seen(e);
    const both = open && e.beside && seen(found.entries.find((o) => keyOf(o) === keyOf(e.beside)));
    const links = [
      open && el('a', { class: 'button', href: addressOf(id, e.run, e.version) }, t('open_in_viewer'), el('span', { class: 'hidden' }, ` ${nameOf(e)}`)),
      e.handed_in?.changed && e.handed_in.taken_away > 0
        && el('a', { class: 'button', href: addressOf(id, e.run, `${e.version}h`) }, t('open_handed_in')),
      e.beside && el('a', { class: 'button', href: `#/compare/${id}/${keyOf(e.beside)}/${keyOf(e)}/beside` }, t(both ? 'open_beside' : 'compare_with', { other: besideName(e) })),
    ].filter(Boolean);
    return links.length > 0 && el('div', { class: 'actions' }, links);
  }

  // -- remarks ----------------------------------------------------------------------------------

  function remarks(e) {
    const fresh = `new-${keyOf(e).replace('.', '-')}`;
    return el('section', { class: 'remarks', 'aria-label': t('remarks_of', { which: nameOf(e) }) },
      e.remarks.length > 0 && el('h3', {}, t('remarks')),
      e.remarks.length > 0 && el('ul', {}, e.remarks.map((r) => el('li', { id: `remark-${r.id}` },
        drafts.has(r.id) ? form(r.id, (words) => put(`studies/${id}/remarks/${r.id}`, words)) : written(r)))),
      drafts.has(fresh)
        ? form(fresh, (words) => post(`studies/${id}/runs/${e.run}/remarks`, { ...words, version: e.version }))
        : el('button', { type: 'button', class: 'quiet', id: `${fresh}-open`, onclick: () => write(fresh, { text: '', label: '' }) },
          t('remark_add'), el('span', { class: 'hidden' }, ` ${nameOf(e)}`)));
  }

  function written(r) {
    return [
      el('p', { class: 'note' }, [t(`remark_by_${r.by}`), r.label, when(r.created),
        r.edited && t('remark_edited', { when: when(r.edited) })].filter(Boolean).join(' · ')),
      el('p', { class: 'own' }, r.text),
      el('div', { class: 'actions' },
        el('button', { type: 'button', class: 'quiet', id: `${r.id}-edit`, onclick: () => write(r.id, { text: r.text, label: r.label ?? '' }) }, t('edit')),
        el('button', { type: 'button', class: 'quiet', onclick: () => drop(r) }, t('remark_delete'))),
    ];
  }

  function write(key, draft) {
    drafts.set(key, draft);
    draw();
    document.getElementById(`${key}-text`).focus();
  }

  function stop(key) {
    drafts.delete(key);
    draw();
    document.getElementById(key.startsWith('new') ? `${key}-open` : `${key}-edit`)?.focus();
  }

  function form(key, send) {
    const draft = drafts.get(key);
    const problem = el('p', { class: 'problem', role: 'alert' });
    const text = el('textarea', { id: `${key}-text`, rows: 4, maxlength: LONGEST.text, required: true, oninput: () => { draft.text = text.value; } });
    text.value = draft.text;
    const label = el('input', { id: `${key}-label`, maxlength: LONGEST.label, value: draft.label, autocomplete: 'off', oninput: () => { draft.label = label.value; } });
    return el('form', {
      class: 'form',
      onsubmit: async (event) => {
        event.preventDefault();
        try { await send({ text: draft.text, label: draft.label }); }
        catch (error) { report(problem, error); return; }
        await look();
        if (closed) return;
        stop(key);
        announce(t('saved'));
      },
    },
    el('div', { class: 'field wide' }, el('label', { for: text.id }, t('remark')), text),
    el('div', { class: 'field' }, el('label', { for: label.id }, t('remark_label')), label),
    el('p', { class: 'note' }, t(professional() ? 'remarks_stay_professional' : 'remarks_stay')), problem,
    el('div', { class: 'actions' }, el('button', { class: 'main' }, t('save')),
      el('button', { type: 'button', onclick: () => stop(key) }, t('cancel'))));
  }

  async function drop(r) {
    if (!await confirmed(t('remark_delete_ask'), t('yes_delete'))) return;
    try { await remove(`studies/${id}/remarks/${r.id}`); }
    catch (error) { report(message, error); return; }
    look();
  }

  look();
  pictures.start(() => { if (found && !closed) draw(); });
  return { node, redraw: () => { if (found) draw(); }, close: () => { closed = true; clearTimeout(timer); pictures.close(); } };
}
