// The chat about one run of a study: consent first, then questions, and a person's yes or no to every
// order of the language model.

import { el } from '../../js/dom.js';
import { get, post, remove } from './api.js';
import { audience } from './mode.js';
import { announce, confirmed, report, usageLink } from './parts.js';
import { has, languageName, said, t } from './strings.js';

export function chatPanel(node, run, { onOrder, onHandIn, onClose, mayScript, auditing, instructions }) {
  const path = `${run}/chat`;
  const log = el('div', { class: 'log', role: 'log', tabindex: '0' });
  const message = el('p', { class: 'problem', role: 'alert' });
  const texts = el('div', { class: 'texts' });
  let state = null;
  let source = null;
  let events = [];
  let busy = false;
  let names = new Map(); // structure id to its name, to say what an order is about
  let input = null;
  let held = null; // the approval of a version that waits until the second agent has finished
  // The view a person chose in the viewer counts more than how the installation is used.
  let level = localStorage.getItem('viewer.mode') ?? audience();

  async function look() {
    message.textContent = '';
    try {
      state = await get(path);
    } catch (error) { report(message, error); node.replaceChildren(message); return; }
    if (state.open && !source) follow();
    draw();
  }

  function draw() {
    const top = el('div', { class: 'chat-head' }, el('h2', {}, t('chat_title')),
      state?.state === 'ready' && events.length > 0
        && el('button', { type: 'button', class: 'quiet', onclick: startAgain }, t('chat_new')),
      el('button', { type: 'button', class: 'quiet', onclick: onClose }, t('chat_close')));
    const parts = !state ? [message]
      : state.state === 'consent_needed' ? [who(), consent(), message]
        : state.state !== 'ready' ? [state.state !== 'no_result' && who(), ...closedFor(state.state), message]
          : [who(), ...conversation()];
    node.replaceChildren(top, ...parts.filter(Boolean));
  }

  /** Which of the models that are set up works here. Nothing to choose with one. */
  function who() {
    const { provider: now, providers } = state;
    if (providers.length < 2 && (now || !providers.length)) return null;
    const select = el('select', {
      id: 'chat-provider', disabled: busy,
      onchange: async () => {
        const chosen = select.value;
        if ((events.length || auditing()) && !await confirmed(t('provider_switch_ask'), t('provider_switch_yes'), { harmless: true })) { draw(); return; }
        stop();
        try { await post(`settings/${chosen}/use`); } catch (error) { report(message, error); }
        await look();
        node.querySelector('#chat-provider')?.focus();
      },
    }, !now && el('option', { value: '' }, t('provider_none')),
    providers.map((p) => el('option', { value: p.id, selected: p.id === now?.id }, `${p.model} · ${t(`provider_${p.kind}`)}`)));
    return el('div', { class: 'chat-who' }, el('label', { for: 'chat-provider' }, t('chat_who')), select);
  }

  function closedFor(why) {
    return [
      el('p', {}, state.text ? said(state.text) : t(`chat_${why}`)),
      why !== 'no_result' && el('p', {}, el('a', { href: '#/settings' }, t('chat_to_settings'))),
    ].filter(Boolean);
  }

  // -- what leaves the server -----------------------------------------------------------------

  function consent() {
    const who = state.provider.recipient;
    const tick = el('input', { type: 'checkbox' });
    const go = el('button', { type: 'button', class: 'main', disabled: true }, t('consent_go'));
    const preview = el('pre', { tabindex: '0' });
    tick.addEventListener('change', () => { go.disabled = !tick.checked; });
    go.addEventListener('click', async () => {
      try { await post(`${path}/consent`, { recipient: who }); await look(); input?.focus(); }
      catch (error) { await look(); report(message, error); }
    });
    return el('div', { class: 'consent' },
      el('h3', {}, t('consent_title')),
      el('p', {}, el('strong', {}, t('consent_receiver', { who }))),
      el('p', {}, t('consent_sent')), el('p', {}, t('consent_kept')), el('p', {}, t('consent_minors')),
      el('details', {
        ontoggle: async () => {
          if (preview.textContent) return;
          try { preview.textContent = JSON.stringify(await get(`${path}/preview`), null, 1); }
          catch (error) { report(message, error); }
        },
      }, el('summary', {}, t('consent_preview')), preview),
      el('label', { class: 'tick' }, tick, el('span', {}, t('consent_tick'))), go);
  }

  // -- the conversation ----------------------------------------------------------------------------

  function conversation() {
    const text = input?.value ?? '';
    input = el('textarea', {
      id: 'question', rows: 2, maxlength: 4000, 'aria-describedby': 'question-note',
      onkeydown: (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(input.value); } },
    });
    input.value = text;
    const levels = el('select', { id: 'chat-level', onchange: () => { level = levels.value; } },
      ['patient', 'clinician'].map((v) => el('option', { value: v, selected: v === level }, t(`chat_${v}`))));
    drawLog();
    return [
      el('p', { class: 'note' }, t('chat_is_ai'), !events.length && ` ${t('chat_not_kept')}`),
      log, texts, message,
      instructions?.()?.length > 0 && el('div', { class: 'recipe-draft' },
        el('p', { class: 'note' }, t('recipe_review')),
        el('button', { type: 'button', disabled: busy, onclick: () => {
          const draft = instructions().map((step, i) => `${i + 1}. ${said(step)}`).join('\n');
          if (input.value.trim()) { message.textContent = t('recipe_clear'); input.focus(); return; }
          input.value = draft;
          input.rows = 7;
          input.focus();
        } }, t('recipe_draft'))),
      el('form', { class: 'ask', onsubmit: (e) => { e.preventDefault(); send(input.value); } },
        el('label', { for: 'question' }, t('chat_message')), input,
        el('p', { class: 'note', id: 'question-note' }, t('chat_goes_to', { who: state.provider.recipient })),
        state.provider.usage_page && el('p', { class: 'note' }, `${t('plan_in_use')} `, usageLink(state.provider.usage_page)),
        el('div', { class: 'actions' },
          el('button', { class: 'main', id: 'send', disabled: busy }, t('chat_send')),
          // Fixed once the conversation has begun.
          !events.length && el('label', { class: 'tick', for: 'chat-level' }, t('chat_level')),
          !events.length && levels)),
    ];
  }

  function drawLog() {
    const lastPerson = events.findLastIndex((e) => e.kind === 'person');
    const shown = events.map((e, i) => entry(e, i, lastPerson)).filter(Boolean);
    if (!events.length) {
      shown.push(el('div', { class: 'examples' }, [1, 2, 3].map((n) => el('button', {
        type: 'button', onclick: () => send(t(`chat_example_${n}`)),
      }, t(`chat_example_${n}`)))));
    }
    // An answer arrives in one piece, so there is nothing to show of it until then.
    if (busy) shown.push(el('label', { class: 'note busy' }, t('chat_busy'), el('progress', {})));
    log.setAttribute('aria-label', t('chat_title'));
    log.replaceChildren(...shown);
    log.scrollTop = log.scrollHeight;
  }

  function entry(e, i, lastPerson) {
    if (e.kind === 'person') return el('div', { class: 'said person' }, el('strong', {}, t('chat_you')), el('p', {}, e.text));
    if (e.kind === 'assistant') {
      if (e.text === null) {
        const why = e.check === 'held' ? t('chat_held') : withheld(e, i);
        return why && el('p', { class: 'said withheld' }, why);
      }
      return el('div', { class: 'said model' }, el('strong', {}, t('chat_ai')), el('p', {}, e.text),
        e.check !== 'clear' && el('p', { class: 'caution' }, t('chat_mark')));
    }
    if (e.kind === 'tool') {
      const name = has(`tool_${e.name}`) ? e.name : 'other';
      const what = t(e.name.startsWith('model_') ? 'tool_worked' : 'tool_looked', { what: t(`tool_${name}`) });
      // Several calls in one answer: which one this is, so that a long wait shows how far it is.
      return el('p', { class: 'note' }, e.of > 1 ? t('tool_place', { what, n: e.number, of: e.of }) : what);
    }
    // What went wrong with a call, in the words of the tool. The loop's own errors have none.
    if (e.kind === 'tool_result') return e.text ? el('p', { class: 'note' }, said(e.text)) : null;
    if (e.kind === 'approval') return approval(e, answerTo(e, i), i > lastPerson);
    if (e.kind === 'error') {
      const last = !busy && !events.slice(i + 1).some((x) => x.kind !== 'done');
      return el('div', { class: 'said problem' }, el('p', {}, e.text ? said(e.text) : t('test_failed')),
        e.code === 'plan_limit' && state.provider?.usage_page && el('p', {}, usageLink(state.provider.usage_page, { class: 'button main' })),
        e.retry && last && el('button', { type: 'button', onclick: () => act(() => post(`${path}/retry`)) }, t('chat_retry')));
    }
    return null;
  }

  /** Why an answer is not here. The model writes one that was stopped a second time by itself: once
   *  that has arrived, there is nothing left to say about the first. */
  function withheld(e, i) {
    const what = e.sentences > 1 ? t('chat_sentences', { n: e.sentences }) : t('chat_one_sentence');
    if (e.check === 'again') {
      const next = events.slice(i + 1).find((x) => ['assistant', 'done'].includes(x.kind))?.kind;
      if (next === 'assistant') return null;
      if (!next) return t('chat_again', { what });
    }
    return [t('chat_withheld', { what }), t(e.modelling ? 'chat_withheld_model' : 'chat_withheld_report'),
      e.final && t('chat_withheld_ask')].filter(Boolean).join(' ');
  }

  /** The same order asked for again has the same id, so only an answer that came after counts. */
  const answerTo = (e, i) => events.slice(i).find((d) => d.kind === 'decided' && d.approval_id === e.approval_id)?.approved;

  function approval(e, answer, current) {
    const a = e.arguments ?? {};
    const sides = a.views ?? [a.preset, a.start].filter(Boolean);
    const list = (ids) => ids.map((s) => names.get(s) ?? s).join(', ');
    const script = e.tool === 'model_script';
    const title = { model_script: 'approval_script', model_submit: 'approval_submit' }[e.tool] ?? 'approval_title';
    const decide = (approved) => () => {
      if (approved && e.tool === 'model_submit' && auditing()) hold(e.approval_id);
      else tell(e.approval_id, approved, e.tool);
    };
    return el('div', { class: 'said approval' },
      el('strong', {}, t(title)),
      e.tool === 'model_submit' ? el('p', {}, t('approval_submit_help')) : script ? el('p', {}, t('approval_script_help'))
        : el('p', {}, t(`tool_${has(`tool_${e.tool}`) ? e.tool : 'other'}`)),
      a.look && el('p', { class: 'note' }, `${t(`look_${a.look}`)}: ${t(`look_${a.look}_about`)}`),
      sides.length > 0 && el('p', { class: 'note' }, t('approval_views', { what: sides.map((v) => t(`view_${v}`)).join(', ') })),
      a.focus?.length > 0 && el('p', { class: 'note' }, t('approval_focus', { what: list(a.focus) })),
      script && !mayScript() && el('p', {}, t('modelling_no_scripts')),
      script && a.structure_ids?.length > 0 && el('p', { class: 'note' }, t('approval_on', { what: list(a.structure_ids) })),
      script && a.hold_out && el('p', { class: 'note' }, t('approval_only_test')),
      script && a.dry_run && el('p', { class: 'note' }, t('approval_dry_run')),
      script && el('pre', { class: 'code', tabindex: '0', 'aria-label': t('approval_script_code') }, a.code),
      a.hide?.length > 0 && el('p', { class: 'note' }, t('approval_hide', { what: list(a.hide) })),
      answer !== undefined ? el('p', {}, t(answer ? 'approval_approved' : 'approval_declined'))
        : !current ? el('p', {}, t('approval_over'))
          : held === e.approval_id ? el('div', { class: 'held' }, el('p', {}, t('approval_held')), el('progress', { 'aria-label': t('audit_running') }),
            el('button', { type: 'button', onclick: () => { held = null; drawLog(); } }, t('approval_take_back')))
            : el('div', { class: 'actions' },
              el('button', { type: 'button', class: 'main', onclick: decide(true) }, t('approval_yes')),
              el('button', { type: 'button', onclick: decide(false) }, t('approval_no'))));
  }

  /** An audit is about the version it was given, so a new one waits for its end. */
  function hold(approval) {
    held = approval;
    announce(t('approval_held'));
    drawLog();
  }

  function tell(approval, approved, tool) {
    held = null;
    return act(async () => {
      try { await post(`${path}/approvals/${approval}`, { approved }); }
      catch (error) {
        if (error.code !== 'audit_running' || tool !== 'model_submit') throw error;
        hold(approval); // it began a moment ago
        onHandIn();
      }
    });
  }

  async function act(what) {
    message.textContent = '';
    try { await what(); if (!source) follow(); }
    catch (error) {
      if (['no_chat', 'provider_changed', 'consent_needed', 'no_provider'].includes(error.code)) { stop(); await look(); }
      report(message, error);
    }
  }

  function send(text) {
    if (busy || !text.trim()) return;
    act(async () => {
      await post(path, { text: text.trim(), language: languageName(), audience: level });
      if (input) input.value = '';
    });
  }

  async function startAgain() {
    stop();
    await act(() => remove(path).then(() => { source = null; }));
    stop();
    await look();
    input?.focus();
  }

  // -- news ---------------------------------------------------------------------------------------------

  function stop() {
    source?.close();
    source = null;
    events = [];
    busy = false;
    held = null;
  }

  function follow() {
    source = new EventSource(`/api/${path}/events`);
    source.onmessage = (e) => {
      const event = JSON.parse(e.data);
      if (event.n !== events.length) return; // seen before a break of the line
      const first = !events.length;
      events.push(event);
      busy = working();
      if (event.kind === 'approval') { announce(t('approval_title')); nameStructures(); }
      if (event.kind === 'tool_result' && event.ok && event.name === 'model_submit') onHandIn();
      if (event.kind === 'assistant' && event.text) announce(event.text);
      if (event.kind === 'tool_result' && event.ok && event.name.startsWith('render_')) onOrder();
      if (['done', 'text_waiting'].includes(event.kind)) lookAtTexts();
      if (first) draw(); else { drawLog(); const b = node.querySelector('#send'); if (b) b.disabled = busy; }
    };
  }

  /** A turn begins with a question, a retry or the last open answer, and ends with 'done'. */
  function working() {
    const last = events.at(-1);
    if (last.kind === 'done') return false;
    if (last.kind !== 'decided') {
      // An answer that had waited for an approval arrives between turns.
      return !(last.kind === 'assistant' && events.at(-2)?.kind === 'done');
    }
    const from = events.findLastIndex((e) => e.kind === 'person');
    return events.every((e, i) => i < from || e.kind !== 'approval' || answerTo(e, i) !== undefined);
  }

  async function nameStructures() {
    if (names.size) return;
    try {
      const { structures } = await get(`${run}/report`);
      names = new Map(structures.map((s) => [s.id, said(s.name)]));
      drawLog();
    } catch { /* the ids are shown */ }
  }

  async function lookAtTexts() {
    let waiting;
    try { ({ texts: waiting } = await get(path)); } catch { return; }
    texts.replaceChildren(...waiting.map(({ approval_id: id, text, what_to_do: help }) => el('div', { class: 'said approval' },
      el('strong', {}, t('text_title')), el('p', { class: 'note' }, said(help)),
      // The whole text, as it would be shown.
      [text.summary, text.limits, ...text.structures.map((s) => s.text),
        ...['not_assessed', 'notice', 'kind_note', 'draft_note', 'ai_label'].map((k) => text.shared[k])]
        .filter(Boolean).map((part) => el('p', {}, part)),
      el('button', {
        type: 'button', class: 'main', onclick: () => act(async () => { await post(`${path}/texts/${id}`); await lookAtTexts(); }),
      }, t('approval_yes')))));
  }

  look();
  return {
    redraw: () => { names = new Map(); draw(); },
    /** The server has ended the conversation. */
    restart: () => { stop(); look(); },
    /** The approval that waited for this goes out now, if its question is still open. */
    auditEnded: () => { if (held) tell(held, true, 'model_submit'); },
    ask: async (text) => { if (!state) await look(); send(text); },
    focus: () => (input ?? node.querySelector('button, input'))?.focus(),
    close: () => { source?.close(); source = null; },
  };
}
