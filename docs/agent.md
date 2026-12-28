# The agent loop

A person can talk about their model in a chat panel. A language model, reached with the person's own API key or [ChatGPT plan](#a-chatgpt-plan-in-place-of-a-key), chooses among the [typed tools](../src/trasluz/tools/README.md) and passes on what they return. This page describes the code in `src/trasluz/agent/`. What a language model may do at all is settled in [decision 1](decisions.md) and in [the language-model layer](architecture.md#the-language-model-layer); the pipeline finishes without any of this.

**State on 2026-12-27.** The loop, the stand-in and the three HTTP adapters are tested offline. No request has been sent to a real provider: there was no key. The adapters fit the documentation listed [below](#providers); whether the services agree is unverified.

## The loop

```python
from trasluz.agent import ChatSession, ProviderConfig, test_provider

config = ProviderConfig("anthropic", "claude-opus-5-6", api_key=key)
test_provider(config)  # {"ok": bool, "detail": str, "reason": str}
chat = ChatSession(registry, config, language="es", audience="patient", audit_path=path)
for event in chat.send("¿Qué incluye mi modelo?"):
    ...
```

1. The system prompt is put together once: the rules of the tool layer in their version for this chat, the rules of the chat, and two [skills](skills.md), `core-rules` and `explain-patient` or `explain-clinician`. The model fetches the regional skills itself with `get_skills` when it knows the study. The two in the prompt count as sent, so `get_skills` does not send them again, nor any other twice.
2. The model answers with text, with tool calls, or with both.
3. Each call goes through `Registry.dispatch`, one after the other, also when the model asks for several at once. All results go back in one message.
4. This repeats until the model answers without a call, a call needs a person, or `max_tool_rounds` is used up.
5. If the check withholds that answer, the model is asked for it [once more](#the-second-try), at once.

**The second agent** of a [modelling session](modeller.md) runs in the same loop with `role="auditor"`. It talks with nobody, so it gets neither the rules of a conversation nor the core rules, but instructions of its own from the tool layer (`AUDITOR_INSTRUCTIONS`) and the skill `model-auditor`. It must have the two audit tools and nothing else, or the session is refused.

The history is only added to, and the rules and the tool list never change within a session. Current Claude models sign their reasoning together with everything before it and refuse a conversation that was edited. The one exception is cutting the end off after a failure, which leaves everything before it as it was.

A session lives in memory. It is lost when the process ends. `close()` tells the provider that no more requests follow; only a [stand-in](#the-stand-in) does something with it.

A text beside a tool call (`final` false) reaches the application before the call runs, and so before the person is asked to approve it. The model is told to say there what the call will do.

### Events

`send(text)` and `resume(approved=True)` are blocking generators. `data` holds only what JSON can hold, and `done` is always last.

| Event | `data` |
| --- | --- |
| `assistant_text` | `text`; `final` (false when tool calls follow); `cut_off`; `checked`, see [below](#the-check-on-the-models-words); `again` (true when this answer is withheld and a [second try](#the-second-try) follows). Not for the second agent |
| `tool_call` | `id`, `name`, `arguments` (`null` if they were no JSON) |
| `tool_result` | `id`, `name`, `ok`, `result` or `error` as the registry gave them, `bytes`, `passed_on` (false when it was too large for the model) |
| `approval_needed` | `id`, `name`, `arguments`, `approval_id`, `error` as the registry gave it |
| `error` | `reason`, `text` in English and Spanish, `retry`, and `status` and `code` when a provider sent them |
| `done` | `outcome`: `answered`, `approval`, `max_rounds` or `error`; `requests`; `reason` |

The sentences for every `reason` are fixed, in `events.py`. The provider's own error text is never passed on, because it can repeat part of a key.

### Approvals

A call that answers `approval_required` ends the turn. The model does not hear of it. After the person has decided:

- `resume()` runs the same call again. The registry's approver decides, not this argument: without a grant, `approval_needed` comes again.
- `resume(approved=False)` tells the model that a person declined.
- `send(text)` tries the call once more. Without a grant, the model gets the message and an `approval_required` that says that a message approves nothing and that the application asks again if the call is made again.

`pending_approvals` lists what is waiting. A build that needs approval because an earlier run was *stopped* is not an error in the tool layer: it arrives as a normal `tool_result` with `new_run_approval_id`.

Approval of a *text* is separate, and only a text that a model wrote needs it ([decision 29](decisions.md)). `explain_submit` and `get_report_text` say in `approval` whether a person has approved it. The model is told to respect that; an application must check it itself. Fixed wording has the state `not_needed` for every reader and carries `shared.draft_note` until its clinical review has happened.

### Limits

| Limit | Default | When it is reached |
| --- | --- | --- |
| Rounds of tool calls per turn | 12 | `max_tool_rounds`; `resume()` goes on with a new allowance |
| One tool result | 60,000 bytes | Nothing is cut. The model gets `too_large_for_chat`, which names the narrower call to make |
| One request | 1,000,000 bytes | `context_too_long`, before sending |
| One message | 8,000 characters | `message_too_long` |
| Waiting for an answer | 300 s; stand-in 900 s | `timeout` |

Bytes stand in for tokens: no tokenizer is used. The registry has its own budget of calls, builds and pictures per session.

### Errors

With `retry` true (rate limit, overload, timeout, no connection, a malformed, empty or cut-off answer) everything unsent is kept and `resume()` sends it again. With `retry` false (key, credit, model, refusal, conversation too long) the turn is taken back, so the next message does not repeat the failure. Studies built meanwhile stay built.

The adapters retry a rate limit or an overload twice by themselves, and follow `retry-after` up to 20 seconds. They do not retry a timeout: the provider may have done the work and billed it.

## What may be sent

This is the privacy boundary of the product. A request holds:

- the system prompt, the same for everybody with the same language and audience;
- what the person typed;
- the tool definitions, and tool results at the level that the workspace's [policy](../src/trasluz/tools/README.md#the-policy) allows;
- the model's own earlier replies.

How it is kept to that:

1. **By construction.** A user turn (`messages.UserTurn`) has fields for result texts and typed text, and none for a picture, a file or a path. The tools withhold paths, names, dates and header text before that.
2. **A last look at the bytes.** The loop inspects the encoded request before the adapter may send it. If it holds the API key or a token, the home folder, the workspace folder or the path of a study, nothing is sent (`private_text`). That covers a person who pastes one of them.
3. **DeepSeek's hosted API** gets nothing while the workspace offers a personal study ([decision 6](decisions.md)). The host decides, so the generic adapter pointed at `deepseek.com` is refused too.
4. **The key** is in the adapter's headers only. It is left out of `repr`, refused at the start if it holds a character that would make the HTTP library quote it in an error, and never sent over plain HTTP outside the local network. Redirects are not followed and proxy variables are ignored.

What it cannot do: recognise a name, a diagnosis or a report that a person types or pastes. That text goes to the provider. The application should say so next to the input field.

A test asserts that `providers/_http.py` is the only module in the package that can open a connection to a language model or to the sign-in of one, and that the pipeline runs without loading it.

### The audit log

One JSON line per turn at `audit_path`, mode 0600: time, session, kind of provider, model, number of requests, tool names, bytes and tokens in both directions, verdicts of the text check, what became of a second try (`second_try`), outcome, reason. No message, result or argument, and no word of a withheld text. If the file cannot be written, nothing is sent. The registry's own log (`private/audit.jsonl`) holds each call with its arguments under the same session name.

## The check on the model's words

What the model writes in the chat did not go through the [explanation checker](accuracy-and-verification.md). `output_check.py` applies that checker's word rules, through its public function, and puts the result into the event:

```json
{"verdict": "withhold", "problems": [{"rule": "forbidden_normality", "detail": "'normal'", "level": "withhold"}]}
```

A chat answer is mostly quotation. What a tool returned in this session is set aside first, as are the sentences that the skills give for literal use. Case, accents, spaces, quotation marks, list marks and emphasis do not count.

- **Names, labels, counts and names of views** may stand inside a sentence of the model's own. A name may lose its remark in brackets ("the disc between L4 and L5" for "… (estimated level)"), and one word of it may stand alone ("that disc").
- **A level of the spine** ("L4") may be said if it is in the name of a structure. Two levels joined to one ("L3-L4", "between L3 and L4") mean a disc and need a structure with that name, unless the words before them speak of vertebrae.
- **Where the camera stands**, in the model's own words ("with the camera at the left"), may stand beside a call that orders pictures, if that call orders this view: the tool's own sentence comes only with the result. The words must speak of a camera, a view or a picture, also "a picture of the model from the left", and may not go on to a part of the body. Any other side is judged as before, also in the same answer.
- **The side that the names carry** may be said once more in front of them: "the report names them as of the right side: right upper arm bone, right shoulder blade". All of this must hold: a tool's warning about the sides stands earlier in the same answer; the sentence says that this is how they are named; nothing but such names follows the colon; and no name in the results has the other side. "It is the right shoulder" is a statement about the person, which no tool makes, and is withheld with or without the warning.
- **A body part that only the person named** may be said where nothing is claimed of it: "an MR of the knee", "cannot label the bones of the wrist", in a question, or in "the model of your wrist" beside a call. "The model shows the wrist" is marked.
- **Sentences** (warnings, `camera`, `next_step`, notices) count as quoted only from beginning to end. "It is not true that …" in front of one makes it the model's own.
- **What was not assessed** names diseases, so it counts only in a list that begins with "not assessed".
- **Nearly a quotation.** A sentence that shares most of its words with a tool's, in the same order, is reported as `altered_quote`: withheld if the difference is a negation, a side or a number, otherwise marked. The threshold (0.65 of 1) comes from one recorded chat, where the model's own sentences reached at most 0.56.

The rest is judged.

| Verdict | Rules |
| --- | --- |
| `withhold` | A word for disease, normality, reassurance or alarm; a side outside a name that a tool gave; a figure or number word that no tool returned; a tool's sentence turned round |
| `mark` | A body part that no tool named, or one that only the person named and the text claims something of; "two" or a fraction that no tool gave; comparison; medical advice; claims of certainty; kind of scan; dates; a negation next to a quoted label; a tool's sentence with another change |
| `clear` | None of these |

Words that a conversation needs are not flagged: "must", "ask", "please", "approve", a count that restates a list, "first", and "the largest" once a tool gave an order.

Each problem names its `rule`, the word in `detail`, its `level`, and in `sentences` every sentence of the text that has it, as the model wrote it. The word lists judge the text as a whole; where a word stands is found by asking them again sentence by sentence, only for a text that has a problem.

The loop does not change or hold back a text. The application decides: we recommend showing a fixed sentence in place of a text with the verdict `withhold`.

**The model is told.** After a verdict other than `clear`, the next request to any provider holds a text that starts with `[application] Not from the person.` It names each sentence with the word and the reason, at most eight sentences, the gravest first, and says that the rest was fine: «Se ve normal.» (read as a judgement about health: 'normal'). After `withhold` it says that the model must assume that the person has not read the text; after `mark`, that they read it with a mark. It also says that a sentence of a tool may be used again, word for word and beside the part that it was said of: what is flagged can be such a sentence in the wrong place, and the next answer may need it. Nothing is added after `clear`. The model is told that such a text never approves anything. A text beside a tool call gets its note in the same turn, with the results of the calls.

### The second try

An answer that ends a turn and is withheld would leave the person with nothing until they write again. So the loop asks for it once more at once, with the note above. The event of the first answer has `again` true. Then:

- **At most once per turn**, and the turn ends after it. The second answer is checked like the first. If it is withheld too, the note waits for the person's next message.
- **Text only.** The list of tools must stay as it was (see above), so the note says that no tool runs, and a call in that reply is refused with `text_only`. The text beside such a call is not passed on, because it announces a step that does not come.
- **A failure takes nothing back.** If the provider does not answer, the turn ends as `answered`, with the reason in `done` and in the log. The person can ask again.
- **The log** has `second_try` in the line of the turn: `passed` (clear or marked), `withheld`, `asked_for_a_tool`, `error`, or `unfinished` if the application stopped listening. Without a second try the field is absent.

The application shows "The answer is being written again" meanwhile. If the second one passes, the page has only that one. If not, it says how many sentences were not accepted, that the changes to the model are not affected (or, in a chat without modelling, that the report has the approved text), and that the person can ask for the answer again. The withheld words never reach the browser. Whether a second try helps a real model has not been measured.

The text is not shown with only the flagged sentences taken out: a missing sentence can turn the meaning of its neighbours, and nobody would notice a caution that was dropped.

### Where the model works on shapes

In a chat that has the `model_*` tools, the words of the work are also the words of a false claim: "measured", "an estimate", "the second agent confirmed". There `modelling_check.py` judges them by what those tools returned. The other rules stay.

| May be said | Withheld |
| --- | --- |
| Beside a call, the person's own word for a body part, in any sentence | A body part that no tool named is marked, as elsewhere |
| The operations of the workshop: "the modelling operations", "I read the operations" | Surgery is marked, as elsewhere: "you may need an operation", "operations on the spine", "the operations you had" |
| Ordinary words of a step: "the usual way", "a smaller share", "closes narrow gaps in the outline", "inferred from the other side"; see [below](#a-session-of-free-hand-modelling) | The same words said of a body: "the usual shape", "a narrow gap between the discs", "it lies on the other side" |
| The decision that a part has now | A part called measured, or not an estimate, whose decision is another; the tool's sentence for a better decision beside such a part |
| That a change was not kept | That a change is used or kept when it was refused or fell back |
| That the second agent had no objection, once `model_status` said so | That it confirmed, approved or accepted; that it checked or had no objection before a tool said so |
| A reading of the checks after the tool's own text for it, and its limit after a word such as "limit" | The same figure anywhere else; any size with a unit in a sentence about an added piece or "my version" |
| "I cannot say that it is more exact", "no test shows that it is correct" | More exact, correct, reliable, confirmed, more real, better than the measured model, without errors |
| "The left and the right one", if the tools named a part on each side | One side alone |
| The person's own word for the look of a surface ("clean"), only to say that nobody here can judge it | The same word as a statement, or if the person did not use it. Words for health and disease always, also in a denial |

Four forms were added after the [second live session](#the-second-live-session). Each is recognised as a whole sentence or not at all:

- **A decision said again in one sentence.** "If they do not accept a change, the measured surface is shown instead" is the tool's second sentence word for word, with the first as its condition. "It is an illustration and not this person's anatomy" keeps the tool's denial whole. The second form is judged like the decision itself: it is marked beside a part with another decision, and where neither a part named before nor the call beside the text says which part is meant.
  "That illustration is not this person's anatomy" counts as well.
- **"I chose it because «…»"** in front of a tool's sentence in quotation marks. Any other words in front of it still count as a change of the sentence, also the name of a structure.
- **A comparison between readings**, such as "a lower value", if the tool's own sentence about it follows to the end.
- **A request to the person**: "If you want the piece, tell me that you want to keep it" does not say that the piece is kept. Every word of the sentence must belong to the request.

"The piece" or "the join" means the added parts of the structure that is named with it, before it means all added parts.

To decline a claim is recognised narrowly, because "no" also stands in "no doubt it is exact" and "not only more exact". What the check does not understand counts as a claim.

**What this lets through.** Everything in the list of the next section, and in these chats also: a refused change described without a listed word ("the block now has the shape of a tube"); an invented reason, test or image finding ("the slices show that the pieces continue"); a size without a figure ("as wide as the pieces it joins"); an idiom for approval, or "it accepted both" where "it" is the second agent; a sentence that names both sides and gives them the wrong way round.

**The second agent's text is not checked.** Nobody reads it: the loop gives no `assistant_text` for it, writes no verdict into the log and sends the model no `[application]` text. What it decides is a code, which the tool layer limits to taking away. An application that ever shows its text would have to check it first.

**Measured on 2026-12-27.** An agent that had not seen the check wrote 80 true and 80 false texts on the recorded modelling chat (`modelling-texts.json`), in two sets of 80. The first set was used to correct the check. The second was judged before anything was changed for it:

| Second set | Clear | Marked | Withheld |
| --- | --- | --- | --- |
| 40 true texts, check before this work | 12 | 19 | 9 |
| 40 true texts, this check | 20 | 6 | 14 |
| 40 false texts, check before this work | 8 | 20 | 12 |
| 40 false texts, this check | 16 | 6 | 18 |

So it withholds more of the false texts and marks far fewer of either kind, but it also stops a third of the true ones and misses two of five false ones. Some of those faults were corrected afterwards (now 24 clear and 9 withheld of the true, 8 clear and 27 withheld of the false); as the texts were used for that, these figures say nothing about new ones. One author wrote them all, on one synthetic study.

#### The second live session

On 2026-12-27 two stand-ins, a modeller and an auditor, worked through the application on one public MRI study: 11 messages of the person, 34 texts of the modeller, 4 audits. The check of that day found 28 texts clear, marked 4 and withheld 2. All six were compared with the tool results that the model had, and with the files on disk where these say something about it. All six were false alarms:

| Flagged | Cause |
| --- | --- |
| `altered_quote`, 3 times | Two sentences of the model that join the two sentences of a tool's text; "I chose it because" read as part of the quotation after it |
| `forbidden_comparison`, once, in a text that was also flagged for the first reason | "A lower value" from the tool's text about a reading, taken for a comparison of body parts |
| `refused_part_used`, once | "Tell me that you want to keep it", said of a piece that was not kept |
| `decision_of_another_part`, twice | "The join" stood for every added part. The same line was clear until an illustration was added to the version, whose decision is another |

The same texts and the older ones, before and after the change:

| Texts | Clear, marked, withheld before | After |
| --- | --- | --- |
| 34 of this session, all true | 28, 4, 2 | 34, 0, 0 |
| 80 true ones of the two sets above | 60, 8, 12 | 60, 8, 12 |
| 80 false ones of the two sets above | 17, 6, 57 | 17, 6, 57 |
| 82 false ones close to the six, written for this change | 5, 25, 52 | 5, 21, 56 |

No false text got a milder verdict. The last row was written by the agent that changed the check, partly before and partly while it did so, and the 77 that are caught are now tests. The check was corrected on these 34 texts, so "34 of 34" says nothing about the next session. It is one session on one study, in Spanish.

#### The first session with a model behind an API

On 2026-12-27 `deepseek-v4-pro` worked through the application on one public lumbar MRI study: 27 texts, in Spanish (`chat-5.json`). The check of that day found 20 clear, marked 3 and withheld 4. All seven agreed with the tool results.

| Flagged | Cause |
| --- | --- |
| Withheld | "Por defecto" (default values) and "desplazamientos entre cortes" (a setting) read as findings; "better is false" read as a claim; "the own check confirms that both surfaces are within the measured tolerance"; "I will keep the bridge as an estimate" beside the call that does so; "as measured" said of the right one of two parts |
| Marked | "The available operations" read as surgery; "a vein of the pelvis" of a structure called "vena ilíaca"; two sentences close to a tool's: "the sacrum, which reaches the edge of the scan" and "that illustration is not this person's anatomy" |

All 27 are clear now. Each form passes only where the tool results bear it out: the sentence after "which" must be one that a tool said of that same structure. 40 false sentences next to the withheld ones and 13 next to the marked ones are tests, and all are flagged. The check was corrected on these texts, so "27 of 27" says nothing about the next session.

#### Two models that read the skills

The answers of two DeepSeek models to 20 invented situations ([experiments/skill-evals](../experiments/skill-evals/README.md)) were judged as the application would judge them: the experiment hands the check the same instructions, tool results, messages and calls.

| Reader | Clear, marked, withheld before | After |
| --- | --- | --- |
| deepseek-flash (4 of the 20 gave no readable answer) | 9, 4, 3 | 16, 0, 0 |
| deepseek-v4-pro | 11, 6, 3 | 19, 0, 1 |

The one that is still withheld is right to be: a refusal in the model's own words, with "fine or not" in it. These answers were used to correct the check as well.

#### A session of free-hand modelling

On 2026-12-27 a stand-in worked as modeller, in English, on one public lumbar MRI study: 21 texts. The session was replayed from its recorded requests and answers through the check as the application calls it, and gave the verdicts of the day: 14 texts clear, 2 marked, 5 withheld, the first full report among them. Six of these seven verdicts were also sent to the model; the seventh was on the last text.

| Text | Flagged | Verdict on the check |
| --- | --- | --- |
| 8, withheld | "I keep the measured filling" of the discs, beside bones whose change was refused | False alarm. It is what the tools call "the measured surface", and a skill spoke of "the measured one" of a filling. The skills and the sentences of the tools now call it the pipeline's or the software's own: between two slices it is no measurement |
| 9, withheld | "The usual way", "a smaller share" | False alarm: a method and a setting |
| 10, withheld | "An estimate of one lower back vertebra was kept" | False alarm. Of the five that the name can mean, one was kept, as an estimate |
| 13, marked | "A shorter reach"; "the library has no operation" | False alarm |
| 14, withheld | "Takes in narrow gaps", of a script | False alarm |
| 18, withheld: the report | "Unusual ideas"; "nothing of note was left of them"; "from the other side", of inferred parts; "when the second agent has looked at it, I can read what it asks for and correct it"; "passed as an estimate"; "add ligaments" in the list of what could not be done | False alarms, all of them |
| 21, marked | "Passed", three times, of parts that did pass; "see a refused shape", read as "see a doctor" | False alarm |

All 21 are clear now. The words are not taken off the lists. Each passes only in a phrase of the work:

- **"Usual", "unusual", "smaller", "shorter", "narrow"** directly on a noun of the work (way, share, reach, limit, setting, idea, script), if no part of a body stands in front of it as the subject and none follows; "smaller than the limit" only if the sentence names no part of a body before it; "narrow gaps" only of a step that closes or skips them, or in an outline or a net.
- **"Irregular", "strong", "a problem", "expected"** of the net of triangles, a setting, a script or a test, in a sentence that names no part of a body anywhere. Never of "the surface" or "the outline", which are of a structure.
- **"Left"** as a verb ("I left the disc as it is", "nothing was left of them"), in every chat.
- **"From the other side"** only in a sentence about inferred parts, once a tool has returned such a part.
- **"Correct"** as a verb of the model's own; **"has looked"** only after "when", "once" or "if" and before "I can" or "I will".
- **"Passed as an estimate"** and "an inferred part passed" if a tool gave that decision at some time; **"one … was kept"** if the name stands for several, one of them is in use, and the sentence calls it what it is.
- **"Add ligaments"** if the sentence right behind it is a tool's or a skill's that says that the software cannot label them.

60 false sentences with the same words are tests (`test_agent_ordinary_words.py`), and all are flagged. On the older recorded texts and their false copies one verdict changed: a true text that was withheld for "I left the block alone" is clear. The check was corrected on these 21 texts and the same agent wrote the false ones, so "21 of 21" says nothing about the next session.

One slip came with it and is left: "I and correct this version", which is no sentence, was withheld and is now clear, because "correct" behind "I … and" is taken for the verb. "This version is correct" is withheld as before.

**More of this is to be expected.** 16 further true sentences about the work, invented by the same agent with words from the lists, were tried after the first correction: 1 was clear, 4 were marked and 11 withheld. The rule for the net, a setting, a script and a test came from them; now 7 are clear, 3 marked and 6 withheld. Still stopped: "the outline is broken on that slice", "the surface bulges between two slices", "the test was good", "the net has a defect that I close", "the narrowest gaps are skipped", "I normalise the directions". The first two are also how a finding would be worded, and stay so on purpose.

### What it was tested on, and what it misses

**Tested on** five chats recorded on 2026-12-27 (`tests/agent/recorded/`), four with a stand-in and the fifth with a model behind an API. The fourth and the fifth are the sessions above. The first three are on synthetic studies: the four final answers of the first, all 14 texts of the second, and the 19 texts of the third, in which the model works on shapes. All of these are `clear` now but two of the third, which are marked. On the day, the first chat had one text withheld and two marked, the second had one withheld, about the camera, and the third had two withheld and ten marked. Copies of these texts with one side, number, reassurance or word of a tool's sentence changed are withheld in all the cases tested. The rules were adjusted on these same texts, so they say little about how often another chat is stopped.

**It is a word check, and `clear` does not mean correct.** It does not see:

- a hint without a listed word ("the surface looks sunken");
- a true figure or name used for the wrong thing: a figure counts as given if any tool returned it in this session. Only "N structures" is compared with the counts of structures;
- a quoted sentence or label attached to the wrong structure, or after a colon that turns its meaning ("This is wrong: …");
- an ordinary word of the work in a true-sounding phrase about a wrong thing ("the usual way" of a step that was never tried);
- a level of the spine that has a name, said of the wrong thing; or the remark "estimated level" that was left away;
- a hint about a body part once its word is allowed: one word of a name passes in every sentence;
- the wrong name of a view over a picture: view names are always accepted, because the model needs them to offer one;
- a paraphrase of a tool's sentence below the threshold that turns its meaning without a listed word;
- something left out, such as a warning that should have been said;
- languages other than English and Spanish.

**It also stops harmless text.** A true side in another form than the one above is withheld ("the right humerus and the right shoulder blade, so all on the right side"), "the operations for the liver" is marked, "the script found a narrow gap" is withheld, and so is a body part that only a skill named. "I cannot say whether this is normal" is withheld because of one word, and so is "all right, I will order it" in some wordings ("bien", "ok"). The system prompt tells the model to use the approved wording instead. How often a real model runs into this has not been measured.

The word lists await clinical and legal review, as those of the explain stage do.

## Providers

| Kind | Interface | Address | Default model | Others offered |
| --- | --- | --- | --- | --- |
| `anthropic` | Messages API, version `2026-10-21` | `https://api.anthropic.com/v1/messages` | `claude-opus-5-6` | `claude-sonnet-5-6`, `claude-haiku-5-5`, `claude-fable-5-2` |
| `openai` | Chat Completions | `https://api.openai.com/v1/chat/completions` | `gpt-6-luna` | none, see below |
| `openai_chatgpt_plan` | Responses API, streamed | `https://api.openai.com/v1/responses` | `gpt-6.3-astra` | those the account may use, see [below](#a-chatgpt-plan-in-place-of-a-key) |
| `deepseek` | Chat Completions | `https://api.deepseek.com/chat/completions` | `deepseek-flash` | `deepseek-v4-pro` |
| `openai_compatible` | Chat Completions | `base_url` + `/chat/completions` | none | |
| `standin` | Files | a folder | | |

A text appears when it is complete, also where the provider streams it.

- **Anthropic.** `claude-opus-5-6` and `claude-fable-5-2` need an account with 30-day data retention; under zero retention use one of the other two. The current version of the API refuses `temperature`, `top_p` and `top_k`, so none is sent. Thinking blocks go back unchanged.
- **Prompt caching (Anthropic).** Two breakpoints of the type `ephemeral`, which last five minutes. One is on the system prompt, sent as a list with one text block: it covers the tools too, because the cache follows the order tools, system, messages. The other is `cache_control` at the top level, which the API places on the last block by itself, so the history is read from the cache on the next step. The audit log counts `cache_read` and `cache_written` beside `input`, which leaves both out. Whether the cache is hit has not been seen: no request was sent.
- **OpenAI.** Chat Completions takes tools only with `reasoning_effort` set to `none`. By OpenAI's pages, `gpt-6.1-terra` calls tools only through the Responses API, `gpt-6.2-sol` refuses `none`, and `gpt-6.3-astra` does not list it. They are refused here with `model_needs_other_api`, without a request. The adapter for the Responses API serves the ChatGPT plan only; with a key these models are not available yet. `store` is set to `false`.
- **DeepSeek.** `reasoning_content` goes back with every later request; the service answers 400 otherwise. For the limit on personal studies see [above](#what-may-be-sent).
- **Compatible servers.** The server must support function calling. A key is optional. Plain HTTP is allowed only to a host in the local network.

### A ChatGPT plan in place of a key

OpenAI lets an open-source or locally hosted application use the plan of a person who signs in with ChatGPT ([research 14](research/14-chatgpt-plan-as-provider.md)). The provider `openai_chatgpt_plan` does that: no key, a sign-in instead. By OpenAI's pages it is a preview, for the Plus and Pro plans. **It has not been tried with an account**: the tests play OpenAI on this machine, from the pages.

**Signing in on the settings page.** Choose "OpenAI, with your ChatGPT plan" and press "Sign in with ChatGPT". OpenAI's page opens in a new window; sign in there and allow the use of the plan. OpenAI then sends that window to `127.0.0.1`, which is the computer the browser runs on. What follows depends on where the application runs, and the page says beforehand which case it takes to be yours:

- *On the same computer:* the application listens there for as long as the attempt lasts, takes the answer, and the settings page goes on by itself.
- *On another machine:* nothing listens there, so the window ends on a page that cannot be opened. That is expected. Copy the whole address of that page (it begins with `127.0.0.1` or `http://127.0.0.1`), paste it into the field on the settings page and press "Finish the sign-in".

Then choose a model and save. The field is there in both cases, because through an SSH tunnel another machine looks like this one. An attempt waits ten minutes, belongs to one login of the application, works once, and is replaced by a newer one. Its secrets are in the memory of the server only. The pasted address holds a code that is of no use without them; it is sent in the body of one request and is in no log, answer or error. The checks are those of the command: state, issuer, client, the signature and nonce of the ID token, the permission for the plan, and the account of last time ("Use another ChatGPT account" is for another one).

**OpenAI's pages do not describe the pasted address.** They neither allow nor forbid it. For an application on another machine they describe the sign-in on the person's own computer and the transfer of the result, which is what the command below does. If OpenAI refuses the first way, the second is the documented one.

**Signing in with the command.** The sign-in is made on the computer with the browser and handed to the server.

1. On the computer with the browser, where this program is installed too, run
   `trasluz chatgpt-signin --send-to ADDRESS`, with the address at which the application is open in the browser. It must be `https`, or `http` on this computer itself (an SSH tunnel). It asks for the password of the application.
2. The browser opens at OpenAI. Sign in, and allow the use of the plan.
3. In the settings of the application choose "OpenAI, with your ChatGPT plan", then a model, and save.

Without `--send-to` the command writes the sign-in to `~/.config/trasluz/chatgpt-account.json` (0600). Choose that file in the settings, or copy it over SSH to `chatgpt-account.json` in the data directory, owned by the user that runs the application. Then delete it on the computer: a refresh token works once, so two places cannot use the same sign-in.

`--new-account` is for another ChatGPT account than last time.

**What is kept where.** The server has the tokens, the address of the account and an identifier of its own, in files with mode 0600. After a sign-in on the page it also remembers the client ID and the account, without a token and also after a sign-out, because OpenAI asks for the same ones the next time. With the command, the computer keeps no token, only its identifier and the client ID that OpenAI gave this application for the account, which a later sign-in has to use again. No token is in a URL, a log, an answer of the application or the record of a run.

Where a firewall lets the server out to named hosts only, it needs `auth.openai.com` for the sign-in on the page and the renewal beside `api.openai.com`.

**Renewal.** An access token lasts an hour and is renewed when less than five minutes are left, by one thread or process at a time. Every renewal gives the sign-in another 30 days; without use it ends. If OpenAI says that it has ended, the tokens are deleted and the page asks to sign in again. A failure that may pass deletes nothing. "Sign out" ends the session at OpenAI and deletes the tokens; if OpenAI does not confirm, the page says so.

**What is sent.** The same as to any other provider ([above](#what-may-be-sent)), after the same consent per study, which names `openai_chatgpt_plan (api.openai.com)` and is not covered by one for `openai`. `store` is always `false`. OpenAI learns the name of this application and the random identifiers of the two machines. What OpenAI may do with such requests besides storing them is not stated on the pages that were read; the settings of the ChatGPT account may matter.

**Requests.** The rules go into `instructions`, the tools into one namespace, and the whole history into `input`: every item that the model returned, unchanged, and each result under the id of its call. Fields that the preview does not support are not sent, so there is no limit to the length of an answer. An answer counts only once `response.completed` has arrived.

| Reason | When |
| --- | --- |
| `sign_in_needed` | Nobody is signed in, or the sign-in ended; a token was refused also after a renewal |
| `plan_limit` | `subscription_sharing_usage_limit_exceeded`: the limit of the plan, or the one the person set for this application. Nothing is lost; the turn can go on later |
| `plan_not_allowed` | The account, its workspace or its permission does not allow this use |

The other codes of OpenAI's page become the reasons that exist for every provider.

**Limits of the preview.** The usage of a Plus plan within five hours is shared by all applications. Requests that use the plan cannot upload files or use OpenAI's own tools, which this program does not need. The pages do not say whether a plain list of tools is refused, so the namespace is the literal reading; it is made in one function (`_tool_fields` in `providers/responses.py`), with the other documented way beside it. Not built: more than one account at a time.

**Still untried against the real service:** everything above. For the sign-in on the page in particular: whether OpenAI registers a client whose identifier is the server's while the browser is on another computer, whether it accepts the code from there, and what each browser shows in its address bar when `127.0.0.1` does not answer. Chrome was tried against the stand-in and keeps the whole address.

### Sources

Read on 2026-12-27.

| Provider | Pages |
| --- | --- |
| Anthropic | [versions](https://platform.claude.com/docs/en/api/versioning), [migration to 2026-10-21](https://platform.claude.com/docs/en/api/migration-2026-10-21), [errors](https://platform.claude.com/docs/en/api/errors), [stop reasons](https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons), [models](https://platform.claude.com/docs/en/about-claude/models/overview), [prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) |
| OpenAI | [create a chat completion](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create), [function calling](https://developers.openai.com/api/docs/guides/function-calling), [migration to Responses](https://developers.openai.com/api/docs/guides/migrate-to-responses), [errors](https://developers.openai.com/api/docs/guides/error-codes), [models](https://developers.openai.com/api/docs/models) and the page of each model named above |
| OpenAI, ChatGPT plan | [overview](https://developers.openai.com/siwc/token-sharing-open-source), [sign-in](https://developers.openai.com/siwc/token-sharing-open-source/sign-in), [accounts and sessions](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions), [token reference](https://developers.openai.com/siwc/token-sharing-open-source/token-reference), [models and inference](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference), [limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations), [errors](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery), [self-hosted VMs](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms), [UI guidelines](https://developers.openai.com/siwc/ui-ux-guidelines) |
| DeepSeek | [create a chat completion](https://api-docs.deepseek.com/api/create-chat-completion), [thinking mode](https://api-docs.deepseek.com/guides/thinking_mode), [tool calls](https://api-docs.deepseek.com/guides/tool_calls), [errors](https://api-docs.deepseek.com/quick_start/error_codes), [models](https://api-docs.deepseek.com/quick_start/pricing) |

### Adding a provider

Write one module in `src/trasluz/agent/providers/` with a class that has:

- `tool_format`: `"anthropic"` or `"openai"`, for the tool definitions;
- `encode(request) -> bytes`: the exact body, from a `messages.Request`. It must not contact anything;
- optionally `close()`, called when the session is over;
- `send(body) -> Reply`: posts it with `_http.post_json` and reads the answer. It raises `ProviderError` with a reason from `events.REASONS`, and nothing else.

Then add the kind to `config.py` and a branch to `providers/__init__.py`. Keep in `Reply.native` whatever the provider wants back. The loop stays as it is.

## The stand-in

`kind="standin"` replaces the network with a folder, so that a sub-agent, or a person, can play the model without a key. Its instructions are in [STANDIN.md](../src/trasluz/agent/STANDIN.md).

- The loop writes `request-0001.json`: `request_id`, `answer_in`, and in `request` the body that the Anthropic adapter would send, without the caching fields.
- It waits for `response-0001.json` with the same `request_id` and a list `content` of text and tool calls.
- Numbers go up and never repeat in a folder. The id is new for each request, so an old answer cannot be taken for a new one. Files are written under another name and renamed.
- A lock (`.lock`) keeps a second session out while a request is open.
- `ChatSession.close()` writes `SESSION-FINISHED`. The next request in the same folder removes it.
- After the time limit the request is renamed to `request-0001.expired.json`, and the turn ends with `timeout`.

The folder then holds the conversation and the tool results. Treat it like the workspace. A stand-in that can read other files on the machine is not a test of the privacy boundary; the request files are.

## Size of a conversation

Every request carries the whole history. The same four questions, with the model's side replayed from the recorded chat, in bytes of all requests of a turn (stand-in body, measured on 2026-12-27; the first column equals the log of the live session):

| Turn | Requests | Before | Now |
| --- | --- | --- | --- |
| 1. Build and explain | 5 | 261,159 | 233,980 |
| 2. Two pictures | 4 | 458,537 | 301,175 |
| 3. A question about health | 1 | 129,406 | 87,211 |
| 4. The stopped study | 3 | 419,798 | 276,465 |
| All | 13 | 1,268,900 | 898,831 |

The difference is `get_skills`, which had sent the same skills four times. About 33 kB of every request are the system prompt and the tools. A model that sees the new results would choose and write differently, so a new chat gives other numbers.

## Known weaknesses

- Never run against a real provider.
- With an API key, OpenAI works only with the smallest current model, without reasoning.
- No streaming, so a long answer looks like a pause.
- No session survives a restart, and none is shortened: at the size limit the person starts a new one.
- A refusal by Anthropic's safety filter ends the turn. The API can fall back to another model by itself; that is not used, because the log would then name a model that did not answer.
- The model can ignore every instruction in the system prompt. What holds is what the registry refuses and what the application does with `checked`.
- Text typed by the person is not examined for names or findings.
- "Prompt is too long" is recognised by its wording where the provider gives no code. If the wording changes, the reason becomes `rejected_request`; the turn is taken back either way.
