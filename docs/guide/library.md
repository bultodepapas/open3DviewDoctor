# Exam library

[Task index](./index.md) · [App API](../app.md#addresses) · [Design](../../DESIGN.md)

## Where state belongs

| Scope | Behavior |
| --- | --- |
| Installation | **My exams** opens on the model. Professional mode groups studies by patient and opens on the report. Switching [mode](../../web/app/js/mode.js) changes presentation. Both modes reach the same records. |
| Study | Uploaded images, name, patient assignment, tags, note and chat consent survive reprocessing. Consent also depends on the recipient. |
| Run | Processing again makes a separate result with a [recipe](../recipes.md) snapshot, report, pictures, chat, modelling permission and audit. Keep the selected run stable when a newer one finishes. |
| Agent version | Candidate edits belong to one run. [Compare](../runs.md#comparing-two-runs) separates agent edits from reconstruction differences. |

## Public GOLD demo

After choosing either mode, select **Explore in 3D** on the demo card. The application shows the experimental spine by itself. Drag to orbit, scroll to zoom or use the arrow keys and +/−. **Layers** controls colour and opacity. **MRI slices** opens selected cropped frames with the current reconstruction outlined. Choose a series, move through the included frames, then use **Slice in 3D**, **Clip at slice** and **Flip** independently. The slider counts the displayed frames. Skipped frames may leave gaps.

The sample is a permissioned public display of experimental geometry and cropped images. Treat it as educational material. A GOLD number identifies an edition. It conveys no clinical validation. The demo is separate from the user's exams, patient records and AI tools. It cannot be reprocessed or used to generate a report.

The card is present by default. Opening it makes the server fetch a [release descriptor](../../src/trasluz/app/demo_release.json) and the corresponding data asset from GitHub over HTTPS. No local study fields or credentials accompany the request. The server checks the SHA-256 digest, caches the display in its data directory and reuses it offline. Checks for newer compatible editions occur on opening the demo, once a day per running service after success. The last verified display remains usable if an update fails.

**Delete demo** removes this installation's cache and records the choice in its data directory across upgrades. The sample stays available to other installations. Private studies and exports are unaffected. The [release procedure](../../experiments/spine-lab/demo/README.md) covers promotion and review.

## Change tags

Edit [upload](../../web/app/js/upload.js), [tag controls](../../web/app/js/tags.js) and [translations](../../web/app/js/strings.js) together. [Server validation](../../src/trasluz/app/server.py) accepts up to eight tags of 32 characters each. It trims, drops blanks and deduplicates without regard to case. Send `tags: []` to clear.

Suggested tags have stable English values and localized labels. Search matches both languages. Preserve custom spelling. Keep tags out of anatomy selection, provider requests and audit logs because they can contain personal text.

Test both modes in English and Spanish. Switch language before upload, filter by a suggestion and a custom tag, then repeat the exam and verify the tags persist.
