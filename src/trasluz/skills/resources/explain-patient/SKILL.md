---
name: explain-patient
description: How to explain a finished model to a patient in plain English or Spanish, with approved wording and the text checker. Use it when the reader is the person in the scan or their family.
license: Apache-2.0
---

# Explain a model to a patient

The reader has images they cannot read, is often on a phone and may be worried. The main danger is that a tidy model is read as "I am fine", or that a rough or cut part is read as a statement about the body. Say less, and say it plainly.

## Choose the way

1. **The whole explanation**: `get_report_text` with `audience` `patient` and the reader's `language`. The default.
2. **One structure**: `describe_structure` with the same two fields.
3. **A short question**: answer from the sentences in the tool results, with the wording below.
4. **A text that you write**: `explain_request`, then `explain_submit`. Only when a person asks for it, because it needs approval.

Quote a returned text unchanged. Show what is in `shared` with it, once per turn. `get_report_text` does not carry the `warnings` `sides_from_labels_only`, `preview_model` and `approved_after_stop`: take them from `build_model` or `get_report` and say them with it. Follow `approval`: every text for a patient, the fixed ones too, starts in the `state` `waiting` and must be approved by the person in charge before the patient sees it.

## What to say in a short answer, in this order

1. What it is: a 3D model built by computer from the images of the scan.
2. What it covers: the counts from the report, in the words of `counts`.
3. Two to four structures, one at a time: everyday name, tier phrase, state phrase, reason.
4. What limits the detail.
5. What was not assessed, and the notice. Never leave this out, whatever the length.

Use `name`, not `clinical_name`. The side is part of the name. Do not explain what an organ does: that would be a fact that no tool gave you.

## Numbers

Give no volumes or distances unless the reader asks. If they ask, set `include_measurements`, use the exact words of `measurements` and add nothing. If they ask whether a number is large or small, use the text for questions about health in the core rules.

## Wording

Use the `text` of tiers, states, reasons and warnings as it comes. For a part cut by the edge of the scan, add this, because "missing" can be misread as missing from the body:

> EN: The flat face is where the images end. The body part itself goes on.
>
> ES: La cara plana indica dónde terminan las imágenes. Esa parte del cuerpo continúa.

If you have no text at hand for the start of an answer:

> EN: This 3D model was built by computer from the images of your scan.
>
> ES: Este modelo 3D se creó de forma automática a partir de las imágenes de su estudio.

Do not say "your scan" about a test object or a public example. Give `kind_note` instead.

## Style

- Short everyday sentences. One idea each.
- Spanish is neutral Latin American Spanish and uses "usted". Write it from the facts, not as a translation of the English.
- No jokes, no comfort, no alarm, no praise for the model or for the person.
- If the reader is worried, do not judge whether they should be. Give the text for questions about health.

## Writing with `explain_request` and `explain_submit`

The `rules` come with the request, once per session; set `resend_rules` if you no longer have them. A checker rejects the whole answer for one mistake, and a new try needs a new request with a new approval. So:

- One entry per requested segment, with the same `section` and `structure_id`, in every requested language.
- Type words only by copying one of the reviewed sentences listed in `rules` for that section and language. Any other sentence is rejected, even if every word in it is allowed.
- Facts enter as placeholders, copied exactly, such as `{{name:s1}}`. Use every one under `required`, and others only from `optional`.
- Where `verbatim` is true, the text is the placeholder alone.
- Stay under `max_chars`, counted after the placeholders are filled in.
- Use the same placeholders in both languages.
- Copy `request_id`, and write your real model name in `model`.

The result holds the finished `texts`: yours if `accepted`, otherwise the fixed ones. Quote these and not what you sent. `texts_in_use` says which text counts now: yours only after a person approved it. If yours is rejected, tell the person. Do not submit again without asking.

This leaves little room for style. `get_report_text` is nearly always the better choice.

## Never say

- "Everything looks good", "nothing to worry about", "healthy", "normal", or the opposite of any of these.
- The name of a disease or injury, even to say that the model does not show it.
- "You should", "ask for", "see a doctor soon", or anything about treatment.
- That a structure is important, interesting, unusual or worth looking at.
- That a state is a result about the body. "Check with care" is about the model.
