// Puts the page together: one state, two linked views, one list.

import { connectWorkspace } from './workspace.js';
import { Appearance } from './appearance.js';
import { connectCut } from './cut.js';
import { byId, el, icon } from './dom.js';
import { detail } from './detail.js';
import { LabelMap } from './labelmap.js';
import { StructureList, aiMark, matching } from './list.js';
import { readNifti } from './nifti.js';
import { Scene3D } from './scene.js';
import { SeriesView } from './series.js';
import { Slices } from './slices.js';
import { ui } from './strings.js';
import { askedBeside, findVersions } from './versions.js';
import { formatNumber } from './wording.js';
import {
  BIG_FILE_MB, MB, askedVersion, firstFew, fits, getFile, getJson, isInferred, openStudy, readAgent, withAgent,
} from './study.js';

/** docs/architecture.md, "Delivery targets". */
const MANY_TRIANGLES = 400_000;

/** How much larger the images are close up. */
const CLOSE_UP = 4;

const state = {
  // What the person chose here before counts more than what the page around the viewer asks for.
  mode: remembered('mode', ['patient', 'clinician'],
    new URLSearchParams(location.search).get('audience') === 'clinician' ? 'clinician' : 'patient'),
  language: remembered('language', ['en', 'es'], navigator.language.startsWith('es') ? 'es' : 'en'),
  selected: null,
  hidden: new Set(),
  opacity: new Map(),
  visibilityEdited: false,
  spineFirst: true, // in an exam of the spine: what is around it is faint
  full: new Set(), // what the person turned on in full nevertheless
  isolated: null, // what was hidden before "show only this"
  marks: false, // the marks of state, slices and cuts, drawn on the model
  version: 'measured', // or 'agent': the model that is drawn. Never remembered: see askedVersion
  inferred: true, // with the agent's version: also what no image confirms
  close: false, // the images near the point only, larger
  bare: false, // the images with nothing drawn on them
  compare: false, // the outlines of two versions on the images
  change: null, // {key, places, at} or {key, words}: where the two are farthest apart
  wholeList: false,
  query: '',
  warnings: new Map(),
};
const styles = { measured: new Appearance(), agent: new Appearance() };
let workspace;
let study;
let scene = null;
let slices = null;
let labels = null;
let list;
let level = null; // the level of detail that is drawn
let switching = false; // to or from the version an agent worked on
let versions = null; // the two that can be compared, see versions.js
const others = new Map(); // the other series that are open, by name

/** Only view settings are kept in the browser. Nothing about the study is. */
function remembered(name, allowed, otherwise = allowed[0]) {
  const value = localStorage.getItem(`viewer.${name}`);
  return allowed.includes(value) ? value : otherwise;
}
const remember = (name, value) => localStorage.setItem(`viewer.${name}`, value);

const say = (key, values) => ui(key, state.language, values);
const find = (key) => study.structures.find((s) => s.key === key) ?? null;
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** A structure with everything the views need to know about it now. */
function describe(s) {
  const everyday = state.language === 'es' ? s.name_es : s.name_en;
  const name = state.mode === 'clinician' && state.language === 'en' ? s.clinical_name : everyday;
  const drawn = isDrawn(s);
  const whole = name.charAt(0).toUpperCase() + name.slice(1);
  const kind = isInferred(s.ai) ? 'inferred' : s.part_of && (['bridge', 'ghost'].includes(s.ai.role) ? s.ai.role : 'other');
  return {
    ...s,
    name: kind ? `${whole}: ${say(`part_${kind}`)}` : whole,
    drawn,
    visible: drawn && !state.hidden.has(s.key),
    faint: isFaint(s),
    colour: scene?.colourOf(s.key) ?? s.colour,
  };
}

const isDrawn = (s) =>
  s.state !== 'not_reliable' && study.has('model.glb') &&
  (!scene?.structures.size || scene.structures.has(s.key));

/** Around the spine, and not turned on by the person. Its parts by an agent go with it. */
const isFaint = (s) => state.spineFirst && !state.full.has(s.key) && study.around.has(s.part_of ?? s.key);

const drawFaint = () => scene?.setFaint(new Set(study.structures.filter(isFaint).map((s) => s.key)));

/** The spine first, or everything at full strength. Nothing is hidden or removed by either. */
function setSpineFirst(on) {
  state.spineFirst = on;
  state.full.clear();
  drawFaint();
  render();
}

// ---- What the person does ------------------------------------------------------------------

function select(key, { jump = true } = {}) {
  const s = find(key);
  if (state.selected !== key) byId('colour-group').checked = false;
  state.selected = s?.key ?? null;
  if (s) {
    workspace?.inspect();
    if (state.hidden.has(key)) setVisible([key], true);
    if (jump && isDrawn(s) && s.tier !== 'D') goToCentre(s);
    const { name } = describe(s);
    byId('live').textContent = `${say('selected', { name })}. ${
      s.ai?.modelled_by_ai ? say(aiMark(s)) : study.wording.state(s.state, state.language)}`;
  }
  scene?.select(state.selected);
  if (state.change?.key !== state.selected) state.change = null;
  render();
}

/** The one point that every view shows, LPS mm. Each goes to its nearest slice, or says that its
 * series does not cover the point. */
function goTo(point) {
  if (slices?.ready) slices.goTo(point);
  else moved(point);
}

/** The point is somewhere else, whoever moved it. */
function moved(point) {
  // Where the slices stand at first says nothing. The ring appears when they are moved.
  if (!slices || slices.settled) scene?.setCursor(point);
  for (const view of others.values()) view.goTo(point);
  if (byId('cut').checked) renderCut();
}

/** A click on the model: that structure, and that very point of its surface. */
function pickIn3D(key, point) {
  select(key, { jump: !point });
  if (point) goTo(point);
}

function goToCentre(s) {
  const centre = labels?.centreOf(s.label) ?? scene?.centreOf(s.key);
  if (centre) goTo(centre);
}

/** A click on an image: the label map says which structure is there. */
function pickAt(point) {
  const label = labels?.labelAt(point);
  const s = label ? study.structures.find((x) => x.label === label) : null;
  // A structure that is not reliable is not shown, so it is not pointed at here either.
  select(s && isDrawn(s) ? s.key : null, { jump: false });
}

function setVisible(keys, visible) {
  for (const key of keys) {
    if (visible) state.hidden.delete(key);
    else state.hidden.add(key);
    scene?.setVisible(key, visible);
  }
  drawFaint();
  state.isolated = null;
}

