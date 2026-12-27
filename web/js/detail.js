// The panel for the selected structure, or for the model as a whole when nothing is selected.

import { el, icon } from './dom.js';
import { aiIcon, aiMark } from './list.js';
import { ui } from './strings.js';
import { formatNumber } from './wording.js';

const dashes = (code) => code.replaceAll('_', '-');

/** @returns {Node[]} the content of the panel */
export function detail(s, view) {
  return s ? structureDetail(s, view) : modelDetail(view);
}

function modelDetail({ study, language, mode, version }) {
  const { wording, report } = study;
  const paragraph = (section) => {
    const text = wording.section(mode, language, section);
    return text && el('p', {}, text);
  };
  // A stopped run has no model, so the sentence that introduces one is left out.
  const model = study.has('model.glb');
  return [
    el('h2', {}, ui(model ? 'about' : 'about_scan', language)),
    origin(study, mode, language),
    version === 'agent' && el('p', { class: 'note' }, ui('about_measured', language)),
    model && paragraph('summary'),
    paragraph('acquisition'),
    paragraph('not_assessed'),
    mode === 'clinician' && report &&
      checks(ui('study_checks', language), report.study_gates, study, language),
  ].filter(Boolean);
}

function structureDetail(s, { study, language, mode, opacity, only, actions }) {
  const { wording } = study;
  const byAi = Boolean(s.ai?.modelled_by_ai);
  const clinician = mode === 'clinician';
  const drawn = s.drawn;
  return [
    el('div', { class: 'detail-head' },
      el('h2', {}, s.name),
      el('button', { type: 'button', class: 'quiet', onclick: actions.close }, ui('close', language))),
    el('ul', { class: 'chips' },
      s.state && el('li', { class: 'chip', 'data-state': s.state },
        icon(`state-${dashes(s.state)}`), wording.state(s.state, language)),
      // The phrase of tier C is about flat images. Of a shape the AI made, the page says that.
      el('li', { class: byAi ? 'chip ai' : 'chip' }, icon(byAi ? aiIcon(s) : `tier-${s.tier.toLowerCase()}`),
        clinician && `${ui('tier', language, { t: s.tier })}: `,
        byAi ? ui(aiMark(s), language) : wording.tier(s.tier, language)),
      s.partial && el('li', { class: 'chip' }, icon('partial'), ui('partial', language))),
    origin(study, mode, language),
    s.ai && judged(s.ai, language),
    ...(s.unused ?? []).map((part) => el('section', {},
      el('h3', {}, ui('ai_unused', language)), judged(part, language))),
    // An added part has no text of its own in the report, which is about the measured model.
    !s.part_of && (s.ai || s.unused?.length > 0) && el('p', { class: 'note' }, ui('about_measured', language)),
    !s.part_of && el('p', {}, wording.section(mode, language, 'structure', s.key)),
    drawn && el('div', { class: 'actions' },
      el('button', { type: 'button', 'aria-pressed': String(only), onclick: actions.isolate },
        ui('isolate', language)),
      el('label', { class: 'slider' }, ui('opacity', language),
        el('input', {
          type: 'range', min: '0.1', max: '1', step: '0.1', value: String(opacity), id: 'opacity',
          oninput: (e) => actions.opacity(Number(e.target.value)),
        }))),
    ...(clinician && !s.part_of ? forClinicians(s, study, language) : []),
  ].filter(Boolean);
}

function forClinicians(s, study, language) {
  // The report's messages are the technical record, written once, in English.
  return [
    s.reasons.length > 0 && el('section', {},
      el('h3', {}, ui('reasons', language)),
      englishNote(language),
      el('ul', { lang: 'en' }, s.reasons.map((r) => el('li', {}, r)))),
    volume(s, language),
    checks(ui('checks', language), s.gates, study, language),
  ];
}

/** Measurements are offered for tiers A and B only (docs/accuracy-and-verification.md). */
function volume(s, language) {
  // The size is the measured model's, whatever an agent did to the surface on screen.
  const { tier, state } = s.measured ?? s;
  if (s.volume_mm3 === null || !['A', 'B'].includes(tier) || state === 'not_reliable') return null;
  return el('dl', { class: 'facts' },
    el('dt', {}, ui(s.partial ? 'volume_partial' : 'volume', language)),
    el('dd', {}, `${formatNumber(s.volume_mm3 / 1000, language)} cm³`,
      el('small', {}, ui('volume_method', language))));
}

/** What the scripts and the second agent said about a part that an agent handed in. */
function judged(part, language) {
  const said = [...part.reasons, ...part.cautions].map((r) => r.text[language]);
  return el('div', { class: 'judged' }, el('p', {}, part.text[language]),
    said.length > 0 && el('ul', {}, said.map((text) => el('li', {}, text))));
}

function checks(title, gates, study, language) {
  if (!gates.length) return null;
  const { wording } = study;
  return el('section', {},
    el('h3', {}, title),
    englishNote(language),
    el('div', { class: 'scroll', tabindex: '0', role: 'region', 'aria-label': title },
      el('table', {},
        el('thead', {}, el('tr', {},
          ['check', 'result', 'recorded'].map((k) => el('th', { scope: 'col' }, ui(k, language))))),
        el('tbody', {}, gates.map((g) => el('tr', { 'data-outcome': g.outcome },
          el('td', {}, `${g.gate} ${wording.phrase(language, 'gate', String(g.gate))}`),
          el('td', {}, wording.phrase(language, 'outcome', g.outcome)),
          el('td', { lang: 'en' }, g.message)))))));
}

const englishNote = (language) => {
  const text = ui('english_only', language);
  return text && el('p', { class: 'note' }, text);
};

/** Who wrote the text: a language model, or us, while the fixed wording awaits its review. */
function origin(study, mode, language) {
  const text = study.wording.aiLabel(mode, language) || study.manifest.draft_note?.[language];
  return text && el('p', { class: 'note' }, text);
}
