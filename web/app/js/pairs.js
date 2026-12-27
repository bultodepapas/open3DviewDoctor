// Two entries of a history in one picture: the first, the second, and the second coloured by how far
// its surface is from the first. A person picks the two; the program that draws works the distances
// out from the two files. Nothing on this page says which of the two is better.

import { el } from '../../js/dom.js';
import { get, post } from './api.js';
import { VIEWS, select, viewChoices } from './ordering.js';
import { announce, report } from './parts.js';
import { languageName, t, when } from './strings.js';

const LOOK_EVERY_MS = 3000;

/** nameOf(key): how the page calls an entry, such as '2' or '2.1'. node(entries) gives the section;
 * entries are the keys of those that have a model, the newest first. */
export function pairPictures(id, nameOf) {
  const wish = { a: null, b: null, view: VIEWS[0] };
  const list = el('div', { class: 'pairs' });
  let pairs = null;
  let canDraw = false;
  let closed = false;
  let timer = null;
  let made = null; // {node, key}
  let changed = () => {};

  async function look() {
    clearTimeout(timer);
    let again = pairs?.some((p) => p.state === 'queued');
    try {
      const answer = await get(`studies/${id}/pairs`);
      if (closed) return;
      const ready = answer.pairs.filter((p) => p.state === 'made'
        && pairs?.some((q) => q.number === p.number && q.state === 'queued'));
      if (ready.length) announce(t('pair_ready'));
      const other = canDraw !== answer.can_draw || !pairs;
      const same = JSON.stringify(answer.pairs) === JSON.stringify(pairs);
      ({ pairs, can_draw: canDraw } = answer);
      if (other) changed();
      if (!same) draw();
      again = pairs.some((p) => p.state === 'queued');
    } catch (error) {
      if (error.code === undefined) throw error; // the history itself says what is wrong
    }
    if (again && !closed) timer = setTimeout(look, LOOK_EVERY_MS);
  }

  const title = (p) => t('pair_title', { a: nameOf(p.a), b: nameOf(p.b) });

  function draw() {
    list.replaceChildren(...(pairs ?? []).map((p) => {
      const address = `api/studies/${id}/pairs/${p.number}.png`;
      const words = `${title(p)} · ${t('pair_from', { view: t(`view_${p.view}`) })}`;
      if (p.state !== 'made') return el('p', { class: 'note' }, words, ': ', t(p.state === 'queued' ? 'picture_waiting' : 'pair_failed'));
      return el('figure', { id: `pair-${p.number}` },
        el('a', { href: address, target: '_blank' }, el('img', { src: address, alt: `${words}. ${t('pair_alt')}`, loading: 'lazy' })),
        el('figcaption', {}, words, ' · ', when(p.created), ' ', el('a', { href: `${address}?save=1` }, t('picture_save'))));
    }));
  }

  function build(entries) {
    const problem = el('p', { class: 'problem', role: 'alert' });
    const button = el('button', { class: 'main' }, t('pair_order'));
    if (!entries.includes(wish.b)) [wish.b] = entries;
    if (!entries.includes(wish.a) || wish.a === wish.b) wish.a = entries.find((e) => e !== wish.b);
    const choices = entries.map((e) => [e, nameOf(e)]);
    return el('form', {
      class: 'form',
      onsubmit: async (event) => {
        event.preventDefault();
        problem.textContent = '';
        button.disabled = true;
        try { await post(`studies/${id}/pairs`, { ...wish, language: languageName() }); await look(); }
        catch (error) { report(problem, error); }
        finally { button.disabled = false; }
      },
    }, el('div', { class: 'choices' },
      select(t('pair_a'), choices, wish.a, (v) => { wish.a = v; }).node,
      select(t('pair_b'), choices, wish.b, (v) => { wish.b = v; }).node,
      select(t('picture_view'), viewChoices(), wish.view, (v) => { wish.view = v; }).node),
    problem, el('div', { class: 'actions' }, button, el('span', { class: 'note' }, t('picture_takes'))));
  }

  return {
    /** Nothing where there is nothing to compare, or no program that draws and no picture. */
    node(entries) {
      if (entries.length < 2 || !(canDraw || pairs?.length)) return null;
      const key = JSON.stringify([languageName(), entries, canDraw]);
      if (made?.key !== key) {
        draw();
        made = {
          key,
          node: el('section', { class: 'card', id: 'pairs', 'aria-labelledby': 'pairs-title' },
            el('h2', { id: 'pairs-title' }, t('pair_heading')), el('p', { class: 'note' }, t('pair_help')),
            canDraw && build(entries), list),
        };
      }
      return made.node;
    },
    start(onChange) { changed = onChange; look(); },
    look,
    close() { closed = true; clearTimeout(timer); },
  };
}