function turnOn(keys, visible) {
  state.visibilityEdited = true;
  for (const key of keys) state.full[visible ? 'add' : 'delete'](key);
  setVisible(keys, visible);
}

function showOnly(keys) {
  for (const s of study.structures) {
    if (keys.has(s.key)) state.hidden.delete(s.key);
    else state.hidden.add(s.key);
    scene?.setVisible(s.key, keys.has(s.key));
  }
}

function toggleIsolate() {
  if (state.isolated) {
    const before = state.isolated;
    state.isolated = null;
    showOnly(new Set(study.structures.map((s) => s.key).filter((k) => !before.has(k))));
  } else {
    const before = new Set(state.hidden);
    showOnly(new Set([state.selected]));
    state.isolated = before;
  }
  scene?.fit({ glide: true });
  render();
  byId('detail').querySelector('[aria-pressed]')?.focus();
}

function setMode(mode) {
  state.mode = mode;
  workspace?.setMode(mode);
  if (!state.isolated && !state.visibilityEdited) {
    showOnly(shownAtFirst(mode));
    if (state.selected) setVisible([state.selected], true);
  }
  setPlanes(mode === 'patient' ? slices?.cutPlane ?? acquiredPlane() : 'multi');
  render();
  if (!state.isolated && !state.visibilityEdited) scene?.fit();
}

/** An illustration is off until someone turns it on. An inferred part is on with its version. */
const isOff = (s) => (isInferred(s.ai) ? !state.inferred : s.tier === 'D');

/** What is shown when a model is opened. What the AI modelled is never left out
 * without a word, so it is shown with the structure it belongs to. */
function shownAtFirst(mode) {
  const few = firstFew(study.structures, study.around);
  const modelled = new Set(study.structures.filter((s) => s.ai?.modelled_by_ai && !isOff(s))
    .flatMap((s) => [s.key, s.part_of ?? s.key]));
  return new Set(study.structures.filter((s) => !isOff(s))
    .filter((s) => mode !== 'patient' || few.has(s.key) || modelled.has(s.key) || study.around.has(s.part_of ?? s.key))
    .map((s) => s.key));
}

/** The plane the scan was made in: its images are measured, not put together from others. */
function acquiredPlane() {
  const plane = study.report?.source[0]?.orientation;
  return ['axial', 'coronal', 'sagittal'].includes(plane) ? plane : 'axial';
}

function setPlanes(planes) {
  byId('planes').value = planes;
  if (slices?.ready) slices.setPlanes(planes);
}

// ---- Drawing the page ----------------------------------------------------------------------

function render() {
  const { language, mode } = state;
  document.documentElement.lang = language;
  document.body.dataset.mode = mode;
  document.title = say('title');
  for (const node of document.querySelectorAll('[data-ui]')) node.textContent = say(node.dataset.ui);
  for (const node of document.querySelectorAll('[data-ui-label]')) {
    const text = say(node.dataset.uiLabel);
    node.setAttribute('aria-label', text);
    if (node.tagName === 'BUTTON') node.title = text;
  }
  for (const node of document.querySelectorAll('[data-ui-placeholder]')) {
    node.placeholder = say(node.dataset.uiPlaceholder);
  }
  byId('slices-title').textContent = say(mode === 'patient' ? 'source' : 'slices');
  byId('notice').textContent = study.wording.notice(language);
  setSheet(document.body.classList.contains('sheet-open'));
  renderScan();
  renderList();
  renderAppearance();
  renderDetail();
  renderVersion();
  renderLevels();
  renderTrust();
  renderOverlay();
  renderCompare();
  renderSeries();
  renderMessages();
}

function renderScan() {
  const source = study.report?.source[0];
  const words = [
    source?.modality === 'OTHER' ? null : source?.modality,
    source?.sequence,
    source?.orientation && source.orientation !== 'oblique' && say(source.orientation).toLowerCase(),
  ];
  byId('scan').textContent = state.mode === 'clinician' ? words.filter(Boolean).join(' · ') : '';
}

function renderList() {
  const found = matching(study.structures, state.query);
  const few = firstFew(study.structures, study.around);
  const short = state.mode === 'patient' && !state.wholeList && !state.query;
  const listed = short
    ? found.filter((s) => few.has(s.key) || s.key === state.selected || s.ai?.modelled_by_ai) : found;
  const { systems } = study.tokens.anatomy;
  const groups = [...Object.keys(systems), 'phantom'].map((system) => ({
    system,
    name: systems[system]?.label[state.language] ?? say('test_shapes'),
    items: listed.filter((s) => s.system === system).map(describe),
  })).filter((g) => g.items.length);
  list.render(groups, {
    language: state.language, selected: state.selected, wording: study.wording,
    clinician: state.mode === 'clinician',
  });
  byId('no-match').hidden = found.length > 0;
  const more = byId('more');
  more.hidden = state.mode !== 'patient' || Boolean(state.query) ||
    study.structures.length <= few.size;
  more.textContent = short ? say('show_more', { n: study.structures.length }) : say('show_fewer');
}

function renderDetail() {
  const s = find(state.selected);
  byId('detail').replaceChildren(...detail(s && describe(s), {
    study, language: state.language, mode: state.mode, version: state.version,
    opacity: state.opacity.get(state.selected) ?? 1,
    only: Boolean(state.isolated),
    actions: {
      close: () => {
        select(null);
        workspace?.closeDetails();
        byId('grid').querySelector('[tabindex="0"]')?.focus();
      },
      isolate: toggleIsolate,
      opacity: (value) => {
        state.opacity.set(state.selected, value);
        scene?.setOpacity(state.selected, value);
      },
    },
  }));
}

