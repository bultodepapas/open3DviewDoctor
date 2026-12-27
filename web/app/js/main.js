// The frame of the application: who is logged in, which page is open, language, theme, notice.

import { byId, el } from '../../js/dom.js';
import { get, post, setToken, whenLoggedOut } from './api.js';
import { homePage } from './home.js';
import { loginPage } from './login.js';
import { settingsPage } from './settings.js';
import { noticeFull, said, setLanguage, languageName, t } from './strings.js';
import { studyPage } from './study.js';

const kept = (name, allowed) => {
  const value = localStorage.getItem(`viewer.${name}`); // shared with the viewer in its frame
  return allowed.includes(value) ? value : null;
};

let session = null;
let page = null; // what is on the screen: {close?, node}

async function start() {
  setLanguage(kept('language', ['en', 'es']) ?? (navigator.language.startsWith('es') ? 'es' : 'en'));
  const theme = kept('theme', ['light', 'dark']);
  if (theme) document.documentElement.dataset.theme = theme;
  whenLoggedOut(refresh);
  window.addEventListener('hashchange', show);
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
  show();
}

function show() {
  page?.close?.();
  page = null;
  frame();
  const main = byId('main');
  main.className = '';
  if (session.state !== 'open') {
    page = loginPage(session.state, refresh);
  } else {
    const [name, id] = location.hash.replace(/^#\/?/, '').split('/');
    if (name === 'settings') page = settingsPage({ onSession: refresh });
    else if (name === 'study' && /^[0-9a-f]{16}$/.test(id)) page = studyPage(id, { readNotice });
    else page = homePage();
  }
  main.replaceChildren(page.node);
}

function frame() {
  document.documentElement.lang = languageName();
  byId('skip').textContent = t('skip');
  const open = session?.state === 'open';
  const here = location.hash.startsWith('#/settings') ? 'settings' : 'studies';
  const link = (name, address) =>
    el('a', { href: address, 'aria-current': name === here && 'page' }, t(name));
  byId('top').replaceChildren(...[
    el('p', { class: 'brand' }, t('product')),
    open && el('nav', { 'aria-label': t('nav') }, link('studies', '#/'), link('settings', '#/settings')),
    el('div', { class: 'switches' },
      el('fieldset', { class: 'segmented' },
        el('legend', { class: 'hidden' }, t('language')),
        [['en', 'English'], ['es', 'Español']].map(([value, name]) => el('label', { lang: value },
          el('input', {
            type: 'radio', name: 'language', value, checked: value === languageName(),
            onchange: () => changeLanguage(value),
          }), el('span', {}, name)))),
      el('button', { type: 'button', class: 'quiet theme', onclick: changeTheme }, t('theme')),
      open && el('button', { type: 'button', class: 'quiet', onclick: logOut }, t('log_out'))),
  ].filter(Boolean));
  byId('notice').replaceChildren(
    el('strong', {}, t('notice_short')), ' ', el('span', {}, said(session?.notice), ' '),
    el('button', { type: 'button', class: 'link', onclick: () => readNotice(true) }, t('notice_open')),
  );
}

function changeLanguage(value) {
  localStorage.setItem('viewer.language', value);
  setLanguage(value);
  if (page?.redraw) { frame(); page.redraw(); } else show();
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

/** The full notice: before the first model on this device, and whenever somebody asks for it. */
function readNotice(asked = false) {
  if (!asked && localStorage.getItem('app.notice') === 'read') return;
  const dialog = byId('dialog');
  if (dialog.open) return;
  dialog.replaceChildren(
    el('h2', { id: 'dialog-title' }, t('notice_title')),
    el('p', {}, noticeFull()),
    el('form', { method: 'dialog' }, el('button', { class: 'main' }, t('notice_close'))),
  );
  dialog.setAttribute('aria-labelledby', 'dialog-title');
  dialog.onclose = () => localStorage.setItem('app.notice', 'read');
  dialog.showModal();
}

start();
