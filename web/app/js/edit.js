// The box in which a person names an exam, notes something about it and says whose it is.

import { byId, el } from '../../js/dom.js';
import { put } from './api.js';
import { professional } from './mode.js';
import { LONGEST, field, report } from './parts.js';
import { patientSelect } from './patients.js';
import { t } from './strings.js';
import { what } from './studies.js';
import { tagEditor } from './tags.js';

/** Asks for the person's own words about an exam. True once something was stored. */
export function editStudy(study) {
  const dialog = byId('dialog');
  const name = field(t('name'), { maxlength: LONGEST.name, value: study.name ?? '', autocomplete: 'off', placeholder: what(study) });
  const tags = tagEditor(study.tags);
  const note = el('textarea', { id: 'study-note', rows: 4, maxlength: LONGEST.note });
  note.value = study.note ?? '';
  const owner = professional() ? patientSelect(study.patient) : null;
  const message = el('p', { class: 'problem', role: 'alert' });
  let stored = false;
  return new Promise((done) => {
    dialog.replaceChildren(
      el('h2', { id: 'dialog-title' }, t(study.name ? 'edit_title' : 'name_it')),
      el('form', {
        class: 'form',
        onsubmit: async (e) => {
          e.preventDefault();
          message.textContent = '';
          const values = tags.value();
          if (!values) return;
          try {
            await put(`studies/${study.id}`, { name: name.input.value, tags: values, note: note.value, ...(owner && { patient: owner.value() }) });
            stored = true;
            dialog.close();
          } catch (error) { report(message, error); }
        },
      },
      owner?.node, name.node, tags.node,
      el('div', { class: 'field' }, el('label', { for: 'study-note' }, t('note')), note),
      el('p', { class: 'note' }, t('own_words_stay')), message,
      el('div', { class: 'actions' },
        el('button', { class: 'main' }, t('save')),
        el('button', { type: 'button', onclick: () => dialog.close() }, t('cancel')))));
    dialog.setAttribute('aria-labelledby', 'dialog-title');
    dialog.onclose = () => done(stored);
    dialog.showModal();
    name.input.focus();
  });
}
