// Adding an exam: which files, whose they are, a name, and the way to the server.

import { tagEditor } from './tags.js';
import { planes } from './planes.js';
import { el, icon } from '../../js/dom.js';
import { Problem, get, post, remove, upload } from './api.js';
import { professional } from './mode.js';
import { LONGEST, choice, field, report } from './parts.js';
import { recipePicker } from './recipes.js';
import { patientSelect } from './patients.js';
import { number, size, t } from './strings.js';

/** Files that systems leave in folders and that nobody means to upload. */
const LITTER = /^(\.|thumbs\.db$|desktop\.ini$|__macosx$)/i;
const NIFTI = /\.nii(\.gz)?$/i;
const ALONE = /\.(zip|nii|nii\.gz)$/i;

/** A page of its own, for when there is already something in the list. */
export function addPage(patient, draft) {
  const card = uploadCard({ patient, draft });
  const node = el('div', { class: 'home adding' },
    el('p', {}, el('a', { href: patient ? `#/patient/${patient}` : '#/' }, icon('turn-left'), t(professional() ? 'back_patients' : 'back_mine'))),
    card.node);
  return { ...card, node };
}

export function uploadCard({ patient = null, draft = {} } = {}) {
  const chosen = { files: [], kind: draft.kind ?? 'personal', scan: draft.scan ?? null };
  let sending = null;
  let limits = null;
  const message = el('div', { class: 'problem', role: 'alert' });
  const summary = el('p', { class: 'chosen', 'aria-live': 'polite' });
  const limit = el('span', {});
  const allowed = el('input', { type: 'checkbox', id: 'allowed', checked: draft.allowed });
  const start = el('button', { type: 'button', class: 'main', disabled: true, onclick: send }, t('upload_start'));
  const scan = el('div', { hidden: true }, choice('scan', t('which_scan'),
    [['CT', t('scan_CT')], ['MR', t('scan_MR')]], chosen.scan, (v) => { chosen.scan = v; check(); }));
  const progress = el('div', { class: 'progress', hidden: true });

  const picker = (options) => {
    const input = el('input', { type: 'file', hidden: true, ...options, onchange: () => { choose([...input.files]); input.value = ''; } });
    return input;
  };
  const files = picker({ multiple: true });
  const folder = picker({ webkitdirectory: true, multiple: true });
  const clear = el('button', { type: 'button', class: 'link', hidden: true, onclick: () => choose([]) }, t('clear_files'));
  const prompt = el('h2', {}, t('drop_here'));
  const drop = el('div', { class: 'drop' },
    planes(), prompt, summary, clear,
    el('p', { class: 'note' }, t('upload_what')),
    el('div', { class: 'actions' },
      el('button', { type: 'button', onclick: () => files.click() }, icon('upload'), t('choose_files')),
      el('button', { type: 'button', onclick: () => folder.click() }, icon('folder'), t('choose_folder'))),
    files, folder, el('p', { class: 'note' }, limit));
  drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('over'));
  drop.addEventListener('drop', async (e) => {
    e.preventDefault();
    drop.classList.remove('over');
    choose([]);
    try { choose(await dropped(e.dataTransfer)); }
    catch { message.textContent = t('drop_error'); }
  });
  allowed.addEventListener('change', check);

  const name = field(t('name_optional'), { maxlength: LONGEST.name, autocomplete: 'off', value: draft.name },
    t(professional() ? 'name_help_professional' : 'name_help'));
  const whose = choice('kind', t('whose'), ['personal', 'public', 'synthetic'].map((k) => [k, t(`kind_${k}`)]),
    chosen.kind, (v) => { chosen.kind = v; });
  const owner = professional() ? patientSelect(Object.hasOwn(draft, 'patient') ? draft.patient : patient, { canAdd: true }) : null;

  const recipesBox = el('div', { class: 'recipes-box note' }, t('loading'));
  let pickerPlan = null;
  get('recipes').then(({ recipes }) => {
    pickerPlan = recipePicker(recipes, draft.recipe_id, {
      onBusy: (busy) => { example.disabled = busy; check(); },
    });
    recipesBox.classList.remove('note');
    recipesBox.replaceChildren(pickerPlan.node);
  }).catch((e) => report(recipesBox, e));
  const tags = tagEditor(draft.tags, draft.pending);
  const example = el('button', { type: 'button', class: 'quiet', onclick: addExample }, icon('cube'), t('example_add'));
  const form = el('div', { class: 'upload-grid' },
    el('div', { class: 'source-files' }, drop, message, scan,
      professional() ? whose : el('details', { open: chosen.kind !== 'personal' }, el('summary', {}, t('whose_other')), whose),
      recipesBox, el('div', { class: 'example' }, el('p', { class: 'note' }, t('example_help')), example)),
    el('div', { class: 'form metadata' },
      el('h2', {}, t('file_details')), owner?.node, name.node, tags.node,
      el('p', { class: 'privacy note' }, icon('lock'), t('upload_whose')),
      el('label', { class: 'tick' }, allowed, el('span', {}, t('statement'))),
      start));
  const node = el('section', { class: 'upload', 'aria-labelledby': 'upload-title' },
    el('div', { class: 'page-head' }, el('h1', { id: 'upload-title' }, t('upload_title')),
      el('p', { class: 'note' }, icon('lock'), t('local_files'))),
    form, progress);

  if (draft.files) choose(draft.files, true);
  get('installation').then((here) => {
    limits = here;
    if (chosen.files.length) choose(chosen.files, true);
    limit.textContent = t('upload_limits', { files: number(here.max_files), size: size(here.max_bytes) });
  }).catch(() => {}); // the server applies its limits in any case

  function choose(all, restore = false) {
    if (!restore) {
      chosen.scan = null;
      for (const radio of scan.querySelectorAll('input')) radio.checked = false;
      allowed.checked = false;
    }
    chosen.files = all.filter((f) => !(f.webkitRelativePath || f.name).split('/').some((part) => LITTER.test(part)));
    message.textContent = '';
    const bytes = chosen.files.reduce((sum, f) => sum + f.size, 0);
    summary.textContent = !chosen.files.length ? ''
      : t(chosen.files.length === 1 ? 'chosen_one' : 'chosen', { files: number(chosen.files.length), size: size(bytes) });
    let refused = null;
    if (chosen.files.length > 1 && chosen.files.some((f) => ALONE.test(f.name))) refused = t('one_at_a_time');
    else if (limits && chosen.files.length > limits.max_files) refused = t('error_too_many_files');
    else if (limits && bytes > limits.max_bytes) refused = t('error_too_large');
    if (refused) { message.textContent = refused; chosen.files = []; }
    clear.hidden = !chosen.files.length;
    drop.classList.toggle('ready', !clear.hidden);
    prompt.textContent = t(clear.hidden ? 'drop_here' : 'files_ready');
    if (refused) summary.textContent = '';
    example.closest('.example').hidden = !clear.hidden;
    scan.hidden = !(chosen.files.length === 1 && NIFTI.test(chosen.files[0].name));
    check();
  }

  function check() {
    start.disabled = example.disabled || !chosen.files.length || !allowed.checked || (!scan.hidden && !chosen.scan);
  }

  /** What the person said about the exam in their own words, and whose it is. */
  const own = () => ({ recipe_id: pickerPlan?.value() ?? draft.recipe_id, name: name.input.value, ...(owner && { patient: owner.value() }) });

  async function send() {
    if (sending || example.disabled) return;
    const values = tags.value();
    if (!values) return;
    sending = new AbortController();
    const all = chosen.files.reduce((sum, f) => sum + f.size, 0);
    const bar = el('progress', { max: Math.max(1, all), value: 0 });
    const text = el('span', {}, t('uploading', { done: size(0), all: size(all) }));
    progress.replaceChildren(el('label', {}, text, bar), el('p', { class: 'note' }, t('upload_keep_open')),
      el('button', { type: 'button', onclick: () => sending.abort() }, t('cancel')));
    form.hidden = true;
    progress.hidden = false;
    message.textContent = '';
    window.addEventListener('beforeunload', stay);
    let study = null;
    try {
      study = await post('studies', {
        kind: chosen.kind, scan: scan.hidden ? null : chosen.scan, allowed: allowed.checked, ...own(), tags: values,
      });
      if (sending.signal.aborted) throw new Problem('cut_short');
      await upload(study.id, chosen.files, (bytes) => {
        bar.value = bytes;
        text.textContent = t('uploading', { done: size(bytes), all: size(all) });
      }, sending.signal);
      await post(`studies/${study.id}/finish`, { files: chosen.files.length });
      window.removeEventListener('beforeunload', stay);
      location.hash = `#/study/${study.id}`;
    } catch (error) {
      window.removeEventListener('beforeunload', stay);
      if (study) remove(`studies/${study.id}`).catch(() => {}); // a start of the server removes it too
      if (!node.isConnected) return;
      sending = null;
      form.hidden = false;
      progress.hidden = true;
      const reason = el('p', { class: 'problem' }, t('upload_failed'), ' ');
      const why = el('span', {});
      report(why, error);
      reason.append(why);
      message.replaceChildren(reason);
      message.scrollIntoView({ block: 'nearest' });
    }
  }

  async function addExample() {
    message.textContent = '';
    const values = tags.value();
    if (!values) return;
    example.disabled = true;
    check();
    try {
      const study = await post('studies/example', { ...own(), tags: values });
      if (!node.isConnected) return;
      location.hash = `#/study/${study.id}`;
    } catch (error) { example.disabled = false; check(); report(message, error); }
  }

  return {
    node, close: () => sending?.abort(),
    busy: () => Boolean(sending) || example.disabled,
    draft: () => ({ ...chosen, ...own(), ...tags.draft(), allowed: allowed.checked }),
  };
}

const stay = (e) => e.preventDefault();

/** The files of a drop, with those inside folders. */
async function dropped(transfer) {
  const entries = [...transfer.items].map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
  if (!entries.length) return [...transfer.files];
  const files = [];
  const walk = async (entry) => {
    if (LITTER.test(entry.name)) return;
    if (entry.isFile) {
      files.push(await new Promise((done, failed) => entry.file(done, failed)));
      return;
    }
    const reader = entry.createReader();
    for (;;) { // a reader gives a folder in pieces
      const some = await new Promise((done, failed) => reader.readEntries(done, failed));
      if (!some.length) return;
      for (const child of some) await walk(child);
    }
  };
  for (const entry of entries) await walk(entry);
  return files;
}
