// What this installation can do, the provider for the chat, and the password.

import { el } from '../../js/dom.js';
import { get, post, put, remove, setToken } from './api.js';
import { field, report, told, usageLink } from './parts.js';
import { recipeCard } from './recipes.js';
import { signInPart } from './signin.js';
import { day, said, size, t } from './strings.js';
import { modeCard } from './welcome.js';

const PLAN = 'openai_chatgpt_plan'; // a sign-in with ChatGPT in place of a key
const KINDS = ['anthropic', 'openai', PLAN, 'deepseek', 'openai_compatible', 'standin'];

export function settingsPage({ onMode }) {
  const here = el('section', { class: 'card' }, el('h2', {}, t('here_title')), el('p', { class: 'note' }, t('loading')));
  const provider = el('section', { class: 'card' });
  const node = el('div', { class: 'settings' }, el('h1', {}, t('settings')), modeCard(onMode), recipeCard(), provider, passwordCard(), here);

  get('installation').then((can) => {
    here.replaceChildren(el('h2', {}, t('here_title')), el('ul', {},
      el('li', {}, t(can.segmentation ? 'here_segmentation_yes' : 'here_segmentation_no')),
      el('li', {}, t(can.blender ? 'here_blender_yes' : 'here_blender_no')),
      !can.agent && el('li', {}, t('chat_no_agent')),
      el('li', {}, t('here_disk', { size: size(can.free_bytes) }))));
  }).catch((error) => report(here.lastChild, error));

  // A page that was loaded anew while a sign-in waits goes on with it.
  const load = () => get('settings').then((a) => draw(a, '', a.chatgpt?.attempt === 'waiting' ? PLAN : null))
    .catch((error) => { const p = el('p', { class: 'problem' }); report(p, error); provider.replaceChildren(p); });

  function draw({ provider: now, providers, models, chatgpt }, done = '', chosen = null, wrong = null) {
    let kind = chosen ?? now?.kind ?? '';
    const message = el('p', { role: 'status' }, done);
    const problem = el('p', { class: 'problem', role: 'alert' });
    const names = el('datalist', { id: 'models' });
    const model = field(t('model'), { list: 'models', value: (kind === now?.kind && now?.model) || '', spellcheck: 'false', autocomplete: 'off' });
    const address = field(t('base_url'), { type: 'url', value: now?.base_url ?? '', placeholder: 'https://', autocomplete: 'off' });
    // one-time-code: browsers do not offer to keep it as a password.
    const key = field(t('api_key'), { type: 'password', autocomplete: 'one-time-code', spellcheck: 'false' }, t('key_where'));
    const stored = el('p', { class: 'note' });
    const about = el('p', { class: 'note' });
    const select = el('select', { id: 'provider-kind', onchange: () => { kind = select.value; model.input.value = ''; fit(); } },
      ['', ...KINDS].filter((k) => k !== PLAN || chatgpt).map((k) => el('option', { value: k, selected: k === kind }, t(`provider_${k || 'none'}`))));
    const toPlan = el('button', { type: 'button', onclick: () => { select.value = kind = PLAN; model.input.value = ''; fit(); } }, t('plan_title'));
    const save = el('button', { class: 'main' }, t('save'));
    const test = el('button', { type: 'button', onclick: tryIt }, t('test'));
    const forget = el('button', { type: 'button', class: 'quiet', onclick: drop });
    const plan = chatgpt && planPart(chatgpt, (a, said = '', error = null) => draw(a, said, PLAN, error), problem);
    if (wrong) report(problem, wrong);

    function fit() {
      const signedOut = kind === PLAN && !chatgpt.signed_in;
      model.node.hidden = !kind || kind === 'standin' || signedOut;
      address.node.hidden = kind !== 'openai_compatible';
      key.node.hidden = !kind || kind === 'standin' || kind === PLAN;
      if (plan) plan.hidden = kind !== PLAN;
      toPlan.hidden = !plan || kind === PLAN || chatgpt.signed_in;
      names.replaceChildren(...(models[kind] ?? []).map((m) => el('option', { value: m })));
      if (!model.input.value) model.input.value = models[kind]?.[0] ?? '';
      const same = now?.key_set && now.kind === kind;
      const other = providers.some((p) => p.kind === kind && p.key_set);
      stored.hidden = !same && !other;
      stored.textContent = same
        ? `${now.key_ends ? t('key_is_set', { end: now.key_ends }) : t('key_is_set_short')} ${t('key_keep')}` : other ? `${t('key_is_set_short')} ${t('key_keep')}` : '';
      about.hidden = !['anthropic', 'deepseek'].includes(kind);
      about.textContent = about.hidden ? '' : t(`about_${kind}`);
      save.hidden = !kind || signedOut;
      forget.textContent = t(kind === PLAN ? 'forget_model' : 'forget');
      if (kind === PLAN && !signedOut) offer();
      test.hidden = forget.hidden = !now || now.kind !== kind;
    }

    /** The models of this account. The names above stay if there is no answer. */
    async function offer() {
      try {
        const answer = await get('settings/chatgpt/models');
        if (kind !== PLAN) return;
        if (answer.text) problem.textContent = said(answer.text);
        if (!answer.models.length) return;
        names.replaceChildren(...answer.models.map((m) => el('option', { value: m.slug, label: m.display_name })));
        const slugs = answer.models.map((m) => m.slug);
        const untouched = model.input.value === models[PLAN][0] && now?.kind !== PLAN;
        if (untouched && !slugs.includes(model.input.value)) [model.input.value] = slugs;
      } catch (error) { report(problem, error); }
    }

    async function tryIt() {
      message.textContent = t('testing');
      problem.textContent = '';
      test.disabled = true;
      try {
        const answer = await post('settings/test');
        message.textContent = answer.ok ? t('test_ok') : '';
        if (!answer.ok) problem.textContent = answer.text ? said(answer.text) : t('test_failed');
      } catch (error) { message.textContent = ''; report(problem, error); }
      test.disabled = false;
    }

    async function drop() {
      try { draw(await remove(`settings/${now.id}`), t('saved')); }
      catch (error) { report(problem, error); }
    }

    /** Every model that is set up. One of them answers; the others wait for their turn. */
    const known = () => el('ul', { class: 'files known-models' }, providers.map((p) => el('li', {},
      el('span', {}, el('strong', {}, p.model), ` · ${t(`provider_${p.kind}`)}`,
        p.id === now?.id && el('span', { class: 'note' }, ` · ${t('provider_in_use')}`)),
      p.id !== now?.id && el('span', { class: 'actions' },
        el('button', { type: 'button', onclick: async () => { try { draw(await post(`settings/${p.id}/use`), t('saved')); } catch (error) { report(problem, error); } } },
          t('provider_use'), el('span', { class: 'hidden' }, ` ${p.model}`)),
        el('button', { type: 'button', class: 'quiet', onclick: async () => { try { draw(await remove(`settings/${p.id}`), t('saved')); } catch (error) { report(problem, error); } } },
          t('provider_drop'), el('span', { class: 'hidden' }, ` ${p.model}`))))));

    provider.replaceChildren(el('h2', {}, t('provider_title')), el('p', {}, t('provider_help')),
      ...(providers.length > 1 || (providers.length && !now) ? [known(), el('p', { class: 'note' }, t('providers_help'))] : []),
      el('form', {
        onsubmit: async (e) => {
          e.preventDefault();
          problem.textContent = message.textContent = '';
          try {
            const a = await put('settings', {
              kind, model: model.input.value, base_url: address.node.hidden ? '' : address.input.value,
              api_key: key.input.value.trim(),
            });
            draw(a, t('saved'));
          } catch (error) { report(problem, error); }
        },
      },
      el('div', { class: 'field' }, el('label', { for: 'provider-kind' }, t('provider')), select), toPlan,
      plan, model.node, names, address.node, about, key.node, stored,
      el('div', { class: 'actions' }, save, test, forget), message, problem));
    fit();
  }

  load();
  return { node };
}

