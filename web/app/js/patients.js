// The patients of a professional: a label of the professional's own that exams are sorted by.

import { byId, el } from '../../js/dom.js';
import { get, post, put, remove } from './api.js';
import { LONGEST, field, report } from './parts.js';
import { t } from './strings.js';
import { titleOf } from './studies.js';

export const getPatients = async () => (await get('patients')).patients;

/** A choice of patient: {node, value()}. It fills itself, and can make a new one. */
export function patientSelect(chosen, { canAdd = false } = {}) {
  const id = 'patient-of';
  const select = el('select', { id, disabled: true });
  const message = el('p', { class: 'problem', role: 'alert' });
  let value = chosen ?? '';
  const fill = async () => {
    const patients = await getPatients();
    select.replaceChildren(
      el('option', { value: '' }, t('patient_none')),
      ...patients.map((p) => el('option', { value: p.id }, p.label)));
    if (value && !patients.some((p) => p.id === value)) {
      message.textContent = t('error_not_found');
    }
    select.value = value;
    select.disabled = false;
  };
  select.addEventListener('change', () => { value = select.value; message.textContent = ''; });
  fill().catch((error) => report(message, error));
  const add = canAdd && el('button', {
    class: 'link', type: 'button', onclick: async () => {
      const created = await editPatient();
      if (!created) return;
      value = created.id;
      message.textContent = '';
      select.append(el('option', { value }, created.label));
      select.value = value;
      select.disabled = false;
      select.focus();
    },
  }, t('patient_new'));
  return {
    node: el('div', { class: 'field' },
      el('div', { class: 'patient-label' }, el('label', { for: id }, t('patient')), add), select, message),
    value: () => value || null,
  };
}

/** Asks for the label of a new patient, or a new label. Gives the patient, or null. */
export function editPatient(patient = null) {
  const dialog = byId('dialog');
  const label = field(t('patient_label'), {
    maxlength: LONGEST.label, required: true, autocomplete: 'off', value: patient?.label ?? '', placeholder: t('patient_example'),
  }, t('patient_label_help'));
  const message = el('p', { class: 'problem', role: 'alert' });
  let stored = null;
  return new Promise((done) => {
    dialog.replaceChildren(
      el('h2', { id: 'dialog-title' }, t(patient ? 'patient_rename' : 'patient_new')),
      el('form', {
        class: 'form',
        onsubmit: async (e) => {
          e.preventDefault();
          message.textContent = '';
          try {
            const data = { label: label.input.value };
            stored = patient ? await put(`patients/${patient.id}`, data) : await post('patients', data);
            dialog.close();
          } catch (error) { report(message, error); }
        },
      }, label.node, message, el('div', { class: 'actions' },
        el('button', { class: 'main' }, t('save')),
        el('button', { type: 'button', onclick: () => dialog.close() }, t('cancel')))));
    dialog.setAttribute('aria-labelledby', 'dialog-title');
    dialog.onclose = () => done(stored);
    dialog.showModal();
    label.input.focus();
  });
}

/** Says what goes and asks what becomes of the exams. True once the patient is gone. */
export function deletePatient(patient, studies) {
  const dialog = byId('dialog');
  const message = el('p', { class: 'problem', role: 'alert' });
  let fate = 'keep';
  let gone = false;
  const option = (value) => el('label', { class: 'tick' },
    el('input', { type: 'radio', name: 'fate', value, checked: value === fate, onchange: () => { fate = value; } }),
    el('span', {}, t(`patient_delete_${value}`)));
  return new Promise((done) => {
    dialog.replaceChildren(...[
      el('h2', { id: 'dialog-title' }, t('patient_delete_ask', { label: patient.label })),
      !studies.length && el('p', {}, t('patient_delete_empty')),
      studies.length > 0 && el('p', {}, t('patient_delete_has')),
      studies.length > 0 && el('ul', { class: 'going' }, studies.map((s) => el('li', {}, titleOf(s)))),
      studies.length > 0 && el('fieldset', { class: 'fates' }, el('legend', {}, t('patient_delete_fate')), option('keep'), option('delete')),
      message,
      el('div', { class: 'actions' },
        el('button', { type: 'button', autofocus: true, onclick: () => dialog.close() }, t('cancel')),
        el('button', {
          type: 'button', class: 'danger',
          onclick: async () => {
            message.textContent = '';
            try {
              await remove(`patients/${patient.id}${studies.length ? `?studies=${fate}` : ''}`);
              gone = true;
              dialog.close();
            } catch (error) { report(message, error); }
          },
        }, t('patient_delete_yes'))),
    ].filter(Boolean));
    dialog.setAttribute('aria-labelledby', 'dialog-title');
    dialog.onclose = () => done(gone);
    dialog.showModal();
  });
}
