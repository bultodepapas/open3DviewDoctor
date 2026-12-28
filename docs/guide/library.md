# Exam library

[Task index](./index.md) · [App API](../app.md#addresses) · [Design](../../DESIGN.md)

## Where state belongs

| Scope | Behavior |
| --- | --- |
| Installation | **My exams** opens on the model. Professional mode groups studies by patient and opens on the report. Switching [mode](../../web/app/js/mode.js) changes presentation. Both modes reach the same records. |
| Study | Uploaded images, name, patient assignment, tags, note and chat consent survive reprocessing. Consent also depends on the recipient. |
| Run | Processing again makes a separate result with a [recipe](../recipes.md) snapshot, report, pictures, chat, modelling permission and audit. Keep the selected run stable when a newer one finishes. |
| Agent version | Candidate edits belong to one run. [Compare](../runs.md#comparing-two-runs) separates agent edits from reconstruction differences. |

## Change tags

Edit [upload](../../web/app/js/upload.js), [tag controls](../../web/app/js/tags.js) and [translations](../../web/app/js/strings.js) together. [Server validation](../../src/trasluz/app/server.py) accepts up to eight tags of 32 characters each. It trims, drops blanks and deduplicates without regard to case. Send `tags: []` to clear.

Suggested tags have stable English values and localized labels. Search matches both languages. Preserve custom spelling. Keep tags out of anatomy selection, provider requests and audit logs because they can contain personal text.

Test both modes in English and Spanish. Switch language before upload, filter by a suggestion and a custom tag, then repeat the exam and verify the tags persist.