/** Outlines of the final 3D surface on the images, and a tint of the label map. */
function renderOverlay() {
  const clinician = state.mode === 'clinician';
  const views = [...(slices?.ready ? [slices] : []), ...others.values()];
  for (const view of views) {
    view.setBare(state.bare && clinician);
    view.setZoom(state.close && clinician ? CLOSE_UP : 1);
  }
  byId('close-up').checked = state.close;
  if (!views.length) return;
  const everything = !clinician || byId('outlines').checked;
  if (comparing()) {
    const hidden = (s) => state.hidden.has(s.key) || state.hidden.has(s.part_of);
    const both = versions.outlines({
      shown: (s) => !hidden(s) && (everything || [s.key, s.part_of].includes(state.selected)),
      selected: state.selected, colourOf: (s) => scene?.colourOf(s.key) ?? s.colour ?? study.tokens.slice.text,
      second: { colour: study.tokens.slice.text, dash: SECOND_DASH },
    });
    slices?.setOverlay(both, null);
    for (const view of others.values()) view.setOverlay(both);
    return renderCut();
  }
  const outlines = study.structures.map(describe)
    .filter((s) => s.visible && s.tier !== 'D' && scene?.structures.has(s.key))
    .filter((s) => everything || s.key === state.selected)
    .map((s) => ({
      key: s.key, colour: s.colour,
      dash: state.marks && s.state === 'check_with_care' ? study.tokens.slice.outline_check_with_care.dash_px : [],
      selected: s.key === state.selected, surface: surfaceOf(s.key),
    }));
  const chosen = outlines.find((o) => o.selected);
  const label = chosen && find(chosen.key).label;
  slices?.setOverlay(outlines, label ? { label, colour: chosen.colour } : null);
  for (const view of others.values()) view.setOverlay(outlines);
  renderCut();
}

// ---- Two versions on the images ----------------------------------------------------------------

/** The second version's line. Shorter than the dashes of a state, which are off meanwhile. */
const SECOND_DASH = [5, 4];
const comparing = () => state.compare && state.mode === 'clinician' && Boolean(versions?.surfaces);

function renderCompare() {
  byId('two-versions').hidden = !versions;
  makeRoom();
  if (!versions) return;
  byId('compare').checked = state.compare;
  const on = comparing();
  const line = (n) => el('span', { class: `line ${n ? 'second' : 'first'}` });
  byId('two-legend').replaceChildren(...(on ? versions.sides.map(({ name: [key, values] }, n) =>
    el('p', {}, line(n), say(key, values))) : []));
  const s = find(state.selected);
  const places = state.change?.places ?? [];
  byId('change-largest').hidden = byId('change-next').hidden = !on;
  byId('change-largest').disabled = !s || Boolean(state.change?.waiting);
  byId('change-next').disabled = !s || (state.change?.at ?? 0) + 1 >= places.length;
  byId('change-at').textContent = on ? changeWords(s, places) : '';
}

function changeWords(s, places) {
  if (!s) return say('change_choose');
  const { change } = state;
  if (!change) return '';
  const { name } = describe(s);
  if (change.words) return say(change.words, { name });
  return say('change_at', { name, n: change.at + 1, all: places.length, mm: millimetres(places[change.at].mm, 2) });
}

async function setCompare(on) {
  state.compare = on;
  if (on && !versions.surfaces) {
    byId('compare').disabled = true;
    try {
      await versions.load();
      warn('two', null);
    } catch (error) {
      console.warn(error);
      state.compare = false;
      warn('two', 'two_failed');
    }
    byId('compare').disabled = false;
  }
  render();
}

/** Goes to where the two versions of the chosen structure are farthest apart, or to the next such
 * place. The server measures, from the two files. */
async function goToChange(by) {
  const s = find(state.selected);
  if (!s) return;
  const { key } = s;
  if (by && state.change?.places) state.change.at += by;
  else {
    const asked = { key, words: 'change_wait', waiting: true };
    state.change = asked;
    renderCompare();
    let found;
    try {
      const { places, only_in: only } = await versions.places(s.part_of ?? key);
      found = places.length ? { key, places, at: 0 } : { key, words: { a: 'change_only', b: 'change_only', neither: 'change_neither' }[only] ?? 'change_none' };
    } catch (error) {
      console.warn(error);
      found = { key, words: 'change_failed' };
    }
    if (state.change !== asked) return; // something else was chosen meanwhile
    state.change = found;
  }
  renderCompare();
  const place = state.change.places?.[state.change.at];
  if (!place) return;
  // A few millimetres cannot be seen on a whole image. The switch shows that it is a close-up.
  state.close = true;
  renderOverlay();
  goTo(place.point);
}

/** Which two versions there are. They change when an agent hands in another one. */
async function lookForVersions() {
  try {
    versions = await findVersions(study, location);
    warn('beside', null);
  } catch (error) {
    console.warn(error);
    versions = null;
    warn('beside', 'two_failed');
  }
  state.change = null;
  if (versions && state.compare) await setCompare(true);
  else render();
}

// ---- Other series at the same point ------------------------------------------------------------

/** As the report and the lists name a series: by coded facts, and by its number in the exam. */
function seriesName(said) {
  const words = [
    said.modality === 'OTHER' ? null : said.modality, said.sequence,
    said.orientation && said.orientation !== 'oblique' && say(said.orientation).toLowerCase(),
    said.reformat && say('series_reformat'),
  ].filter(Boolean).join(' · ');
  return words ? `${words} (${said.id})` : said.id;
}

const millimetres = (mm, places = 1) =>
  formatNumber(Math.round(Math.abs(mm) * 10 ** places) / 10 ** places, state.language);

/** Where the point lies in a view, in words: image, distance from its middle, thickness. */
function placeWords(view, { place, stack, image }) {
  const thick = { header: 'at_thick', spacing: 'at_spacing', voxel: 'at_voxel' }[stack.from];
  return [
    say('at_image', { view, n: image, all: stack.count }),
    say(place.where === 'gap' ? 'at_gap' : 'at_distance', { mm: millimetres(place.off) }),
    say(thick, { mm: millimetres(stack.thickness, 2) }),
  ].join(' · ');
}

const frameName = (frame) => (frame.plane ? `${say(frame.plane)} ${frame.image}` : `${frame.id} · ${frame.image}`);
const openFrames = () => (state.mode === 'clinician' ? [...others.values()].map((v) => v.frame()).filter(Boolean) : []);

function renderSeries() {
  const [, ...more] = study.manifest.series ?? [];
  const elsewhere = study.manifest.series_elsewhere ?? 0;
  byId('series-choice').hidden = !more.length && !elsewhere;
  byId('series-choice').querySelector('summary').textContent = say('other_series', { n: more.length });
  byId('series-elsewhere').textContent = elsewhere ? say('series_elsewhere', { n: elsewhere }) : '';
  const list = byId('series-list');
  if (list.children.length !== more.length) {
    list.replaceChildren(...more.map((said) => el('label', { class: 'tick' },
      el('input', { type: 'checkbox', value: said.id, onchange: (e) => openSeries(said, e.target.checked) }),
      el('span'))));
  }
  more.forEach((said, n) => { list.children[n].querySelector('span').textContent = seriesName(said); });
  for (const view of others.values()) view.redraw();
}

