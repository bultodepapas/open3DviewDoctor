// The first password, and the login.

import { planes } from './planes.js';
import { el, icon } from '../../js/dom.js';
import { post, setToken } from './api.js';
import { field, report } from './parts.js';
import { t } from './strings.js';

export function loginPage(state, onOpen) {
  const first = state === 'setup';
  const code = field(t('setup_code'), { autocomplete: 'off', required: true, spellcheck: 'false' });
  const password = field(t(first ? 'password_new' : 'password'), {
    type: 'password', required: true, autocomplete: first ? 'new-password' : 'current-password',
  });
  const again = field(t('password_again'), {
    type: 'password', required: true, autocomplete: 'new-password',
  });
  const message = el('p', { class: 'problem', role: 'alert' });
  const button = el('button', { class: 'main' }, t(first ? 'save_password' : 'log_in'));
  const action = el('span', { class: 'hidden' }, t('show_password'));
  const reveal = el('button', {
    type: 'button', class: 'quiet reveal', title: t('show_password'),
    onclick: () => {
      const show = password.input.type === 'password';
      password.input.type = show ? 'text' : 'password';
      const label = t(show ? 'hide_password' : 'show_password');
      action.textContent = label;
      reveal.title = label;
      reveal.replaceChildren(icon(show ? 'state-not-reliable' : 'eye'), action);
    },
  }, icon('eye'), action);
  password.node.append(el('div', { class: 'password' }, password.input, reveal));
  const form = el('form', { class: 'access-form' },
    el('h1', {}, t(first ? 'setup_title' : 'login_title')),
    first && el('p', { class: 'note' }, t('setup_help')),
    first && code.node, password.node, first && again.node, message, button);
  const node = el('div', { class: 'access' },
    el('div', { class: 'intro' }, planes(), el('p', { class: 'intro-title' }, t('intro')),
      el('p', {}, t('intro_help'))), form);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    message.textContent = '';
    if (first && again.input.value !== password.input.value) {
      message.textContent = t('password_differs');
      return;
    }
    button.disabled = true;
    try {
      const data = { password: password.input.value };
      const answer = first
        ? await post('setup', { ...data, code: code.input.value.trim() })
        : await post('login', data);
      setToken(answer.csrf);
      onOpen();
    } catch (error) {
      report(message, error);
      password.input.focus();
    } finally {
      button.disabled = false;
    }
  });
  setTimeout(() => (first ? code : password).input.focus());
  return { node };
}
