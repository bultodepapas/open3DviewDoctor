// The list of structures: the same choices as the 3D scene, with a keyboard and a screen reader.
//
// It follows the ARIA grid pattern. One row is in the tab order at a time; the arrow keys move
// between rows, Enter selects, Space shows or hides.

import { el, icon } from './dom.js';
import { ui } from './strings.js';
import { isInferred } from './study.js';

const fold = (text) =>
  text.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();

export class StructureList {
  /** @param {{grid: HTMLElement, onSelect, onToggle, onToggleGroup}} options */
  constructor({ grid, onSelect, onToggle, onToggleGroup }) {
    Object.assign(this, { grid, onSelect, onToggle, onToggleGroup });
    this.current = null;
    grid.addEventListener('keydown', (e) => this._key(e));
    grid.addEventListener('focusin', (e) => this._setCurrent(e.target.closest('[role=row]')));
  }

  /**
   * @param {{name: string, system: string, items: object[]}[]} groups
   * @param {{language, selected, wording, clinician}} view
   */
  render(groups, view) {
    const hadFocus = this.grid.contains(document.activeElement);
    const inCell = document.activeElement?.matches?.('[role=checkbox]');
    this.grid.replaceChildren(...groups.map((g) => this._group(g, view)));
    const rows = this._rows();
    const row = rows.find((r) => r.dataset.id === this.current) ??
      rows.find((r) => r.getAttribute('aria-selected') === 'true') ?? rows[0];
    this._setCurrent(row);
    if (hadFocus && row) (inCell ? row.querySelector('[role=checkbox]') ?? row : row).focus();
  }

  _group({ name, system, items }, view) {
    const shown = items.filter((s) => s.drawn);
    const on = shown.filter((s) => s.visible && !s.faint).length;
    const some = shown.some((s) => s.visible);
    const heading = el(
      'div',
      { role: 'row', class: 'group-row', tabindex: '-1', 'data-id': `group:${system}` },
      el('span', { role: 'rowheader', class: 'group-name' }, name),
      shown.length
        ? this._check(ui('show_group', view.language, { name }),
            on === shown.length ? 'true' : some ? 'mixed' : 'false',
            () => this.onToggleGroup(shown.map((s) => s.key), on !== shown.length))
        : el('span', { role: 'gridcell' }),
    );
    return el('div', { role: 'rowgroup', 'aria-label': name }, heading,
      items.map((s) => this._row(s, view)));
  }

  _row(s, { language, selected, wording, clinician }) {
    const state = s.state && wording.state(s.state, language);
    const row = el(
      'div',
      {
        role: 'row',
        class: 'row',
        tabindex: '-1',
        'data-id': s.key,
        'aria-selected': String(s.key === selected),
        onclick: (e) => {
          if (!e.target.closest('[role=checkbox]')) this.onSelect(s.key);
        },
      },
      el('span', { role: 'rowheader', class: 'row-name' }, this._swatch(s),
        el('span', { class: 'name' }, s.name)),
      el('span', { role: 'gridcell', class: 'row-marks' },
        s.ai && el('span', { class: s.ai.modelled_by_ai ? 'mark ai' : 'mark' },
          s.ai.modelled_by_ai && icon(aiIcon(s)), ui(aiMark(s), language)),
        state && el('span', { class: 'mark', 'data-state': s.state }, icon(`state-${s.state.replaceAll('_', '-')}`), state),
        s.faint && s.visible && el('span', { class: 'mark' }, ui('faint', language)),
        s.partial && el('span', { class: 'mark' }, icon('partial'), ui('partial', language)),
        clinician && el('span', { class: 'mark tier', title: s.ai?.modelled_by_ai ? null : wording.tier(s.tier, language) },
          icon(`tier-${s.tier.toLowerCase()}`), ui('tier', language, { t: s.tier }))),
      s.drawn
        ? this._check(ui('show', language, { name: s.name }), !s.visible ? 'false' : s.faint ? 'mixed' : 'true', () => this.onToggle(s.key))
        : el('span', { role: 'gridcell', class: 'not-drawn' }),
    );
    return row;
  }

  _swatch(s) {
    const swatch = el('span', { class: 'swatch', 'aria-hidden': 'true' });
    if (s.colour) swatch.style.backgroundColor = s.colour;
    return swatch;
  }

  _check(label, checked, act) {
    return el('span', { role: 'gridcell' },
      el('span', {
        role: 'checkbox', class: 'eye', tabindex: '-1', 'aria-checked': checked, 'aria-label': label,
        title: label, onclick: act,
      }));
  }

  _rows() {
    return [...this.grid.querySelectorAll('[role=row]')];
  }

  _setCurrent(row) {
    if (!row) return;
    for (const other of this._rows()) other.tabIndex = -1;
    row.tabIndex = 0;
    this.current = row.dataset.id;
  }

  _key(e) {
    const rows = this._rows();
    const row = e.target.closest('[role=row]');
    const at = rows.indexOf(row);
    if (at < 0 || e.altKey || e.ctrlKey || e.metaKey) return;
    const box = row.querySelector('[role=checkbox]');
    const go = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: rows.length - 1 }[e.key];
    if (go !== undefined) rows[Math.max(0, Math.min(rows.length - 1, go))].focus();
    else if (e.key === 'ArrowRight') box?.focus();
    else if (e.key === 'ArrowLeft') row.focus();
    else if (e.key === ' ') box?.click();
    else if (e.key === 'Enter') {
      if (e.target === box || row.classList.contains('group-row')) box?.click();
      else this.onSelect(row.dataset.id);
    } else return;
    e.preventDefault();
  }
}

/** What the list and the panel say of a surface that an agent worked on. */
export const aiMark = (s) =>
  isInferred(s.ai) ? 'ai_inferred' : !s.ai.modelled_by_ai ? 'ai_reworked' : s.tier === 'D' ? 'ai_illustration' : 'ai_modelled';

/** The icon beside those words: what the surface looks like in 3D. */
export const aiIcon = (s) => (isInferred(s.ai) ? 'inferred' : `tier-${s.tier.toLowerCase()}`);

/** Structures whose names have a word that begins with each word typed, in either language. */
export function matching(structures, query) {
  const words = fold(query).split(/\s+/).filter(Boolean);
  return structures.filter((s) => {
    const names = fold(`${s.name_en} ${s.name_es} ${s.clinical_name}`).split(/[\s()/-]+/);
    return words.every((w) => names.some((name) => name.startsWith(w)));
  });
}