async function openSeries(said, open) {
  others.get(said.id)?.close();
  others.delete(said.id);
  makeRoom();
  slices?.redraw();
  if (!open) return;
  const view = new SeriesView(said, {
    tokens: study.tokens, onPoint: goTo, onPick: pickAt, onDraw: describeSeries, nameOf: frameName,
    others: () => [...(slices?.frames() ?? []), ...openFrames()],
  });
  others.set(said.id, view);
  makeRoom();
  byId('series-views').append(view.node);
  view.goTo(slices?.point ?? null);
  try {
    view.setVolume(await readNifti(await getFile(said.file, study.manifest.files[said.file])));
  } catch (error) {
    console.warn(error);
    view.failed = true;
  }
  if (others.get(said.id) !== view) return;
  renderOverlay();
  redrawViews();
}

/** Each view shows where the others stand, so all are drawn when one is new or gone. */
function redrawViews() {
  slices?.redraw();
  for (const view of others.values()) view.redraw();
}

/** With other series open, or two versions on them, the images need more room than the model. */
const makeRoom = () => { document.body.dataset.linked = String(others.size > 0 || comparing()); };

function describeSeries(view) {
  const name = seriesName(view.said);
  const { place, stack, said } = view;
  const missed = view.failed ? say('failed') : !view.data ? say('loading', { what: name })
    : view.outside ? say('at_outside') : '';
  view.message.textContent = missed;
  view.message.hidden = !missed;
  view.canvas.setAttribute('role', 'img');
  view.canvas.setAttribute('aria-label', name);
  view.words.textContent = [
    missed || !place ? name : placeWords(name, { place, stack, image: place.slice + 1 }),
    said.moved_mm > 0 && say('series_moved', { mm: millimetres(said.moved_mm) }),
  ].filter(Boolean).join(' · ');
  for (const button of view.stage.querySelectorAll('button')) {
    const text = `${name}: ${say(button.dataset.step === '1' ? 'next' : 'previous')}`;
    button.title = text;
    button.setAttribute('aria-label', text);
  }
}

let cutControls;

function measuredFaces() {
  // A source image on an AI surface would look like confirmation of it.
  return study.structures.map(describe)
    .filter((s) => s.visible && !s.faint && !s.ai?.modelled_by_ai && s.tier !== 'D')
    .map((s) => ({ key: s.key, colour: s.colour, surface: surfaceOf(s.key) }));
}

function renderCut() {
  if (!scene?.structures.size || !slices?.settled) return;
  cutControls ??= connectCut({ scene, slices, measuredFaces, setPlanes, acquiredPlane, say, revealTools });
  cutControls.render();
}

// On phones the list handle is sticky. Keep the last row of controls above it.
function revealTools(id) {
  if (matchMedia('(max-width: 1023px)').matches) {
    requestAnimationFrame(() => {
      const main = document.querySelector('main');
      if (main.scrollHeight <= main.clientHeight) return;
      const panel = byId(id).getBoundingClientRect();
      const model = byId('model').getBoundingClientRect();
      const room = byId('list').getBoundingClientRect().top - main.getBoundingClientRect().top;
      // Prioritise the controls that were just opened, leaving room to see the result.
      const bottom = panel.bottom - main.getBoundingClientRect().top - room;
      const top = model.top - main.getBoundingClientRect().top;
      main.scrollTop += Math.max(top, Math.min(bottom, top + model.height * 0.45));
    });
  }
}

/**
 * What the picture says about trust. How many structures are to be checked is always there, and so
 * is what tells a shape that was not measured. The marks on the model have words when they are on.
 */
function renderTrust() {
  const { language } = state;
  const shown = scene ? study.structures.map(describe).filter((s) => s.visible) : [];
  const measured = shown.filter((s) => !s.ai?.modelled_by_ai);
  const care = measured.filter((s) => s.state === 'check_with_care').length;
  const phrase = study.wording.state('check_with_care', language);
  const line = (sign, text, kind = '') => el('p', { class: kind }, icon(sign), el('span', {}, text));
  const count = care > 0 && line('state-check-with-care',
    say('count_state', { state: phrase, n: care, all: measured.length }));
  const marks = state.marks ? [
    care > 0 && line('state-check-with-care', say('marks_dashes', { state: phrase })),
    measured.some((s) => s.tier === 'B') && line('tier-b', say('marks_lines')),
    measured.some((s) => s.partial) && line('partial', say('marks_cut')),
  ] : [];
  const scheme = styles[state.version].scheme;
  const total = study.structures.filter(isDrawn).length;
  const partial = shown.length < total;
  const visibility = [
    say('visible_count', { n: shown.length, all: total }),
    state.isolated && say('isolated'),
  ].filter(Boolean).join(' · ');
  byId('trust-lines').replaceChildren(...[
    shown.some((s) => s.ai?.modelled_by_ai && s.tier !== 'D') && line('tier-c', say('glass_modelled'), 'ai'),
    shown.some((s) => isInferred(s.ai)) && line('inferred', say('dots_inferred'), 'ai'),
    shown.some((s) => s.tier === 'D' && !isInferred(s.ai)) && line('tier-d', say('glass_illustration'), 'ai'),
    scene && partial && line('eye', visibility),
    scheme !== 'system' && line('layers', say(scheme + '_caption')),
    scene && !state.isolated && aroundLine(partial, shown),
    ...(marks.some(Boolean) ? marks : [count]),
  ].filter(Boolean));
}

/** That something is faint is always said, with the way back beside it. */
function aroundLine(partial, shown) {
  if (!study.around.size) return null;
  const on = state.spineFirst;
  const faint = shown.some((s) => scene.structures.get(s.key)?.faded);
  const compact = document.body.classList.contains('workspace');
  const context = compact || partial || state.selected || state.full.size || state.opacity.size || byId('glass').checked
    ? (faint ? 'context_faint' : 'context_full') : (on ? 'spine_first' : 'all_in_full');
  return el('p', { class: 'around' }, icon('source'),
    el('span', {}, say(context)),
    el('button', {
      type: 'button', id: 'spine-first',
      onclick: () => {
        setSpineFirst(!on);
        byId('spine-first')?.focus();
      },
    }, say(on ? 'show_in_full' : 'spine_only_full')));
}

