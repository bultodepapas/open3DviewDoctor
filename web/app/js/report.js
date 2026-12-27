// The fidelity report in words. Every sentence is the server's; this only lays them out.

import { el, icon } from '../../js/dom.js';
import { get } from './api.js';
import { report as show, sentences } from './parts.js';
import { said, t } from './strings.js';

const kept = new Map(); // one study at a time

/**
 * Lays the report of a run ('<study>/runs/<n>') out in a panel. wanted() says whether it is still asked for when it arrives.
 * numbersFirst: for a clinician the numbers stand with each structure, before the limits.
 */
export async function reportPanel(panel, id, { withNumbers, onNumbers, wanted, numbersFirst }) {
  const key = `${id}/${withNumbers}`;
  if (!kept.has(key)) {
    if (!panel.childElementCount) panel.replaceChildren(el('p', { class: 'note' }, t('loading')));
    try {
      const answer = await get(`studies/${id}/report${withNumbers ? '?measurements=1' : ''}`);
      if ([...kept.keys()].some((k) => !k.startsWith(id))) kept.clear();
      kept.set(key, answer);
    } catch (error) {
      const message = el('p', { class: 'problem', role: 'alert' });
      show(message, error);
      panel.replaceChildren(message);
      return;
    }
  }
  const report = kept.get(key);
  if (!wanted()) return;
  const measured = withNumbers ? report.measurements ?? [] : [];
  const ofScan = measured.filter((m) => !m.structure_id);
  const numbers = el(numbersFirst ? 'div' : 'section', {}, el('h2', {}, t('measurements')),
    !withNumbers ? el('button', { type: 'button', onclick: () => onNumbers(true) }, t('measurements_show'))
      : !measured.length ? el('p', { class: 'note' }, t('measurements_none'))
        : [ofScan.length > 0 && el('ul', { class: 'numbers' }, ofScan.map((m) => el('li', {}, said(m.text)))),
          el('p', { class: 'note' }, t('measurements_where'))]);
  const table = structures(report.structures, measured);
  const limits = el('section', { class: 'columns' },
    el('div', {}, el('h2', {}, t('limits')), sentences(numbersFirst ? [...report.warnings, ...report.limits] : report.limits),
      el('p', {}, el('strong', {}, `${t('best_tier')}: `), said(report.best_possible_tier.text)),
      el('p', {}, said(report.outlines_reviewed.text))),
    el('div', {}, el('h2', {}, t('not_assessed')), sentences(report.not_assessed)),
    el('div', {}, el('h2', {}, t('study_checks')), checks(report.study_checks),
      el('p', { class: 'note' }, said(report.checks_note))));
  panel.replaceChildren(...[
    el('section', { class: numbersFirst && 'columns' }, el('div', {}, el('h2', {}, t('summary')),
      said(report.summary).split('\n').filter(Boolean).map((p) => el('p', {}, p)),
      report.kind_note && el('p', {}, said(report.kind_note)),
      [report.ai_label, report.draft_note].filter(Boolean).map((text) => el('p', { class: 'note' }, said(text))),
      // The page has them above the tabs too; a clinician finds them with the limits.
      !numbersFirst && sentences(report.warnings)), numbersFirst && numbers),
    ...(numbersFirst ? [table, limits] : [limits, table, numbers]),
    el('p', { class: 'note' }, said(report.notice)),
  ]);
}

/** The checks come as one sentence with a part per check; a part may have a remark in brackets. */
function checks({ text }) {
  return el('ul', { class: 'checks' }, said(text).split(/; (?![^(]*\))/).map((part) => el('li', {}, part)));
}

/** Those to look at with care come first; otherwise the order of the report. */
const RANK = ['not_reliable', 'check_with_care', 'consistent'];

function structures(all, measured) {
  const ofOne = new Map(all.map((s) => [s.id, measured.filter((m) => m.structure_id === s.id)]));
  const numbered = measured.some((m) => m.structure_id);
  const columns = ['structure', 'state', 'tier', numbered && 'numbers', 'reasons', 'checks'].filter(Boolean);
  const items = [...all].sort((a, b) => RANK.indexOf(a.state.code) - RANK.indexOf(b.state.code));
  const cell = (label, ...content) => el('td', { 'data-label': label }, ...content);
  return el('section', {}, el('h2', {}, t('structures')),
    el('table', { class: 'structures stacked' },
      el('thead', {}, el('tr', {}, columns.map((c) => el('th', { scope: 'col' }, t(`col_${c}`))))),
      el('tbody', {}, items.map((s) => el('tr', {},
        el('th', { scope: 'row' }, said(s.name), s.clinical_name && el('span', { class: 'note' }, s.clinical_name)),
        cell(t('col_state'), el('span', { class: 'marked' }, icon(`state-${s.state.code.replaceAll('_', '-')}`), said(s.state.text))),
        cell(t('col_tier'), el('span', { class: 'marked' }, icon(`tier-${s.tier.code.toLowerCase()}`), said(s.tier.text))),
        numbered && cell(t('col_numbers'), sentences(ofOne.get(s.id)) ?? '—'),
        cell(t('col_reasons'), sentences(s.reasons) ?? '—'),
        cell(t('col_checks'), el('details', {}, el('summary', {}, t('col_checks')), checks(s.checks))))))));
}
