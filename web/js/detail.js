// The panel for the selected structure, or for the model as a whole when nothing is selected.

import { el, icon } from './dom.js';
import { ui } from './strings.js';
import { formatNumber } from './wording.js';

const dashes = (code) => code.replaceAll('_', '-');

/** @returns {Node[]} the content of the panel */
export function detail(s, view) {
  return s ? structureDetail(s, view) : modelDetail(view);
}

function modelDetail({ study, language, mode }) {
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
    model && paragraph('summary'),
    paragraph('acquisition'),
    paragraph('not_assessed'),
    mode === 'clinician' && report &&
      checks(ui('study_checks', language), report.study_gates, study, language),
  ].filter(Boolean);
}

function structureDetail(s, { study, language, mode, opacity, only, actions }) {
  const { wording } = study;
  const clinician = mode === 'clinician';
  const drawn = s.drawn;
  return [
    el('div', { class: 'detail-head' },
      el('h2', {}, s.name),
      el('button', { type: 'button', class: 'quiet', onclick: actions.close }, ui('close', language))),
    el('ul', { class: 'chips' },
      el('li', { class: 'chip', 'data-state': s.state },
        icon(`state-${dashes(s.state)}`), wording.state(s.state, language)),
      el('li', { class: 'chip' }, icon(`tier-${s.tier.toLowerCase()}`),
        clinician && `${ui('tier', language, { t: s.tier })}: `, wording.tier(s.tier, language)),
      s.partial && el('li', { class: 'chip' }, icon('partial'), ui('partial', language))),
    origin(study, mode, language),
    el('p', {}, wording.section(mode, language, 'structure', s.key)),
    drawn && el('div', { class: 'actions' },
      el('button', { type: 'button', 'aria-pressed': String(only), onclick: actions.isolate },
        ui('isolate', language)),
      el('label', { class: 'slider' }, ui('opacity', language),
        el('input', {
          type: 'range', min: '0.1', max: '1', step: '0.1', value: String(opacity), id: 'opacity',
          oninput: (e) => actions.opacity(Number(e.target.value)),
        }))),
    ...(clinician ? forClinicians(s, study, language) : []),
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
  if (s.volume_mm3 === null || !['A', 'B'].includes(s.tier) || s.state === 'not_reliable') return null;
  return el('dl', { class: 'facts' },
    el('dt', {}, ui(s.partial ? 'volume_partial' : 'volume', language)),
    el('dd', {}, `${formatNumber(s.volume_mm3 / 1000, language)} cm³`,
      el('small', {}, ui('volume_method', language))));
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