/** The name under the pointer, and its state if that is not "consistent". */
function showName(key, x, y) {
  const s = key && find(key);
  const box = byId('hover-name');
  box.hidden = !s;
  if (!s) return;
  const words = s.ai?.modelled_by_ai ? say(aiMark(s))
    : s.state === 'consistent' ? '' : study.wording.state(s.state, state.language);
  box.replaceChildren(el('strong', {}, describe(s).name), words && el('span', {}, words));
  box.style.left = `${Math.max(4, Math.min(x + 14, scene.width - box.offsetWidth - 4))}px`;
  box.style.top = `${Math.max(4, Math.min(y + 18, scene.height - box.offsetHeight - 4))}px`;
}

/** The 3D view as a file, with its letters, what is not measured in it, and the notice. */
function savePicture() {
  const caption = cutControls?.caption();
  const picture = scene?.snapshot();
  if (!picture) return;
  const words = [...byId('trust-lines').querySelectorAll('p > span')].map((span) => span.textContent);
  if (caption) words.unshift(caption);
  const lines = [...words, study.wording.notice(state.language)];
  const size = Math.max(13, Math.round(picture.width / 70));
  const page = document.createElement('canvas');
  const g = page.getContext('2d');
  const font = `${size}px system-ui, sans-serif`;
  g.font = font;
  const rows = lines.flatMap((text) => {
    const out = [''];
    for (const word of text.split(' ')) {
      const next = `${out.at(-1)} ${word}`.trim();
      if (g.measureText(next).width > picture.width - 2 * size) out.push(word);
      else out[out.length - 1] = next;
    }
    return out;
  });
  page.width = picture.width;
  page.height = picture.height + Math.round((rows.length + 1) * 1.5 * size);
  g.fillStyle = css('--ui-notice-bg');
  g.fillRect(0, 0, page.width, page.height);
  g.drawImage(picture, 0, 0);
  g.fillStyle = css('--ui-notice-text');
  g.font = font;
  g.textBaseline = 'middle';
  rows.forEach((row, n) => g.fillText(row, size, picture.height + (n + 1.25) * 1.5 * size));
  page.toBlob((blob) => {
    const link = el('a', { href: URL.createObjectURL(blob), download: 'model-3d.png' });
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
  }, 'image/png');
}

const surfaces = new Map();
function surfaceOf(key) {
  if (!surfaces.has(key)) surfaces.set(key, scene.surface(key));
  return surfaces.get(key);
}

function warn(id, key, values) {
  if (key) state.warnings.set(id, () => say(key, values));
  else state.warnings.delete(id);
}

function renderMessages() {
  const triangles = scene?.visibleTriangles ?? 0;
  const count = (n) => n.toLocaleString(state.language);
  warn('heavy', triangles > MANY_TRIANGLES && 'heavy',
    { n: count(triangles), max: count(MANY_TRIANGLES) });
  const texts = [...state.warnings.values()].map((text) => text());
  const box = byId('messages');
  const now = [...box.children].map((p) => p.textContent);
  if (texts.join('\n') !== now.join('\n')) box.replaceChildren(...texts.map((t) => el('p', {}, t)));
}

/** Letters, plane names and buttons, placed on the image they belong to. */
function layoutTiles(tiles) {
  const clinician = state.mode === 'clinician';
  const unsure = (letters) =>
    study.sidesUnsure ? letters.replace(/[RL]/g, '$&?') : letters;
  const box = byId('tiles');
  while (box.children.length > tiles.length) box.lastChild.remove();
  while (box.children.length < tiles.length) box.append(makeTile());
  const [own] = study.manifest.series ?? [];
  const seen = tiles.filter((t) => t.place && !t.outside);
  byId('views-at').replaceChildren(...[
    own && el('p', {}, el('strong', {}, seriesName(own))),
    ...(tiles.some((t) => t.outside) ? [el('p', {}, say('at_outside'))]
      : seen.map((t) => el('p', {}, placeWords(say(t.plane), t)))),
  ].filter(Boolean));
  tiles.forEach((tile, n) => {
    const node = box.children[n];
    node.classList.toggle('outside', tile.outside);
    node.querySelector('.missed').textContent = tile.outside ? say('at_outside') : '';
    Object.assign(node.style, {
      left: `${tile.x}px`, top: `${tile.y}px`, width: `${tile.w}px`, height: `${tile.h}px`,
    });
    node.dataset.plane = tile.plane;
    node.classList.toggle('small', tile.w < 240 || tile.h < 160);
    node.classList.toggle('narrow', tile.w < 130);
    // Use the black margin above the first row when the renderer leaves one.
    // A second row must never put its labels on the images in the row above it.
    node.classList.toggle('first-row', !tiles.some((other) => other.y + other.h <= tile.y
      && other.x < tile.x + tile.w && tile.x < other.x + other.w));
    node.style.setProperty('--above', `${tile.y}px`);
    for (const side of ['left', 'right', 'top', 'bottom']) {
      node.querySelector(`.letter.${side}`).textContent = unsure(tile.letters[side]);
    }
    const name = say(tile.plane);
    node.querySelector('.plane').textContent = clinician ? `${name} ${tile.image}/${tile.images}` : '';
    for (const button of node.querySelectorAll('button')) {
      const text = `${name}: ${say(button.dataset.step === '1' ? 'next' : 'previous')}`;
      button.title = text;
      button.setAttribute('aria-label', text);
    }
  });
}

function makeTile() {
  const step = (by, sign) => el('button', {
    type: 'button', 'data-step': by,
    onclick: (e) => slices.step(e.target.closest('.tile').dataset.plane, Number(by)),
  }, sign);
  return el('div', { class: 'tile' },
    ['left', 'right', 'top', 'bottom'].map((side) => el('span', { class: `letter ${side}` })),
    el('span', { class: 'plane' }), el('p', { class: 'missed' }),
    el('div', { class: 'tile-tools' }, step('-1', '−'), step('1', '+')));
}

// ---- Covers: loading, failure, no model ------------------------------------------------------

/** Lays a message over one of the two views. The other keeps working. */
function cover(id, ...content) {
  const node = byId(id);
  node.replaceChildren(...content);
  node.hidden = content.length === 0;
}

function loading(id, what, names) {
  const bar = el('progress', { max: '1', 'aria-label': say('loading', { what }) });
  const text = el('p', {}, say('loading', { what }));
  const amount = el('p', { class: 'note' });
  cover(id, text, bar, amount);
  return getFiles(names, (got, all) => {
    bar.value = got / all;
    amount.textContent = say('loading_mb', { got: megabytes(got), all: megabytes(all) });
  });
}

const megabytes = (bytes) =>
  (bytes / MB).toLocaleString(state.language, { maximumFractionDigits: 1 });

