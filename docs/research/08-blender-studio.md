# Research report 08: the Blender studio

Scope: how agents and Blender can work together without giving up rule 5 of [CLAUDE.md](../../CLAUDE.md), how to run Blender so that its pictures can be trusted, and what to build next in [`studio/`](../../studio/README.md).

Research date: 2026-12-27. Continues section 4 of [report 04](04-pipeline-blender-and-viewers.md) and section 4 of [report 02](02-prior-art-and-ecosystem.md), and does not repeat them.

Conventions:

- "Measured" means measured for this report with Blender 5.2.6 LTS on the lab container (Debian, one shared RTX 3060 Ti, OptiX), on the generated phantom `chiral_block` or on one public CT (Cancer Moonshot Biobank, 107 structures, listed in [report 07](07-public-data.md)).
- Everything else is quoted from the source named. "(abstract)" means that only the abstract was read. "(search extract)" means that the page refused direct reading.
- Star counts and dates were read from the GitHub API on the research date. Stars are not evidence of quality.

## Key findings

- **Every widely used Blender MCP server runs Python written by the model, in Blender's own process, with no sandbox.** The official one has 26 tools, two of which execute code [1]. The most used one has four published vulnerabilities from 2026 [3][4][5][6]. Acceptable for writing templates on public data; not in the product.
- **Typed tools alone are not the answer either.** One project offers 279 typed tools with raw Python off by default [8]. They can still smooth, remesh and move a mesh. For this project the safe surface is not "Blender with fewer verbs". It is "a job description for a reviewed picture".
- **Agents look at their own renders and still miss their errors.** This is a main result of a 2026 benchmark of 11 coding agents in Blender [14]. Checks must therefore be computed: hashes, projected letters, measured lengths.
- **The usual look settings change measured colours.** Measured: the 12 colours of the palette come back within 1 of 255 with the view transform "Standard", and are off by up to 43 with AgX, 35 with Filmic and 31 with Khronos PBR Neutral.
- **Blender's importer is faithful; its exporters are less so.** Measured: import moved no vertex (offset 0). Re-export to GLB gave one structure 7,504 vertices instead of 6,528. STL merged four structures into one object without names. The pipeline should keep writing its own GLB and print files.
- **People prefer realistic displays even when they work worse with them** [18][19]. No study was found that measures this for patients looking at models of their own anatomy. The plain default look stays.
- **A stack of translucent organs turns to fog.** The studio draws the context one layer deep instead.

## 1. MCP servers and agent integrations

### 1.1 What exists

| Server | What it exposes | How code runs | Licence, state | Security record |
| --- | --- | --- | --- | --- |
| **Blender Lab MCP** (official) [1][2] | 26 tools: run Python in the open Blender or in a background one, file summaries, manual and API search, screenshots, render to path | Any Python, through a local TCP socket. Blender's page warns that generated code runs without guards (search extract, [report 04](04-pipeline-blender-and-viewers.md)) | GPL-3.0-or-later. 1.0.3, 2026-09-11. Needs Blender 5.1+ | No published vulnerability found. No claim of a sandbox |
| **MCP for Blender** (`ahujasid/mcp-for-blender`, formerly `blender-mcp`) [7] | Run Python, look, scene info; asset search and download; paid 3D, image and video generators; cloud rendering | Any Python. An optional "safe mode" checks scripts first; off by default | GPL-3.0. 41,650 stars, last push 2026-12-21 | Four CVEs, below. A minimal usage record is sent by default; prompts, code and screenshots only after opting in. `DISABLE_TELEMETRY=true` turns all of it off |
| **blenderwright** [8] | 279 typed tools; 13 prompts | Raw Python off until ticked, per session. Its README says that the restricted namespace "is not a sandbox" | MIT. 267 stars, 2026-11-23 | Signed local socket; states no telemetry. The most careful design found |
| **MifBlender** [9] | 741 typed tools | `run_python` on by default | Own licence; its README says it is not open source | – |
| **Baku** [10] | Headless Blender, own scripting language instead of Python, snapshots and rollback | Confined language | No standard licence detected. 1,628 stars | Not examined. Installed by piping a script into a shell |
| **blender-ai-mcp** [11] | Small typed surface with checks by inspection | Typed tools | Apache-2.0. **Discontinued** | Its reasoning is the closest to ours: "vision can describe a result, but it cannot be trusted as the final authority" |

