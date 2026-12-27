// One study: its job while it runs, then its result with the viewer, the report, the pictures,
// the files and the chat.

import { el } from '../../js/dom.js';
import { get, post, remove } from './api.js';
import { chatPanel } from './chat.js';
import { announce, confirmed, report, sentences } from './parts.js';
import { reportPanel } from './report.js';
import { has, said, size, t, when } from './strings.js';

const LOOK_EVERY_MS = 1500;
const ACTIVE = ['queued', 'running', 'uploading'];

export function studyPage(id, { readNotice }) {
  const title = el('div', {});
  const actions = el('div', { class: 'actions' });
  const status = el('div', { class: 'status' });
  const tabs = el('div', { class: 'tabs', role: 'tablist' });
  // The viewer stays where it is: a frame that moves in the page loads everything again.
  const viewer = el('div', { class: 'panel viewer', role: 'tabpanel', id: 'panel-model', hidden: true });
  const panel = el('div', { class: 'panel', role: 'tabpanel', id: 'panel', hidden: true });
  const chatSide = el('aside', { class: 'chat', hidden: true });
  const node = el('div', { class: 'study' },
    el('div', { class: 'study-head' }, title, tabs, actions), status,
    el('div', { class: 'result' }, viewer, panel, chatSide));
  let study = null;
  let tab = null;
  let frame = null;
  let chat = null;
  let orders = null;
  let timer = null;
  let clock = null;
  let closed = false;
  let withNumbers = false;
  let version = null; // the agent's version that the viewer knows
  const unfolded = new Set(); // stays open when the next picture arrives

  async function look() {
    clearTimeout(timer);
    let again = LOOK_EVERY_MS;
    try {
      const before = study && JSON.stringify(study);
      const last = study?.state;
      study = await get(`studies/${id}`);
      if (closed) return;
      if (before !== JSON.stringify(study)) draw();
      if (last && last !== study.state) announce(t(`state_${study.state}`));
      const now = study.modelling.version?.id ?? null;
      if (last && now !== version) {
        frame?.contentWindow?.dispatchEvent(new Event('agent-version'));
        if (now) announce(said(study.modelling.version.audit_text));
      }
      version = now;
      if (tab === 'pictures' || orders) await lookAtPictures();
      const waiting = study.pictures?.state === 'running' || study.modelling.audit?.state === 'running' || orders?.some((o) => o.status === 'queued');
      if (!ACTIVE.includes(study.state) && !waiting) again = null;
    } catch (error) {
      if (closed) return;
      if (error.code !== 'no_connection' || !study) {
        const message = el('p', { class: 'problem', role: 'alert' });
        report(message, error);
        status.replaceChildren(message);
      }
      if (error.code !== 'no_connection') again = null;
    }
    if (again && !closed) timer = setTimeout(look, again);
  }

  async function lookAtPictures() {
    const now = (await get(`studies/${id}/pictures`)).orders;
    if (closed) return;
    const changed = JSON.stringify(now) !== JSON.stringify(orders);
    orders = now;
    if (changed && tab === 'pictures') drawPanel();
  }

  function draw() {
    clearInterval(clock);
    const running = study.state === 'queued' || study.state === 'running';
    const hasReport = hasRun();
    const available = [
      study.viewer && 'model',
      hasReport && 'report',
      hasReport && study.result?.has_3d_model && 'pictures',
      Object.keys(study.downloads ?? {}).length && 'files',
    ].filter(Boolean);
    title.replaceChildren(
      el('h1', {}, t('study', { n: study.number }), ' ',
        el('span', { class: `state ${study.state}` }, t(`state_${study.state}`))),
      el('p', { class: 'note' }, `${t(`kind_${study.kind}`)} · ${when(study.created)}`));
    actions.replaceChildren(...[
      study.state !== 'running' && el('button', { type: 'button', class: 'quiet', onclick: deleteStudy }, t('study_delete')),
      hasReport && chatSide.hidden
        && el('button', { type: 'button', class: 'main', id: 'ask', onclick: toggleChat }, t('ask')),
    ].filter(Boolean));
    status.replaceChildren(...[running ? job() : outcome()].flat().filter(Boolean));
    if (available.length && !available.includes(tab)) tab = available[0];
    if (!available.length) tab = null;
    tabs.hidden = available.length < 2;
    tabs.replaceChildren(...available.map((name) => el('button', {
      type: 'button', role: 'tab', id: `tab-${name}`, 'aria-selected': String(name === tab),
      'aria-controls': name === 'model' ? 'panel-model' : 'panel', tabindex: name === tab ? 0 : -1,
      onclick: () => { tab = name; draw(); document.getElementById(`tab-${name}`)?.focus(); },
      onkeydown: (e) => {
        const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        if (!step) return;
        const n = (available.indexOf(tab) + step + available.length) % available.length;
        document.getElementById(`tab-${available[n]}`).click();
      },
    }, t(name === 'model' && !study.result?.has_3d_model ? 'tab_images' : `tab_${name}`))));
    node.classList.toggle('with-viewer', tab === 'model');
    document.getElementById('main').className = tab === 'model' ? 'wide' : '';
    drawPanel();
  }

  /** A report exists for a finished and for a stopped run, and not for a refused one. */
  const hasRun = () => ['complete', 'stopped'].includes(study.result?.status);

  function drawPanel() {
    viewer.hidden = tab !== 'model';
    panel.hidden = !tab || tab === 'model';
    if (tab === 'model' && !frame) {
      readNotice();
      frame = el('iframe', { src: `view/${id}/` });
      viewer.append(frame);
    }
    if (frame) frame.title = t('viewer_frame');
    if (panel.hidden) return;
    panel.setAttribute('aria-labelledby', `tab-${tab}`);
    if (tab === 'report') {
      reportPanel(panel, id, withNumbers, (wanted) => { withNumbers = wanted; drawPanel(); });
    } else if (tab === 'pictures') {
      panel.replaceChildren(...picturesPanel());
      if (orders === null) { orders = []; lookAtPictures().catch(() => {}); }
    } else panel.replaceChildren(...filesPanel());
  }

  // -- the job ----------------------------------------------------------------------------------

  function job() {
    const queued = study.state === 'queued';
    const at = study.stages.indexOf(study.stage);
    const since = el('p', { class: 'note' });
    if (!queued) {
      const tick = () => {
        const s = Math.max(0, Math.round((Date.now() - new Date(study.started)) / 1000));
        const time = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
        since.textContent = t('progress_since', { time });
      };
      tick();
      clock = setInterval(tick, 1000);
    }
    const step = (name, i) => {
      const where = queued || i > at ? 'later' : i < at ? 'done' : 'now';
      return el('li', { class: where, 'aria-current': where === 'now' && 'step' },
        el('span', {}, t(`stage_${name}`)), el('span', { class: 'note' }, t(`stage_${where}`)));
    };
    return el('section', { class: 'card' },
      el('h2', {}, t(queued ? 'state_queued' : 'progress_title')),
      queued && el('p', {}, study.waiting_for ? t('queue_ahead', { n: study.waiting_for }) : t('queue_next')),
      el('ol', { class: 'stages' }, study.stages.map(step)),
      since,
      el('div', { class: 'actions' },
        el('p', { class: 'note' }, t('progress_leave')),
        el('button', { type: 'button', onclick: act('cancel') }, t('job_cancel'))));
  }

  function outcome() {
    const { result, error, state } = study;
    if (state === 'complete') {
      return el('div', { class: 'known' },
        el('p', {}, said(result.status_text), result.kind_note && ` ${said(result.kind_note)}`),
        result.warnings.length > 0 && el('details', {},
          el('summary', {}, t('know_first', { n: result.warnings.length })), sentences(result.warnings)),
        modelling());
    }
    const code = error?.kind;
    const words = result ? said(result.status_text)
      : state === 'cancelled' ? t('state_cancelled')
        : t(has(`job_${code}`) ? `job_${code}` : 'job_other');
    const reasons = result && sentences(result.reasons);
    return el('section', { class: 'card outcome' },
      el('h2', {}, t(`state_${state}`)),
      el('p', {}, words),
      reasons && el('h3', {}, t('why')), reasons,
      result?.next_step && el('h3', {}, t('next_step')),
      result?.next_step && el('p', {}, said(result.next_step)),
      draft(result),
      state === 'failed' && !has(`job_${code}`) && el('p', { class: 'note' }, t('job_detail', { detail: code })),
      error?.detail && el('p', { class: 'note' }, t('job_detail', { detail: error.detail })),
      ['failed', 'cancelled'].includes(state)
        && el('button', { type: 'button', class: 'main', onclick: act('again') }, t('job_again')),
      ['stopped', 'refused'].includes(state)
        && el('button', { type: 'button', onclick: lookPastStop }, t('after_stop')));
  }

  // -- the agent's work on the model (decision 30) -------------------------------------------------

  function modelling() {
    const { possible, on, scripts, audit, version: made } = study.modelling;
    if (!possible && !on && !made) return [];
    const tick = el('input', {
      type: 'checkbox', id: 'modelling', checked: on, disabled: !possible && !on,
      onchange: async () => {
        try { await post(`studies/${id}/modelling`, { on: tick.checked }); }
        catch (error) { if (error.code !== 'wrong_state') throw error; }
        chat?.restart();
        look();
      },
    });
    return [
      el('details', {
        open: unfolded.has('modelling'),
        ontoggle: (e) => { if (e.target.open) unfolded.add('modelling'); else if (e.target.isConnected) unfolded.delete('modelling'); },
      }, el('summary', {}, t(on ? 'modelling_is_on' : 'modelling_is_off')),
        el('div', { class: 'modelling' },
          el('label', { class: 'tick' }, tick, el('span', {}, t('modelling_switch'))),
          ['modelling_not_better', 'modelling_for', 'modelling_marked', 'modelling_sent'].map((key) => el('p', {}, t(key))),
          on && scripts === false && el('p', {}, t('modelling_no_scripts')),
          el('p', { class: 'note' }, t('modelling_new_chat')))),
      (audit || made) && el('div', { id: 'version' }, ...versionSays(on, audit, made)),
    ];
  }

  /** What there is beside the measured model, and what became of its audit. */
  function versionSays(on, audit, made) {
    const message = el('span', { class: 'problem', role: 'alert' });
    const again = el('button', {
      type: 'button',
      onclick: async () => {
        try { await post(`studies/${id}/audit`); look(); } catch (error) { report(message, error); }
      },
    }, t('audit_again'));
    const failed = audit?.state === 'failed';
    const reason = failed && has(`audit_${audit.reason}`) ? `audit_${audit.reason}` : 'audit_not_finished';
    return [
      // The viewer shows the whole note with the version itself.
      audit?.state === 'running'
        ? el('label', { class: 'checking' }, el('strong', {}, t('audit_running')), el('progress', {}))
        : made && el('p', {}, el('strong', {}, `${t('version')}: `), said(made.changed ? made.audit_text : made.note)),
      made?.changed && el('p', { class: 'note' }, t('version_pictures')),
      failed && el('p', {}, t(reason), ' ', on && made && again, message),
      on && audit?.state === 'done' && made?.audit === 'correction_wanted' && el('button', {
        type: 'button', onclick: () => { if (chatSide.hidden) toggleChat(); chat.ask(t('version_correct_ask')); },
      }, t('version_correct')),
    ].filter(Boolean);
  }

  /** Belongs with every fixed text about a result until its wording was reviewed. */
  const draft = (about) => about && study.draft_note && el('p', { class: 'note' }, said(study.draft_note));

  async function lookPastStop() {
    if (await confirmed(t('after_stop_ask'), t('after_stop_yes'))) await act('again', { after_stop: true })();
  }

  const act = (what, data) => async () => {
    try {
      await post(`studies/${id}/${what}`, data);
      if (what === 'again') { frame?.remove(); frame = null; orders = null; tab = null; closeChat(); }
    } catch (error) {
      if (error.code !== 'wrong_state') throw error;
    }
    look();
  };

  async function deleteStudy() {
    if (!await confirmed(t('study_delete_ask'), t('yes_delete'))) return;
    try {
      await remove(`studies/${id}`);
      location.hash = '#/';
    } catch (error) {
      const message = el('p', { class: 'problem', role: 'alert' });
      report(message, error);
      status.prepend(message);
    }
  }

  // -- pictures and files --------------------------------------------------------------------------

  function picturesPanel() {
    const { state, reason } = study.pictures ?? {};
    const about = state === 'running' ? 'pictures_running' : reason && `pictures_${reason}`;
    const ready = (orders ?? []).map((order) => el('section', { class: 'order' },
      el('h2', {}, t(`drawing_${order.drawing}`)),
      order.drawing_text && el('p', {}, said(order.drawing_text)),
      order.status === 'queued' ? el('p', { class: 'note' }, t('picture_waiting'))
        : order.status !== 'rendered' && el('p', {}, said(order.status_text), order.reason && ` ${said(order.reason.text)}`),
      sentences(order.warnings),
      named(order, 'picture_hidden', order.hidden), named(order, 'picture_no_marks', order.marks_not_drawn),
      el('div', { class: 'gallery' }, order.pictures.filter((p) => p.file).map((p) => {
        const address = `api/studies/${id}/pictures/${order.job_id}/${p.file}`;
        return el('figure', {},
          p.file.endsWith('.mp4')
            ? el('video', { src: address, controls: true, preload: 'metadata', 'aria-label': said(p.camera) })
            : el('a', { href: address, target: '_blank' }, el('img', { src: address, alt: said(p.camera), loading: 'lazy' })),
          el('figcaption', {}, said(p.camera), ' ', el('a', { href: `${address}?save=1` }, t('picture_save'))));
      }))));
    return [
      about && has(about) && el('p', {}, t(about)),
      study.modelling.version?.changed && el('p', {}, t('version_pictures')),
      ...ready,
      draft(ready.length),
      !ready.length && !about && el('p', { class: 'note' }, t('pictures_none')),
    ].filter(Boolean);
  }

  /** Structures that a picture leaves out or draws without a mark, with what the report says. */
  function named(order, key, structures) {
    if (!structures?.length) return null;
    const name = `${order.job_id}/${key}`;
    return el('details', {
      open: unfolded.has(name),
      ontoggle: (e) => { if (e.target.open) unfolded.add(name); else if (e.target.isConnected) unfolded.delete(name); },
    }, el('summary', {}, t(key, { n: structures.length })),
      el('ul', {}, structures.map((s) => el('li', {}, el('strong', {}, s.name ? said(s.name) : s.id),
        s.state && ` · ${said(s.state.text)}`,
        s.reasons.map((r) => ` · ${said(r.text)}`)))));
  }

  function filesPanel() {
    return [
      el('p', {}, t('files_help')),
      el('ul', { class: 'files' }, Object.entries(study.downloads).map(([name, bytes]) => el('li', {},
        el('span', {}, t(`file_${name}`), bytes > 0 && el('span', { class: 'note' }, ` ${size(bytes)}`)),
        el('a', { class: 'button', href: `api/studies/${id}/download/${name}` }, t('save_file'))))),
      el('details', {}, el('summary', {}, t('record')),
        el('table', {}, el('tbody', {}, Object.entries(study.seconds ?? {}).map(([name, s]) => el('tr', {},
          el('th', { scope: 'row' }, name), el('td', {}, String(s))))))),
    ];
  }

  // -- the chat ----------------------------------------------------------------------------------------

  function toggleChat() {
    chatSide.hidden = !chatSide.hidden;
    node.classList.toggle('with-chat', !chatSide.hidden);
    if (!chatSide.hidden && !chat) {
      chat = chatPanel(chatSide, id, {
        onOrder: () => { orders ??= []; look(); }, onHandIn: look, onClose: toggleChat,
        mayScript: () => study.modelling.scripts !== false,
      });
    }
    draw();
    if (chatSide.hidden) document.getElementById('ask')?.focus(); else chat.focus();
  }

  function closeChat() {
    chat?.close();
    chat = null;
    chatSide.hidden = true;
    node.classList.remove('with-chat');
  }

  look();
  return {
    node,
    redraw: () => { if (study) draw(); chat?.redraw(); },
    close: () => { closed = true; clearTimeout(timer); clearInterval(clock); chat?.close(); },
  };
}
