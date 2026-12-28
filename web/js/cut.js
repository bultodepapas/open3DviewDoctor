// One set of cut controls for the model and its source grid. Captures use the same
// effective state, including the reason a requested cut has been suspended.
import { byId } from './dom.js';

export function connectCut({ scene, slices, measuredFaces, setPlanes, acquiredPlane, say, revealTools }) {
  let cutting = 0;
  let previousPlane = slices.cutPlane;
  let sign = 0; // Follow the camera until the user fixes a half relative to the chosen grid.

  /** Coalesce slider events. Outside the source, clear the previous plane immediately. */
  function renderCut() {
    if (!byId('cut').checked || slices.cutCoverage !== 'slice') return updateCut();
    if (!cutting) cutting = requestAnimationFrame(updateCut);
  }

  function updateCut() {
    cancelAnimationFrame(cutting);
    cutting = 0;
    const on = byId('cut').checked;
    const status = byId('cut-status');
    const slider = byId('cut-at');
    const kind = byId('cut-kind').value;
    const plane = slices.cutPlane;
    if (plane !== previousPlane) {
      sign = 0;
      previousPlane = plane;
    }
    const coverage = slices.cutCoverage;
    const active = on && coverage === 'slice';
    const clip = kind !== 'plane';
    const oblique = kind === 'oblique';
    const image = kind === 'both' || kind === 'plane';
    byId('cut-choice').hidden = !on;
    byId('cut-axis').value = plane;
    byId('cut-position').hidden = !active || oblique;
    byId('cut-angles').hidden = !active || !oblique;
    slider.disabled = !active;
    byId('cut-lock').checked = Boolean(sign);
    byId('cut-lock').disabled = byId('cut-flip').disabled = !active || !clip;
    status.hidden = !on;
    if (!active) {
      if (scene.cut || scene.sheets.some(({ sheet }) => sheet.visible)) scene.setCut(null);
      byId('cut-image').textContent = '';
      slider.removeAttribute('aria-valuetext');
      status.textContent = on ? say(coverage === 'gap' ? 'cut_gap' : 'cut_outside') : '';
      return;
    }
    const faces = image && clip ? measuredFaces() : [];
    const cut = slices.cut(faces, clip ? scene.tokens.scene.cut.around : 0.65, image);
    if (oblique) {
      cut.oblique = { pivot: slices.point, bounds: slices.volumeCorners() };
      for (const name of ['tilt', 'turn', 'offset']) {
        const input = byId('cut-' + name);
        cut.oblique[name] = input.valueAsNumber;
        const value = input.value + (name === 'offset' ? '%' : '°');
        input.nextElementSibling.value = value;
        input.setAttribute('aria-valuetext', value);
      }
    }
    scene.setCut(cut, { clip, sign });
    const { at, all } = slices.imageAt(plane);
    Object.assign(slider, { max: all - 1, value: at });
    byId('cut-prev').disabled = at === 0;
    byId('cut-next').disabled = at === all - 1;
    const number = say('cut_at', { n: at + 1, all });
    const origin = image ? say('cut_' + slices.cutOrigin) : say('cut_no_image');
    byId('cut-image').textContent = oblique ? '' : (at + 1) + ' / ' + all;
    slider.setAttribute('aria-valuetext', [say(plane), number, origin].join(' · '));
    const action = clip ? say(sign ? 'cut_fixed' : 'cut_auto') : say('cut_sheet');
    const title = oblique ? say('cut_from', { plane: say(plane) }) : say(plane);
    const caption = [title, action, origin].join(' · ');
    if (status.textContent !== caption) status.textContent = caption;
  }

  function chooseCutAxis(plane) {
    if (slices.planes === 'multi') slices.cutAxis = plane;
    else setPlanes(plane);
    renderCut();
  }

  function caption() {
    if (cutting) updateCut();
    if (!byId('cut').checked) return '';

    const index = byId('cut-angles').hidden ? byId('cut-image').textContent :
        [...byId('cut-angles').querySelectorAll('label')].map((label) =>
          label.firstElementChild.textContent + ' ' + label.lastElementChild.value).join(' · ');
    return [byId('cut-status').textContent, index].filter(Boolean).join(' · ');
  }

  byId('cut').checked = false;
  byId('cut-kind').value = 'both';
  byId('cut').addEventListener('change', () => {
    updateCut();
    if (byId('cut').checked) revealTools('cut-choice');
  });
  for (const input of byId('cut-angles').querySelectorAll('input')) {
    input.value = '0';
    input.addEventListener('input', renderCut);
  }
  byId('cut-at').addEventListener('input', (e) => slices.goToImage(slices.cutPlane, Number(e.target.value)));
  byId('cut-prev').addEventListener('click', () => slices.step(slices.cutPlane, -1));
  byId('cut-next').addEventListener('click', () => slices.step(slices.cutPlane, 1));
  byId('cut-axis').addEventListener('change', (e) => chooseCutAxis(e.target.value));
  byId('cut-kind').addEventListener('change', () => {
    updateCut();
    revealTools('cut-choice');
  });
  byId('cut-lock').addEventListener('change', (e) => {
    sign = e.target.checked ? scene.cutSign : 0;
    renderCut();
  });
  byId('cut-flip').addEventListener('click', () => {
    sign = -(sign || scene.cutSign);
    updateCut();
  });
  byId('cut-reset').addEventListener('click', () => {
    sign = 0;
    byId('cut-kind').value = 'both';
    for (const input of byId('cut-angles').querySelectorAll('input')) input.value = '0';
    chooseCutAxis(acquiredPlane());
  });
  byId('cut').disabled = false;
  return { render: renderCut, caption };
}
