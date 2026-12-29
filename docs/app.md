# The application

[Task index](guide/index.md) · [Exam library](guide/library.md) · [Recipe format](recipes.md) · [Blender scenes](guide/blender.md)

One service that takes a study from an upload to a checked 3D model, in a web page ([decision 27](decisions.md)). It is the code in `src/trasluz/app/` and `web/app/`. It adds no way of its own to build or to judge a model: every job goes through the [tool layer](../src/trasluz/tools/README.md) and the pipeline behind it, and every sentence about a result comes from there.

It needs nothing beyond the packages of the pipeline. Test objects work without segmentation weights. Automatic pictures require Blender. Chat requires a configured provider or stand-in. Everything else works in each case, and the page says what is missing.

The [GOLD demo](guide/library.md#public-gold-demo) comes with the library in both modes. On the authenticated API, `GET /api/demo` returns visibility and edition, `POST /api/demo/open` accepts an empty JSON object and returns the verified gzip-encoded JSON, and `DELETE /api/demo` opts this installation out. The two changes require the session token. Opening the demo can contact GitHub from the server. Other library operations do not fetch demo data.

## Start it

For persistent installations on a Linux host or a Proxmox VM, follow the [Compose guide](guide/self-hosting.md) or [Instalación en español](instalacion.es.md). The [user manual](manual.es.md) covers the browser workflow. The direct command below assumes an editable source checkout.

```bash
trasluz app --data /path/to/data
```

It listens on `127.0.0.1:8080`. The first start prints a one-time code; the page asks for it to set the password. `Ctrl+C` or `SIGTERM` ends the service and the job it is running.

| Option | Meaning |
| --- | --- |
| `--data DIR` | Everything the service keeps. One service per directory |
| `--host`, `--port` | Where it listens |
| `--allow-host NAME` | A name it may be reached by, besides `localhost` and addresses. Can be repeated |
| `--behind-https` | A reverse proxy adds TLS: the cookie is then sent over HTTPS only. If the proxy hands requests on under another `Host` and puts the name the browser used in `X-Forwarded-Host`, that name counts as this application's own only when it was given with `--allow-host`; without `--behind-https` the header is ignored |
| `--set-password` | Choose a new password at the terminal and end. The service must be stopped |

From another computer, use an SSH tunnel and open `http://127.0.0.1:8088/`:

```bash
ssh -N -L 8088:127.0.0.1:8080 SERVER
```

| Environment variable | Used for |
| --- | --- |
| `TRASLUZ_TOTALSEG_BIN`, `TRASLUZ_SEG_PYTHON`, `TOTALSEG_HOME_DIR` | The segmentation environment. Usage statistics must be off there |
| `TRASLUZ_GPU_RUN` | A command in front of every job for the graphics card, so that one runs at a time |
| `TRASLUZ_BLENDER` | Blender, if it is not `blender` on the path |

## Two ways of using it

After the first password the page asks one question: "I am looking at my own exams" or "I am a medical professional". The answer belongs to the installation, is kept in `settings.json` and can be changed in the settings. It changes what is shown first. It is not an access level: both ways reach the same studies and the same functions, and changing it changes no study.

| | Own exams | Medical professional |
| --- | --- | --- |
| Start page | "My exams", with the upload as the main action | The patients with their exams, in a table |
| A study opens on | The model, with the explanation in plain words | The report, with the measured numbers first |
| Report and files | One tab, "Details and files" | A tab each |
| Texts of the viewer and the chat | For a patient | For a clinician |
| Patients | Not shown | Create, rename, delete; every study belongs to one or to "No patient yet" |

**The description of a study** is made by code from coded header fields only: the kind of scan, the part of the body, the date and the number of series. Free text such as the study description is never read for it, because it can name a disease. A body part that is not in the table of `src/trasluz/ingest/about.py` is left out. The description is kept in the application's own record and not in the run folder, so an assistant does not get it. Studies from before this existed are described when the service has nothing else to do.

**Names, tags and notes** belong to the exam. A person can give it a name (80 characters) and tags during upload, then edit these and a note (2,000 characters) from either the list or the study. A professional can create a patient during upload and assign the study immediately. The patient label can be a code or initials (60 characters). The application displays all these fields as plain text and keeps them out of provider requests and the audit log.

**Tags** are an ordered list of up to eight strings, each up to 32 characters. The server removes empty values and case-insensitive duplicates. The four suggestions use stable English values (`Baseline`, `Follow-up`, `Consultation`, `To compare`). The interface recognizes these words in either language, displays them in the current language and preserves other text as supplied. Older records open with an empty list. Tags describe how the user organizes exams. They never affect image processing, model quality or the report.

**Language changes before upload** keep the selected files and form values in memory. Changing the file selection clears the permission checkbox and the NIfTI modality. During a transfer the page keeps its current language until the transfer ends.

**Deleting a patient** who has studies needs a choice: keep the studies without a patient, or delete them too. If one of them is being worked on, nothing is deleted.

Both libraries support text search and an exact tag filter. Search ignores case and accents and includes both translations of the suggested tags. "My exams" can be sorted by the date of the exam, the day it was added or the state. The table of patients can be searched and filtered by the kind of scan, and the arrow keys move between its rows.

## What happens to a study

1. **Upload.** A ZIP, a folder with DICOM files or one NIfTI file. The page sends the files numbered; their names and folders stay on the person's computer. The limits are those of the ingest stage (50,000 files, 32 GiB), and 5 GiB of the disk stay free. A ZIP is not opened here: ingest does that, with its own checks. The person says whose images they are, and for NIfTI whether it is CT or MRI, because the file does not say.
2. **Queue.** One job at a time, oldest first.
3. **Job.** A process of its own: the tool `build_model`, then two orders to the [studio templates](../studio/README.md): from the left as in an atlas (in an exam of the spine also from behind) and, if the images the model was made from are there, cut open with the image on the cut. Other looks, plain stills and a turntable are ordered on the page or in the chat. The model can be opened while the pictures are being made.
4. **Result.** Before the first model on a device the notice stands in its place, and the viewer is loaded once it was read. Then: the viewer, the fidelity report in words, the pictures, the files to download, and the chat. Until the fixed wording has had its clinical review, a line beside it says that it is a draft ([decision 29](decisions.md)). Under the pictures stand the structures they leave out or draw without a mark, with the reasons.

**A study that is already on the server** needs no upload. Whoever can write into the data directory puts it into `DIR/inbox/personal`, `DIR/inbox/public` or `DIR/inbox/synthetic`: one folder or one file (a ZIP) per study. The folder it is put into is that person's statement about whose images they are. The application looks every few seconds, moves the entry into a new study with its files numbered, so that no name is kept here either, and queues it. The limits are those of an upload. An entry whose name starts with a dot is left alone: copy a study under such a name and rename it when it is whole. As a second guard an entry is taken in only when nothing in it has changed for 20 seconds. What cannot be a study (empty, too large, a link) is moved to `DIR/inbox/refused`, and the log says why without the name. A NIfTI file still goes through the page, because somebody has to say whether it is CT or MRI.

A person can stop a job, process a finished study again and delete a study with everything made from it.

A run that is complete and has no model is not shown as a result. If no structure was found, the page says that nothing was found that this version can model, and that this says something about the tool and nothing about the body.

### States

| State | Meaning |
| --- | --- |
| `uploading` | Files are arriving. Deleted if the service restarts |
| `queued` | Waits for its turn, also across a restart |
| `running` | Its process is at work. The page shows the stage, read from the files each stage leaves |
| `complete` | The pipeline finished. Check the report and model availability. `pictures` says separately what became of the pictures |
| `stopped` | A check stopped it. There is a report without a model |
| `refused` | The input does not allow a model, or could not be read |
| `failed` | The program failed. `error.kind` says how: `crashed`, `interrupted`, `segmentation_unavailable`, or a code of the tool layer |
| `cancelled` | A person stopped it |

The segmentation's temporary copies of the images are kept in `work/` and removed when the job ends, however it ends. If the path of the data directory is longer than 45 characters they go to a private folder in `/var/tmp` instead, because the segmentation opens sockets there and the system limits the length of their paths.

A job that was running when the service ended is `failed` with `interrupted`. It is not started again by itself, because a job that brought the machine down would do so again.

## Modelling recipes and Blender scenes

See [model selection](guide/model.md), [passes](guide/passes.md), [portable presets](guide/lab.md), the [import format](recipes.md) and [Blender requirements](guide/blender.md). Each run keeps its own plan. Rebuilding can change surfaces. Scene export changes their presentation without rebuilding them.

## The runs of a study

Every study can be processed again once its last run has ended, however it ended ([decision 31](decisions.md)). A new run is made from the same uploaded files with the program as it is now. It has a folder of its own, so the model, the report, the pictures, the AI versions and the approvals of the earlier ones stay as they were. After a run that a check stopped or refused the page asks first; the new run makes every check again. That question takes the place of the tool layer's own approval for a run after a stop, which does not come up because each run has its own workspace.

- **Which run is shown.** The newest complete one, unless a person chose another. The choice holds until the study is processed again. The page of a study stays with the run it was opened on and says when another one is ready.
- **Deleting.** One run can be deleted, but not the last one and not one that is being worked on. The uploaded files stay. A number is not used again. A run that has remarks is asked about twice, and the question says that the remarks go too.
- **Disk.** Each run says what it takes. Nothing is deleted to make room; a new run is refused when less than 5 GiB are free.
- **Consent, name, tags, note and patient** belong to the study. The switch for the agent's work, the conversation and the audit belong to one run.

**How this was made** stands with each run: on a tab of its own beside the report for a professional, under "Details and files" for a person with their own exams. It gives the date, the version and commit of the program, the series the model was built from (coded fields only), the segmentation model and its task, whether slices were filled in, the time and the kind of machine; then for each AI version who modelled and who checked it, the steps, and what the scripts counted as measured, modelled, illustration or rejected. The whole record is one click behind it. It comes from what the run wrote about itself ([runs.md](runs.md)). For a run from before runs did that, the page says so and shows what its report holds.

**Compare** puts two runs side by side, or two AI versions, or an AI version and the measured model it began with: what was made differently, the states, and a table of the structures with both states, tiers and volumes and the distance between the surfaces, sorted by the largest distance, the largest difference in volume or the name. A measured model of one run and an AI version of another are refused, because their distance would mix two causes. The measuring is done by `trasluz.compare` in a process of its own when a person asks, one at a time, and kept until one of the two sides changes. The page says by how much two results differ and never which one is better. The two models can be opened next to each other.

**Several language models.** The settings keep every provider and model that was set up, with an API key or, for OpenAI, with a [ChatGPT plan](agent.md#a-chatgpt-plan-in-place-of-a-key); one is in use. Another can be put in use in the settings or at the top of the chat, which ends the conversations. So one run can be given to one model after the other, and every version says who made it. The second agent uses the same model as the chat.

## The history of a study, and remarks

**History** (`#/history/<id>`, from the study's page and from its list of runs) is one line of time with every run and every AI version, the newest first. A version stands where it was handed in, so it can stand above a run that was started before it. Each entry says:

- for a run: its state, how many structures are in which state, how it was made, and what was made differently than in the run before, whatever became of the two;
- for an AI version: who modelled and who checked it, the steps, what the scripts counted, how many parts the second agent took away, and whether the AI had the same instructions as for the version before;
- by how much it differs from its neighbour, if that was measured before. For a run that is the last run before it with a report, for an AI version the version before it, for the first one the measured model. Nothing is measured by opening the page. "Show beside" measures it and opens the two models next to each other; the figures are in the history from then on;
- the remarks.

**Remarks** are dated texts about a run or about one AI version of it, up to 4,000 characters, as many as wanted, each with an optional label of up to 60 characters. Each says who wrote it: `person`, on the page, or `developer`, who posts observations through the address below. That field is what the writer said, not a check: whoever is logged in can post as either. They can be changed (the date of the change is kept) and deleted. Like the name and the note they are somebody's own words: shown as text, kept in `remarks.json` and nowhere else, not in the audit log, not in the workspace of an assistant, not sent to a provider.

**Two of them in one picture.** At the top a person picks two entries and a side. The picture shows the first, the second, and the second coloured by its distance from the first in millimetres, which the program that draws works out from the two files ([design.md](design.md#two-models-beside-each-other)). The pictures are kept in `pairs/` of the study. One is offered only while both entries are as they were when it was made, and goes when one of the two runs is deleted.

**Save the history** gives all of it as one JSON file, with the whole record of each run, what each part of an AI version counts as and why, the whole comparisons and the remarks. It holds a person's own words and facts about the study. The audit log says that a history was saved, and for which study.

### What can remove a run or a version

Only a person who deletes a run, a study, or a patient with the studies. Otherwise:

- A new run has a folder of its own, and does not take the number of a folder with a result that the record does not name.
- A version that is handed in gets a new number. An audit changes the version it is about and can take shapes away, so the version is also kept as it was handed in (`agent-versions/N/as-handed-in/`, [runs.md](runs.md)) and can be opened from the history.
- After a start, only folders of runs that a person deleted are cleaned up, and folders without a result. If `study.json` was put back from an older copy, the runs it does not know stay on the disk. The history names them and the audit log has `run_folder_unlisted`. The page cannot take them in again.
- A run that waits and has a result already is not built again: the record says once more how its job had ended (`job_not_repeated`). If that was not written down, the run is `failed` and its files stay.
- A job that was cut short after its model was ready is complete without its pictures, not `failed`.
- An AI version that cannot be read, because it is damaged or from a later version of the program, is named in the history and not left out.

What an agent did and never handed in is no version. It stays in the run's private folder; the page does not show it.

## The data directory

```text
DIR/
  password.json      scrypt hash
  settings.json      the way of using it; the providers with their keys, one of them in use
  chatgpt-account.json   a sign-in with ChatGPT, if there is one: its tokens and the address of the account
  chatgpt-host-id    the random name of this machine for OpenAI
  chatgpt-account-known.json   which account signed in on the page last, and its client ID; no token
  sessions.json      digests of the session tokens, with their times
  patients.json      the patients: a random id and a label each
  audit.jsonl        what was done, one line each
  inbox/<kind>/      studies put here on the server are taken in; inbox/refused/ what could not be
  work/              temporary files of the running job
  standin/           requests to a stand-in provider, for tests only
  standin-auditor/   the same for the second agent
  studies/<id>/
    study.json       the record: name, tags, note, patient, description, and the list of runs; together
                     these are the queue
    upload/          the files as they arrived, numbered
    workspace.json   the first run: a workspace of the tool layer with this one study
    private/           its results, orders, approvals and logs
    images/            the images of a study refused before the pipeline ran
    job/               what the job says of itself, and its log
    runs/<n>/        the same four for each later run, from 2 on
    comparisons/     what was measured between two of them; can be deleted at any time
    remarks.json     what people wrote about the runs and the AI versions
```

A data directory from before there were several runs is read as it is: each of its studies has one run, which stays where it lies. The record is written in the new form when it next changes. An older version of the program cannot read that form.

Folders have mode 0700 and files 0600. Deleting a study removes its folder. The audit log keeps the lines about it, which hold its random id and nothing from the study. For an edit it records which fields changed, and of a remark its random id, its run and who wrote it.

## Addresses

Paths start at `/api/`. Requests and responses use JSON unless the route transfers files or events. All but the first three need a session.

| Address | |
| --- | --- |
| `GET session`, `POST setup`, `POST login` | State of the session, first password, login |
| `POST logout`, `POST password` | |
| `GET installation` | Whether segmentation, Blender and the agent are there; free space; limits |
| `GET`, `PUT`, `DELETE settings`; `POST settings/test` | The providers. `PUT` adds one and puts it in use; `DELETE` removes all. A key is never in an answer |
| `PUT`, `DELETE settings/chatgpt`; `GET settings/chatgpt/models` | The sign-in with ChatGPT ([agent.md](agent.md#a-chatgpt-plan-in-place-of-a-key)): take one that was made on the person's computer, sign out, the models of the account. A token is never in an answer |
| `POST`, `GET settings/chatgpt/start` | Begin a sign-in on the page: the answer is the address of OpenAI's page. `{"new_account": true}` forgets the account of last time. `GET` says how the attempt stands: `none`, `waiting`, `done` or `failed` with the reason |
| `POST settings/chatgpt/finish` | `{"address": …}`: the address to which OpenAI sent the browser, where it runs on another computer. It holds a code and is never repeated |
| `POST settings/<id>/use`, `DELETE settings/<id>` | Put another one in use; remove one |
| `PUT mode` | `{"mode": "patient"}` or `"professional"`; `GET session` answers it |
| `GET`, `POST patients`; `PUT`, `DELETE patients/<id>` | List, create, rename, delete. A patient with studies needs `?studies=keep` or `?studies=delete`; without it the answer is 409 with their number |
| `GET`, `POST recipes`, `DELETE recipes/<id>` | List the library, import a validated JSON recipe, remove a custom recipe |
| `POST studies/<id>/runs/<n>/scene` | Download a checked Blender scene. Optional `recipe_id` selects presentation settings. Packing pixels requires `include_images: true` |
| `GET`, `POST studies`; `POST studies/example` | List, start an upload, add a test object. Both `POST` requests accept `name`, `tags`, `note`, `patient` and `recipe_id` |
| `GET`, `PUT`, `DELETE studies/<id>` | `PUT` changes any of `name`, `tags`, `note` and `patient`. Use `[]` to clear tags and `null` to clear the other fields. Omitted fields stay unchanged. `shown` is the number of the run to show, `null` for the newest complete one |
| `PUT studies/<id>/files/<n>`, `POST studies/<id>/finish` | One file as the raw body; then the number of files |
| `POST studies/<id>/cancel`, `POST studies/<id>/again` | `again` accepts `recipe_id` and returns the new run. Omitting it selects the recommended recipe. After a stop it needs `{"after_stop": true}` |
| `GET studies/<id>/runs`, `DELETE studies/<id>/runs/<n>` | Every run with how it was made, its AI versions and what it takes on the disk; delete one. A run with remarks needs `?remarks=delete`; without it the answer is 409 with their number |
| `GET studies/<id>/history` | Every run and AI version on one line of time, the newest first, with the remarks. `?save=1`: as a file, with the whole records |
| `GET studies/<id>/remarks`; `POST studies/<id>/runs/<n>/remarks` | List, oldest first; add one: `{"text": …}` and maybe `"version"` (number of an AI version of that run), `"by"` (`person`, or `developer`) and `"label"`. Answers with the remark and its `id` |
| `PUT`, `DELETE studies/<id>/remarks/<remark>` | Change `text`, `label` or both (a label of `null` removes it); delete |
| `GET studies/<id>/making` | How a run was made, with the whole record |
| `GET studies/<id>/comparison?a=1&b=2` | Two runs; `2.1` is version 1 of an agent's in run 2 |
| `POST studies/<id>/pictures` | Orders a picture: `tool` (`render_look`, `render_view` or `render_turntable`) and its fields, as an assistant would give them, without `report_id` |
| `GET`, `POST studies/<id>/pairs`, `GET …/pairs/<n>.png` | Pictures of two entries of the history side by side: `a` and `b` (`2`, or `2.1` for an AI version), `view`, `language` |
| `GET studies/<id>/report`, `…/pictures`, `…/pictures/<job>/<file>`, `…/download/<file>` | |
| `POST studies/<id>/modelling`, `POST studies/<id>/audit` | The switch for the agent's work on the model; an audit that did not finish, once more |
| `GET`, `POST`, `DELETE studies/<id>/chat`; `GET …/chat/events` | State, a message, the end; events as they happen (server-sent events) |
| `GET …/chat/preview`, `POST …/chat/consent` | What is sent first, and the person's consent |
| `POST …/chat/approvals/<id>`, `POST …/chat/texts/<id>`, `POST …/chat/retry` | A person's decision on an order or a text |

An address about a result or a job can name a run: `studies/<id>/runs/<n>/report`, and in the same way for `cancel`, `making`, `remarks`, `pictures`, `download`, `modelling`, `audit`, `chat` and the study itself. Without a number it is the run that is shown.

`/view/<id>/<n>/` is the viewer on one run, and `/view/<id>/<n>.<k>/` on it with version `k` of an agent's in place of the newest. `/view/<id>/<n>.<k>h/` is that version as it was handed in, where an audit has changed it. `/view/<id>/` is the [viewer](../web/) of `trasluz serve` on that study, shown in a frame. Its texts are fitted to the kind of study on the way out, by the function that fits the report: only a person's own scan is "your scan". `trasluz serve` on a run folder cannot do this, because the folder does not say whose study it is.

## The chat

The loop, the providers and the check of what a model writes are described in [agent.md](agent.md). The application adds:

- **Consent.** Nothing is sent until a person has allowed it for this study and this receiver, in a box that is not ticked beforehand, with the facts shown that are sent first. Another receiver needs a consent of its own, and putting another provider or model in use ends every conversation.
- **One study.** The model works in a workspace that holds only the run on the page. It can read facts at level L1 and order pictures. It cannot start a build. It can work on the model only where a person switched that on (next section).
- **Orders.** Every picture it orders waits until a person approves it on the page.
- **Words.** An answer with the verdict `withhold` is not sent to the browser, only the number of its sentences that were not accepted. The model is asked for it [once more](agent.md#the-second-try) at once, and the page says meanwhile that the answer is being written again. If the second one passes, only that one is shown. If not, the page says how many sentences the check did not accept and that the person can ask for the answer again; where the agent may work on the model, also that the changes to the model are not affected, and elsewhere that the report has the approved text. A text withheld beside a tool call has no such second try, and the page does not offer to ask for it again. One marked `mark` carries a caution. What the model says beside an order stands before the question about that order.
- **A text the model wrote.** It waits on the page, whole, with what to do and the button to approve it beside it. A message in the chat approves nothing ([decision 29](decisions.md)). An answer that quotes such a text waits with it. Fixed wording needs no approval.
- **The end.** A new conversation, another provider or model, a deleted run or a deleted study ends the conversation and tells the provider so. A turn that is still running stops at its next event first.
- **DeepSeek.** Its hosted service is refused for studies marked as the person's own ([decision 6](decisions.md)).

A conversation is kept in memory and ends with the service.

## The agent's work on the model

[Decision 30](decisions.md): an option, off for every run until a person switches it on, and not a way to a more accurate model. The switch stands under the title of a finished study and says so, with what it is for and what is then sent. The rules, the tools and the files are described in [modeller.md](modeller.md). The application adds:

1. **The switch.** On, the chat offers the `model_…` tools for this study; off, they do not exist there. Changing it ends the conversation. The first message of a new one carries a note of the application that the agent may work on copies if the person asks, and where its instructions are.
2. **Two approvals.** A script that the agent wrote is shown whole, with the structures it works on, before a person lets it run. Handing in a version needs an approval too. The operations of the library need none.
3. **The second agent.** Handing in starts it: a session of its own at the same provider, with `audit_get`, `audit_decide` and the skill `model-auditor`, and no word of the conversation. No text of it is shown; only its decisions count, and they can only take away. The page says that it is at work, then what the tool layer says of the outcome. An audit that decided nothing, left parts out after two reminders, or was stopped is called unfinished, and can be started again. No new version can be handed in while one is being checked: an approval that a person gives in that time waits on the page and is sent by itself when the check ends.
4. **The AI version.** Each version that is handed in is kept, and any of them can be opened from the list of runs. The viewer offers the newest one beside the measured model if a change was accepted. The measured model is always the one shown first. With the AI version stand its note and what became of its audit. A shape that counts as modelled is paler, has slanted lines, and says "Modelled by the AI" in the list and in its panel, with the reasons. An illustration beyond the scan is grey with crossed lines, has its words in the legend and under the pointer, and is off until someone turns it on in the list. A change that was not used is named in the panel of its structure. Sizes and sides stay those of the report.
5. **Files.** The measured model and the AI version are separate downloads under names that say which is which. Illustrations are a third file, as [design.md](design.md) asks, and its name says that it is not the anatomy of the scanned person. The viewer loads it with the AI version.
6. **Pictures** show the measured model, unless a person or the chat asks for the AI version. Then the text with the picture says so, and every part of it that is not measured carries its marks.

An agent's script runs in the sandbox or not at all. Where the sandbox cannot be built, as on macOS, the page says so and the script is refused; the library works without it. The service removes `TRASLUZ_UNSAFE_SCRIPTS` from its environment.

## Security

Made for one person on their own server.

- It listens on this machine only, unless told otherwise. A request under an unknown host name is refused, which stops a web site that points its name at this address.
- One password, stored as a scrypt hash. Wrong guesses are slowed down. The session cookie is `HttpOnly` and `SameSite=Strict`; a session ends after 12 hours without use, after 7 days, or with a new password. It survives a restart of the service: `sessions.json` (0600) holds a digest of the token, with which nobody can log in.
- Every change needs the session's token in a header and must come from our own page.
- The providers' keys are in `settings.json` (0600) and nowhere else; the tokens of a sign-in with ChatGPT are in `chatgpt-account.json` (0600). A stored key is used for the receiver it was given for and no other. The page shows that there is one and its last four characters.
- Pages load nothing from elsewhere, which the content policy enforces. Files are looked up in tables; no address is joined to a folder. For pictures Blender runs reviewed templates only, offline, without automatic scripts, and with none of the service's settings in its environment.

### What is not protected

- **No TLS.** On anything but this machine the password and the images travel readable. Use an SSH tunnel, or a reverse proxy with `--behind-https`.
- **Nothing is encrypted on disk.** Whoever has the account or the disk has the studies and the key.
- **No separation from the segmentation and Blender.** They run as the same user as the service.
- **Browsers do not separate cookies by port.** Another program that serves pages on the same machine name receives the cookie. The token still stops it from making changes through the browser, but such a program could use the cookie itself.
- **One password, no users.** No second factor, and no protection against many slow guesses from several places at once. Do not put it on the internet.
- **Names in the images.** Nothing is de-identified, so only the owner's own studies, public data and test objects may be uploaded ([decision 17](decisions.md)). The page says so and asks for a statement; it cannot check it.

### Moving the data directory

Stop the service, move the folder with the times of its files (`mv`, `cp -a`, `rsync -a`) and start the service on the new path. Reports, pictures and approvals are found again. A picture that was ordered and not finished before the move has to be ordered again. A study without the file `private/paths.json`, which older versions did not write, has to be opened once at the old path first ([why](../src/trasluz/tools/README.md)).

### Posting remarks from a script

A script logs in like the page. Every change needs the token that the login answers with, in the header `X-CSRF-Token`; for the login itself any value will do. Take the password from the environment, never from the command line.

```python
import json, os, urllib.request

BASE, cookie, token = "http://127.0.0.1:8080/api/", "", "none"

def ask(method, path, body=None):
    global cookie
    request = urllib.request.Request(BASE + path, json.dumps(body).encode() if body else None, method=method,
        headers={"Content-Type": "application/json", "X-CSRF-Token": token, "Cookie": cookie})
    with urllib.request.urlopen(request) as answer:
        cookie = (answer.headers["Set-Cookie"] or cookie).partition(";")[0]
        return json.load(answer)

token = ask("POST", "login", {"password": os.environ["APP_PASSWORD"]})["csrf"]
study = ask("GET", "studies")["studies"][0]["id"]
ask("POST", f"studies/{study}/runs/2/remarks",
    {"text": "Smoother than run 1.", "by": "developer", "label": "Fill between slices"})
ask("POST", "logout", {"end": True})
```

## Not built

- A search or a filter in the history, and taking a run in again that is on the disk and not in the record.
- De-identification, more than one user, TLS, resuming a broken upload.
- Choosing another series, or a structure table, on the page: the pipeline's own choice is used.
- An answer that appears word by word; conversations that survive a restart.
- A native system service. The [Compose installation](guide/self-hosting.md) uses Docker's restart policy.
- Moving several studies to a patient at once. A study that comes through the inbox has no name, because the name of the entry is not kept; the page offers to give it one.
- A second agent from another provider than the first; cameras of two viewers that move together.
- The interface texts in `web/app/js/strings.js` await review in both languages.

## Measured

Two whole jobs on 2026-12-27, one after the other, from the upload to the last picture. Version 0.0.1: commit `5c30403` with the changes to the application and the viewer that came into the repository together with this table. Lab container: 10 virtual cores of a Ryzen 5 5500, 24 GiB, RTX 3060 Ti with 8 GiB, Blender 5.2.6.

- **CT.** Trunk, CMB-LCA patient MSB-02936 (Imaging Data Commons): 1,491 files, 1.1 GB; the chosen series has 512 × 512 × 624 voxels of 0.82 × 0.82 × 1 mm. Result: 108 structures. Uploaded inside the container.
- **MRI.** Lumbar spine, CMB-MML patient MSB-08093 (Imaging Data Commons): 200 files, 53 MB; the chosen series is sagittal T2, 448 × 448 × 15 voxels of 0.67 × 0.67 × 5.5 mm. Result: 18 structures, all of tier B. Uploaded with the page, from a Mac through the SSH tunnel.

**Other programs used the processor at the same time**, mostly Blender and Python of another experiment: the one-minute load average was between 3 and 13, with a median of 4.9 (these jobs included). These are single runs, not averages.

| Stage, in seconds | CT | MRI |
| --- | ---: | ---: |
| Upload | 4 | 5 |
| Ingest | 34 | 2 |
| Segmentation, with its wait for the card | 128 | 19 |
| Gates 2 and 3 | 19 | 0.3 |
| Interpolation between slices | not needed | 0.6 |
| Surfaces | 62 | 10 |
| Gate 5 | 36 | 5 |
| Levels of detail | 381 | 32 |
| Export and texts | 3 | 0.3 |
| Everything else before the pictures (hashing, triage, checks of files) | 45 | 2 |
| Four stills (no longer made by default) | 57 | 40 |
| Turntable, 24 frames (no longer made by default) | 97 | 79 |
| **From the start of the job to a model that can be opened** | **709** | **72** |
| **To the last picture** | **863** | **192** |

The levels are more than half of the time to a model for the CT. An earlier run of the same CT on the same day, with a load average of 6 to 13, needed 545 seconds for them.

The viewer was ready with the model, the images and the label map 15 seconds after the page opened for the CT and 1 second for the MRI, on a Mac through the SSH tunnel. In a window of 1440 × 790 the 3D view is 535 pixels high in the simple view, and 497 in the full view with the chat open.

A picture ordered in the chat was ready 43 seconds after its approval, in an earlier run of the CT.

### The agent's work on the model

One whole round on the MRI above on 2026-12-27, through the page's addresses, in the same container. Version 0.0.1: commit `95bc3b5` with the changes that came into the repository together with this section. Both roles were played by a script that answers at once, so the time of a language model is not in the figures. Blender 5.2.6 and the closed space for scripts were in use. The machine was busy with other work: the one-minute load average was between 22 and 29 when it was read. This is a single run.

| Step | Seconds |
| --- | ---: |
| Open the workspace, 18 structures | 54 |
| Test on left-out slices, 3 structures | 34 |
| Rebuild and restore the volume, 6 structures | 65 |
| New mesh with Blender, 1 structure | 19 |
| Join pieces, 4 structures | 73 |
| Continue past the scan, 3 structures | 15 |
| A script of the agent's own, 2 structures | 17 |
| Verify, 9 parts | 46 |
| Hand in | 49 |
| Audit: read the parts | 47 |
| Audit: decide, and build the version again | 40 |
| **From the question to the audited version** | **460** |

What the scripts and the auditor left in the version: four parts counted as measured, two as modelled and two as illustrations; the auditor, told to do so, took one away. Of the four structures with pieces to join, one was joined, two had gaps longer than the limit, and one job was stopped by the limits of the closed space. The largest request to the provider was 111 kB.
