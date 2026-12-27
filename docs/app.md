# The application

One service that takes a study from an upload to a checked 3D model, in a web page ([decision 27](decisions.md)). It is the code in `src/trasluz/app/` and `web/app/`. It adds no way of its own to build or to judge a model: every job goes through the [tool layer](../src/trasluz/tools/README.md) and the pipeline behind it, and every sentence about a result comes from there.

It needs nothing beyond the packages of the pipeline. Without a segmentation environment only test objects can be built; without Blender there are no pictures; without a provider there is no chat. Everything else works in each case, and the page says what is missing.

## Start it

```bash
trasluz app --data /path/to/data
```

It listens on `127.0.0.1:8080`. The first start prints a one-time code; the page asks for it to set the password. `Ctrl+C` or `SIGTERM` ends the service and the job it is running.

| Option | Meaning |
| --- | --- |
| `--data DIR` | Everything the service keeps. One service per directory |
| `--host`, `--port` | Where it listens |
| `--allow-host NAME` | A name it may be reached by, besides `localhost` and addresses. Can be repeated |
| `--behind-https` | A reverse proxy adds TLS: the cookie is then sent over HTTPS only |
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

## What happens to a study

1. **Upload.** A ZIP, a folder with DICOM files or one NIfTI file. The page sends the files numbered; their names and folders stay on the person's computer. The limits are those of the ingest stage (50,000 files, 32 GiB), and 5 GiB of the disk stay free. A ZIP is not opened here: ingest does that, with its own checks. The person says whose images they are, and for NIfTI whether it is CT or MRI, because the file does not say.
2. **Queue.** One job at a time, oldest first.
3. **Job.** A process of its own: the tool `build_model`, then two orders to the [studio templates](../studio/README.md): stills from four sides and a short turntable. The model can be opened while the pictures are being made.
4. **Result.** The viewer, the fidelity report in words, the pictures, the files to download, and the chat. Until the fixed wording has had its clinical review, a line beside it says that it is a draft ([decision 29](decisions.md)). Under the pictures stand the structures they leave out or draw without a mark, with the reasons.

A person can stop a job, start a failed one again and delete a study with everything made from it. A study that a check stopped or refused can also be run again, after a question; the new run makes every check again. That question takes the place of the tool layer's own approval for a run after a stop, which never comes up here because the earlier run is deleted first.

### States

| State | Meaning |
| --- | --- |
| `uploading` | Files are arriving. Deleted if the service restarts |
| `queued` | Waits for its turn, also across a restart |
| `running` | Its process is at work. The page shows the stage, read from the files each stage leaves |
| `complete` | A model and a report exist. `pictures` says separately what became of the pictures |
| `stopped` | A check stopped it. There is a report without a model |
| `refused` | The input does not allow a model, or could not be read |
| `failed` | The program failed. `error.kind` says how: `crashed`, `interrupted`, `segmentation_unavailable`, or a code of the tool layer |
| `cancelled` | A person stopped it |

The segmentation's temporary copies of the images are kept in `work/` and removed when the job ends, however it ends. If the path of the data directory is longer than 45 characters they go to a private folder in `/var/tmp` instead, because the segmentation opens sockets there and the system limits the length of their paths.

A job that was running when the service ended is `failed` with `interrupted`. It is not started again by itself, because a job that brought the machine down would do so again.

## The data directory

```text
DIR/
  password.json      scrypt hash
  settings.json      the provider and its key
  audit.jsonl        what was done, one line each
  work/              temporary files of the running job
  standin/           requests to a stand-in provider, for tests only
  studies/<id>/
    study.json       the record; together these are the queue
    upload/          the files as they arrived, numbered
    workspace.json   a workspace of the tool layer with this one study
    private/         its runs, orders, approvals and logs
    images/          the images of a study refused before a run
    job/             what the job says of itself, and its log
```

Folders have mode 0700 and files 0600. Deleting a study removes its folder. The audit log keeps the lines about it, which hold its random id and nothing from the study.

## Addresses

All under `/api/`, JSON in and out, and all but the first three need a session.

| Address | |
| --- | --- |
| `GET session`, `POST setup`, `POST login` | State of the session, first password, login |
| `POST logout`, `POST password` | |
| `GET installation` | Whether segmentation, Blender and the agent are there; free space; limits |
| `GET`, `PUT`, `DELETE settings`; `POST settings/test` | The provider. The key is never in an answer |
| `GET`, `POST studies`; `POST studies/example` | List, start an upload, add a test object |
| `GET`, `DELETE studies/<id>` | |
| `PUT studies/<id>/files/<n>`, `POST studies/<id>/finish` | One file as the raw body; then the number of files |
| `POST studies/<id>/cancel`, `POST studies/<id>/again` | |
| `GET studies/<id>/report`, `…/pictures`, `…/pictures/<job>/<file>`, `…/download/<file>` | |
| `GET`, `POST`, `DELETE studies/<id>/chat`; `GET …/chat/events` | State, a message, the end; events as they happen (server-sent events) |
| `GET …/chat/preview`, `POST …/chat/consent` | What is sent first, and the person's consent |
| `POST …/chat/approvals/<id>`, `POST …/chat/texts/<id>`, `POST …/chat/retry` | A person's decision on an order or a text |

