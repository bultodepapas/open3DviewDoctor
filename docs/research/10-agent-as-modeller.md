# Research report 10: the agent as a modeller

Scope: what an AI agent can usefully do to a 3D model of a scan, how its work can be checked without trusting it, and which options were built. It answers [decision 28](../decisions.md). How the result works is in [docs/modeller.md](../modeller.md). All measurements are in [experiments/agent-modeller](../../experiments/agent-modeller/README.md).

Research date: 2026-12-27. Continues [report 08](08-blender-studio.md), which covers Blender servers, skills and public benchmarks.

Conventions: "measured" means measured for this report on public data, simulated thick slices, in the lab container. Everything else is quoted from the source named; "(abstract)" and "(search extract)" say how much of it was read.

## Key findings

- **An agent can be a modeller without being trusted.** It works on copies, scripts compare every part with the slices, and a second agent can only take away. All of it runs without root and without a network.
- **It brings the model hardly closer to the truth.** Ten held-out patients, slices about 5 mm apart: mean surface error 0.352 to 0.341 mm (−3 %), 0.349 mm (−1 %) if only parts that pass as measured are used. Liver and spleen gain 12–13 %, most other structures nothing (measured).
- **What gain there is comes from a test, not from skill in modelling.** Hiding every second slice shows which way of filling the gaps suits a structure. A fixed program uses it as well as a language model does. So the pipeline can have that gain without an agent.
- **The checks catch what matters and miss what is small.** No lump or dent of 1.5 pixels or more passed as measured in 720 tries. One of 1 pixel can (measured).
- **The checks do not know what is closer to the truth.** They know what the slices support. Rejected steps were on average as good as accepted ones (measured).
- **The value of the agent lies elsewhere:** joining pieces, drawing a tube or a continuation on request, clean surfaces, all of them marked for what they are.

## 1. What there is to gain

The pipeline draws surfaces from an outline on each slice. On a slice the outline is known to about a pixel. Between slices nothing was seen. So a better model can only come from three places:

1. a better guess about the space between slices;
2. a cleaner drawing of what is already known;
3. an honest picture of what is not known: a missing link, a cut edge.

Everything else that a modeller could add would come from the model's idea of anatomy, not from the person. That is the line the checks have to hold.

## 2. The options

| | Option | What the agent does | Verdict |
| --- | --- | --- | --- |
| A | **Refine within the measurement** | Chooses how the gaps are filled, smooths terraces, restores volume, thins the mesh | **Built.** The main use. Can keep its tier |
| B | **Rebuild from measured features** | Tube along the measured centre line, bridge between two measured pieces | **Built.** Always tier C, however close it is |
| B2 | Loft or fit a shape template (a typical vertebra) to the outlines | Would replace a person's shape by a typical one where the scan is silent | **Not built.** The checks could not tell a good fit from a plausible invention, and a template carries an idea of what is typical |
| C | **Complete beyond the evidence** | Plain continuation past the edge of the scan | **Built, off unless asked for.** Tier D, a separate object, outside the scan only |
| C2 | Replace a missing or mirrored side from the other side | Copies left to right | **Not built.** It would invent the very thing a reader might look for |
| D | **Scene and presentation** | Chooses views, focus and what to hide | **Already there** as studio templates with typed jobs ([report 08](08-blender-studio.md)). Shapes and scenes stay apart: a script for a shape never makes a picture |
| E1 | **Audit by numbers** | Checks measure every part against the slices | **Built.** The only judge |
| E2 | Audit by pictures | The agent looks at an outline drawn over the slice | **Not built.** It would send pixels of a study to a provider, so only a person may switch it on. Agents also miss their own errors in renders ([report 08](08-blender-studio.md), source 14) |
| F | **Two agents** | A modeller and an independent auditor | **Built.** The second can only take away |
| G | **Hold-out test** (own idea) | Hide every second slice, rebuild, compare with the hidden ones | **Built.** Gives the agent a goal that it can measure itself and that no opinion can move |
| H | **Change against surroundings** (own idea) | Compares every changed spot with the surface around it | **Built,** after the first red team got a lump through |
| I | Many candidates, scripts pick | The agent proposes several ways; the hold-out test ranks them | **Built** as part of the skill |
| J | Learn from past sessions which way suits which kind of structure | Stores choices per kind, never a shape | Not built. Cheap, and worth trying once there are enough studies |
| K | An uncertainty shell: draw the space between the two bounding outlines | Shows what is *not* known instead of one guess | Not built. The evidence code already computes the bounds. The most honest picture of a thick-slice scan |

## 3. How each part was decided

### The judge is a script

A language model is a poor judge of its own work. Without outside feedback, self-correction did not improve reasoning and sometimes made it worse [1] (abstract). Models that rate text recognise and prefer their own [2] (abstract). In Blender, agents inspected their renders and still did not correct their errors (report 08, source 14, abstract).

So acceptance is a table of limits on measured numbers. The agent gets the numbers back, with the limit beside each. That is outside feedback in the sense of [1].

### The evidence rule

A rule such as "stay within one voxel of the pipeline's surface" would forbid every improvement. A rule such as "stay near the truth" cannot be tested, because the truth is not there. The rule chosen asks only what the slices can answer: is a point outside *both* neighbouring outlines, or deep inside *both*? It needs no idea of anatomy and prefers no way of filling a gap.

Its blind spot is the space between two unlike outlines, where many surfaces are possible. The red team found it at once: a narrow lump of three pixels between two slices still counted as measured. Option H closes it down to about one pixel.

Its other limit: a thin structure that runs sideways from slice to slice truly lies outside both outlines halfway between them. The rule calls that "added". This costs some real improvement, and it is the safe side to err on.

