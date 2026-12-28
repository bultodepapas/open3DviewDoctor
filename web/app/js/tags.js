// Suggested labels have stable English values. Free text stays as entered.
import { el, icon } from '../../js/dom.js';
import { field } from './parts.js';
import { t, translations } from './strings.js';

const MAX = 8;
const LENGTH = 32;
const presets = ['baseline', 'follow_up', 'consultation', 'compare'];
const keyOf = (value) => value.normalize('NFC').toLowerCase();
const presetOf = (value) => presets.find((key) =>
  translations(`tag_${key}`).some((word) => keyOf(word) === keyOf(value)));
const label = (value) => {
  const preset = presetOf(value);
  return preset ? t(`tag_${preset}`) : value;
};
const canonical = (value) => {
  const preset = presetOf(value);
  return preset ? translations(`tag_${preset}`)[0] : value;
};

export const tagWords = (study) => (study.tags ?? []).flatMap((value) => {
  const preset = presetOf(value);
  return preset ? translations(`tag_${preset}`) : [value];
});

export const tagList = (study) => study.tags?.length ? el('div', { class: 'tags', role: 'list', 'aria-label': t('tags') },
  study.tags.map((tag) => el('span', { role: 'listitem', class: 'tag' }, label(tag)))) : null;

/** An unconfirmed last label is included on save, even when the person skips Enter. */
export function tagEditor(initial = [], pending = '') {
  const tags = [...initial];
  const custom = field(t('tags'), { autocomplete: 'off', value: pending, placeholder: t('tag_placeholder') });
  const { input } = custom;
  const add = el('button', { type: 'button', title: t('tag_add'), 'aria-label': t('tag_add'), onclick: () => commit() }, icon('closer'));
  const message = el('p', { class: 'problem', role: 'alert' });
  const selected = el('div', { class: 'tags', 'aria-live': 'polite' });
  const suggestions = el('div', { class: 'tags suggestions' });
  const row = el('div', { class: 'tag-entry' }, input, add);
  custom.node.classList.add('tag-editor');
  custom.node.append(row, message, selected, suggestions);

  function commit(raw = input.value, suggested = false) {
    const value = canonical(raw.trim().replace(/\s+/gu, ' '));
    const duplicate = tags.some((tag) => keyOf(canonical(tag)) === keyOf(value));
    if (value && !duplicate) {
      if (tags.length >= MAX || [...value].length > LENGTH) {
        message.textContent = tags.length >= MAX ? t('error_too_many_tags', { most: MAX })
          : t('error_text_too_long', { most: LENGTH });
        input.focus();
        return false;
      }
      tags.push(value);
    }
    if (!suggested) input.value = '';
    draw();
    input.focus();
    return true;
  }

  function draw() {
    message.textContent = '';
    add.disabled = !input.value.trim();
    selected.replaceChildren(...tags.map((tag, i) => el('button', {
      class: 'tag', type: 'button', 'aria-label': t('tag_remove', { tag: label(tag) }),
      onclick: () => { tags.splice(i, 1); draw(); (selected.children[i] ?? input).focus(); },
    }, label(tag), el('span', { class: 'cross' }, icon('closer')))));
    const available = presets.filter((p) => !tags.some((tag) => presetOf(tag) === p));
    suggestions.replaceChildren(...(tags.length < MAX ? available.map((p) => el('button', {
      type: 'button', class: 'tag', onclick: () => commit(t(`tag_${p}`), true),
    }, icon('closer'), t(`tag_${p}`))) : []));
  }

  input.addEventListener('input', () => { message.textContent = ''; add.disabled = !input.value.trim(); });
  input.addEventListener('keydown', (event) => {
    if (event.isComposing || event.key !== 'Enter') return;
    event.preventDefault();
    commit();
  });
  draw();
  return {
    node: custom.node,
    draft: () => ({ tags: [...tags], pending: input.value }),
    value: () => (!input.value.trim() || commit() ? [...tags] : null),
  };
}

/** Keep the filter outside the polling results so typing and focus survive a refresh. */
export function tagFilter(initial, onChange) {
  let value = initial ?? '';
  let previous = [];
  const select = el('select', { id: 'filter-tag', onchange: () => { value = select.value; onChange(); } });
  const node = el('div', { class: 'field filter-tag', hidden: true },
    el('label', { for: 'filter-tag' }, t('filter_tag')), select);
  const key = (tag) => keyOf(canonical(tag));
  function update(studies) {
    const available = new Map();
    for (const study of studies) {
      for (const tag of study.tags ?? []) available.set(key(tag), label(tag));
    }
    if (!available.has(value)) value = '';
    node.hidden = !available.size;
    const options = [...available].sort((a, b) => a[1].localeCompare(b[1]));
    if (JSON.stringify(previous) === JSON.stringify(options)) return;
    previous = options;
    select.replaceChildren(el('option', { value: '' }, t('all_tags')),
      ...options.map(([id, text]) => el('option', { value: id, selected: id === value }, text)));
  }
  return {
    node, update, value: () => value,
    matches: (study) => !value || study.tags?.some((tag) => key(tag) === value),
  };
}
