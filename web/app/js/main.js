// The frame of the application: who is logged in, which page is open, language, theme, notice.

import { byId, el, icon } from '../../js/dom.js';
import { get, post, setToken, whenLoggedOut } from './api.js';
import { comparePage } from './compare.js';
import { demoPage, scenePage } from './demo.js';
import { historyPage } from './history.js';
import { homePage, patientPage } from './home.js';
import { loginPage } from './login.js';
import { currentMode, professional, setMode } from './mode.js';
import { settingsPage } from './settings.js';
import { announce } from './parts.js';
import { noticeFull, said, setLanguage, languageName, t } from './strings.js';
import { studyPage } from './study.js';
import { addPage } from './upload.js';
import { welcomePage } from './welcome.js';

const kept = (name, allowed) => {
  const value = localStorage.getItem(`viewer.${name}`); // shared with the viewer in its frame
  return allowed.includes(value) ? value : null;
};

const ID = /^[0-9a-f]{16}$/;
/** A run, or a run and one of its AI versions: 2 or 2.1. 2.1h is that version as it was handed in. */
const PICK = /^(\d{1,6})(?:\.(\d{1,6})(h)?)?$/;

let session = null;
let page = null; // what is on the screen: {close?, node}

async function start() {
  setLanguage(kept('language', ['en', 'es']) ?? (navigator.language.startsWith('es') ? 'es' : 'en'));
  const theme = kept('theme', ['light', 'dark']);
  if (theme) document.documentElement.dataset.theme = theme;
  whenLoggedOut(refresh);
  window.addEventListener('hashchange', () => show());
  // The link must not change the address, which says which page is open.
  byId('skip').addEventListener('click', (e) => { e.preventDefault(); byId('main').focus(); });
  await refresh();
}

/** Asks the server who we are, then draws the page. */
async function refresh() {
  try {
    session = await get('session');
  } catch {
    frame();
    byId('main').replaceChildren(el('p', { class: 'problem', role: 'alert' }, t('no_connection')));
    return;
  }
  setToken(session.csrf);
  setMode(session.mode);
  show();
}

function show(draft) {
  page?.close?.();
  page = null;
  frame();
  const main = byId('main');
  main.className = '';
  main.scrollTop = 0;
  if (session.state !== 'open') {
    page = loginPage(session.state, refresh);
  } else if (!currentMode()) {
    page = welcomePage(show);
  } else {
    const [name, id, one, two, more] = location.hash.replace(/^#\/?/, '').split('/');
    if (name === 'settings') page = settingsPage({ onMode: () => { show(); announce(t('saved')); } });
    else if (name === 'demo') page = demoPage();
    else if (name === 'study' && ID.test(id)) {
      const [, run, version, handedIn] = PICK.exec(one) ?? [];
      page = run && !version && two === 'scene' && /^[a-z0-9-]{1,48}$/.test(more ?? '')
        ? scenePage(id, Number(run), more)
        : studyPage(id, run && Number(run), version && Number(version), Boolean(handedIn), two === 'model');
    } else if (name === 'compare' && ID.test(id)) page = comparePage(id, [one, two].map((p) => (PICK.test(p) ? p : null)), more === 'beside');
    else if (name === 'history' && ID.test(id)) page = historyPage(id);
    else if (name === 'add') page = addPage(ID.test(id) ? id : null, draft);
    else if (name === 'patient' && professional() && (id === 'none' || ID.test(id))) page = patientPage(id);
    else page = homePage(draft);
  }
  main.replaceChildren(page.node);
}

function frame() {
  document.documentElement.lang = languageName();
  byId('skip').textContent = t('skip');
  const open = session?.state === 'open';
  const here = location.hash.startsWith('#/settings') ? 'settings' : 'studies';
  const link = (name, address, words) =>
    el('a', { href: address, 'aria-current': name === here && 'page' }, icon(name === 'settings' ? 'settings' : professional() ? 'people' : 'layers'), t(words));
  byId('top').replaceChildren(...[
    el('p', { class: 'brand' }, icon('layers'), t('product')),
    open && currentMode() && el('nav', { 'aria-label': t('nav') },
      link('studies', '#/', professional() ? 'patients' : 'my_exams'), link('settings', '#/settings', 'settings')),
    el('div', { class: 'switches' },
      el('fieldset', { class: 'segmented' },
        el('legend', { class: 'hidden' }, t('language')),
        [['en', 'English'], ['es', 'Español']].map(([value, name]) => el('label', { lang: value },
          el('input', {
            type: 'radio', name: 'language', 'aria-label': name, value, checked: value === languageName(),
            onchange: () => changeLanguage(value),
          }), el('span', { 'data-short': value.toUpperCase() }, name)))),
      el('button', { type: 'button', class: 'quiet theme', title: t('theme'), 'aria-label': t('theme'), onclick: changeTheme }, icon('theme')),
      open && el('button', { type: 'button', class: 'quiet exit', title: t('log_out'), 'aria-label': t('log_out'), onclick: logOut }, icon('logout'))),
  ].filter(Boolean));
  byId('notice').replaceChildren(
    el('strong', {}, t('notice_short')), ' ', el('span', {}, said(session?.notice), ' '),
    el('button', { type: 'button', class: 'link', onclick: readNotice }, t('notice_open')),
  );
}

function changeLanguage(value) {
  if (page?.busy?.()) {
    frame();
    announce(t('upload_keep_open'));
    return;
  }
  const draft = page?.draft?.();
  localStorage.setItem('viewer.language', value);
  setLanguage(value);
  if (page?.redraw) { frame(); page.redraw(); } else show(draft);
  document.querySelector(`input[name='language'][value='${value}']`)?.focus();
}

function changeTheme() {
  const root = document.documentElement;
  const dark = root.dataset.theme
    ? root.dataset.theme === 'dark'
    : matchMedia('(prefers-color-scheme: dark)').matches;
  root.dataset.theme = dark ? 'light' : 'dark';
  localStorage.setItem('viewer.theme', root.dataset.theme);
}

async function logOut() {
  try { await post('logout'); } catch { /* the session is gone either way */ }
  refresh();
}

/** The full notice, whenever somebody asks for it. Before the first model on a device the study
 * page shows it in the place of the model. */
function readNotice() {
  const dialog = byId('dialog');
  if (dialog.open) return;
  dialog.replaceChildren(
    el('h2', { id: 'dialog-title' }, t('notice_title')),
    el('p', {}, noticeFull()),
    el('form', { method: 'dialog' }, el('button', { class: 'main' }, t('notice_close'))),
  );
  dialog.setAttribute('aria-labelledby', 'dialog-title');
  dialog.onclose = null;
  dialog.showModal();
}

start();