### The hold-out test

Withholding slices and predicting them is the usual way to score interpolation between contours, for example in [3] (search extract). Here the same idea works *inside* one study, as a tool: the scan judges the method, on the person's own structure, before anything is shown. The gaps are doubled, so its error is not the accuracy of the model.

### The auditor

| Question | Choice | Why |
| --- | --- | --- |
| What does it see? | Numbers, limits, the steps | No text from the modeller, so nothing to be persuaded or instructed by |
| What may it decide? | No objection, care, correct, reject | A second opinion is worth having only when it can say no. It cannot say yes to what the scripts refused |
| How do they disagree? | The more careful side wins | No third judge, no debate |
| When does it end? | Two rounds of correction | After that a part is taken or left |
| Who runs it? | Another session; another model if the operator has one | [2] speaks for a different model. Not measured here |

### The sandbox

| Way | Needs | Verdict |
| --- | --- | --- |
| **User namespaces, `pivot_root`, no capabilities, systemd scope** | Nothing beyond util-linux and a kernel that allows user namespaces | **Built and tested** |
| `bubblewrap` | One more package | The same mechanism. A drop-in if the hand-written part should go |
| Podman, rootless | Package, image, storage | More to maintain, no stronger |
| gVisor | A separate runtime | Would also filter system calls. **The next step** if strangers' studies are ever processed |
| A list of forbidden words in Python | – | Not a protection. Kept only as an early, readable refusal |

## 4. What was measured

All figures, the data and the limits: [experiments/agent-modeller](../../experiments/agent-modeller/README.md). In short:

| Question | Answer |
| --- | --- |
| Is the agent's surface closer? | Practically the same: −3 % in the mean, −1 % at the 95th percentile, ten patients |
| For which structures? | Liver 0.366 to 0.321 mm, spleen 0.286 to 0.249 mm. Vertebrae and discs 3–4 %, the vertebrae with a worse 95th percentile |
| Does a language model do better than a fixed program? | Not shown. On the four patients it played, −2 %, all of it counted as measured. The program kept modelled parts too, so the two are not the same comparison |
| Did scripts of its own help? | No. Two ideas, neither better than the library in the hold-out test overall, one rejected when applied |
| Do the checks pick the better surfaces? | No. They pick the supported ones |
| What gets through? | A narrow lump or dent up to 1 pixel (0.94 mm), a wide one up to 0.75 pixel, a shift of 0.25 pixel |
| Does the hold-out test choose well? | On development data its ranking agreed with the truth (rank correlation 0.77, 57 pairs). On structures with few slices it does not |

## 5. What to try next

1. **Give the pipeline the hold-out test.** `prepare` could choose the reach of its interpolation per structure, with no agent and no model. This is where the measured gain is.
2. **Judge a sideways slide for what it is.** `follow` won the hold-out test on every set of discs and is mostly refused, because a surface that slides from one outline to the next lies outside both halfway. A rule that first matches the two outlines could allow it. The red team has to be run again on such a rule.
3. **Draw the uncertainty** (option K) instead of a better guess.
4. **Real thick slices with a real segmentation.** Everything here had perfect outlines.
5. **Show the auditor the hold-out results,** and plant errors for it to find. So far only its path was tested.
6. **A system call filter** before the sandbox runs scripts on behalf of strangers.

## Note of 2026-12-27: against the pipeline's new default

Written after the report, which stands as it was. The first item of section 5 was built the same day: `prepare` chooses the reach of its filling per structure by the hold-out test (commit 0597d5f). The comparison was run again on the same ten held-out patients and 121 structures, with the same truth and the fixed program as the player, on the same machine (AMD Ryzen 5 5500). The language model did not play again.

| Mean / 95th percentile, mm | Pipeline | Agent, as kept | Agent, measured parts only |
| --- | --- | --- | --- |
| Pipeline as in this report | 0.352 / 1.301 | 0.341 / 1.292 | 0.349 / 1.298 |
| Pipeline with the new default | 0.342 / 1.292 | 0.338 / 1.289 | 0.342 / 1.292 |

So the agent's version is now 1 % closer in the mean, not 3 %, and not closer at all if only the parts that pass as measured are used. Liver: 0.317 to 0.306 mm; spleen: no longer any gain. This confirms the report's third finding: the gain came from the test and not from the agent. The details are in [experiments/agent-modeller](../../experiments/agent-modeller/README.md#the-same-comparison-with-the-pipelines-new-default).

Item 5 of section 5 is half done: the auditor now sees the hold-out result of a part, and signs that a script computed. Errors planted by a script show what those signs find and miss. No auditor has yet been tested against planted errors.

## Sources

1. Huang J. et al. Large Language Models Cannot Self-Correct Reasoning Yet. ICLR 2024. https://arxiv.org/abs/2310.01798 (abstract)
2. Panickssery A., Bowman S. R., Feng S. LLM Evaluators Recognize and Favor Their Own Generations. NeurIPS 2024. https://arxiv.org/abs/2404.13076 (abstract)
3. Contour interpolation by deep learning, tested on withheld slices of 15 organs, 2022. https://pmc.ncbi.nlm.nih.gov/articles/PMC9768435 (search extract)
4. Raya S. P., Udupa J. K. Shape-based interpolation of multidimensional objects. IEEE Transactions on Medical Imaging, 1990. https://pubmed.ncbi.nlm.nih.gov/18222748/ (the method the pipeline and `rebuild` start from)
5. Linux manual pages `user_namespaces(7)`, `pivot_root(2)`, `unshare(1)`, `setpriv(1)`. https://man7.org/linux/man-pages/
