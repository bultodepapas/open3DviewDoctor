// Reconstruction passes are executed locally. Instructions remain drafts until a person sends one.
import { el, icon } from '../../js/dom.js';
import { get, post, remove, scene } from './api.js';
import { confirmed, field, report, told } from './parts.js';
import { said, t } from './strings.js';

export const recipeName = (item) => item ? `${said(item.name)} · v${item.version}` : t('recipe_unknown');
const button = (label, onclick) => el('button', { type: 'button', onclick }, t(label));

function download(item) {
  const file = new Blob([JSON.stringify(item.recipe, null, 2)], { type: 'application/json' });
  saveFile(file, `recipe-${item.id.slice(0, 12)}.json`);
}

function saveFile(file, name) {
  const href = URL.createObjectURL(file);
  el('a', { href, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

function studioPlan(b, orders = true) {
  const labels = (list, prefix) => list.map((key) => t(`${prefix}_${key}`)).join(', ');
  return el('div', {}, orders && el('strong', {}, t('scene_title')),
    el('p', {}, [t(`layout_${b.layout}`), t(`material_${b.material}`), t('scene_slices', { n: b.slices })].join(' · ')),
    el('p', {}, t('scene_views'), ' · ', labels(b.views, 'view')),
    el('p', {}, t('scene_frame_value', { n: b.frame_percent })),
    orders && el('p', {}, t('scene_looks'), ' · ', b.looks.length ? labels(b.looks, 'look') : t('scene_standard')));
}

export function sceneButton(study) {
  const slice = study.state === 'failed' && study.error?.kind === 'segmentation_unavailable';
  const xr = ['failed', 'refused'].includes(study.state) && study.about?.kinds?.join() === 'XR';
  if (!(slice || xr || (study.state === 'complete' && study.result?.has_3d_model))) return null;
  const open = button('scene_button', async () => {
    if (!study.scene_available) { told(t('scene_title'), el('p', {}, t('error_scene_unavailable'))); return; }
    open.disabled = true;
    try {
      const { recipes } = await get('recipes');
      if (study.recipe && !recipes.some((r) => r.id === study.recipe.id)) recipes.push(study.recipe);
      const picker = el('select', { 'aria-label': t('recipe_label'), onchange: show },
        recipes.map((r) => el('option', { value: r.id, selected: r.id === study.recipe?.id }, recipeName(r))));
      const preview = el('div', {});
      const include = el('input', { type: 'checkbox' });
      function show() {
        const spec = recipes.find((r) => r.id === picker.value).recipe.blender;
        include.checked = false;
        if (xr || slice) preview.replaceChildren(el('p', {}, t('scene_frame_value', { n: spec.frame_percent })));
        else {
          preview.replaceChildren(studioPlan(spec, false));
          if (spec.slices) preview.append(el('label', { class: 'tick' }, include, t('scene_include')));
        }
      }
      show();
      const extra = el('div', { class: 'recipe-plan field' },
        el('p', {}, t(xr ? 'scene_xr' : slice ? 'scene_slice' : 'scene_only')), picker, preview,
        el('p', { class: 'note' }, t('scene_private')));
      if (!await confirmed(t('scene_title'), t('scene_get'), { harmless: true, extra })) return;
      open.textContent = t('scene_work');
      const file = await scene(`studies/${study.id}/runs/${study.run}`, xr || slice || include.checked, picker.value);
      saveFile(file, 'scene.blend');
    } catch (error) {
      const reason = el('p', { class: 'problem' });
      report(reason, error);
      told(t('scene_title'), reason);
    } finally {
      open.disabled = false;
      open.textContent = t('scene_button');
    }
  });
  return open;
}

function plan(item) {
  const { reconstruction: r, instructions } = item.recipe;
  return el('div', { class: 'recipe-plan' },
    el('strong', {}, t('recipe_local')),
    el('ol', {}, r.passes.map((p) => el('li', {}, t(`pass_${p}`, r)))),
    el('p', { class: 'note' }, t('recipe_checks')),
    studioPlan(item.recipe.blender),
    instructions.length > 0 && el('div', {}, el('strong', {}, t('recipe_manual')),
      el('ol', {}, instructions.map((step) => el('li', {}, said(step)))),
      el('p', { class: 'note' }, t('recipe_review'))),
    button('recipe_download', () => download(item)));
}

export function recipeDetails(item) {
  return el('details', { class: 'recipe-details' }, el('summary', {}, t('recipe_steps')), plan(item));
}

/** Shared by the upload, the rerun dialog and Settings. Retired plans remain repeatable. */
export function recipePicker(items, current, { manage = false, active = null, onBusy = () => {} } = {}) {
  const selected = current ?? items[0].id;
  let choices = [...items];
  if (active && !choices.some((i) => i.id === active.id)) choices.push(active);
  const select = el('select', { 'aria-label': t('recipe_label'), onchange: show });
  const preview = el('div', {});
  const controls = el('div', { class: 'actions' });
  const editor = el('div', {});
  const message = el('p', { role: 'status' });
  const error = el('p', { class: 'problem', role: 'alert' });
  const file = el('input', { type: 'file', accept: '.json,application/json', hidden: true, onchange: read });
  const upload = el('button', { type: 'button', class: 'link', onclick: () => file.click() }, icon('upload'), t('recipe_upload'));
  const node = el('div', { class: 'recipe-picker field' },
    el('div', { class: 'patient-label' }, el('strong', {}, t('recipe_label')), upload),
    select, preview, controls, editor, file, message, error);

  function draw(key) {
    select.replaceChildren(...['recommended', 'historical', 'guide', 'custom'].map((group) => {
      const members = choices.filter((i) => i.group === group);
      return members.length ? el('optgroup', { label: t(`recipe_${group}`) },
        members.map((i) => el('option', { value: i.id }, recipeName(i)))) : null;
    }).filter(Boolean));
    select.value = key;
    show();
  }

  function show() {
    const item = choices.find((i) => i.id === select.value);
    error.textContent = message.textContent = '';
    controls.replaceChildren();
    editor.replaceChildren();
    preview.replaceChildren();
    if (!item) { error.textContent = t('error_recipe_unknown'); return; }
    preview.append(el('p', { class: 'note', 'aria-live': 'polite' }, t(`recipe_hint_${item.group}`)),
      manage ? plan(item) : recipeDetails(item));
    if (manage) {
      controls.append(button('recipe_copy', () => editor.replaceChildren(copyForm(item.recipe, save))));
      if (item.group === 'custom') controls.append(button('recipe_remove', () => drop(item)));
    }
  }

  async function drop(item) {
    if (!await confirmed(t('recipe_remove_ask'), t('yes_delete'))) return;
    try {
      await remove(`recipes/${item.id}`);
      choices = choices.filter((i) => i.id !== item.id);
      draw(choices[0].id);
      message.textContent = t('recipe_removed');
    } catch (e) { report(error, e); }
  }

  function busy(on) {
    select.disabled = upload.disabled = on;
    controls.inert = editor.inert = on;
    onBusy(on);
  }

  async function read() {
    const [picked] = file.files;
    file.value = '';
    if (!picked) return;
    busy(true);
    message.textContent = t('loading');
    let data;
    try {
      if (picked.size > 65536) throw new Error();
      data = JSON.parse(await picked.text());
      if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error();
    } catch {
      busy(false);
      message.textContent = '';
      error.textContent = t('error_recipe_invalid');
      return;
    }
    await save(data);
  }

  async function save(data) {
    busy(true);
    message.textContent = error.textContent = '';
    try {
      const item = await post('recipes', data);
      if (!choices.some((i) => i.id === item.id)) choices.push(item);
      draw(item.id);
      message.textContent = t('recipe_added');
    } catch (e) { report(error, e); }
    finally { busy(false); }
    if (!error.textContent) select.focus();
  }

  draw(selected);
  return { node, value: () => select.value };
}

function copyForm(recipe, save) {
  const r = recipe.reconstruction;
  const name = field(t('recipe_name'), { required: true, maxlength: 56, autocomplete: 'off' });
  const version = field(t('recipe_version'), { required: true, maxlength: 16, value: '1', pattern: '[0-9]+([.][0-9]+){0,2}' });
  const count = (key, max) => field(t(`recipe_${key}`), { type: 'number', min: 1, max, value: r[key], required: true });
  const iterations = count('iterations', 150);
  const outline = count('outline_iterations', 60);
  const passes = ['refine', 'fusion', 'prediction'];
  const ticks = passes.map((p) => el('input', { type: 'checkbox', checked: r.passes.includes(p) }));
  function adjust() {
    for (const tick of ticks.slice(1)) tick.disabled = !ticks[0].checked;
    outline.input.disabled = !ticks[0].checked;
  }
  ticks[0].addEventListener('change', adjust);
  adjust();
  const b = recipe.blender;
  const menu = (key, values) => el('select', { 'aria-label': t(`scene_${key}`) },
    values.map((v) => el('option', { selected: v === b[key], value: v }, t(`${key}_${v}`))));
  const layout = menu('layout', ['groups', 'parts', 'state']);
  const material = menu('material', ['atlas', 'clay', 'glass']);
  const frame = field(t('scene_frame'), { type: 'number', min: 105, max: 180, value: b.frame_percent, required: true });
  const slices = field(t('scene_cards'), { type: 'number', min: 0, max: 3, value: b.slices, required: true });
  function options(key, prefix, values) {
    const inputs = [...new Set([...b[key], ...values])].map((v) =>
      el('input', { type: 'checkbox', value: v, checked: b[key].includes(v) }));
    return {
      node: el('fieldset', { class: 'choice' }, el('legend', {}, t(`scene_${key}`)),
        inputs.map((tick) => el('label', { class: 'tick' }, tick, t(`${prefix}_${tick.value}`)))),
      value: () => inputs.filter((tick) => tick.checked).map((tick) => tick.value),
    };
  }
  const views = options('views', 'view', ['anterior', 'posterior', 'left', 'right', 'superior', 'inferior']);
  const looks = options('looks', 'look', ['atlas', 'crystal', 'through', 'cutaway', 'apart', 'levels', 'layers', 'clay']);
  const warning = el('p', { class: 'problem', role: 'alert' });
  const notes = el('textarea', { rows: 5, maxlength: 3009 }, recipe.instructions.map(said).join('\n'));
  const form = el('form', { class: 'recipe-copy', onsubmit: (event) => {
    event.preventDefault();
    if (!views.value().length || looks.value().length > 3) {
      warning.textContent = t('scene_bounds');
      return;
    }
    warning.textContent = '';
    const text = name.input.value.trim();
    const steps = notes.value.split('\n').map((s) => s.trim()).filter(Boolean);
    save({ format: recipe.format, name: { en: text, es: text }, version: version.input.value,
      reconstruction: { passes: [...passes.filter((p, i) => ticks[i].checked && !ticks[i].disabled), 'surface'],
        iterations: iterations.input.valueAsNumber, outline_iterations: outline.input.disabled ? 60 : outline.input.valueAsNumber },
      blender: { frame_percent: frame.input.valueAsNumber, layout: layout.value, material: material.value, slices: slices.input.valueAsNumber,
        views: views.value(), looks: looks.value() },
      instructions: steps.map((s) => recipe.instructions.find((step) => said(step) === s) ?? { en: s, es: s }) });
  } }, el('h3', {}, t('recipe_copy')), name.node, version.node,
  el('fieldset', { class: 'recipe-ticks' }, el('legend', {}, t('recipe_local')),
    ticks.map((tick, i) => el('label', { class: 'tick' }, tick, t(`pass_${passes[i]}`)))),
  iterations.node, outline.node, el('h4', {}, t('scene_title')),
  el('label', { class: 'field' }, t('scene_layout'), layout), el('label', { class: 'field' }, t('scene_material'), material),
  frame.node, slices.node, views.node, looks.node, el('p', { class: 'note' }, t('scene_bounds')), warning,
  el('label', { class: 'field' }, t('recipe_manual'), notes),
  el('p', { class: 'note' }, t('recipe_copy_help')),
  el('div', { class: 'actions' }, el('button', { class: 'main' }, t('save')), button('cancel', () => form.remove())));
  queueMicrotask(() => name.input.focus());
  return form;
}

export function recipeCard() {
  const box = el('div', {}, t('loading'));
  get('recipes').then(({ recipes }) => box.replaceChildren(recipePicker(recipes, null, { manage: true }).node))
    .catch((e) => report(box, e));
  return el('section', { class: 'card recipe-card' }, el('h2', {}, t('recipe_title')),
    el('p', { class: 'note' }, t('recipe_about')), box);
}
