// A choice points to an existing result. Only the final action can start another run.
import { el, icon } from '../../js/dom.js';
import { recipeName } from './recipes.js';
import { addressOf, isBusy, lookAt, runName } from './runs.js';
import { t } from './strings.js';

export function representationPicker(study, { version, handedIn, scene, again, current }) {
  const select = el('select', { id: 'representation', 'aria-label': t('representations') });
  const group = (name, choices) => {
    if (choices.length) select.append(el('optgroup', { label: name }, choices));
  };
  const option = (value, label) => el('option', { value }, label);
  const runs = [], agents = [];
  for (const r of study.runs) {
    if (r.state !== 'complete' || !r.has_3d_model) continue;
    const name = '#' + r.run;
    runs.push(option('run:' + r.run, r.recipe ? name + ' · ' + recipeName(r.recipe) : runName(r.run) + ' · 3D'));
    for (const v of study.model_versions?.[r.run] ?? []) {
      const label = t('ai_version_n', { n: v.version }) + ' · ' + name;
      if (v.changed) agents.push(option('ai:' + r.run + ':' + v.version, label));
      if (v.original) agents.push(option('ai:' + r.run + ':' + v.version + 'h', t('as_submitted') + ' · ' + label));
    }
  }
  group(t('run_models'), runs);
  const items = study.representations ?? [];
  function byName(a, b) {
    // Place the base edition before its variations.
    if (b.key.startsWith(a.key + '-')) return -1;
    if (a.key.startsWith(b.key + '-')) return 1;
    return b.key.localeCompare(a.key, 'en', { numeric: true });
  }
  const scenes = (gold) => items.filter((item) => item.key.startsWith('gold-') === gold)
    .sort(byName).map(({ key, label }) => option('scene:' + key, label));
  group('Gold Standard · Blender', scenes(true));
  group(t('lab_models'), scenes(false));
  group(t('agent_models'), agents);
  if (again && !study.runs.some(isBusy)) select.append(option('new', '+ ' + t('process_again') + '…'));
  const active = scene ? 'scene:' + scene : version
    ? 'ai:' + study.run + ':' + version + (handedIn ? 'h' : '') : 'run:' + study.run;
  let shown = active;
  function reflect(value) {
    select.value = shown = value;
    select.title = [t('representations'), select.selectedOptions[0]?.label].filter(Boolean).join(' · ');
  }
  reflect(active);
  select.addEventListener('display-version', ({ detail }) => {
    const latest = study.model_versions?.[study.run]?.[0];
    const number = version || (latest?.changed && latest.version);
    reflect(detail === 'agent' && number ? 'ai:' + study.run + ':' + number + (handedIn ? 'h' : '') : 'run:' + study.run);
  });
  select.onchange = () => {
    const [kind, key, v] = select.value.split(':');
    const requested = select.value;
    select.value = shown;
    if (requested === active && current) current();
    else if (kind === 'new') again();
    else if (kind === 'scene') location.hash = addressOf(study.id, study.run) + '/scene/' + key;
    else if (kind === 'ai') location.hash = addressOf(study.id, key, v);
    else lookAt(study, Number(key));
  };
  return el('label', { class: 'model-picker' }, icon('cube'), t('pick_model'), select);
}
