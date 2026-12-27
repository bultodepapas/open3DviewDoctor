// The patients of a professional: a label of the professional's own that exams are sorted by.

import { byId, el } from '../../js/dom.js';
import { get, post, put, remove } from './api.js';
import { LONGEST, field, report } from './parts.js';
import { t } from './strings.js';
import { titleOf } from './studies.js';

export const getPatients = async () => (await get('patients')).patients;

/** A choice of patient: {node, value()}. It fills itself, and can make a new one. */
export function patientSelect(chosen) {
  const id = 'patient-of';
  const select = el('select', { id });
  let value = chosen ?? '';
  const fill = async () => {
    const patients = await getPatients();
    select.replaceChildren(
      el('option', { value: '' }, t('patient_none')),
      ...patients.map((p) => el('option', { value: p.id }, p.label)));
    select.value = patients.some((p) => p.id === value) ? value : '';
  };
  select.addEventListener('change', () => { value = select.value; });
  fill().catch(() => {}); // the choice that was there is kept
  return {
    node: el('div', { class: 'field' }, el('label', { for: id }, t('patient')), select),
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
