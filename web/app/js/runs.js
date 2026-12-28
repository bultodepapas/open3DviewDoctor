// The runs of one exam: which there are, how each was made, what agents handed in for it, and
// what may be done with them. A run is never changed by a later one.

import { el } from '../../js/dom.js';
import { get, post, put, remove } from './api.js';
import { confirmed, report } from './parts.js';
import { recipeName, recipePicker, recipeDetails } from './recipes.js';
import { has, number, size, t, when } from './strings.js';

export const runName = (n) => t('run_n', { n });
const ACTIVE = ['queued', 'running', 'uploading'];
export const isBusy = (run) => ACTIVE.includes(run.state);
export const addressOf = (study, run, version) => `#/study/${study}/${run}${version ? `.${version}` : ''}`;

/** What a run is called in a list of them. A complete run without a model says so. */
export const runState = (run) => t(run.state === 'complete' && !run.has_3d_model ? 'state_nothing' : `state_${run.state}`);
const dated = (run) => (run.finished ?? run.queued ? when(run.finished ?? run.queued) : '');

/** Which run is on the page. Nothing for an exam that was processed once. */
export function runSelect(study) {
  if (study.runs.length < 2) return null;
  const select = el('select', { id: 'run', onchange: () => lookAt(study, Number(select.value)) },
    study.runs.map((r) => el('option', { value: r.run, selected: r.run === study.run },
      [runName(r.run), recipeName(r.recipe), dated(r), runState(r)].filter(Boolean).join(' · '))));
  return el('label', { class: 'run-select' }, el('span', {}, t('run_label')), ' ', select);
}

/** Opens a run, and has the lists show the same one if there is something to show. */
export async function lookAt(study, run) {
  if (study.runs.find((r) => r.run === run)?.state === 'complete') {
    const newest = study.runs.find((r) => r.state === 'complete').run;
    try { await put(`studies/${study.id}`, { shown: run === newest ? null : run }); }
    catch (error) { if (error.code === undefined) throw error; } // it opens all the same
  }
  location.hash = addressOf(study.id, run);
}

// -- how a run was made -------------------------------------------------------------------------

const numeral = (n) => number(Math.round(n * 100) / 100);

export function timeWords(seconds) {
  if (seconds < 60) return t('time_s', { s: numeral(seconds < 10 ? seconds : Math.round(seconds)) });
  const whole = Math.round(seconds);
  if (whole < 3600) return t('time_min', { m: Math.floor(whole / 60), s: whole % 60 });
  return t('time_h', { h: Math.floor(whole / 3600), m: Math.floor((whole % 3600) / 60) });
}

export const machineWords = (m) => [
  m.gpu ?? t('no_gpu'), m.cpu !== 'unknown' && m.cpu, m.cores && t('cores', { n: m.cores }),
  m.memory_gb && t('memory', { n: numeral(m.memory_gb) })].filter(Boolean).join(', ');

export const workerWords = (workers) => workers.map((w) => (w.provider === 'standin' ? t('worker_standin')
  : `${w.model} (${has(`provider_${w.provider}`) ? t(`provider_${w.provider}`) : w.provider})`)).join(', ');