/** Several files of the study, one after the other, with one count of the bytes. */
async function getFiles(names, onProgress = () => {}) {
  const sizes = names.map((name) => study.manifest.files[name]);
  const all = sizes.reduce((a, b) => a + b, 0);
  const buffers = [];
  let before = 0;
  for (const [n, name] of names.entries()) {
    buffers.push(await getFile(name, sizes[n], (got) => onProgress(before + got, all)));
    before += sizes[n];
  }
  return buffers;
}

function failure(id, error, key = 'failed') {
  console.warn(error);
  cover(id, el('p', { role: 'alert' }, say(key)));
}

const hasWebGL = () => Boolean(document.createElement('canvas').getContext('webgl2'));

function showNoModel() {
  document.body.classList.add('no-model');
  const reasons = study.stopReasons;
  cover('scene-cover',
    el('div', { class: 'refusal', role: 'alert' },
      icon('state-not-reliable'),
      el('h2', {}, say('no_model')),
      el('p', {}, say(reasons.length ? 'no_model_reason' : 'no_model_unknown')),
      reasons.length > 0 && el('ul', { lang: 'en' }, reasons.map((r) => el('li', {}, r)))));
}

// ---- Loading -------------------------------------------------------------------------------

async function loadModel() {
  if (!study.has('model.glb')) return;
  const lightest = study.levels[0];
  const mb = lightest.bytes / MB;
  if (mb > BIG_FILE_MB) {
    await new Promise((resolve) => {
      cover('scene-cover', el('p', {}, say('big_file', { mb: Math.round(mb) })),
        el('button', { type: 'button', onclick: resolve }, say('load_anyway')));
    });
  }
  try {
    if (!hasWebGL()) return failure('scene-cover', new Error('no WebGL 2'), 'no_webgl');
    const buffers = await loading('scene-cover', say('view3d'), lightest.files);
    scene = new Scene3D({
      canvas: byId('model'), compass: byId('compass'), tokens: study.tokens,
      onPick: pickIn3D, onHover: showName,
    });
    const about = await scene.load(buffers, (facts) => find(facts.key));
    level = lightest;
    if (about.fidelity_report_sha256 && about.fidelity_report_sha256 !== study.manifest.report_sha256) {
      warn('report', 'other_report');
    }
    scene.setTheme(css);
    for (const key of state.hidden) scene.setVisible(key, false);
    drawFaint();
    scene.select(state.selected);
    scene.fit();
    useGrid();
    cover('scene-cover');
    renderLevels();
    render();
  } catch (error) {
    scene = null;
    failure('scene-cover', error);
  }
}

/** The finest version that this device should draw smoothly. A phone keeps the lightest. */
function suitedLevel() {
  if (matchMedia('(max-width: 639px), (pointer: coarse)').matches) return study.levels[0];
  return study.levels.findLast((l) => l.triangles !== null && l.triangles <= MANY_TRIANGLES)
    ?? study.levels[0];
}

/** Swaps the surfaces for another version of the same model. The view stays as it is. */
async function useLevel(wanted) {
  if (!scene || switching || wanted === level || state.version !== 'measured') return;
  const choice = byId('surface');
  choice.disabled = true;
  try {
    const buffers = await getFiles(wanted.files);
    if (switching || state.version !== 'measured') return; // another model was chosen meanwhile
    await scene.load(buffers, (facts) => find(facts.key));
    level = wanted;
    surfaces.clear();
    useGrid();
    scene.select(state.selected);
    warn('level', null);
  } catch (error) {
    console.warn(error);
    warn('level', 'level_failed');
  } finally {
    choice.disabled = false;
  }
  render();
}

/** The choice between the versions, with their size, and what a lighter one gives up. */
function renderLevels() {
  const several = study.levels.length > 1 && scene && state.version === 'measured';
  byId('surface-choice').hidden = !several;
  if (!several) return;
  const names = ['level_light', 'level_medium', 'level_full'];
  byId('surface').replaceChildren(...study.levels.map((l, n) => {
    const name = names[n === study.levels.length - 1 ? 2 : Math.min(n, 1)];
    return el('option', { value: l.name, selected: l === level },
      say(name, { mb: megabytes(l.bytes) }));
  }));
  byId('surface-note').textContent = level?.bound_mm > 0
    ? say('level_bound', { mm: formatNumber(level.bound_mm, state.language) }) : '';
}

// ---- The version an agent worked on (docs/decisions.md, 28 and 30) ----------------------------

/** The three choices: measured only, with what the agent modelled, and also with what it inferred. */
async function chooseVersion(value) {
  state.inferred = value !== 'agent';
  const wanted = value === 'measured' ? 'measured' : 'agent';
  if (state.version !== wanted) return useVersion(wanted);
  setVisible(study.structures.filter((s) => isInferred(s.ai)).map((s) => s.key), state.inferred);
  render();
}

/** Swaps the whole model: the measured one, or the one with the agent's accepted changes. */
async function useVersion(wanted) {
  if (!scene || switching) return;
  switching = true;
  renderVersion();
  try {
    const { agent } = study;
    const theirs = wanted === 'agent';
    const structures = theirs ? withAgent(study.measured, agent.record, study.tokens) : study.measured;
    const next = theirs ? null : suitedLevel();
    const buffers = await getFiles(theirs ? agent.files.map((f) => f.name) : next.files);
    const lookOf = (facts) => structures.find((s) => s.key === facts.key);
    if (theirs) await Promise.all(agent.files.map((f, n) => fits(buffers[n], f.sha256)));
    await scene.load(buffers, lookOf, { fresh: true });
    const before = new Set(study.structures.map((s) => s.key));
    level = next;
    state.version = wanted;
    byId('colour-group').checked = false;
    styles[wanted].apply(scene);
    study.structures = structures;
    state.isolated = null;
    surfaces.clear();
    const first = shownAtFirst(state.mode);
    for (const s of structures) {
      if (isOff(s) && (isInferred(s.ai) || !before.has(s.key))) state.hidden.add(s.key);
      else if (s.ai?.modelled_by_ai && first.has(s.key)) {
        state.hidden.delete(s.key);
        state.hidden.delete(s.part_of);
      }
    }
    for (const s of structures) {
      scene.setVisible(s.key, !state.hidden.has(s.key));
      scene.setOpacity(s.key, state.opacity.get(s.key) ?? 1);
    }
    drawFaint();
    if (!find(state.selected)) state.selected = null;
    scene.select(state.selected);
    useGrid();
    warn('version', null);
  } catch (error) {
    console.warn(error);
    warn('version', 'version_failed');
  }
  switching = false;
  render();
}
/** The application says that the agent's version is new, was changed by the audit, or is gone. */
async function lookForAgent() {
  try {
    study.manifest = await getJson('study/manifest.json');
    study.agent = await readAgent(study.manifest);
  } catch (error) {
    console.warn(error);
    return;
  }
  if (state.version === 'agent') await useVersion(study.agent ? 'agent' : 'measured');
  await lookForVersions();
}

