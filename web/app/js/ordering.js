// The form with which a person orders a picture of a model: a look, where the camera stands and what
// it is about. The page only offers choices. The server checks the order, a reviewed template of the
// studio draws it, and the picture comes back with the others.

import { el } from '../../js/dom.js';
import { get, post } from './api.js';
import { report } from './parts.js';
import { languageName, said, t } from './strings.js';

/** In the order in which they are offered; the first one is chosen. */
const LOOKS = ['atlas', 'cutaway', 'crystal', 'lantern', 'through', 'levels', 'layers', 'apart', 'clay'];
const VIDEO = 'turntable';
export const VIEWS = ['left', 'right', 'anterior', 'posterior', 'superior', 'inferior',
  'anterior_left', 'anterior_right', 'posterior_left', 'posterior_right'];

let ids = 0;

/** A labelled list: {node, input}. choices: [[value, label]]. */
export function select(label, choices, value, onChange) {
  const id = `select-${++ids}`;
  const input = el('select', { id, onchange: () => onChange(input.value) },
    choices.map(([v, text]) => el('option', { value: v, selected: v === value }, text)));
  return { node: el('div', { class: 'field' }, el('label', { for: id }, label), input), input };
}

export const viewChoices = () => VIEWS.map((v) => [v, t(`view_${v}`)]);

/** path: of the run. node() gives the form in the present language, with what was chosen before.
 * versions: whether there is a version of an agent's to draw. */
export function pictureForm(path, { onOrdered }) {
  const wish = { look: LOOKS[0], view: VIEWS[0], structure: '', near: true, model: 'measured', faint: true };
  let structures = null;
  let spine = false; // an exam of the spine, with something around it
  let made = null; // {node, key}

  function build(versions) {
    const problem = el('p', { class: 'problem', role: 'alert' });
    const more = el('div', { class: 'choices' });
    const about = el('p', { class: 'note' });
    const button = el('button', { class: 'main' }, t('picture_order'));
    const show = () => {
      const { look } = wish;
      const lit = look === 'lantern';
      const video = look === VIDEO;
      if (lit && !wish.structure) wish.structure = structures?.[0]?.id ?? '';
      about.textContent = t(`look_${look}_about`);
      button.disabled = lit && !wish.structure;
      const pick = (key, value) => { wish[key] = value; };
      more.replaceChildren(...[
        !video && select(t('picture_view'), viewChoices(), wish.view, (v) => pick('view', v)).node,
        !video && look !== 'layers' && structures?.length > 0 && select(t(lit ? 'picture_lit' : 'picture_near'),
          [...(lit ? [] : [['', t('picture_whole')]]), ...structures.map((s) => [s.id, said(s.name)])],
          wish.structure, (v) => pick('structure', v)).node,
        !video && versions && select(t('picture_model'), [['measured', t('picture_measured')], ['ai_version', t('version')]],
          wish.model, (v) => pick('model', v)).node,
        lit && el('label', { class: 'tick' },
          el('input', { type: 'checkbox', checked: wish.near, onchange: (e) => pick('near', e.target.checked) }),
          el('span', {}, t('picture_close'))),
        !video && look !== 'layers' && spine && el('label', { class: 'tick' },
          el('input', { type: 'checkbox', checked: wish.faint, onchange: (e) => pick('faint', e.target.checked) }),
          el('span', {}, t('picture_spine'))),
      ].filter(Boolean));
    };
    const looks = select(t('picture_look'), [...LOOKS, VIDEO].map((l) => [l, t(`look_${l}`)]), wish.look,
      (v) => { wish.look = v; show(); });
    show();
    return el('form', {
      class: 'form card', id: 'picture-form',
      onsubmit: async (event) => {
        event.preventDefault();
        problem.textContent = '';
        button.disabled = true;
        try { await post(`${path}/pictures`, order(versions)); onOrdered(); }
        catch (error) { report(problem, error); }
        finally { button.disabled = false; }
      },
    }, el('h2', {}, t('picture_another')), el('div', { class: 'choices' }, looks.node), about, more, problem,
    el('div', { class: 'actions' }, button, el('span', { class: 'note' }, t('picture_takes'))));
  }

  function order(versions) {
    const { look, view, structure, near, model, faint } = wish;
    if (look === VIDEO) return { tool: 'render_turntable', language: languageName() };
    const lit = look === 'lantern';
    return {
      tool: 'render_look', look, views: [view], language: languageName(),
      ...(lit && { focus: [structure] }),
      ...(structure && look !== 'layers' && (!lit || near) && { close: [structure] }),
      ...(versions && { model }),
      ...(spine && { spine_first: faint }),
    };
  }

  return {
    /** The same element as long as nothing about it changed, so that an open list stays open. */
    node(versions) {
      const key = JSON.stringify([languageName(), Boolean(versions), structures !== null, spine]);
      if (made?.key !== key) made = { key, node: build(versions) };
      return made.node;
    },
    /** The names of the structures; without them a picture is of the whole model. */
    async load({ around = false } = {}) {
      spine = around;
      if (structures) return;
      structures = (await get(`${path}/report`)).structures.map(({ id, name }) => ({ id, name }));
    },
  };
}
