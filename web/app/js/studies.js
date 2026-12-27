// How an exam is called and described wherever it appears.
//
// The description comes from codes that the server read from the files. The words for the codes are
// in strings.js, so nothing that somebody typed into a scanner is ever shown.

import { el, icon } from '../../js/dom.js';
import { get } from './api.js';
import { professional } from './mode.js';
import { day, has, said, t } from './strings.js';

/** The kinds of scan in the files; for a file that does not say, what the person said. */
export const kindsOf = (study) => (study.about?.kinds?.length ? study.about.kinds : [study.scan].filter(Boolean));
export const kindWords = (study) => kindsOf(study).map((k) => t(`image_${k}`)).join(' + ');
export const partWords = (study) => (study.about?.parts ?? [])
  .map((p) => t(professional() && has(`clinical_${p}`) ? `clinical_${p}` : `part_${p}`)).join(', ');
export const numberOf = (study) => t('study', { n: study.number });
export const examDay = (study) => (study.about?.date ? day(study.about.date) : '');
const seriesWords = (study) => {
  const n = study.about?.series ?? 0;
  return n > 1 ? t('series_n', { n }) : n === 1 ? t('series_1') : '';
};

/** Kind of scan and body part. */
export const what = (study) => [kindWords(study), partWords(study)].filter(Boolean).join(' · ');

/** The person's name for it, or what it is, or its number. */
export const titleOf = (study) => study.name ?? (what(study) || numberOf(study));

/** Everything else that tells it from the others, as one line. */
export const describe = (study) => [
  study.name && what(study),
  examDay(study),
  seriesWords(study),
  (study.name || what(study)) && numberOf(study),
  study.kind !== 'personal' && t(`short_${study.kind}`),
].filter(Boolean).join(' · ');

/** The run was finished and there is no model: the study holds nothing this version can model, or
 * nothing that could be shown. */
export const withoutModel = (study) => study.state === 'complete' && study.result?.has_3d_model === false;

export const stateWords = (study) => t(withoutModel(study) ? 'state_nothing' : `state_${study.state}`)
  + (study.state === 'running' && study.stage ? `: ${t(`stage_${study.stage}`)}` : '');

/** A run after the one that is shown, if there is something to say about it. */
export function newerWords(study) {
  const newest = study.runs[0];
  if (newest.run <= study.run || newest.state === 'complete') return '';
  return `${t('run_n', { n: newest.run })}: ${t(`state_${newest.state}`)}`
    + (newest.stage ? ` (${t(`stage_${newest.stage}`)})` : '');
}

/** How many structures the model has, and how many in which state. The words are the server's. */
export function countsOf(study, { short = false } = {}) {
  const counts = study.result?.counts ?? [];
  if (!counts.length) return null;
  const [all, ...states] = counts;
  return el('span', { class: 'counts' }, el('span', {}, said(all.text)),
    states.map(({ code, text }) => {
      const mark = icon(`state-${code.replaceAll('_', '-')}`);
      if (!short) return el('span', { class: 'marked' }, mark, said(text));
      return el('span', { class: 'marked', title: said(text) }, mark,
        el('span', { 'aria-hidden': 'true' }, said(text).match(/^\d+/)?.[0]), el('span', { class: 'hidden' }, said(text)));
    }));
}

const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
/** Something to look at first, then what is under way, then what ended without a model. */
const STATES = ['complete', 'running', 'queued', 'uploading', 'stopped', 'refused', 'failed', 'cancelled'];
const ORDERS = {
  // An exam without a date comes after those that have one.
  exam: (a, b) => byText(b.about?.date ?? '', a.about?.date ?? ''),
  added: () => 0,
  state: (a, b) => STATES.indexOf(a.state) - STATES.indexOf(b.state),
};
export const SORTS = Object.keys(ORDERS);
export const sorted = (studies, by) => [...studies].sort((a, b) => ORDERS[by](a, b) || b.number - a.number);

/** Whether any of its runs is still to come. */
export const isActive = (study) => study.runs.some((r) => ['queued', 'running', 'uploading'].includes(r.state));

export const getStudies = async () => (await get('studies')).studies;
