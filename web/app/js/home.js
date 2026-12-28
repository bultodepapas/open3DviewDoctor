// The lists: "My exams" for whoever looks at their own, and patients with their exams for a
// professional. Both show the same exams; only the order of things differs.

import { el, icon } from '../../js/dom.js';
import { demoCard } from './demo.js';
import { editStudy } from './edit.js';
import { professional } from './mode.js';
import { report } from './parts.js';
import { deletePatient, editPatient, getPatients } from './patients.js';
import {
  SORTS, countsOf, describe, examDay, getStudies, isActive, kindWords, kindsOf, numberOf,
  newerWords, partWords, sorted, stateWords, titleOf, withoutModel,
} from './studies.js';
import { number, t } from './strings.js';
import { tagFilter, tagList, tagWords } from './tags.js';
import { uploadCard } from './upload.js';

const LOOK_EVERY_MS = 2000;

export function homePage(draft) {
  const page = professional() ? patientsPage(draft) : myPage(draft);
  // Keep the public sample out of patient lists, study counts, searches and jobs.
  page.node.querySelector('.page-head').after(demoCard());
  return page;
}

/**
 * What the lists share: asks again while something is at work, says what went wrong, and leaves
 * the focus where it was. draw(data) gives the nodes.
 */
function living(node, load, draw) {
  let timer = null;
  let closed = false;
  let data = null;

  async function look() {
    clearTimeout(timer);
    try {
      data = await load();
    } catch (error) {
      if (closed) return;
      const message = el('p', { class: 'problem', role: 'alert' });
      report(message, error);
      if (!data) node.replaceChildren(message);
      timer = setTimeout(look, LOOK_EVERY_MS);
      return;
    }
    if (closed) return;
    redraw();
    if (data.studies.some(isActive)) timer = setTimeout(look, LOOK_EVERY_MS);
  }

  function redraw() {
    if (!data) return;
    const focused = node.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    node.replaceChildren(...draw(data).filter(Boolean));
    if (focused) node.querySelector(`[data-key='${focused}']`)?.focus();
  }

  look();
  return { look, redraw, close: () => { closed = true; clearTimeout(timer); } };
}

const editButton = (study, look) => el('button', {
  type: 'button', class: 'quiet', 'data-key': `edit-${study.id}`,
  onclick: async () => { if (await editStudy(study)) await look(); },
}, icon('pencil'), t(study.name || professional() ? 'edit' : 'name_it'), el('span', { class: 'hidden' }, ` ${titleOf(study)}`));

const link = (study, text) => (study.state === 'uploading' ? el('span', { class: 'name' }, text)
  : el('a', { class: 'name', href: `#/study/${study.id}`, 'data-key': study.id }, text));

const state = (study) => el('span', { class: 'states' },
  el('span', { class: `state ${withoutModel(study) ? 'stopped' : study.state}` }, stateWords(study)),
  newerWords(study) && el('span', { class: 'note' }, newerWords(study)));

// ---- My exams ------------------------------------------------------------------------------------

function searchField(pro, value, redraw) {
  const search = el('input', {
    type: 'search', id: 'search', autocomplete: 'off', value, placeholder: t(pro ? 'search_pro_hint' : 'search_hint'),
    oninput: () => redraw(plain(search.value.trim())),
  });
  return el('div', { class: 'field find' },
    el('label', { for: 'search' }, t(pro ? 'search' : 'search_mine')),
    el('div', {}, icon('search'), search));
}

