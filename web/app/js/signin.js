// "Sign in with ChatGPT" on the settings page.
//
// OpenAI sends its window back to 127.0.0.1, the computer this browser runs on. If the application
// runs there too, it takes the answer itself and this page only asks how it went. If not, that
// window ends on an error, and the person pastes its address here. That address is worth a
// sign-in: it is sent once in a request body and then cleared from the page.

import { el } from '../../js/dom.js';
import { get, post, Problem } from './api.js';
import { field, report } from './parts.js';
import { t } from './strings.js';

const ASK_EVERY_MS = 1500;

/** redraw(settings, said, error) shows the card anew. */
export function signInPart({ browser_is_here: here, attempt, known }, redraw, problem) {
  const waiting = el('div', { class: 'plan', hidden: true });
  const begin = (newAccount) => el('button', {
    type: 'button', class: newAccount ? 'quiet' : 'main', onclick: () => start(newAccount),
  }, t(newAccount ? 'plan_sign_in_other' : 'plan_sign_in'));
  const node = el('div', { class: 'plan' }, el('p', {}, t(here ? 'plan_before_here' : 'plan_before')),
    el('div', { class: 'actions' }, begin(false), known && begin(true)), waiting);
  let turn = 0; // of the attempt that is shown; an answer to an earlier one says nothing

  async function start(newAccount) {
    problem.textContent = '';
    // Now, while the click counts: a browser blocks a window that opens after an answer.
    const opened = window.open('', '_blank');
    if (opened) opened.opener = null;
    try {
      const { address } = await post('settings/chatgpt/start', { new_account: newAccount });
      if (opened) opened.location.replace(address);
      wait(address);
    } catch (error) {
      opened?.close();
      report(problem, error);
    }
  }

  function wait(address) {
    turn += 1;
    const mine = turn;
    let sending = false;
    const status = el('p', { class: 'note', role: 'status' }, t('plan_waiting'));
    const pasted = field(t('plan_paste'), {
      type: 'text', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false', placeholder: '127.0.0.1…',
      onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); finish(); } }, // not the form around it
    }, t(here ? 'plan_paste_here' : 'plan_paste_help'));
    const send = el('button', { type: 'button', class: here ? '' : 'main', onclick: finish }, t('plan_finish'));

    async function finish() {
      const value = pasted.input.value.trim();
      if (!value || sending) return;
      pasted.input.value = problem.textContent = '';
      sending = send.disabled = true;
      status.textContent = t('plan_finishing');
      try {
        redraw(await post('settings/chatgpt/finish', { address: value }));
      } catch (error) {
        if (error.code === 'sign_in_address_wrong' || error.code === 'no_connection') report(problem, error);
        else await over(error);
      }
      sending = send.disabled = false;
      status.textContent = t('plan_waiting');
    }

    /** The attempt has ended. How is in the settings, except for what went wrong. */
    async function over(error) {
      try { redraw(await get('settings'), '', error); } catch (e) { report(problem, e); }
    }

    async function look() {
      if (mine !== turn || !node.isConnected) return;
      try {
        const now = sending ? null : await get('settings/chatgpt/start');
        if (now && now.state !== 'waiting' && !sending && mine === turn && node.isConnected) {
          await over(now.error && new Problem(now.error));
          return;
        }
      } catch (error) {
        if (error.code !== 'no_connection') return;
      }
      setTimeout(look, ASK_EVERY_MS);
    }

    waiting.replaceChildren(status, el('div', {},
      address && el('p', {}, el('a', { href: address, target: '_blank', rel: 'noopener noreferrer' }, t('plan_open')), ' ', el('span', { class: 'note' }, t('plan_open_help')))),
    pasted.node, el('div', { class: 'actions' }, send));
    waiting.hidden = false;
    setTimeout(look, ASK_EVERY_MS);
  }

  if (attempt === 'waiting') wait(null);
  return node;
}
