// A separate sample page. Never pass the public display to upload, chat or patient APIs.
import { el, icon } from '../../js/dom.js';
import { get, post, remove } from './api.js';
import { confirmed, report } from './parts.js';
import { representationPicker } from './representations.js';
import { addressOf } from './runs.js';
import { titleOf } from './studies.js';
import { noticeFull, t } from './strings.js';

export function demoCard() {
  const card = el('section', { class: 'demo-card', hidden: true });
  const message = el('p', { role: 'alert', class: 'problem' });
  async function discard() {
    if (!await confirmed(t('demo_ask'), t('yes_delete'))) return;
    try {
      await remove('demo');
      card.remove();
    } catch (error) { report(message, error); }
  }
  get('demo').then(({ visible, edition }) => {
    if (!visible) return;
    card.append(icon('cube'),
      el('div', { class: 'demo-name' },
        el('strong', {}, t('demo_title')),
        el('span', {}, t('demo_tag'), ' · ', edition)),
      el('a', { class: 'button', href: '#/demo' }, t('demo_open')),
      el('button', { type: 'button', class: 'quiet', onclick: discard }, t('demo_remove')), message);
    card.hidden = false;
  }).catch(() => {}); // A missing sample must not block access to the library.
  return card;
}

export const demoPage = () => displayPage();
export const scenePage = (id, run, key) => displayPage({ id, run, key });

function displayPage(scene) {
  const node = el('section', { class: 'gold-view studio' });
  const stage = el('div', { class: 'gold-stage' });
  const tools = el('div', { class: 'actions' });
  const edition = el('strong', {});
  const status = el('p', { role: 'status' });
  const title = el('h1', {}, edition, ' · ', t('demo_title'));
  const back = scene ? addressOf(scene.id, scene.run) + '/model' : '#/';
  const header = el('header', {}, el('a', { href: back, 'aria-label': t(scene ? 'tab_model' : 'my_exams') },
    icon('turn-left')), title, tools);
  const note = el('p', { class: 'note' }, t(scene ? 'lab_info' : 'demo_info'));
  node.append(header, stage, note);
  async function privateScene({ id, run, key }) {
    const study = await get(`studies/${id}/runs/${run}`);
    if (closed) return;
    title.textContent = titleOf(study);
    header.querySelector('.model-picker')?.remove();
    title.after(representationPicker(study, { scene: key }));
    const path = `studies/${id}/representations/${key}`;
    const item = study.representations.find((r) => r.key === key);
    if (!item) throw { code: 'not_found' };
    const preview = await get(path + '/preview');
    if (closed) return;
    if (preview.edition !== item.label || preview.cards) throw { code: 'not_found' };
    if (preview.parts.some((p) => p.guide)) note.textContent = t('lab_guides');
    tools.append(el('button', { type: 'button', onclick: async () => {
      if (!await confirmed(t('scene_private'), t('scene_get'), { harmless: true }) || closed) return;
      el('a', { href: '/api/' + path + '/blender', download: key + '.blend' }).click();
    } }, t('scene_get')));
    return preview;
  }
  let dispose;
  let closed = false;
  async function load() {
    status.textContent = t(scene ? 'lab_pending' : 'demo_pending');
    stage.replaceChildren(status);
    let data;
    try {
      data = scene ? await privateScene(scene) : await post('demo/open');
      if (closed) return;
      const { display } = await import('./gold.js');
      if (closed) return;
      edition.textContent = data.edition;
      stage.replaceChildren();
      dispose = display(data, stage, tools);
    } catch (error) {
      if (closed) return;
      if (data) status.textContent = t('demo_webgl');
      else report(status, error);
      tools.replaceChildren();
      stage.replaceChildren(status, el('button', { type: 'button', onclick: load }, t('demo_retry')));
    }
  }
  document.getElementById('main').className = 'wide';
  if (scene) title.textContent = t('scene_title');
  else edition.textContent = t('demo_tag');
  if (localStorage.getItem('app.notice') === 'read') load();
  else stage.append(el('section', { class: 'card first-notice' },
    el('h2', {}, t('notice_title')), el('p', {}, noticeFull()),
    el('button', { type: 'button', class: 'main', onclick: () => {
      localStorage.setItem('app.notice', 'read');
      load();
    } }, t('notice_close'))));
  return { node, close() { closed = true; dispose?.(); } };
}