/** The sign-in with ChatGPT: how to do it, or who did. redraw gets the settings as they are then. */
function planPart(chatgpt, redraw, problem) {
  const { signed_in: signedIn, ended, email, ends, usage_page: usage } = chatgpt;
  const who = email ?? t('plan_someone');
  const tryTo = (what) => async () => {
    problem.textContent = '';
    try { await what(); } catch (error) { report(problem, error); }
  };
  const command = (more = '') => el('pre', { class: 'code' }, `trasluz chatgpt-signin${more}`);
  if (signedIn) {
    if (localStorage.getItem('app.chatgpt') !== 'told') {
      localStorage.setItem('app.chatgpt', 'told');
      told(t('plan_welcome'), el('p', {}, t('plan_welcome_text')));
    }
    return el('div', { class: 'plan' }, el('p', {}, t('plan_who', { who })), el('p', { class: 'note' }, t('plan_until', { date: day(ends) })),
      el('div', { class: 'actions' }, usageLink(usage), el('button', {
        type: 'button', onclick: tryTo(async () => {
          const a = await remove('settings/chatgpt');
          redraw(a, t(a.revoked ? 'plan_signed_out' : 'plan_not_revoked'));
        }),
      }, t('plan_sign_out'))));
  }
  const file = field(t('plan_choose'), {
    type: 'file', accept: '.json,application/json',
    onchange: tryTo(async () => {
      const [chosen] = file.input.files;
      file.input.value = '';
      let account = null;
      try { account = JSON.parse(await chosen.text()); } catch { /* the server says that it is none */ }
      redraw(await put('settings/chatgpt', { account }));
    }),
  }, t('plan_file'));
  const steps = window.isSecureContext
    ? [signInPart(chatgpt, redraw, problem), el('details', {}, el('summary', {}, t('plan_command')), el('ol', {},
      el('li', {}, t('plan_step_run'), command(` --send-to ${location.origin}`)),
      el('li', {}, t('plan_step_allow')),
      el('li', {}, t('plan_step_back'), ' ', el('button', { type: 'button', onclick: tryTo(async () => redraw(await get('settings'))) }, t('plan_look')))),
    file.node)]
    : [el('p', {}, t('plan_not_secure')), command()];
  return el('div', { class: 'plan' }, el('h3', {}, t('plan_title')), el('p', {}, t('plan_about')),
    ended && el('p', { class: 'problem' }, t('plan_ended', { who })), ...steps);
}

function passwordCard() {
  const old = field(t('password_old'), { type: 'password', autocomplete: 'current-password', required: true });
  const fresh = field(t('password_new'), { type: 'password', autocomplete: 'new-password', required: true });
  const message = el('p', { role: 'status' });
  const problem = el('p', { class: 'problem', role: 'alert' });
  return el('section', { class: 'card' }, el('h2', {}, t('password_title')),
    el('form', {
      onsubmit: async (e) => {
        e.preventDefault();
        message.textContent = problem.textContent = '';
        try {
          setToken((await post('password', { old: old.input.value, new: fresh.input.value })).csrf);
          message.textContent = t('password_saved');
          old.input.value = fresh.input.value = '';
        } catch (error) { report(problem, error); }
      },
    }, old.node, fresh.node, el('button', {}, t('save_password')), message, problem));
}