/** The choice, and with the agent's version always what it is and what its audit said. */
function renderVersion() {
  if (!switching && document.body.dataset.displayVersion !== state.version) {
    document.body.dataset.displayVersion = state.version;
    window.frameElement?.dispatchEvent(new Event('display-version'));
  }
  byId('version').hidden = !study.agent || !scene;
  const three = Boolean(study.agent?.record.structures.some((s) => s.parts.some(isInferred)));
  for (const input of document.querySelectorAll('input[name=version]')) {
    const inferred = input.value === 'inferred';
    if (inferred) input.closest('label').hidden = !three;
    input.checked = input.value === (three && state.version === 'agent' && state.inferred ? 'inferred' : state.version);
    input.disabled = switching;
    if (input.value === 'agent') {
      input.nextElementSibling.dataset.ui = three ? 'version_with_modelled' : 'version_agent';
      input.nextElementSibling.textContent = say(input.nextElementSibling.dataset.ui);
    }
  }
  const { language } = state;
  const theirs = state.version === 'agent' && study.agent;
  const shapes = study.structures.filter((s) => s.ai?.modelled_by_ai);
  const kindOf = (s) => (isInferred(s.ai) ? 'inferred' : s.tier === 'D' ? 'tier-d' : 'tier-c');
  const legend = (kind, key) => shapes.some((s) => kindOf(s) === kind)
    && el('p', { class: 'mark ai' }, icon(kind), say(key));
  byId('version-note').replaceChildren(...(theirs ? [
    el('p', {}, theirs.record.note[language]),
    el('p', {}, theirs.record.audit_text[language]),
    legend('tier-c', 'legend_modelled'), state.inferred && legend('inferred', 'legend_inferred'),
    legend('tier-d', 'legend_illustration'),
  ].filter(Boolean) : []));
}

async function loadImages() {
  if (!study.has('volume.nii.gz')) return cover('slices-cover', el('p', {}, say('no_volume')));
  try {
    if (!hasWebGL()) return failure('slices-cover', new Error('no WebGL 2'), 'no_webgl');
    const [buffer] = await loading('slices-cover', say('slices'), ['volume.nii.gz']);
    slices = new Slices({
      canvas: byId('images'), overlay: byId('overlay'), tokens: study.tokens,
      onMove: moved, onPick: pickAt, onLayout: layoutTiles, others: openFrames, nameOf: frameName,
    });
    await slices.load(buffer);
    const [own] = study.manifest.series ?? [];
    if (own) {
      const { affine_lps: grid, slice_axis: axis, slice_thickness_mm: thickness } = own;
      slices.setSeries({ direction: axis === null ? null : [0, 1, 2].map((r) => grid[r][axis]), thickness });
    }
    setPlanes(state.mode === 'patient' ? acquiredPlane() : 'multi');
    setUpContrast();
    if (labels) slices.setLabels(labels);
    cover('slices-cover');
    slices.settled = true;
    if (state.selected) goToCentre(find(state.selected));
    renderOverlay();
  } catch (error) {
    slices = null;
    failure('slices-cover', error);
  }
}

async function loadLabels() {
  // Without a model the study was stopped. Its outlines did not pass, so they are not drawn.
  if (!study.has('model.glb')) return;
  if (!study.has('labels.nii.gz')) return warn('labels', 'no_labels');
  try {
    labels = await LabelMap.read(await getFile('labels.nii.gz', 0, () => {}));
    slices?.setLabels(labels);
    useGrid();
    if (state.selected) goToCentre(find(state.selected));
    renderOverlay();
  } catch (error) {
    console.warn(error);
    warn('labels', 'no_labels');
  }
}

/** The grid is the label map's, the one the surfaces were built on. */
function useGrid() {
  if (scene?.structures.size && labels) {
    scene.setGrid(labels.toIndex, labels.shape, study.report?.acquisition.slice_axis);
  }
}

// ---- Controls ------------------------------------------------------------------------------

function setUpContrast() {
  const { low, high, robustLow, robustHigh } = slices.contrast;
  const span = Math.max(robustHigh - robustLow, high - low, 1e-6);
  const level = byId('level');
  const width = byId('window');
  Object.assign(level, { min: robustLow - span / 2, max: robustHigh + span / 2, step: span / 200 });
  Object.assign(width, { min: span / 50, max: span * 2, step: span / 200 });
  const reflect = () => {
    const { low, high } = slices.contrast;
    level.value = (low + high) / 2;
    width.value = high - low;
    if (byId('cut').checked) renderCut();
  };
  reflect();
  slices.nv.onIntensityChange = reflect;
  const apply = () => {
    const [centre, half] = [Number(level.value), Number(width.value) / 2];
    slices.setContrast(centre - half, centre + half);
    if (byId('cut').checked) renderCut();
  };
  level.oninput = apply;
  width.oninput = apply;
}

function setSheet(open) {
  document.body.classList.toggle('sheet-open', open);
  const button = byId('sheet');
  button.setAttribute('aria-expanded', String(open));
  button.textContent = say(open ? 'close_list' : 'open_list');
}

function setTheme(theme) {
  if (theme) document.documentElement.dataset.theme = theme;
  scene?.setTheme(css);
}

function renderAppearance() {
  byId('layers').disabled = !scene;
  if (!scene) return;
  const selected = find(state.selected);
  styles[state.version].render(scene, selected && describe(selected), say);
}

function setUpAppearance() {
  byId('layers').addEventListener('click', (e) => {
    const open = byId('scene').classList.toggle('layers-open');
    byId('layer-settings').hidden = !open;
    e.currentTarget.setAttribute('aria-expanded', String(open));
    if (open) revealTools('appearance');
  });
  byId('palette').addEventListener('change', (e) => {
    const style = styles[state.version];
    style.scheme = e.target.value;
    style.apply(scene);
    render();
  });
  byId('part-colour').addEventListener('input', (e) => {
    styles[state.version].paint(scene, state.selected, byId('colour-group').checked, e.target.value);
    renderAppearance();
    renderList();
    renderOverlay();
    renderTrust();
  });
  byId('reset-colours').addEventListener('click', () => {
    styles[state.version].reset(scene);
    byId('colour-group').checked = false;
    render();
  });
  byId('context-opacity').addEventListener('input', (e) => {
    scene.setContextOpacity(e.target.valueAsNumber / 100);
    renderAppearance();
  });
}