The four published vulnerabilities of `blender-mcp`:

| CVE | What | Score (CVSS 3.1) |
| --- | --- | --- |
| CVE-2026-10688 [3] | Code injection through `execute_blender_code`. The record says that the project had not answered | 5.5 |
| CVE-2026-66004 [4] | Path traversal in the asset downloader: a manipulated answer or an injected prompt can write files such as `.bashrc` | 5.3 |
| CVE-2026-10661 [5] | Injection through `input_image_url`. A patch is named | 4.3 |
| CVE-2026-10662 [6] | Server-side request forgery through `zip_file_url`. A patch is named | 6.3 |

The first is not a bug that a patch removes: running the model's code is the function. Anything the model reads can become code: a web page, an object name, a text block inside a `.blend` file. An asset search in the same server is therefore both the source of the injected text and the place where it runs.

### 1.2 Verdict

| Use | Verdict |
| --- | --- |
| Official server, by a developer, to look things up and try ideas for a template | **Acceptable** under the conditions below |
| `mcp-for-blender` | **Not used.** Its additions (asset download, generators, cloud rendering) are what this project must not have, and it reports usage by default |
| blenderwright | Not needed. Worth reading for its socket authentication |
| Any of them in the product, or on a machine that holds a private study | **No** |

Conditions for the official server: a separate user or container without network access, public data or phantoms only, no credentials in reach, the socket on localhost, `.blend` files from elsewhere never opened with automatic scripts on. What it produces is an idea. The template is then written, reviewed and tested as ordinary code.

**Why free-form execution cannot be in the product.** (1) `bpy` can move any vertex and write any file, so no statement about the picture would hold. (2) A rejected-words list does not contain Python; the authors of the best attempt say so [8]. (3) The same request would not give the same picture twice. (4) A reviewer can approve a template once; nobody can approve code that is new each time.

### 1.3 A safe "studio MCP" for this project

Not a new server. Two more tools in the existing typed layer ([`src/trasluz/tools/`](../../src/trasluz/tools/README.md)), next to `render_view`:

| Tool | The agent gives | The host fills in | Returns |
| --- | --- | --- | --- |
| `render_context` | `report_id`, `views`, `focus` and `hide` as structure ids (`s3`), `language` | `model`, `model_sha256`, `labels`, `out_dir`, size, samples | Job id, status, what is hidden, which marks are not drawn |
| `render_turntable` | `report_id`, `start`, `hide`, `language`, a preset `short` or `full` | The same, and `frames`, `fps` | The same |
| `render_status` | `job_id` | – | `queued`, `rendered`, `render_failed` and a fixed reason |

Rules: ids instead of names or paths; enumerations instead of free text; no picture returned to the model at level L1; a person's approval for each job, or a standing one; a quota of frames per session; one line in the audit log per call. The host runs `validate_job.check` before the queue, and the template runs it again.

## 2. Skills, prompts and research on language models in Blender

### 2.1 Public skills

| Source | What it is | Use here |
| --- | --- | --- |
| `polywright-blender` [12] | A skill for headless Blender 5.x: rules for scripts, a table of outdated API names, recipes that its test suite runs | **The best found.** Its traps agree with the release notes. MIT, 3 stars: popularity says nothing |
| `arjun988/blender-skills` [13] | 95 skills, from "hard surface" to "horror style", driven through MCP | Role play and general knowledge ("Key 45° above, 30° side"). No checks. Written for games, where embellishing is the aim |
| Official MCP's bundled API and manual search [1] | Looks facts up instead of recalling them | Useful for template authors |

