// One question after the first password, and again in the settings: who is using this?

import { el, icon } from '../../js/dom.js';
import { put } from './api.js';
import { currentMode, setMode } from './mode.js';
import { report } from './parts.js';
import { t } from './strings.js';

const MODES = ['patient', 'professional'];

/** onDone runs once the server has the answer. */
function answers(onDone) {
  const message = el('p', { class: 'problem', role: 'alert' });
  const choose = (mode) => async () => {
    message.textContent = '';
    try {
      await put('mode', { mode });
      if (mode !== currentMode()) localStorage.removeItem('viewer.mode'); // the viewer's own switch
      setMode(mode);
      onDone();
    } catch (error) { report(message, error); }
  };
  return [
    el('div', { class: 'modes' }, MODES.map((mode) => el('button', {
      type: 'button', class: 'mode', id: `mode-${mode}`, 'aria-pressed': currentMode() && String(mode === currentMode()),
      onclick: choose(mode),
    }, el('span', { class: 'role-icons' }, icon(mode === 'patient' ? 'person' : 'people'), icon('turn-right')),
    el('strong', {}, t(`mode_${mode}`)), el('span', {}, t(`mode_${mode}_help`))))),
    message,
  ];
}

export function welcomePage(onDone) {
  return {
    node: el('section', { class: 'welcome' }, el('h1', {}, t('mode_title')), ...answers(onDone),
      el('p', { class: 'note' }, t('mode_later'))),
  };
}

export const modeCard = (onDone) => el('section', { class: 'card' },
  el('h2', {}, t('mode_title')), ...answers(onDone), el('p', { class: 'note' }, t('mode_nothing_lost')));
