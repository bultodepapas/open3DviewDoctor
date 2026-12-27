// The first password, and the login.

import { el } from '../../js/dom.js';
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
  const node = el('form', { class: 'card narrow' },
    el('h1', {}, t(first ? 'setup_title' : 'login_title')),
    first && el('p', {}, t('setup_help')),
    first && code.node, password.node, first && again.node, message, button);
  node.addEventListener('submit', async (e) => {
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