`/view/<id>/` is the [viewer](../web/) of `trasluz serve` on that study, shown in a frame.

## The chat

The loop, the providers and the check of what a model writes are described in [agent.md](agent.md). The application adds:

- **Consent.** Nothing is sent until a person has allowed it for this study and this receiver, in a box that is not ticked beforehand, with the facts shown that are sent first. Another provider needs a new consent and ends every conversation.
- **One study.** The model works in a workspace that holds only the study on the page. It can read facts at level L1 and order pictures. It cannot start a build.
- **Orders.** Every picture it orders waits until a person approves it on the page.
- **Words.** An answer with the verdict `withhold` is not sent to the browser; a fixed sentence says so. One marked `mark` carries a caution. What the model says beside an order stands before the question about that order.
- **A text the model wrote.** It waits on the page, whole, with what to do and the button to approve it beside it. A message in the chat approves nothing ([decision 29](decisions.md)). An answer that quotes such a text waits with it. Fixed wording needs no approval.
- **The end.** A new conversation, another provider, a new run or a deleted study ends the conversation and tells the provider so. A turn that is still running stops at its next event first.
- **DeepSeek.** Its hosted service is refused for studies marked as the person's own ([decision 6](decisions.md)).

A conversation is kept in memory and ends with the service.

## Security

Made for one person on their own server.

- It listens on this machine only, unless told otherwise. A request under an unknown host name is refused, which stops a web site that points its name at this address.
- One password, stored as a scrypt hash. Wrong guesses are slowed down. The session cookie is `HttpOnly` and `SameSite=Strict`; a session ends after 12 hours without use, after 7 days, or with the service.
- Every change needs the session's token in a header and must come from our own page.
- The provider's key is in `settings.json` (0600) and nowhere else. It is kept only while the same receiver gets it. The page shows that there is one and its last four characters.
- Pages load nothing from elsewhere, which the content policy enforces. Files are looked up in tables; no address is joined to a folder. Blender runs reviewed templates only, offline, without automatic scripts, and with none of the service's settings in its environment.

### What is not protected

- **No TLS.** On anything but this machine the password and the images travel readable. Use an SSH tunnel, or a reverse proxy with `--behind-https`.
- **Nothing is encrypted on disk.** Whoever has the account or the disk has the studies and the key.
- **No separation from the segmentation and Blender.** They run as the same user as the service.
- **Browsers do not separate cookies by port.** Another program that serves pages on the same machine name receives the cookie. The token still stops it from making changes through the browser, but such a program could use the cookie itself.
- **One password, no users.** No second factor, and no protection against many slow guesses from several places at once. Do not put it on the internet.
- **Names in the images.** Nothing is de-identified, so only the owner's own studies, public data and test objects may be uploaded ([decision 17](decisions.md)). The page says so and asks for a statement; it cannot check it.

### Moving the data directory

Stop the service, move the folder with the times of its files (`mv`, `cp -a`, `rsync -a`) and start the service on the new path. Reports, pictures and approvals are found again. A picture that was ordered and not finished before the move has to be ordered again. A study without the file `private/paths.json`, which older versions did not write, has to be opened once at the old path first ([why](../src/trasluz/tools/README.md)).

## Not built

- De-identification, more than one user, TLS, resuming a broken upload.
- Choosing another series, or a structure table, on the page: the pipeline's own choice is used.
- An answer that appears word by word; conversations that survive a restart.
- An installer or a system service.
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
| Four stills | 57 | 40 |
| Turntable, 24 frames | 97 | 79 |
| **From the start of the job to a model that can be opened** | **709** | **72** |
| **To the last picture** | **863** | **192** |

The levels are more than half of the time to a model for the CT. An earlier run of the same CT on the same day, with a load average of 6 to 13, needed 545 seconds for them.

The viewer was ready with the model, the images and the label map 15 seconds after the page opened for the CT and 1 second for the MRI, on a Mac through the SSH tunnel. In a window of 1440 × 790 the 3D view is 535 pixels high in the simple view, and 497 in the full view with the chat open.

A picture ordered in the chat was ready 43 seconds after its approval, in an earlier run of the CT.