export function madeWords(run) {
  const { program, series, segmentation, filled, seconds, machine } = run.making;
  const mm = (n) => numeral(n);
  const lines = [
    recipeName(run.recipe),
    program && t('made_with', { version: program.version })
      + (program.revision ? t('made_revision', { revision: program.revision }) : '')
      + (program.uncommitted_changes ? t('made_uncommitted') : ''),
    series && t('made_from', { what: [
      t(has(`image_${series.modality}`) ? `image_${series.modality}` : 'image_other'),
      series.sequence?.replaceAll('_', ' '), series.orientation && t(`plane_${series.orientation}`),
      t('slices_n', { n: series.slices }),
      series.slice_spacing_mm && t('slices_apart', { mm: mm(series.slice_spacing_mm) })].filter(Boolean).join(', ') }),
    segmentation && (segmentation.by_model === false ? t('outlines_given')
      : t('outlines_by', { model: [segmentation.model, segmentation.version].filter(Boolean).join(' ') || '—' })
        + (segmentation.task ? t('outlines_task', { task: segmentation.task }) : '')
        + (segmentation.spine_model ? t('outlines_spine', { model: segmentation.spine_model }) : '')),
    segmentation?.handed_over === 'filled_along_slice_axis' && t('made_handed_over'),
    run.making.refined === true && t('made_refined'),
    run.making.other_series_used > 0 && t('made_other_series', { n: run.making.other_series_used }),
    filled === true && (run.making.slice_interval_mm && run.making.output_interval_mm
      ? t('filled_from_to', { from: mm(run.making.slice_interval_mm), to: mm(run.making.output_interval_mm) }) : t('filled_yes')),
    filled === false && t('filled_no'),
    seconds > 0 && t('took', { time: timeWords(seconds) }) + (machine ? t('took_on', { machine: machineWords(machine) }) : ''),
  ].filter(Boolean);
  return [
    !program && !series ? el('p', { class: 'note' }, t('made_nothing'))
      : !run.making.recorded && el('p', { class: 'note' }, t('made_before_records')),
    lines.length > 0 && el('ul', {}, lines.map((line) => el('li', {}, line))),
  ];
}

/** The whole record, asked for when somebody opens it. */
function wholeRecord(study, run) {
  const recipe = el('div', {});
  const text = el('pre', { tabindex: '0', class: 'code', 'aria-label': t('whole_record') });
  return el('details', {
    ontoggle: async () => {
      if (text.textContent) return;
      try {
        const { making, recipe: item } = await get(`studies/${study}/runs/${run}/making`);
        if (item) recipe.replaceChildren(recipeDetails(item));
        text.textContent = JSON.stringify(making.record, null, 1);
      } catch (error) { report(text, error); }
    },
  }, el('summary', {}, t('whole_record')), recipe, text);
}

// -- the versions of agents ---------------------------------------------------------------------

export const countWords = (counts) => ['measured', 'modelled', 'inferred', 'illustration', 'rejected']
  .filter((c) => counts?.[c]).map((c) => t(`counts_${c}`, { n: counts[c] })).join(', ') || t('counts_none');

function versionItem(study, run, v, seen) {
  const facts = [
    v.modellers.length ? t('modelled_by', { who: workerWords(v.modellers) }) : t('modelled_unknown'),
    v.auditors.length ? t('audited_by', { who: workerWords(v.auditors) }) : t(v.audit === 'not_audited' ? 'audited_no' : 'audited_unknown'),
    v.steps !== null && t('steps_n', { n: v.steps, kept: v.steps_kept ?? 0 }),
    v.submission !== null && t('submission_n', { n: v.submission }),
    t('counted_as', { what: countWords(v.counts) }),
  ].filter(Boolean);
  return el('li', {},
    el('strong', {}, t('ai_version_n', { n: v.version })), ` · ${when(new Date(v.written * 1000).toISOString())}`,
    el('ul', {}, facts.map((f) => el('li', {}, f))),
    v.changed ? seen ? el('p', { class: 'note' }, t('version_on_page'))
      : el('p', {}, el('a', { href: addressOf(study, run, v.version) }, t('version_look')))
      : el('p', { class: 'note' }, t('version_unchanged')));
}

// -- the panel ----------------------------------------------------------------------------------

/**
 * Every run of the exam. at: {run, version} on the page. again(): processes it once more; null
 * where the page offers that already.
 * onChange(left): a run was deleted; left is the study as it is now.
 */