function myPage(draft = {}) {
  const list = el('div', { class: 'mine' });
  let by = SORTS.includes(localStorage.getItem('app.sort')) ? localStorage.getItem('app.sort') : 'exam';
  let adding = null;
  let query = draft.query ?? '';
  const tags = tagFilter(draft.tag, () => alive.redraw());
  const search = searchField(false, query, (value) => { query = value; alive.redraw(); });
  const select = el('select', { id: 'sort', onchange: () => { by = select.value; localStorage.setItem('app.sort', by); alive.redraw(); } },
    SORTS.map((s) => el('option', { value: s, selected: s === by }, t(`sort_${s}`))));
  const heading = el('div', { class: 'page-head', hidden: true },
    el('h1', {}, t('my_exams')),
    el('a', { class: 'button main', href: '#/add' }, icon('closer'), t('upload_title')));
  const tools = el('div', { class: 'tools', hidden: true }, search, tags.node,
    el('div', { class: 'field' }, el('label', { for: 'sort' }, t('sort')), select));
  const node = el('div', { class: 'home' }, heading, tools, list);
  const alive = living(list, async () => ({ studies: await getStudies() }), ({ studies }) => {
    heading.hidden = !studies.length;
    tools.hidden = !studies.length;
    if (!studies.length) {
      adding ??= uploadCard({ draft });
      return [adding.node];
    }
    tags.update(studies);
    const shown = sorted(studies.filter((s) => tags.matches(s) && (!query || plain(words(s)).includes(query))), by);
    if (!shown.length) return [el('p', { role: 'status' }, t('search_none'))];
    return [el('ul', { id: 'studies' }, shown.map((s) => el('li', {},
      el('div', { class: 'what' }, icon('layers'), link(s, titleOf(s)),
        el('p', { class: 'note' }, describe(s)),
        s.note && el('p', { class: 'note own' }, firstLine(s.note)),
        tagList(s), countsOf(s)),
      state(s), editButton(s, alive.look))))];
  });
  return {
    node, close: () => { alive.close(); adding?.close(); },
    draft: () => adding?.draft() ?? { query, tag: tags.value() }, busy: () => adding?.busy(),
  };
}

const firstLine = (note) => note.split('\n')[0];

// ---- Patients --------------------------------------------------------------------------------------

const load = async () => {
  const [studies, patients] = await Promise.all([getStudies(), getPatients()]);
  return { studies, patients };
};

const plain = (text) => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

function patientsPage(draft = {}) {
  const list = el('div', { class: 'patients' });
  let query = draft.query ?? '';
  const tags = tagFilter(draft.tag, () => alive.redraw());
  let kind = draft.kind ?? '';
  const search = searchField(true, query, (value) => { query = value; alive.redraw(); });
  const kinds = el('select', { id: 'kind', onchange: () => { kind = kinds.value; alive.redraw(); } });
  const tools = el('div', { class: 'tools', hidden: true },
    search, tags.node,
    el('div', { class: 'field' }, el('label', { for: 'kind' }, t('col_kind')), kinds));
  const node = el('div', { class: 'home' },
    el('div', { class: 'page-head' }, el('h1', {}, t('patients')),
      el('div', { class: 'actions' },
        el('button', {
          type: 'button',
          onclick: async () => { const made = await editPatient(); if (made) location.hash = `#/patient/${made.id}`; },
        }, icon('user-add'), t('patient_new')),
        el('a', { class: 'button main', href: '#/add' }, icon('closer'), t('upload_title')))),
    tools, list);

  const alive = living(list, load, ({ studies, patients }) => {
    tags.update(studies);
    const present = [...new Set(studies.flatMap(kindsOf))].sort();
    if (!present.includes(kind)) kind = '';
    kinds.replaceChildren(...['', ...present].map((k) => el('option', { value: k, selected: k === kind }, t(k ? `image_${k}` : 'every_kind'))));
    tools.hidden = !studies.length && !patients.length;
    if (tools.hidden) return [el('div', { class: 'card empty' }, icon('people'), el('h2', {}, t('patients_none')), el('p', { class: 'note' }, t('patients_none_help')))];
    const buckets = new Map(patients.map((p) => [p.id, []]));
    buckets.set('none', []);
    for (const study of studies) (buckets.get(study.patient) ?? buckets.get('none')).push(study);
    const groups = [...patients, { id: 'none', label: t('patient_none') }].map((p) => {
      const all = buckets.get(p.id);
      const whole = p.id !== 'none' && plain(p.label).includes(query); // then all of the patient's exams count
      const shown = all.filter((s) => tags.matches(s) && (!kind || kindsOf(s).includes(kind)) && (whole || plain(words(s)).includes(query)));
      return { ...p, all, shown, hit: shown.length > 0 || (whole && !kind && !tags.value()) };
    }).filter((g) => (query || kind || tags.value() ? g.hit : g.id !== 'none' || g.all.length));
    if (!groups.length) return [el('p', { role: 'status' }, t('search_none'))];
    return [examTable(groups, alive.look), el('p', { class: 'note' }, t('keys_help'))];
  });
  return { node, close: alive.close, draft: () => ({ query, kind, tag: tags.value() }) };
}

