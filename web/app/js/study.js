// One run of a study: its job while it runs, then its result with the viewer, the report, the
// pictures, the files and the chat. Another run is another page, so nothing of one can be taken for
// the other.

import { tagList } from './tags.js';
import { el, icon } from '../../js/dom.js';
import { get, post, remove } from './api.js';
import { chatPanel } from './chat.js';
import { editStudy } from './edit.js';
import { audience, professional } from './mode.js';
import { pictureForm } from './ordering.js';
import { announce, confirmed, report, sentences } from './parts.js';
import { getPatients } from './patients.js';
import { recipeName, sceneButton } from './recipes.js';
import { representationPicker } from './representations.js';
import { reportPanel } from './report.js';
import { addressOf, isBusy, processAgain, runName, runSelect, runState, runsPanel } from './runs.js';
import { has, noticeFull, said, size, t, when } from './strings.js';
import { describe, stateWords, titleOf, withoutModel } from './studies.js';

const LOOK_EVERY_MS = 1500;
const ACTIVE = ['queued', 'running', 'uploading'];
/** The tab that was open, for a person who goes from one run of an exam to another. */
let left = { id: null, tab: null };

/** Without a run: the one that is shown, and the page stays with it when a newer one is ready.
 * version: a version of an agent's in the viewer, other than the newest. handedIn: as it was before
 * the second agent took parts away. */
