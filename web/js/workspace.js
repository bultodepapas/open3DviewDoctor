// The full-page exam has room for an inspector. Leave comparison frames and phones alone.
import { byId, el } from './dom.js';

export function connectWorkspace() {
  const desktop = matchMedia('(min-width: 720px)');
  const narrow = matchMedia('(max-width: 1099px)');
  const main = document.querySelector('main');
  const panels = new Set(); // In opening order, so Escape dismisses the last panel first.
  const names = ['list', 'images', 'detail'];
  const button = (name) => byId('toggle-' + name);
  const dock = el('div', { id: 'dock' });

  function resize() {
    // Move the same controls so that a resize keeps the choice, labels and handlers.
    if (desktop.matches) {
      byId('modes').before(byId('version'));
      byId('scene-tools').before(dock);
      dock.append(byId('trust-lines'), byId('scene-tools'));
    } else if (dock.isConnected) {
      byId('trust').before(byId('version'));
      byId('trust').append(byId('trust-lines'));
      dock.replaceWith(byId('scene-tools'));
    }
    layout();
  }

  function layout() {
    document.body.classList.toggle('workspace', desktop.matches);
    if (narrow.matches && panels.size > 1) panels.delete('list');
    for (const name of names) {
      const open = desktop.matches && panels.has(name);
      main.classList.toggle('has-' + name, open);
      button(name).setAttribute('aria-expanded', String(open));
    }
  }

  function toggle(name, open) {
    const leavingList = narrow.matches && name !== 'list' && open && byId('list').contains(document.activeElement);
    panels.delete(name);
    if (open) {
      if (narrow.matches && name === 'list') panels.clear();
      panels.add(name);
    }
    layout();
    if (leavingList) button(name).focus();
  }

  for (const name of names) {
    button(name).addEventListener('click', () => toggle(name, !panels.has(name)));
  }
  document.querySelector('.skip').addEventListener('click', () => {
    if (desktop.matches) toggle('list', true);
  });
  document.addEventListener('keydown', (event) => {
    if (!desktop.matches || !panels.size || event.key !== 'Escape' || event.defaultPrevented) return;
    if (event.target.matches('select, input[type=search]:not(:placeholder-shown)')) return;
    const name = [...panels].pop();
    toggle(name, false);
    button(name).focus();
  });
  resize();
  desktop.addEventListener('change', resize);
  narrow.addEventListener('change', layout);
  return {
    setMode(mode) { toggle('images', mode === 'clinician'); },
    inspect() { if (desktop.matches) toggle('detail', true); },
    closeDetails() {
      if (!desktop.matches) return;
      toggle('detail', false);
      if (!panels.has('list')) button('detail').focus();
    },
  };
}