export async function runsPanel(box, study, { at, again, onChange, wanted }) {
  const message = el('p', { class: 'problem', role: 'alert' });
  let found;
  try { found = await get(`studies/${study.id}/runs`); }
  catch (error) { report(message, error); if (wanted()) box.replaceChildren(message); return; }
  if (!wanted()) return;
  const { runs } = found;
  const several = runs.length > 1;
  const comparable = runs.filter((r) => r.state === 'complete').length > 1
    || runs.some((r) => r.making.agent_versions.length);

  async function drop(run) {
    const which = { run: runName(run.run), n: run.remarks };
    const ask = [t('run_delete_ask', which), run.remarks && t('run_delete_remarks', which)].filter(Boolean).join(' ');
    if (!await confirmed(ask, t('yes_delete'))) return;
    // Somebody thought about this run, so it does not go with one click too many.
    if (run.remarks && !await confirmed(t('run_delete_again', which), t('run_delete_again_yes'))) return;
    try { onChange(await remove(`studies/${study.id}/runs/${run.run}${run.remarks ? '?remarks=delete' : ''}`), run.run); }
    catch (error) { report(message, error); }
  }

  const item = (run) => {
    const here = run.run === at.run;
    const versions = run.making.agent_versions;
    return el('article', { class: 'card run', 'aria-current': here && 'true', id: `run-${run.run}` },
      el('div', { class: 'run-head' },
        el('h3', {}, runName(run.run)), el('span', { class: `state ${run.state}` }, runState(run)),
        el('span', { class: 'note' }, dated(run)),
        here && el('span', { class: 'note' }, t('run_here')),
        el('span', { class: 'note' }, t('run_takes', { size: size(run.bytes) }))),
      run.remarks > 0 && el('p', {}, el('a', { href: `#/history/${study.id}` }, t('remarks_n', { n: run.remarks }))),
      el('div', {}, el('h4', {}, t('how_made')), madeWords(run), run.making.recorded && wholeRecord(study.id, run.run)),
      versions.length > 0 && el('div', {}, el('h4', {}, t('ai_versions')),
        el('ul', { class: 'versions' }, versions.map((v) => versionItem(study.id, run.run, v,
          here && !at.handedIn && (at.version ?? versions[0].version) === v.version)))),
      several && el('div', { class: 'actions' },
        !here && el('button', { type: 'button', onclick: () => lookAt({ ...study, runs }, run.run) }, t('run_look')),
        !isBusy(run) && el('button', { type: 'button', class: 'quiet', onclick: () => drop(run) }, t('run_delete'),
          el('span', { class: 'hidden' }, ` ${runName(run.run)}`))));
  };

  const open = [...box.querySelectorAll('.run details[open]')].map((d) => d.closest('.run').id);
  box.replaceChildren(
    el('div', { class: 'runs-head' }, el('h2', {}, t('runs_title')),
      el('div', { class: 'actions' },
        el('a', { class: 'button', href: `#/history/${study.id}` }, t('history')),
        comparable && el('a', { class: 'button', href: `#/compare/${study.id}` }, t('compare')),
        again && !runs.some(isBusy) && el('button', { type: 'button', id: 'again', onclick: again }, t('process_again')))),
    el('p', { class: 'note' }, t('runs_help')), message, ...runs.map(item));
  for (const id of open) { const d = box.querySelector(`#${id} details`); if (d) d.open = true; }
}

/** Puts the exam in the queue once more. Returns the number of the new run, or null. */
export async function processAgain(study, message) {
  const last = study.runs[0].state;
  const stopped = ['stopped', 'refused'].includes(last);
  try {
    const { recipes } = await get('recipes');
    const picker = recipePicker(recipes, study.recipe?.id, {
      active: study.recipe,
      onBusy: (busy) => {
        const yes = picker.node.closest('dialog[open]')?.querySelector('button[value=yes]');
        if (yes) yes.disabled = busy;
      },
    });
    if (!await confirmed(t(stopped ? 'after_stop_ask' : 'again_ask'), t('after_stop_yes'),
      { harmless: true, extra: picker.node })) return null;
    return (await post(`studies/${study.id}/again`, { after_stop: stopped, recipe_id: picker.value() })).run;
  }
  catch (error) { report(message, error); return null; }
}