export function studyPage(id, run = null, version = null, handedIn = false, forceModel = false) {
  const title = el('div', {});
  const models = el('div', { class: 'models' });
  const actions = el('div', { class: 'actions' });
  const status = el('div', { class: 'status' });
  const tabs = el('div', { class: 'tabs', role: 'tablist' });
  // The viewer stays where it is: a frame that moves in the page loads everything again.
  const viewer = el('div', { class: 'panel viewer', role: 'tabpanel', id: 'panel-model', hidden: true });
  const panel = el('div', { class: 'panel', role: 'tabpanel', id: 'panel', hidden: true });
  const chatSide = el('aside', { class: 'chat', hidden: true });
  const node = el('div', { class: 'study' },
    el('div', { class: 'study-head' }, title, models, tabs, actions), status,
    el('div', { class: 'result' }, viewer, panel, chatSide));
  let study = null;
  let tab = version || forceModel ? 'model' : left.id === id ? left.tab : null;
  let frame = null;
  let chat = null;
  let orders = null;
  let canDraw = false; // whether the server has a program that makes pictures
  let form = null; // to order a picture of this run
  let timer = null;
  let clock = null;
  let closed = false;
  let lead = null; // the explanation for a patient: {summary, label}, each {en, es}
  let patients = []; // of a professional, to say whose exam this is
  let withNumbers = professional(); // for them the measured numbers come first
  let newest = null; // the agent's version that the viewer knows
  let arrives = false; // a newer run was under way while this page was open
  let announced = null; // the state of the newest run when it was last looked at
  const path = () => (run ? `studies/${id}/runs/${run}` : `studies/${id}`);
  const view = () => `view/${id}/${run}${version ? `.${version}${handedIn ? 'h' : ''}` : ''}/`;
  const unfolded = new Set(); // stays open when the next picture arrives
  const menus = new AbortController();
  function dismiss(except, restore = false) {
    for (const menu of node.querySelectorAll('.study-menu[open]')) {
      if (menu.contains(except)) continue;
      menu.open = false;
      unfolded.delete(menu.id);
      if (restore) menu.querySelector('summary').focus();
    }
  }
  for (const event of ['pointerdown', 'focusin']) {
    document.addEventListener(event, (e) => dismiss(e.target), { signal: menus.signal });
  }
  window.addEventListener('blur', () => {
    requestAnimationFrame(() => { if (frame && document.activeElement === frame) dismiss(null); });
  }, { signal: menus.signal });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !document.querySelector('dialog[open]')) dismiss(null, true);
  }, { signal: menus.signal });

  async function look() {
    clearTimeout(timer);
    let again = LOOK_EVERY_MS;
    try {
      const before = study && JSON.stringify(study);
      const last = study?.state;
      study = await get(path());
      if (closed) return;
      run = study.run;
      const other = study.runs[0];
      if (announced && other.run !== run && announced !== other.state) announce(`${runName(other.run)}: ${runState(other)}`);
      announced = other.state;
      arrives ||= other.run > run && isBusy(other);
      if (before !== JSON.stringify(study)) { draw(); explain(); }
      if (last && last !== study.state) announce(t(`state_${study.state}`));
      const now = study.modelling.version?.id ?? null;
      if (last && now !== newest) {
        frame?.contentWindow?.dispatchEvent(new Event('agent-version'));
        if (now) announce(said(study.modelling.version.audit_text));
      }
      newest = now;
      if (study.modelling.audit?.state !== 'running') chat?.auditEnded();
      if (tab === 'pictures' || orders) await lookAtPictures();
      const waiting = study.pictures?.state === 'running' || study.modelling.audit?.state === 'running' || orders?.some((o) => o.status === 'queued');
      if (!study.runs.some(isBusy) && !waiting) again = null;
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
    const { orders: now, can_draw: can, around_the_spine: around } = await get(`${path()}/pictures`);
    form ??= pictureForm(path(), { onOrdered: look });
    if (can) await form.load({ around });
    if (closed) return;
    const changed = JSON.stringify(now) !== JSON.stringify(orders) || can !== canDraw;
    canDraw = can;
    orders = now;
    if (changed && tab === 'pictures') drawPanel();
  }

  // The embedded viewer also lets a person switch between measured and AI layers.
  function syncPicker() {
    const displayed = frame?.contentDocument?.body?.dataset.displayVersion;
    if (displayed) models.querySelector('select')?.dispatchEvent(new CustomEvent('display-version', { detail: displayed }));
  }

  function current() {
    const doc = frame?.contentDocument;
    const inferred = doc?.querySelector('input[value=inferred]')?.closest('label');
    const layer = !version ? 'measured' : inferred && !inferred.hidden ? 'inferred' : 'agent';
    doc?.querySelector(`input[name=version][value=${layer}]`)?.click();
  }

  function draw() {
    clearInterval(clock);
    // Once there is a model it is what the page shows, and the pictures still to come are a line.
    const open = study.state === 'running' && study.viewer && study.result.has_3d_model;
    const running = ACTIVE.slice(0, 2).includes(study.state) && !open;
    const hasReport = hasRun();
    const pictures = hasReport && study.result?.has_3d_model && 'pictures';
    const files = Object.keys(study.downloads ?? {}).length > 0;
    const ended = !ACTIVE.includes(study.state) || study.runs.length > 1;
    // The first one is what opens. For a person with their own exam the report and the files are
    // together in one place, a step away; a professional starts with the report.
    const available = (professional()
      ? [hasReport && 'report', study.viewer && 'model', ended && 'runs', pictures, files && 'files']
      : [study.viewer && 'model', pictures, ended && 'details']).filter(Boolean);
    if (available.length && !available.includes(tab)) tab = available[0];
    if (!available.length) tab = null;
    left = { id, tab };
    const studio = tab === 'model' && study.result?.has_3d_model && study.state === 'complete';
    node.classList.toggle('studio', Boolean(studio));
    const heading = el('h1', {}, el('span', {}, titleOf(study)));
    const state = el('span', { class: `state ${withoutModel(study) ? 'stopped' : study.state}` }, stateWords({ ...study, stage: null }));
    const metadata = [
      el('p', { class: 'note' }, [describe(study), study.runs.length === 1 && recipeName(study.recipe), !study.about?.date && t('added', { when: when(study.created) })].filter(Boolean).join(' · ')),
      tagList(study), runSelect(study),
    ].filter(Boolean);
    const manage = [
      el('button', { type: 'button', class: 'quiet', id: 'edit', onclick: edit }, t(study.name ? 'edit_title' : 'name_it')),
      el('a', { class: 'button quiet', id: 'history', href: `#/history/${id}` }, t('history')),
    ];
    models.hidden = !studio;
    if (studio) {
      models.replaceChildren(representationPicker(study, { version, handedIn, again: processItAgain, current }));
      syncPicker();
      title.replaceChildren(studyMenu('exam', [heading],
        el('strong', {}, titleOf(study)), state, ...metadata, ownNote(), el('div', { class: 'actions' }, back(), ...manage)));
    } else {
      heading.append(' ', state);
      title.replaceChildren(el('p', { class: 'note' }, back()), heading, ...metadata);
    }
    actions.replaceChildren(...[
      ...(studio ? [reviewMenu()] : manage),
      // With the files if there are any, so that the head stays short.
      sceneButton(study),
      !files && !study.runs.some(isBusy) && deleteButton(),
      hasReport && chatSide.hidden
        && el('button', { type: 'button', class: 'main', id: 'ask', onclick: toggleChat }, t('ask')),
    ].filter(Boolean));
    status.replaceChildren(...[!studio && ownNote(), otherRuns(), !studio && (running ? job() : outcome())].flat().filter(Boolean));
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

  function studyMenu(id, label, ...content) {
    const menu = unfolding(id, label, el('div', { class: 'study-popover' }, ...content));
    menu.className = 'study-menu';
    menu.id = id;
    menu.querySelector('summary').id = id + '-toggle';
    return menu;
  }

  function reviewMenu() {
    const { audit, version: made } = study.modelling;
    const count = study.result.warnings.length;
    const label = audit?.state === 'failed' ? 'review_incomplete'
      : audit?.state === 'running' ? 'review_running'
      : made && !version && made.audit === 'correction_wanted' ? 'review_changes' : 'model_review';
    return studyMenu('review', [
      icon('state-check-with-care'), el('span', {}, t(label)),
      count > 0 && el('span', { class: 'warning-count', title: t('know_first', { n: count }) }, String(count)),
    ], outcome());
  }

  /** The way back: to the list, or to the patient whose exam it is. */
  function back() {
    const patient = professional() && patients.find((p) => p.id === study.patient);
    if (patient) return el('a', { href: `#/patient/${patient.id}` }, `${t('patient')}: ${patient.label}`);
    return el('a', { href: '#/' }, t(professional() ? 'back_patients' : 'back_mine'));
  }

  function ownNote() {
    if (!study.note) return null;
    const [first, ...more] = study.note.split('\n');
    // One line, so that the model keeps its height. The rest is a click away.
    if (!more.length && first.length <= 90) return el('p', { class: 'own' }, `${t('note')}: ${first}`);
    return el('div', { class: 'own' }, unfolding('note', `${t('note')}: ${first.slice(0, 80).trimEnd()} …`, el('p', {}, study.note)));
  }

  /** What there is to say of another run while this one is on the page. */
  function otherRuns() {
    const [last] = study.runs;
    const link = (key, to) => el('a', { href: to }, t(key, { run: runName(last.run) }));
    const own = study.modelling.version;
    return [
      last.run > run && arrives && el('p', { class: 'whose', id: 'other-run' },
        `${runName(last.run)}: ${runState(last)}${last.stage ? ` (${t(`stage_${last.stage}`)})` : ''}. `,
        link('run_open', addressOf(id, last.run))),
      last.run === run && isBusy(last) && study.runs.length > 1 && el('p', { class: 'whose' }, t('runs_before_stay')),
      version && own && el('p', { class: 'whose', id: 'other-version' }, t(handedIn ? 'version_handed_in' : 'version_in_viewer', { n: version }), ' ',
        el('a', { href: addressOf(id, run) }, t('version_newest'))),
    ];
  }

  const deleteButton = () => el('button', { type: 'button', class: 'quiet', onclick: deleteStudy }, t('study_delete'));

  /** The explanation in plain words, as the viewer has it. Beside the model on a wide screen it is
   * the viewer that shows it; on a phone it would lie below the model, so it stands here first. */
  async function explain() {
    if (professional() || lead || !study.viewer || !study.result?.has_3d_model) return;
    try {
      const answer = await fetch(`${view()}study/explanation-patient.json`);
      if (!answer.ok) return;
      const text = await answer.json();
      lead = { summary: text.segments.find((s) => s.section === 'summary')?.text, label: text.ai_label };
    } catch { return; } // the viewer says it too
    if (!closed) draw();
  }

  async function edit() {
    if (!await editStudy(study)) return;
    if (professional()) await lookAtPatients();
    await look();
    document.getElementById('edit')?.focus();
  }

  async function lookAtPatients() {
    try { patients = await getPatients(); } catch { return; } // the way back is then the list
    if (study && !closed) draw();
  }

  /** Something to open that stays open when the page is drawn again. */
  const unfolding = (name, summary, ...content) => el('details', {
    open: unfolded.has(name),
    ontoggle: (e) => { if (e.target.open) unfolded.add(name); else if (e.target.isConnected) unfolded.delete(name); },
  }, el('summary', {}, summary), ...content);

  /** A report exists for a finished and for a stopped run, and not for a refused one. */
  const hasRun = () => ['complete', 'stopped'].includes(study.result?.status);

  function drawPanel() {
    viewer.hidden = tab !== 'model';
    panel.hidden = !tab || tab === 'model';
    const read = localStorage.getItem('app.notice') === 'read';
    if (tab === 'model' && !read) viewer.replaceChildren(firstNotice());
    if (tab === 'model' && read && !frame) {
      viewer.replaceChildren();
      frame = el('iframe', { src: `${view()}?audience=${audience()}&workspace=1` });
      frame.addEventListener('display-version', syncPicker);
      viewer.append(frame);
    }
    if (frame) frame.title = t('viewer_frame');
    if (panel.hidden) return;
    panel.setAttribute('aria-labelledby', `tab-${tab}`);
    if (tab === 'report') theReport(panel);
    else if (tab === 'details') {
      const box = el('div', { class: 'panel' });
      const runs = el('div', { class: 'panel runs' });
      runs.append(...(panel.querySelector('.runs')?.childNodes ?? []));
      const files = Object.keys(study.downloads ?? {}).length ? [el('h2', {}, t('tab_files')), ...filesPanel()] : [];
      // What is there is kept until the new one is ready, so that the page does not jump.
      box.append(...(panel.querySelector('.panel:not(.runs)')?.childNodes ?? []));
      panel.replaceChildren(...(hasRun() ? [box] : []), runs, el('section', {}, ...files));
      if (hasRun()) theReport(box);
      theRuns(runs);
    } else if (tab === 'runs') {
      if (!panel.querySelector(':scope > .runs')) panel.replaceChildren(el('div', { class: 'panel runs' }));
      theRuns(panel.firstChild);
    } else if (tab === 'pictures') {
      // The form stays where it is, so that a list in it stays open while pictures arrive.
      const order = canDraw && form.node(study.modelling.version?.changed);
      if (!order || panel.firstChild !== order) panel.replaceChildren(...(order ? [order] : []));
      while (panel.lastChild && panel.lastChild !== order) panel.lastChild.remove();
      panel.append(...picturesPanel());
      if (orders === null) { orders = []; lookAtPictures().catch(() => {}); }
    } else panel.replaceChildren(...filesPanel());
  }

  /** Once on a device, before the first model: it takes the model's place, and the model is
   * loaded after it. */
  const firstNotice = () => el('section', { class: 'card first-notice' },
    el('h2', {}, t('notice_title')), el('p', {}, noticeFull()),
    el('button', {
      type: 'button', class: 'main',
      onclick: () => { localStorage.setItem('app.notice', 'read'); drawPanel(); },
    }, t('notice_close')));

  function theReport(box) {
    const at = tab;
    reportPanel(box, `${id}/runs/${run}`, {
      withNumbers, numbersFirst: professional(),
      onNumbers: (wanted) => { withNumbers = wanted; drawPanel(); },
      wanted: () => tab === at && !closed && (box === panel || box.isConnected),
    });
  }

  function theRuns(box) {
    runsPanel(box, study, {
      at: { run, version, handedIn }, again: study.state === 'complete' ? processItAgain : null,
      wanted: () => ['runs', 'details'].includes(tab) && !closed && box.isConnected,
      onChange: (now, gone) => {
        // The address may name the run that is gone.
        if (gone === run) location.replace(addressOf(id, now.run)); else look();
      },
    });
  }

  /** From here on the page is about the new run; the one that was on it stays as it is. */
  async function processItAgain() {
    const message = el('p', { class: 'problem', role: 'alert' });
    const made = await processAgain(study, message);
    if (made) location.hash = addressOf(id, made); else if (message.textContent) status.prepend(message);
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

  const stillDrawing = () => el('p', { class: 'drawing' }, t('pictures_running'), ' ',
    el('button', { type: 'button', class: 'quiet', onclick: act('cancel') }, t('job_cancel')),
    study.result.kind_note && ` ${said(study.result.kind_note)}`);

  /** Nothing in the study that this version can model: said plainly, so that nobody waits for it. */
  const hasStructures = () => study.result.counts.length > 1; // the first one counts them all
  const nothingFound = () => el('section', { class: 'card outcome', id: 'nothing' },
    el('h2', {}, t(hasStructures() ? 'nothing_shown_title' : 'nothing_title')),
    el('p', {}, hasStructures() ? said(study.result.status_text) : t('nothing_text')),
    !hasStructures() && el('p', {}, t('nothing_not_a_finding')),
    study.viewer && el('p', {}, t('nothing_images')),
    study.result.kind_note && el('p', { class: 'note' }, said(study.result.kind_note)),
    study.result.warnings.length > 0 && el('details', {},
      el('summary', {}, t('know_first', { n: study.result.warnings.length })), sentences(study.result.warnings)),
    draft(study.result));

  function outcome() {
    const { result, error, state } = study;
    if (withoutModel(study)) return nothingFound();
    if (state === 'complete' || state === 'running') {
      return el('div', { class: 'known' },
        lead?.summary && tab !== 'details' && el('div', { class: 'lead' }, el('p', {}, said(lead.summary)),
          el('p', { class: 'note' }, said(lead.label ?? study.draft_note))),
        state === 'running' ? stillDrawing()
          : el('p', { class: lead?.summary && 'after-lead' }, said(result.status_text), result.kind_note && ` ${said(result.kind_note)}`),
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
      study.about?.kinds?.join() === 'XR' && el('p', { class: 'note' }, t('scene_xr')),
      reasons && el('h3', {}, t('why')), reasons,
      result?.next_step && el('h3', {}, t('next_step')),
      result?.next_step && el('p', {}, said(result.next_step)),
      draft(result),
      state === 'failed' && !has(`job_${code}`) && el('p', { class: 'note' }, t('job_detail', { detail: code })),
      error?.detail && el('p', { class: 'note' }, t('job_detail', { detail: error.detail })),
      ['failed', 'cancelled'].includes(state)
        && el('button', { type: 'button', class: 'main', onclick: processItAgain }, t('job_again')),
      ['stopped', 'refused'].includes(state)
        && el('button', { type: 'button', onclick: processItAgain }, t('after_stop')));
  }

  // -- the agent's work on the model (decision 30) -------------------------------------------------

  function modelling() {
    const { possible, on, scripts, audit, version: made } = study.modelling;
    if (!possible && !on && !made) return [];
    const tick = el('input', {
      type: 'checkbox', id: 'modelling', checked: on, disabled: !possible && !on,
      onchange: async () => {
        try { await post(`${path()}/modelling`, { on: tick.checked }); }
        catch (error) { if (error.code !== 'wrong_state') throw error; }
        chat?.restart();
        look();
      },
    });
    return [
      unfolding('modelling', t(on ? 'modelling_is_on' : 'modelling_is_off'),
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
        try { await post(`${path()}/audit`); look(); } catch (error) { report(message, error); }
      },
    }, t('audit_again'));
    const failed = audit?.state === 'failed';
    const reason = failed && has(`audit_${audit.reason}`) ? `audit_${audit.reason}` : 'audit_not_finished';
    return [
      // The viewer shows the whole note with the version itself.
      audit?.state === 'running'
        ? el('label', { class: 'checking' }, el('strong', {}, t('audit_running')), el('progress', {}))
        // About the newest one, so not where the viewer has another.
        : made && !version && el('p', {}, el('strong', {}, `${t('version')}: `), said(made.changed ? made.audit_text : made.note)),
      made?.changed && el('p', { class: 'note' }, t('version_pictures')),
      failed && el('p', {}, t(reason), ' ', on && made && again, message),
      on && audit?.state === 'done' && made?.audit === 'correction_wanted' && el('button', {
        type: 'button', onclick: () => { if (chatSide.hidden) toggleChat(); chat.ask(t('version_correct_ask')); },
      }, t('version_correct')),
    ].filter(Boolean);
  }

  /** Belongs with every fixed text about a result until its wording was reviewed. */
  const draft = (about) => about && study.draft_note && el('p', { class: 'note' }, said(study.draft_note));

  const act = (what) => async () => {
    try {
      await post(`${path()}/${what}`);
    } catch (error) {
      if (error.code !== 'wrong_state') throw error;
    }
    look();
  };

  async function deleteStudy() {
    const ask = [t(study.runs.length > 1 ? 'study_delete_all_ask' : 'study_delete_ask', { n: study.runs.length }),
      study.remarks > 0 && t('study_delete_remarks', { n: study.remarks })].filter(Boolean).join(' ');
    if (!await confirmed(ask, t('yes_delete'))) return;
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
    // The newest is next to the form with which it was ordered.
    const ready = [...(orders ?? [])].reverse().map((order) => el('section', { class: 'order' },
      el('h2', {}, t(order.look ? `look_${order.look}` : `drawing_${order.drawing}`)),
      order.drawing_text && el('p', {}, said(order.drawing_text)),
      order.status === 'queued' ? el('p', { class: 'note' }, t('picture_waiting'))
        : order.status !== 'rendered' && el('p', {}, said(order.status_text), order.reason && ` ${said(order.reason.text)}`),
      sentences(order.warnings),
      named(order, 'picture_hidden', order.hidden), named(order, 'picture_no_marks', order.marks_not_drawn),
      el('div', { class: 'gallery' }, order.pictures.filter((p) => p.file).map((p) => {
        const address = `api/${path()}/pictures/${order.job_id}/${p.file}`;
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
    return unfolding(`${order.job_id}/${key}`, t(key, { n: structures.length }),
      el('ul', {}, structures.map((s) => el('li', {}, el('strong', {}, s.name ? said(s.name) : s.id),
        s.state && ` · ${said(s.state.text)}`,
        s.reasons.map((r) => ` · ${said(r.text)}`)))));
  }

  function filesPanel() {
    return [
      el('p', {}, t('files_help')),
      el('ul', { class: 'files' }, Object.entries(study.downloads).map(([name, bytes]) => el('li', {},
        el('span', {}, t(`file_${name}`), bytes > 0 && el('span', { class: 'note' }, ` ${size(bytes)}`)),
        el('a', { class: 'button', href: `api/${path()}/download/${name}` }, t('save_file'))))),
      el('details', {}, el('summary', {}, t('record')),
        el('table', {}, el('tbody', {}, Object.entries(study.seconds ?? {}).map(([name, s]) => el('tr', {},
          el('th', { scope: 'row' }, name), el('td', {}, String(s))))))),
      el('p', {}, deleteButton()),
    ];
  }

  // -- the chat ----------------------------------------------------------------------------------------

  function toggleChat() {
    chatSide.hidden = !chatSide.hidden;
    node.classList.toggle('with-chat', !chatSide.hidden);
    if (!chatSide.hidden && !chat) {
      chat = chatPanel(chatSide, path(), {
        onOrder: () => { orders ??= []; look(); }, onHandIn: look, onClose: toggleChat,
        instructions: () => study.modelling.on ? study.recipe?.recipe?.instructions : null,
        mayScript: () => study.modelling.scripts !== false,
        auditing: () => study.modelling.audit?.state === 'running',
      });
    }
    draw();
    if (chatSide.hidden) document.getElementById('ask')?.focus(); else chat.focus();
  }

  look();
  if (professional()) lookAtPatients();
  return {
    node,
    redraw: () => { if (study) draw(); chat?.redraw(); },
    close: () => { closed = true; menus.abort(); clearTimeout(timer); clearInterval(clock); chat?.close(); },
  };
}
