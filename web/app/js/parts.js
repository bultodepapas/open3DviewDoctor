// Pieces that several pages use.

import { byId, el } from '../../js/dom.js';
import { problem, said, t } from './strings.js';

/** The server's limits for a person's own words. */
export const LONGEST = { name: 80, label: 60, note: 2000, text: 4000 };

let ids = 0;

/** A labelled input: {node, input}. */
export function field(label, options = {}, help = null) {
  const id = `field-${++ids}`;
  const input = el('input', { id, 'aria-describedby': help && `${id}-help`, ...options });
  const node = el('div', { class: 'field' },
    el('label', { for: id }, label), input, help && el('p', { class: 'note', id: `${id}-help` }, help));
  return { node, input };
}

/** A group of radio buttons. choices: [[value, label]]. */
export function choice(name, legend, choices, value, onChange) {
  return el('fieldset', { class: 'choice' },
    el('legend', {}, legend),
    choices.map(([v, label]) => el('label', { class: 'tick' },
      el('input', { type: 'radio', name, value: v, checked: v === value, onchange: () => onChange(v) }),
      el('span', {}, label))));
}

/** Shows why something did not work. */
export function report(node, error) {
  if (error.code === undefined) throw error; // a fault of this page, not an answer
  node.textContent = error.code === 'no_connection' ? t('no_connection') : problem(error.code, error.data);
}

export const announce = (text) => { byId('live').textContent = text; };

/** Coded texts of the server as a list, or nothing. */
export const sentences = (items) =>
  (items?.length ? el('ul', {}, items.map((i) => el('li', {}, said(i.text)))) : null);

/** Says something once, with one button. */
export function told(title, ...children) {
  const dialog = byId('dialog');
  dialog.replaceChildren(el('h2', { id: 'dialog-title' }, title), ...children,
    el('form', { method: 'dialog', class: 'actions' }, el('button', { class: 'main', autofocus: true }, t('got_it'))));
  dialog.setAttribute('aria-labelledby', 'dialog-title');
  dialog.onclose = null;
  dialog.showModal();
}

/** A page of the provider, in a window of its own. The address comes from the server. */
export const usageLink = (href, options = {}) => el('a', { href, target: '_blank', rel: 'noopener noreferrer', ...options }, t('plan_usage'));

/** Asks before something that cannot be undone, or (harmless) that takes a while. */
export function confirmed(question, yes, { harmless = false, extra = null } = {}) {
  const dialog = byId('dialog');
  return new Promise((done) => {
    dialog.replaceChildren(
      el('p', { id: 'dialog-title' }, question), ...(extra ? [extra] : []),
      el('form', { method: 'dialog', class: 'actions' },
        el('button', { value: 'no', autofocus: true }, t('cancel')),
        el('button', { value: 'yes', class: harmless ? 'main' : 'danger' }, yes)));
    dialog.setAttribute('aria-labelledby', 'dialog-title');
    dialog.returnValue = 'no';
    dialog.onclose = () => done(dialog.returnValue === 'yes');
    dialog.showModal();
  });
}
