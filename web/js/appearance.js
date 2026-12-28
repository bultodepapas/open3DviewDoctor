// Session-only presentation. Colours never enter a model, a label map or an evidence record.
import { byId } from './dom.js';

const regions = { C: 'cervical', T: 'thoracic', L: 'lumbar', S: 'sacral' };

// Use the explicit structure keys and the same alternating pair as Studio's levels look.
// Never guess a missing level from position or from the order of the list.
function levelColour(key, levels) {
  if (key === 'sacrum') return levels.sacral.colours[0];
  const match = /^vertebrae_([CTLS])(\d{1,2})$/.exec(key);
  return match ? levels[regions[match[1]]].colours[Number(match[2]) % 2] : null;
}

const editable = (s) => s && s.tier !== 'D' && !s.modelled_by_ai && !s.ai?.modelled_by_ai &&
  s.state !== 'not_reliable';

export class Appearance {
  constructor() {
    this.scheme = 'system';
    this.custom = new Map();
  }

  apply(scene) {
    const levels = scene.tokens.look.level;
    scene.setColours((key) => {
      const { facts } = scene.structures.get(key);
      if (!editable(facts)) return null;
      if (this.scheme === 'custom') return this.custom.get(key);
      if (this.scheme === 'level') return levelColour(key, levels) ?? '#c9ced5';
      return null;
    });
  }

  paint(scene, selected, group, colour) {
    const own = scene.structures.get(selected);
    if (!own || !editable(own.facts)) return;
    this.scheme = 'custom';
    for (const [key, part] of scene.structures) {
      if (editable(part.facts) && (key === selected || (group && part.system === own.system))) {
        this.custom.set(key, colour);
      }
    }
    this.apply(scene);
  }

  reset(scene) {
    this.scheme = 'system';
    this.custom.clear();
    this.apply(scene);
  }

  render(scene, selected, say) {
    const enabled = editable(selected) && selected.drawn;
    const parts = [...scene.structures.values()];
    byId('palette').value = this.scheme;
    byId('palette').querySelector('[value=custom]').disabled = !this.custom.size;
    byId('palette').querySelector('[value=level]').disabled =
      !parts.some((s) => editable(s.facts) && levelColour(s.mesh.userData.key, scene.tokens.look.level));
    byId('part-colour').disabled = byId('colour-group').disabled = !enabled;
    byId('colour-name').textContent = enabled ? selected.name : say('choose_colour');
    if (enabled) byId('part-colour').value = selected.colour;
    byId('context-opacity').disabled = !parts.some((s) => s.visible && s.faded);
    const amount = Math.round(scene.contextOpacity * 100);
    byId('context-opacity').value = amount;
    byId('context-value').value = amount + '%';
    byId('context-opacity').setAttribute('aria-valuetext', amount + '%');
  }
}