What the useful ones share, and this project adopts: run headless with `--python-exit-code`; start from an empty factory file; use data access instead of operators where possible; write absolute paths; read a property's allowed values instead of guessing; print numbers instead of judging by eye; after two failures look it up. What does not help: personas, adjectives, long lists of style words.

Third-party skills are instructions with the agent's full rights. None is installed in this repository. Ours are written here ([`skills/studio-blender`](../../skills/studio-blender/SKILL.md)).

### 2.2 What has been measured

| Work | Finding | Consequence |
| --- | --- | --- |
| BlenderGym, CVPR 2025 [15] (abstract) | 245 scene edits; the best systems struggle with tasks that are easy for people who know Blender | No unattended authoring |
| 3DCodeBench, 2026 [16] (abstract) | 12 models. Failures "mostly arise from API mismatches"; pictures that do render still hold floating or disconnected parts | Pin the version. A render without an error proves nothing |
| VibePrevisBench, 2026 [14] (abstract) | 242 tasks, 11 agents. Agents inspect their renders "but fail to correct their errors". It asks for item-by-item checks against the brief | Each promise of a template becomes a computed check |
| 3DHarnessBench, 2026 [17] (abstract) | Models recover shape much better with free access to views and to the object; the gain differs strongly between models | Supports a live server for authoring, not for production |
| LL3M, 2025 [20]; BlenderLLM, 2024 [21]; SceneCraft, 2024 [22]; 3D-GPT, 2023 [23] (abstracts) | Better scripts from retrieval over the API documentation, fine-tuning, or a scene graph with constraints before code | The pattern "structured description first, code second" is ours too, with the code fixed |

**Hype.** Demonstrations show scenes invented from a sentence. None of these works tests whether a given surface stays unchanged, which is the only thing that matters here. No benchmark of medical scenes in Blender was found.

**Verdict.** Language models help to write and review templates. In production they choose from fields.

## 3. Running Blender headless

### 3.1 Version

5.3 was released on 2026-11-10 [24]. It adds a DLSS denoiser for the viewport, Gaussian splats, and `OpenEXR` as a Python module [25][26]. Nothing in it is needed here. **Stay on 5.2 LTS** and refuse other versions: the templates of version 2 stop unless Blender is 5.2.

Changes since 4.x that break old scripts: `scene.node_tree` is gone; `use_nodes` on materials and worlds does nothing and disappears in 6.0; output files need `image_settings.media_type` before the format [27][28]. Most examples on the web, and most code from language models, are older.

### 3.2 Command line

```bash
blender -b --offline-mode --factory-startup --disable-autoexec --python-exit-code 1 \
  -P studio/templates/turntable.py -- job.json
```

| Option | Why |
| --- | --- |
| `--factory-startup` | No user preferences, start-up file or add-ons |
| `--python-exit-code 1` | Without it a failed script ends with code 0 [29] |
| `--offline-mode` | Blender and its extensions make no request. It does not stop Python: isolation is the container's task |
| `--disable-autoexec` | The default, stated anyway. Drivers and registered text blocks in a `.blend` can run code [30]. The studio opens no `.blend` at all |

Order matters: options are carried out from left to right, so all of them stand before `-P`.

### 3.3 Reproducible pictures

| Choice | Reason |
| --- | --- |
| Fixed `seed`, not animated | The manual advises an animated seed because moving noise is less visible [31]. With enough samples and no denoiser a fixed one is simpler to compare |
| No denoiser | A denoiser is a trained model that decides what is detail. It could remove or invent a small step in a surface |
| No adaptive sampling, no bounced light | Same work for every pixel; no organ tinted by its neighbour |
| Layers read as 32-bit EXR, marks drawn with numpy | One place decides the colours |

Measured: the same job run twice on the same GPU gave 24 frames of which 21 were identical. In the other three, one pixel differed by 1 of 255. **GPU renders are repeatable, not bit-identical.** Compare with a tolerance; hash the geometry, not the picture. Another card or driver was not tested; users report small differences [32].

### 3.4 Cycles or EEVEE