/** What the search looks at: everything the row says in words. */
const words = (study) => [study.name, study.note, ...tagWords(study), describe(study), titleOf(study)].filter(Boolean).join(' ');

const COLUMNS = ['exam', 'kind', 'part', 'date', 'series', 'whose', 'state', 'result'];

/** groups: [{id, label, all, shown}]. One group without a label is a patient's own page. */
function examTable(groups, look) {
  const cell = (name, content) => el('td', { class: `c-${name}${content ? '' : ' nothing'}`, 'data-label': t(`col_${name}`) }, content || '—');
  const row = (s) => el('tr', {},
    el('th', { scope: 'row' }, link(s, s.name ?? numberOf(s)),
      el('span', { class: 'note' }, [s.name && numberOf(s), s.note && firstLine(s.note)].filter(Boolean).join(' · ')), tagList(s)),
    cell('kind', kindWords(s)), cell('part', partWords(s)), cell('date', examDay(s)),
    cell('series', s.about?.series && number(s.about.series)), cell('whose', t(`short_${s.kind}`)),
    cell('state', state(s)), cell('result', countsOf(s, { short: true })),
    el('td', { class: 'edit' }, editButton(s, look)));
  return el('div', { class: 'scroll' }, el('table', { class: 'exams stacked', onkeydown: walk },
    el('thead', {}, el('tr', {}, COLUMNS.map((c) => el('th', { scope: 'col' }, t(`col_${c}`))),
      el('th', { scope: 'col' }, el('span', { class: 'hidden' }, t('edit'))))),
    groups.map((g) => el('tbody', {},
      g.label && el('tr', { class: 'group' }, el('th', { scope: 'rowgroup', colspan: COLUMNS.length + 1 },
        el('a', { class: 'name', href: `#/patient/${g.id}`, 'data-key': `patient-${g.id}` }, icon('person'), g.label), ' ',
        el('span', { class: 'note' }, t(g.all.length === 1 ? 'exams_1' : 'exams_n', { n: g.all.length })))),
      sorted(g.shown, 'exam').map(row)))));
}

/** Arrow keys, Home and End go from name to name; Enter opens, because the names are links. */
function walk(e) {
  if (!e.target.matches('a.name') || e.altKey || e.ctrlKey || e.metaKey) return;
  const all = [...e.currentTarget.querySelectorAll('a.name')];
  const at = all.indexOf(e.target);
  const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[e.key];
  if (to === undefined) return;
  e.preventDefault();
  all[Math.min(all.length - 1, Math.max(0, to))].focus();
}

/** One patient, or the exams that belong to none yet (id 'none'). */
export function patientPage(id) {
  const node = el('div', { class: 'home' });
  const alive = living(node, load, ({ studies, patients }) => {
    const none = id === 'none';
    const patient = patients.find((p) => p.id === id);
    const back = el('p', {}, el('a', { href: '#/' }, t('back_patients')));
    if (!patient && !none) return [back, el('p', { class: 'problem' }, t('error_not_found'))];
    const known = new Set(patients.map((p) => p.id));
    const own = studies.filter((s) => (none ? !known.has(s.patient) : s.patient === id));
    return [
      back,
      el('div', { class: 'page-head' }, el('h1', {}, none ? t('patient_none') : patient.label),
        el('div', { class: 'actions' },
          !none && el('button', { type: 'button', class: 'quiet', 'data-key': 'rename', onclick: async () => { if (await editPatient(patient)) alive.look(); } }, t('patient_rename')),
          !none && el('button', { type: 'button', class: 'quiet', 'data-key': 'delete', onclick: async () => { if (await deletePatient(patient, own)) location.hash = '#/'; } }, t('patient_delete')),
          el('a', { class: 'button main', href: none ? '#/add' : `#/add/${id}`, 'data-key': 'add' }, icon('closer'), t('upload_title')))),
      none && el('p', { class: 'note' }, t('patient_none_help')),
      own.length ? examTable([{ id, all: own, shown: own }], alive.look) : el('p', {}, t('patient_empty')),
    ];
  });
  return { node, close: alive.close };
}