function setUpControls() {
  for (const node of document.querySelectorAll('[data-icon]')) node.append(icon(node.dataset.icon));
  byId('marks').checked = state.marks; // a browser may bring back a tick after a reload
  const radios = (name, act) => {
    for (const input of document.querySelectorAll(`input[name=${name}]`)) {
      input.checked = input.value === state[name];
      input.addEventListener('change', () => act(input.value));
    }
  };
  const setLanguage = (language) => {
    state.language = language;
    remember('language', language);
    render();
    slices?.redraw();
    if (!study.has('model.glb')) showNoModel();
  };
  // Only a person's own choice is kept, not what the page around the viewer asked for.
  radios('mode', (mode) => { remember('mode', mode); setMode(mode); });
  radios('language', setLanguage);
  // The application shows this page inside its own, which has the switches for both.
  const embedded = window.parent !== window;
  document.body.dataset.embedded = String(embedded);
  if (embedded) document.querySelector('main').prepend(document.querySelector('header'));
  if (embedded && study.has('model.glb') && new URLSearchParams(location.search).get('workspace') === '1') {
    workspace = connectWorkspace();
  }
  addEventListener('storage', (e) => {
    if (e.key === 'viewer.language') setLanguage(remembered('language', ['en', 'es']));
    if (e.key === 'viewer.theme') setTheme(remembered('theme', ['light', 'dark'], null));
  });
  setTheme(remembered('theme', ['light', 'dark'], null));
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => setTheme(null));
  byId('theme').addEventListener('click', () => {
    const theme = getComputedStyle(document.documentElement).colorScheme === 'dark' ? 'light' : 'dark';
    remember('theme', theme);
    setTheme(theme);
  });
  byId('sheet').addEventListener('click', () =>
    setSheet(!document.body.classList.contains('sheet-open')));
  byId('search').addEventListener('input', (e) => {
    state.query = e.target.value;
    renderList();
  });
  byId('more').addEventListener('click', () => {
    state.wholeList = !state.wholeList;
    renderList();
  });
  byId('show-all').addEventListener('click', () => {
    state.visibilityEdited = true;
    setSpineFirst(false);
    setVisible(study.structures.filter((s) => !isOff(s)).map((s) => s.key), true);
    scene?.fit();
    render();
  });
  byId('from').addEventListener('change', (e) => {
    scene?.view(e.target.value, { glide: true });
    e.target.value = '';
  });
  for (const button of document.querySelectorAll('[data-turn]')) {
    const [sideways, up] = button.dataset.turn.split(',').map(Number);
    button.addEventListener('click', () => scene?.turn(sideways, up));
  }
  for (const button of document.querySelectorAll('[data-zoom]')) {
    button.addEventListener('click', () => scene?.zoom(Number(button.dataset.zoom)));
  }
  byId('fit').addEventListener('click', () => scene?.fit({ glide: true }));
  byId('save').addEventListener('click', savePicture);
  byId('marks').addEventListener('change', (e) => {
    state.marks = e.target.checked;
    scene?.setMarks(state.marks);
    renderTrust();
    renderOverlay();
  });
  byId('fade').addEventListener('change', (e) => {
    scene?.setFade(e.target.checked);
    renderAppearance();
    renderTrust();
  });
  byId('glass').addEventListener('change', (e) => {
    scene?.setGlass(e.target.checked);
    renderTrust();
  });
  setUpAppearance();
  byId('cut').checked = false;
  byId('planes').addEventListener('change', (e) => {
    setPlanes(e.target.value);
    renderCut();
  });
  byId('outlines').addEventListener('change', renderOverlay);
  byId('close-up').addEventListener('change', (e) => { state.close = e.target.checked; renderOverlay(); });
  byId('bare').checked = false;
  byId('bare').addEventListener('change', (e) => { state.bare = e.target.checked; renderOverlay(); });
  byId('compare').addEventListener('change', (e) => setCompare(e.target.checked));
  byId('change-largest').addEventListener('click', () => goToChange(0));
  byId('change-next').addEventListener('click', () => goToChange(1));
  for (const input of document.querySelectorAll('input[name=version]')) {
    input.addEventListener('change', () => chooseVersion(input.value));
  }
  addEventListener('agent-version', lookForAgent);
  byId('surface').addEventListener('change', (e) =>
    useLevel(study.levels.find((l) => l.name === e.target.value)));
}

async function start() {
  try {
    study = await openStudy();
  } catch (error) {
    console.warn(error);
    byId('messages').append(el('p', { role: 'alert' }, ui('failed_all', state.language)));
    return;
  }
  list = new StructureList({
    grid: byId('grid'),
    onSelect: (key) => {
      select(key);
      setSheet(false);
    },
    // Whoever turns one on wants to see it: from hidden or faint to full, from full to hidden.
    onToggle: (key) => {
      turnOn([key], state.hidden.has(key) || isFaint(find(key)));
      render();
    },
    onToggleGroup: (keys, visible) => {
      turnOn(keys, visible);
      render();
    },
  });
  // Two versions were asked for in the address. They are compared in the full view.
  if (askedBeside(location)) Object.assign(state, { mode: 'clinician', compare: true });
  setUpControls();
  if (study.manifest.withheld.length) warn('withheld', 'withheld', { what: study.manifest.withheld.join(', ') });
  if (study.sidesUnsure) warn('sides', 'side_unsure');
  setMode(state.mode);
  if (!study.has('model.glb')) showNoModel();
  await Promise.all([loadModel(), loadImages(), loadLabels()]);
  if (askedVersion(location) === 'agent' && scene) {
    if (study.agent) await useVersion('agent');
    else warn('version', 'version_failed');
  }
  await lookForVersions();
  renderMessages();
  document.body.dataset.ready = 'true';
  if (scene) await useLevel(suitedLevel());
}

// For tests and for a developer's console. Read-only use: the page never reads it.
window.viewer = {
  state,
  get study() { return study; },
  get scene() { return scene; },
  get slices() { return slices; },
  get labels() { return labels; },
  get level() { return level; },
  get versions() { return versions; },
  others,
  goTo,
};

start();