**Cycles with OptiX.** It gives exact object numbers, positions and normals per pixel, which the marks need. EEVEE also runs in the container without a display (measured: OpenGL backend; the first 400 × 400 picture took 31 s, most of it probably shader compilation, which was not separated). It would help only with long videos. Rendering is not the main cost: see the times in section 7.

### 3.5 Colour management

| View transform | Largest error, of 255 | Mean over 12 colours |
| --- | --- | --- |
| **Standard** | **1** | 0.1 |
| Khronos PBR Neutral | 31 | 18.9 |
| Filmic (deprecated, says the manual [33]) | 35 | 17.2 |
| AgX | 43 | 19.2 |

Measured with flat patches of the system colours in `design/tokens.json`. PBR Neutral is built to keep base colours under grey light, but it compresses bright ones, and most of the palette is bright.

**Verdict: Standard.** In this project colour means body system, so a "filmic" curve is an error, not a style. The templates scale the lights so that a surface facing the light shows its stored colour and nothing clips.

### 3.6 The glTF importer

| Behaviour | Measured or source | Consequence |
| --- | --- | --- |
| Axes: glTF (x, y, z) becomes Blender (x, −z, y) | Measured, offset 0 on all vertices | The lock compares with exactly this rule |
| Vertex order and count kept with `merge_vertices` off, the default [34] | Measured | Vertices can be compared one by one |
| `extras` become custom properties [34] | Measured | Tier, state and partial arrive. The templates read them from the file itself, not from Blender |
| Quantised files get a scale and a translation on the object | Tested without Blender | Compare placed positions, not raw ones |
| Names longer than Blender allows, or repeated, are changed | Not measured | The lock stops if the names differ |

### 3.7 `bpy` from pip, or the program

`bpy` is on PyPI: 5.3.1 is the newest, for exactly Python 3.13, GPL-3.0 [35]. As a module it takes no command-line options, writes no crash log and can compete for the GPU with other modules in the process [36].

| | Program as a subprocess | `bpy` module |
| --- | --- | --- |
| Crash or lack of memory | Ends the job | Ends the application |
| Licence | Templates are GPL. The core only writes a JSON file and starts a program | Importing `bpy` puts the importing program under GPL-compatible terms. That would reach the Apache core |
| Python | Its own | Forces 3.13 on the project (3.12) |

**Verdict: the program.** The GPL covers Blender and scripts that use its interface, not the pictures [37]. This is an engineering reading, not legal advice.

## 4. Craft: showing anatomy without embellishing it

### 4.1 What the field does, and what to take

| Practice | Evidence or source | Verdict here |
| --- | --- | --- |
| **Ghosted context**: the surroundings reduced to a faint shape | In three studies with aneurysm models, people strongly preferred two ghosted views over plain translucency [38] (abstract; preference, not accuracy) | **Yes.** One layer deep, with an edge line |
| Plain translucency for every organ | The baseline in that comparison. The opacity of stacked surfaces adds up: ten at 18 % cover 86 % (calculated) | No |
| **Edge lines, hatching, shading for depth** | Survey of perceptually motivated medical visualisation, 2016 [39] (abstract) | Yes; edges, dashes and hatches also carry the trust marks |
| **Turntable** | Common in every tool | Yes. Camera moves, light moves with it, letters stay with the body |
| Cutaway | Standard in textbooks | Later, on a slice plane, with the source image on the cut. A cut that shows an invented inside is worse than none |
| Exploded view | Standard in textbooks | Later, translations only, and marked: distances between parts are then false |
| Leader-line labels | Standard. No evaluation was found | Later. Names from the report only |
| Dramatic light, depth of field, fog | Game and film skills | No. Shadows and blur hide surface. "Cinematic" shadowing in CT can hide structures (search extract) [40] |
| **Subsurface scattering, wet highlights, procedural texture** | Bioxel Nodes and MedBlend render volumes this way ([report 02](02-prior-art-and-ecosystem.md)); the data there is the image itself | **No on segmented surfaces.** Pores, vessels or gloss on a smooth mask show detail that was never measured. Scattering also softens the very steps that show the voxel size |
| Bespoke anatomy (Z-Anatomy) | A generic atlas in Blender, CC BY-SA 4.0 | Tier D only, never in the same picture |

