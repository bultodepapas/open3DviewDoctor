// The first page: add a study, and the list of those that are here.

import { el } from '../../js/dom.js';
import { get, post, remove, upload } from './api.js';
import { choice, report } from './parts.js';
import { size, number, t, when } from './strings.js';

/** Files that systems leave in folders and that nobody means to upload. */
const LITTER = /^(\.|thumbs\.db$|desktop\.ini$|__macosx$)/i;
const NIFTI = /\.nii(\.gz)?$/i;
const ALONE = /\.(zip|nii|nii\.gz)$/i;
const LOOK_EVERY_MS = 2000;

export function homePage() {
  const node = el('div', { class: 'home' });
  const list = el('section', { class: 'card', 'aria-labelledby': 'studies-title' });
  const adding = uploadCard();
  node.append(adding.node, list);
  let timer = null;
  let closed = false;

  async function look() {
    clearTimeout(timer);
    let studies;
    try {
      ({ studies } = await get('studies'));
    } catch (error) {
      if (closed) return;
      const message = el('p', { class: 'problem', role: 'alert' });
      report(message, error);
      list.replaceChildren(message);
      timer = setTimeout(look, LOOK_EVERY_MS);
      return;
    }
    if (closed) return;
    const focused = document.activeElement?.closest?.('#studies a')?.hash;
    list.replaceChildren(
      el('h2', { id: 'studies-title' }, t('studies')),
      studies.length ? el('ul', { id: 'studies' }, studies.map(row)) : el('p', { class: 'note' }, t('studies_none')));
    if (focused) list.querySelector(`a[href='${focused}']`)?.focus();
    if (studies.some((s) => ['queued', 'running', 'uploading'].includes(s.state))) {
      timer = setTimeout(look, LOOK_EVERY_MS);
    }
  }

  look();
  return { node, close: () => { closed = true; clearTimeout(timer); adding.close(); } };
}

function row(study) {
  const about = `${t(`kind_${study.kind}`)} · ${when(study.created)}`;
  const state = t(`state_${study.state}`)
    + (study.state === 'running' && study.stage ? `: ${t(`stage_${study.stage}`)}` : '');
  const name = t('study', { n: study.number });
  return el('li', {},
    study.state === 'uploading' ? el('span', { class: 'name' }, name)
      : el('a', { class: 'name', href: `#/study/${study.id}` }, name),
    el('span', { class: 'note' }, about),
    el('span', { class: `state ${study.state}` }, state));
}

function uploadCard() {
  const chosen = { files: [], kind: 'personal', scan: null };
  const sending = new AbortController();
  let limits = null;
  const message = el('p', { class: 'problem', role: 'alert' });
  const summary = el('p', { class: 'chosen', 'aria-live': 'polite' });
  const limit = el('span', {});
  const allowed = el('input', { type: 'checkbox', id: 'allowed' });
  const start = el('button', { type: 'button', class: 'main', disabled: true, onclick: send }, t('upload_start'));
  const scan = el('div', { hidden: true }, choice('scan', t('which_scan'),
    [['CT', t('scan_CT')], ['MR', t('scan_MR')]], null, (v) => { chosen.scan = v; check(); }));
  const progress = el('div', { class: 'progress', hidden: true });

  const picker = (options) => {
    const input = el('input', { type: 'file', hidden: true, ...options, onchange: () => { choose([...input.files]); input.value = ''; } });
    return input;
  };
  const files = picker({ multiple: true });
  const folder = picker({ webkitdirectory: true, multiple: true });
  const drop = el('div', { class: 'drop' },
    el('p', {}, t('drop_here')),
    el('div', { class: 'actions' },
      el('button', { type: 'button', onclick: () => files.click() }, t('choose_files')),
      el('button', { type: 'button', onclick: () => folder.click() }, t('choose_folder'))),
    files, folder, summary);
  drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('over'));
  drop.addEventListener('drop', async (e) => {
    e.preventDefault();
    drop.classList.remove('over');
    choose(await dropped(e.dataTransfer));
  });
  allowed.addEventListener('change', check);

  const form = el('div', { class: 'form' },
    drop, scan,
    choice('kind', t('whose'), ['personal', 'public', 'synthetic'].map((k) => [k, t(`kind_${k}`)]),
      chosen.kind, (v) => { chosen.kind = v; }),
    el('label', { class: 'tick' }, allowed, el('span', {}, t('statement'))),
    start);
  const example = el('div', { class: 'example' },
    el('h3', {}, t('example_title')), el('p', { class: 'note' }, t('example_help')),
    el('button', { type: 'button', onclick: addExample }, t('example_add')));
  const node = el('section', { class: 'card', 'aria-labelledby': 'upload-title' },
    el('h1', { id: 'upload-title' }, t('upload_title')),
    el('p', { class: 'whose' }, t('upload_whose')),
    el('p', {}, t('upload_what'), ' ', limit),
    form, progress, message, example);

  get('installation').then((here) => {
    limits = here;
    limit.textContent = t('upload_limits', { files: number(here.max_files), size: size(here.max_bytes) });
  }).catch(() => {}); // the server applies its limits in any case

  function choose(all) {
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
    scan.hidden = !(chosen.files.length === 1 && NIFTI.test(chosen.files[0].name));
    check();
  }

  function check() {
    start.disabled = !chosen.files.length || !allowed.checked || (!scan.hidden && !chosen.scan);
  }

  async function send() {
    const all = chosen.files.reduce((sum, f) => sum + f.size, 0);
    const bar = el('progress', { max: Math.max(1, all), value: 0 });
    const text = el('span', {}, t('uploading', { done: size(0), all: size(all) }));
    progress.replaceChildren(el('label', {}, text, bar), el('p', { class: 'note' }, t('upload_keep_open')),
      el('button', { type: 'button', onclick: () => sending.abort() }, t('cancel')));
    form.hidden = example.hidden = true;
    progress.hidden = false;
    message.textContent = '';
    window.addEventListener('beforeunload', stay);
    let study = null;
    try {
      study = await post('studies', { kind: chosen.kind, scan: scan.hidden ? null : chosen.scan, allowed: allowed.checked });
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
      const fresh = uploadCard();
      node.replaceWith(fresh.node);
      const reason = el('p', { class: 'problem' }, t('upload_failed'), ' ');
      const why = el('span', {});
      report(why, error);
      reason.append(why);
      fresh.node.querySelector('[role=alert]').replaceChildren(reason);
    }
  }

  async function addExample() {
    message.textContent = '';
    try {
      const study = await post('studies/example');
      location.hash = `#/study/${study.id}`;
    } catch (error) { report(message, error); }
  }

  return { node, close: () => sending.abort() };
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