*Note of 2026-12-27.* The template `look` was built after this table. Cutaway and exploded view exist now, under the conditions named here. Three verdicts changed, for named looks only:

- Scattering: Cycles' own is not used (it gave coloured noise on thin discs). Light is spread a few millimetres on the finished picture, inside one structure at a time, so its outline stays. It does soften the light on voxel steps; `marks: drawn` turns the softened directions off, not the spread.
- Shine: a soft one on discs and on glass. No texture anywhere.
- Plain translucency is still not used: a shell is clear where it faces the viewer and only its nearest surface counts.

See [design.md, "Looks"](../design.md#looks).

Data-driven scenes, in the manner of building-information tools: the scene is rebuilt from the data each time, and nobody edits it by hand. There is no `.blend` to keep.

### 4.2 Realism

Smallman and St. John called the preference for realistic displays "naive realism": users and designers want them "despite their poor performance" [18]. In an experiment with weather maps, added realism made students slower and less accurate, and experts still preferred it as often as students [19]. In the other direction, surgeons understood anatomy faster and more correctly with cinematic rendering than with CT slices ([report 04](04-pipeline-blender-and-viewers.md), source 74): three dimensions helped, and that study did not compare it with a plain 3D surface.

### 4.3 The mindset

What a senior technical artist would insist on when the picture must be true:

1. **The picture is a function of its inputs.** Same file, same job, same picture. No manual step, no saved scene.
2. **Nothing the viewer sees is invented.** If a feature is not in the mesh or the report, the picture must not suggest it.
3. **Marks are drawn on the picture, not modelled.** An outline made with a modifier is geometry nobody measured.
4. **A template must be able to fail.** It refuses rather than guesses, and leaves no record when it fails.
5. **Prove it with a number, then look.** Then look again at the picture, because the number answers only the question you asked.
6. **Fewer options.** Each field is a promise to test.

## 5. Geometry: what is forbidden, what is allowed, how it is proved

| On measured surfaces | |
| --- | --- |
| **Never** | Subdivision, Remesh, Smooth, Corrective or Laplacian Smooth, Decimate, Displace, displacement in a shader, Boolean, Solidify, Weld, Shrinkwrap, shape keys, armatures, "merge by distance", `transform_apply`, Geometry Nodes that set positions or resample, negative scale |
| **Shading that lies** | Bump and normal maps, procedural noise, "auto smooth" that overrides the file's normals |
| **Allowed** | Camera, light, material without relief, visibility, object numbers, new helper objects (letters, scale bar), marks computed from render layers |
| **Allowed later, if the picture says so** | Moving a whole structure for an exploded view; hiding part of a surface with a cut plane in the shader, which leaves the vertices alone |

Smoothing and decimation belong to the pipeline, where their deviation is measured.

**The proof**, in `studio/kit/scene.py` (`GeometryLock`):

1. Read the vertex positions from the GLB with code that does not use Blender.
2. After import, compare every vertex, placed by its object's matrix, with the file. Limit: 0.001 mm. Measured: 0.
3. Hash names, positions, triangles and matrices.
4. After the last render, hash the **evaluated** meshes, the ones Blender draws with all modifiers applied.
5. If the hashes differ, end with code 1 and write no `render.json`. Pictures without a record are not valid.

The lock was seen to fail when it should (measured): one vertex moved by 0.0001 mm, a Smooth modifier, and an object scaled by −1 were each caught.

What it does not prove: that the camera, the letters or the marks are right. Tests measure those on the phantom's pictures.

## 6. Delivery formats

| Format | Good for | Loses | Verdict |
| --- | --- | --- | --- |
| **PNG** | Everything; the exact record | Depth, interaction. The studio writes the notice into the picture and its metadata | Main output |
| **MP4 (H.264)** | Turntables on a phone | Exact colours and thin lines (lossy, half-resolution colour) | Next to the frames, never instead of them |
| **USDZ** | Apple AR | Measured after writing and reading back in Blender: no vertex moved, names, colours and most extras kept, empty extras (`side` of a midline structure) dropped. The marks of trust are drawn on pictures, so they are absent: a partial structure looks whole | Not yet. Needs a way to carry the notice and the cut mark. Not opened on an iPhone |
| **GLB from Blender** | – | Measured: vertices split at sharp normals (6,528 became 7,504), empty extras dropped | No. The pipeline's own GLB is better |
| **STL** | Old printers | Measured: four structures became one object without names or colours. No units: a 57 mm model is written as 0.057 | No |
| **3MF** | Printing, with units | Not in Blender's factory build (measured: no such operator). An extension under GPL exists [41] | Write it from the pipeline, if printing is wanted. Printing for surgical planning is excluded ([risks](../risks-and-compliance.md)) |

## 7. What was built and measured

Two templates, `turntable.py` and `context.py`, a validator and the shared `kit/`. Fields and usage: [studio/README.md](../../studio/README.md).

Times, in seconds, from `render.json`. Hardware: the lab container, one shared RTX 3060 Ti, OptiX, Blender 5.2.6 LTS, 2026-12-27. One run each, so no spread is given. "Load" includes reading and comparing every vertex. "Total" adds drawing the marks, writing PNG and, for the turntable, the video.

| Job | Model | Pictures | Load | Render | Total |
| --- | --- | --- | --- | --- | --- |
| `turntable` | Phantom, 4 structures | 24 frames, 600 × 600 | 0.6 | 9.2 | 18.4 |
| `context` | Public CT, 4.4 million vertices | 3 views, 1200 × 1600, 64 samples | 17.5 | 17.2 | 46.0 |
| `turntable` | Same | 24 frames, 720 × 960, 32 samples | 17.8 | 25.4 | 68.3 |

In all three the geometry lock found no moved vertex and the same fingerprint before and after.

Looked at by the agent that wrote the templates, not by a person: the public CT from front, left and below, and eight frames of its turntable. Letters, scale bar and hatched cut faces were where they should be and nothing was clipped. Visible weak points: the steps of the voxels still show on the surfaces (the studio does not hide them); the key names the hatching in views where no cut face can be seen; structures shown as context carry no marks.

Checked by tests in Blender on the phantom: "R" is on the side of the right-hand marker in every frame where both can be told apart; the scale bar has the length it states, within two pixels; the block has the width of its label map, within three pixels; nothing touches the border; the three kinds of damage in section 5 are caught.

## 8. Recommended roadmap

Small steps, each useful alone.

| # | Step | Done when |
| --- | --- | --- |
| 1 | A person reviews `turntable` and `context` with the list in section 11 | The status in `studio/README.md` says who and when |
| 2 | The GLB carries the voxel grid (`shape`, `index_to_lps_mm`, slice axis) in `asset.extras` | `labels` can leave the job; the studio reads one file |
| 3 | A runner in the lab: queue, unprivileged user, no network, read-only input, time and memory limit | A template that opens a socket or writes elsewhere fails |
| 4 | `render_context` and `render_turntable` in the typed tools (section 1.3) | An agent can order both without a path or a name |
| 5 | `still` version 2: same fields, marks and frame as `context`; version 1 retired | One look for all pictures |
| 6 | Names with leader lines, from the report, placed by a fixed rule | No label overlaps or points at a hidden structure, tested |
| 7 | Cutaway on a slice plane, with the source image on the cut | The outline on the cut equals the contour overlay of gate 7 |
| 8 | Exploded view, with "moved apart" in the picture and no scale bar between parts | Reviewed wording exists |
| 9 | USDZ, with the notice and a mark for partial structures | Opened on a real phone; lock holds after reading back |
| 10 | Pictures of the raw CT volume | Only if the browser's own path tracing is not enough |

## 9. Job description, version 2

Implemented in `studio/validate_job.py`. A job carries choices. It never carries geometry, measurements, colours, text or code, and an unknown field is an error.

| Field | Template | Type and range | Default |
| --- | --- | --- | --- |
| `template`, `version` | all | `turntable` or `context`; 2 | required |
| `model` | all | Absolute path, `.glb` | required |
| `model_sha256` | all | 64 hexadecimal digits; must match the file | required |
| `labels` | all | Absolute path, `.nii.gz`. Only its header is read, for the edge and the slices of the scan | none; required if a structure drawn at full strength is partial |
| `out_dir` | all | Absolute path, new or empty | required |
| `hide` | all | Structure keys in the model | `[]` |
| `width`, `height` | all | 256–2048, even | 1200 |
| `samples` | all | 1–512 per pixel | 64 |
| `seed` | all | 0 to 2³¹ − 1 | 0 |
| `language` | all | `en`, `es` | `en` |
| `theme` | all | `light`, `dark` | `light` |
| `start` | turntable | `anterior`, `posterior`, `left`, `right` | `anterior` |
| `frames` | turntable | 4–360 | 72 |
| `fps` | turntable | 1–60; without it no video | none |
| `views` | context | 1–6 of the six directions, no repeats | `["anterior"]` |
| `focus` | context | 1–24 structure keys, none of them in `hide` | required |

Rules beyond single fields: at most 64 KiB; no field twice; no `NaN`; no `..` in a path. Inside Blender: every key exists; every state may be shown; tiers C and D are refused, because their look is not built; the file's vertices are the ones Blender has.

Left out on purpose: colours, light, camera angle, zoom, captions, arrows. Each could be used to point at something as if it were a finding.

## 10. Studio mindset: a checklist for people and agents

- [ ] I can say which file each visible thing comes from.
- [ ] I looked the function up for 5.2 instead of remembering it.
- [ ] I measured the promise, on the asymmetric phantom, before I looked at a nice picture.
- [ ] I looked at the picture at full size: letters, border, scale bar, marks, legend.
- [ ] I broke it on purpose and saw it fail.
- [ ] I used public data or phantoms only.
- [ ] I added no option that no test covers.
- [ ] I wrote what I did not check.

## 11. Checklist for reviewing a template

**Input.** [ ] Reads the job through `validate_job` only. [ ] Refuses unknown fields, keys, tiers, states and Blender versions. [ ] Opens no `.blend`, no network, no other file.

**Code.** [ ] No `exec`, `eval` or text run as a script. [ ] No modifier, Geometry Nodes, displacement or edit operator on an imported mesh (a test reads the source for these). [ ] GPL-3.0-or-later identifier; sources of ideas named.

**Geometry.** [ ] `GeometryLock` at import and after the last render. [ ] Failure ends with code 1 and without `render.json`.

**Truth in the picture.** [ ] Orthographic, or no scale bar. [ ] Letters computed from the camera, in every frame. [ ] Notice in the picture. [ ] State, partial and tier drawn for every structure at full strength; what is not drawn is listed in the record. [ ] Colours from the file, "Standard", no clipping. [ ] Only approved sentences, and nothing that points at a place.

**Evidence.** [ ] Lab tests pass, damage tests included. [ ] A person looked at front, back, side and a cut face. [ ] Time and memory measured on a public study.

## Open questions

1. Do people read the dashed outline and the hatch as intended? Nobody has been asked.
2. In a video the dashes of an outline move along the edge as the shape turns. Is that disturbing, and should turntables use a legend instead?
3. How much GPU memory does a whole-body model need? Not measured: the container has no tool for it.
4. Does the result stay within one step of 255 on another card or driver?

## Sources

1. Blender Lab MCP, tool list. https://projects.blender.org/lab/blender_mcp/src/branch/main/readme_tools.rst
2. Blender Lab MCP, README, manifest and releases. https://projects.blender.org/lab/blender_mcp
3. https://nvd.nist.gov/vuln/detail/CVE-2026-10688
4. https://nvd.nist.gov/vuln/detail/CVE-2026-66004
5. https://nvd.nist.gov/vuln/detail/CVE-2026-10661
6. https://nvd.nist.gov/vuln/detail/CVE-2026-10662
7. MCP for Blender, README. https://github.com/ahujasid/mcp-for-blender
8. blenderwright, README. https://github.com/HoldMyBeer-gg/blenderwright
9. MifBlender, README. https://github.com/mifsopo1/MifBlender
10. Baku, README. https://github.com/anomalyco/baku
11. blender-ai-mcp, README. https://github.com/PatrykIti/blender-ai-mcp
12. polywright-blender, SKILL.md. https://github.com/m4bwav/polywright/blob/HEAD/skills/polywright-blender/SKILL.md
13. blender-skills, README and lighting skill. https://github.com/arjun988/blender-skills
14. VibePrevisBench, 2026-11. https://arxiv.org/abs/2611.15789
15. BlenderGym, 2025. https://arxiv.org/abs/2504.01786 and https://blendergym.github.io
16. 3DCodeBench, 2026-05. https://arxiv.org/abs/2606.01057
17. 3DHarnessBench, 2026-09. https://arxiv.org/abs/2609.06535
18. Smallman and St. John, Naive realism, Ergonomics in Design 2005 (abstract, from Crossref). https://doi.org/10.1177/106480460501300303
19. Hegarty, Smallman and Stull, J Exp Psychol Appl 2012 (abstract). https://doi.org/10.1037/a0026625
20. LL3M, 2025. https://arxiv.org/abs/2508.08228
21. BlenderLLM, 2024. https://arxiv.org/abs/2412.14203
22. SceneCraft, 2024. https://arxiv.org/abs/2403.01248
23. 3D-GPT, 2023. https://arxiv.org/abs/2310.12945
24. Blender 5.3 release notes. https://developer.blender.org/docs/release_notes/5.3/
25. Blender 5.3: Cycles. https://developer.blender.org/docs/release_notes/5.3/cycles/
26. Blender 5.3: Python API. https://developer.blender.org/docs/release_notes/5.3/python_api/
27. Blender 5.0: Python API. https://developer.blender.org/docs/release_notes/5.0/python_api/
28. Blender 5.2: Python API. https://developer.blender.org/docs/release_notes/5.2/python_api/
29. Blender 5.2 manual: command line. https://docs.blender.org/manual/en/5.2/advanced/command_line/arguments.html
30. Blender 5.2 manual: scripting and security. https://docs.blender.org/manual/en/5.2/advanced/scripting/security.html
31. Blender 5.2 manual: Cycles sampling. https://docs.blender.org/manual/en/5.2/render/cycles/render_settings/sampling.html
32. Different results from CUDA and OptiX (forum, search extract). https://blenderartists.org/t/different-render-results-from-cuda-optix/1374426
33. Blender 5.2 manual: displays and views. https://docs.blender.org/manual/en/5.2/render/color_management/displays_views.html
34. glTF importer documentation. https://github.com/KhronosGroup/glTF-Blender-IO/blob/main/docs/blender_docs/scene_gltf2.rst
35. bpy on PyPI. https://pypi.org/project/bpy/
36. Blender as a Python module. https://docs.blender.org/api/5.2/info_advanced_blender_as_bpy.html
37. Blender 5.2 manual: licence. https://docs.blender.org/manual/en/5.2/getting_started/about/license.html
38. Baer and others, Computer Graphics Forum 2011 (abstract). https://doi.org/10.1111/j.1467-8659.2011.01930.x
39. Preim and others, Computer Graphics Forum 2016 (abstract). https://doi.org/10.1111/cgf.12927
40. AuntMinnie on two AJR papers about cinematic rendering, 2017 (search extract). https://www.auntminnie.com/imaging-informatics/advanced-visualization/article/15618178/ajr-papers-shine-spotlight-on-cinematic-rendering
41. 3MF extension for Blender. https://extensions.blender.org/add-ons/threemf-io/
