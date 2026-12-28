# Agents at the modeller's bench

What happens when a language model is given the bench of [docs/bench.md](../../docs/bench.md): a survey of the study, recipes to build variants of a structure, witnesses that score each variant, and a verdict from slices that were held back.

Everything here was measured on **2026-12-27** on three people of the public SPIDER collection (lumbar MR, CC BY 4.0; cases 142, 162 and 209, the only ones with labels on all three of our prepared series), in the lab container (CPU only), with the working tree of that day. They are **development cases**: the bench was changed between the rounds because of what they showed. No number here is a result on unseen data.

**Truth error** is the mean two-way distance in millimetres between a model and the collection's own fine segmentation, where both mean the same part. The agent never sees it. "Measured" is the pipeline's model without any agent.

## Scripts

| File | Does |
| --- | --- |
| `truth.py` | Loads a case and its truth; `error(mesh, truth)` |
| `sweep.py` | Builds a fixed list of recipes and writes each one's witnesses and truth error: `python sweep.py CASE OUT.jsonl [between]` |
| `verdicts.py` | Puts each recipe before `keep` and writes the verdict, what was kept and its truth error: `python verdicts.py CASE OUT.jsonl` |
| `registration.py` | How far off a registration is when its two halves agree, on known movements |
| `tools.py`, `prompts.py` | The bench as tools for a chat model, and the two prompts (`GUIDED`: a suggested order; `FREE`: the rules only) |
| `agent.py` | A sitting with a chat-completions provider (DeepSeek). The key comes from the environment |
| `serve.py` | The same bench for a stand-in that answers through files (an Opus 5.6 sub-agent) |

## A fixed recipe, without an agent

| Case | Structure | Measured | Trace the image edge | Trace, and fill from the other two series |
| --- | --- | --- | --- | --- |
| 209 | Vertebrae | 0.856 | 0.756 | 0.708 |
| 142 | Vertebrae | 0.872 | 0.840 | 0.798 |
| 162 | Vertebrae | 0.970 | 0.913 | 0.877 |
| 209 | Discs | 1.415 | 1.408 | 1.381 |
| 142 | Discs | 1.442 | 1.433 | 1.405 |
| 162 | Discs | 0.869 | 0.810 | 0.781 |

A recipe that let the outline leave the model's own freely was worse than the plain trace in six of six, and was removed. Deciding near each series' own slices (`every_series`) on case 209 lowered the 95th percentile for vertebrae (2.506 against 2.630 mm) and not the mean (0.738 against 0.708).

## Sittings

Truth error of what the agent kept, in millimetres. Case 209 unless named.

| Round | Agent | Prompt | Builds | Vertebrae (measured 0.856) | Discs (measured 1.415) |
| --- | --- | --- | --- | --- | --- |
| 1 | deepseek-v4-pro | free | 11 | 0.708 | 1.381 |
| 1 | deepseek-v4-pro | guided | 3 | 0.721 | 1.379 |
| 1 | deepseek-flash | free | 21 | 0.715 | 1.415 (kept the measured one) |
| 1 | Opus 5.6 stand-in | free | 15 | 0.738 | **1.445, worse than measured** |
| 2 | Opus 5.6 stand-in | free | 9 | 0.729 | 1.406 |
| 2 | deepseek-v4-pro | free | 21 | 0.722 | **1.448, worse than measured** |
| 2 | deepseek-v4-pro, case 142 | free | 12 | 0.820 (measured 0.872) | 1.429 (measured 1.442) |
| 2 | deepseek-v4-pro, case 162 | free | 12 | 0.871 (measured 0.970) | 0.770 (measured 0.869) |
| 3 | Opus 5.6 stand-in | free | 10 | 0.729 | 1.406 |

Between the rounds: after round 1 the free outline was removed, the last word went to slices of the judging series that the agent had not seen, numbers got a spread, and `inspect` was added. After round 2 `inspect` writes pictures; the stand-in of round 3 could not open them (relative paths), so round 3 is round 2 again without pictures.

The first DeepSeek sitting used 137,025 tokens in 376 seconds.

## What this says

1. **The gain is in the recipe, not in the agent.** Tracing the image edge and filling from the other series takes 8 to 17 % off the vertebrae's error, whoever chooses it. Every agent landed within a few hundredths of a millimetre of the fixed recipe.
2. **Agents now differ, and the differences are not improvements.** With real choices the models behaved differently: the weaker one stopped early, the stronger ones searched. Searching for a high number on an imperfect witness made the discs worse than the measured model twice.
3. **A verdict from hidden slices of the home series alone is not enough.** In round 2 on case 209 the kept discs were "shown better" by hidden slices only, with no judging series left because all series had been used, and they were worse on truth. A variant that uses every series has no independent judge. Since then `keep` answers `no_independent_judge` for such a variant and the measured surface stays. How weak such a verdict can be was measured on 2026-12-27 for surfaces filled from a reference shape: hiding every second slice makes the gaps twice as wide as they are, which favours whatever knows a whole vertebra. With the full correction (`share` 1) hidden slices called all 60 fits of the development cases better than the pipeline's filling, and 27 of the 60 were ([reference_rules.py](../agent-modeller/reference_rules.py)). `keep` relies on held-back slices too, so a verdict from them is a reason to look and not a proof. For those surfaces the ceiling on the distance from the measured surface does most of the work ([modeller.md](../../docs/modeller.md#a-surface-filled-from-a-reference-shape)).
4. **Judges are weak inside one family of recipes.** Across the tracing recipes, the edge score in a judging series follows truth on case 209 and hardly on the other two.

## After the rounds: two faults of the bench, found and fixed

Both times that an agent's discs came out worse than the measured model, the discs had been built **without the vertebrae beside them**. An outline is held in place by its neighbours; alone, a disc grows into the room a vertebra would take. On case 209 the same recipe gave 1.447 to 1.451 mm for discs built alone and 1.400 to 1.420 mm with the vertebrae present (measured 1.415). `build` now always builds with every structure of the case present and hands back the ones that were asked for. So finding 2 above is, at least in part, a fault of the bench and not of the agents.

A variant that uses every series had no independent judge (finding 3). Now a helping series gives only every second slice while a recipe is tried; its other slices judge the variant in `keep`; a recipe that is kept is built again with all slices. Checked on case 209 with six recipes that use the other series: every variant that was kept is better than the measured model for vertebrae (0.704 to 0.732 against 0.856) and equal or better for discs within 0.005 mm (1.400 to 1.420 against 1.415); the one recipe that the held-back slices spoke against was not kept. One case, a development case.

A fourth round on the corrected bench, the same day:

| Agent | Case | Builds | Vertebrae kept (measured) | Discs kept (measured) |
| --- | --- | --- | --- | --- |
| Opus 5.6 stand-in | 209 | 10 | 0.720 (0.856) | 1.406 (1.415) |
| deepseek-v4-pro | 209 | 15 | 0.723 (0.856) | 1.406 (1.415) |
| deepseek-v4-pro | 142 | 18 | 0.830 (0.872) | 1.439 (1.442) |
| deepseek-v4-pro | 162 | 11 | 0.878 (0.970) | 0.794 (0.869) |

Eight of eight kept structures are better than the measured model; in the first two rounds it was ten of twelve, with two worse. The gain on the discs of two cases is within a hundredth of a millimetre, which is nothing. The stand-in looked at four pictures of `inspect` and said that they tipped one decision (the flanks of the vertebrae, between the sagittal slices, bulged outwards).

`parts` was added after this round, at the stand-in's request: two variants compared part by part (on the slices of the home series and between them; walls that face the next slice and walls within a slice), for every series that judges both. No agent has used it yet. Tried by hand on case 209 it says what anatomy predicts: tracing the image edge improves the walls that lie within a sagittal slice (both judges, +0.09 to +0.29 on the edge score) and changes nothing on the walls that face the next slice; filling from the coronal series improves exactly those walls for the discs (+0.14 for the axial judge). For the vertebrae the axial judge calls the same filling worse on every part, while truth calls it better (0.731 against 0.766 mm): one more sign that a single judging series is a weak witness for vertebrae.

### The outline code changed afterwards

Every figure above was computed before a fault in the outline code was corrected the same day (`prepare/refine.py` and `prepare/interpolate.py`: where two structures touch, the stored distance ran to each structure's own outline and not to the border they share). The agents' rounds have not been repeated with the corrected code. The check by hand on case 209 has, with the same six recipes:

| | Vertebrae (measured 0.856) | Discs (measured 1.415) |
| --- | --- | --- |
| Five recipes kept, built again with all slices | 0.704 to 0.731 | 1.403 to 1.412 |
| One recipe the held-back slices spoke against | not kept | not kept |
| Discs built alone, two recipes | | 1.446 and 1.447 |

So both findings hold with the corrected code: what is kept is no worse than the measured model, and discs built without their neighbours are worse than it. The `parts` figures were not recomputed.

### Round five, with the corrected outline code

The same sittings again, the same day, on the code of commit `51b03ba` (free prompt, one sitting each):

| Agent | Case | Builds | Vertebrae kept (measured) | Discs kept (measured) | Best disc variant that was built |
| --- | --- | --- | --- | --- | --- |
| deepseek-v4-pro | 209 | 13 | 0.718 (0.856) | 1.404 (1.415) | 1.393 |
| deepseek-v4-pro | 142 | 11 | 0.816 (0.872) | 1.430 (1.442) | 1.418 |
| deepseek-v4-pro | 162 | 14 | 0.874 (0.970) | 0.793 (0.869) | 0.759 |
| deepseek-flash | 209 | 23 | 0.718 (0.856) | 1.404 (1.415) | 1.299 |

Again eight of eight kept structures are better than the measured model, and the vertebrae are where round four had them. Two things are new. The smaller model, which stopped early in round one, now searched the longest and ended on the same recipe as the larger one. And for the discs every sitting had built a variant that truth calls better than the one it kept, once by a tenth of a millimetre (a recipe that reads the disc's edge as the brighter side): the witnesses do not find the best disc, they only keep out the bad ones.

## After the review: a judge by sections

A [review](../../docs/research/15-spine-lab-review.md) found the witness of all rounds above wrong in two ways: it read mesh corners without weights, and its spread was far too small. `keep` also kept what was not shown to be better, and kept another shape than the judged one. All four are corrected ([bench.md](../../docs/bench.md)). The truth errors above do not depend on the witness and stand. **Every edge score, spread and verdict above comes from the old witness.** The agents' sittings have not been repeated.

Case 209 again, on 2026-12-27 (Apple M1, working tree on commit `224bf11` with the corrected bench), `verdicts.py`. Truth error in mm; measured: vertebrae 0.856, discs 1.415.

| Recipe | Vertebrae: built | Verdict | Kept | Discs: built | Verdict | Kept |
| --- | --- | --- | --- | --- | --- | --- |
| `trace` | 0.769 | better | 0.769 | 1.430 | better | 1.430 |
| `trace-reach0.75` | 0.797 | better | 0.797 | 1.432 | better | 1.432 |
| `trace-reach2.5` | 0.753 | mixed (depth, v3) | measured | 1.422 | better | 1.422 |
| `trace-strong` | 0.753 | mixed (depth, v3) | measured | 1.426 | better | 1.426 |
| `trace-blur2` | 0.789 | better | 0.789 | 1.415 | better | 1.415 |
| `model+v2` | 0.823 | mixed | measured | 1.376 | mixed | measured |
| `model+v2+v3` | 0.813 | no independent judge | measured | 1.372 | mixed | measured |
| `trace+v2` | 0.736 | better | 0.736, as judged | 1.408 | better | 1.404, judged again |
| `trace+v3` | 0.739 | better | 0.728, judged again | 1.416 | mixed (depth, v3) | measured |
| `trace+v2+v3` | 0.730 | better | 0.718, not judged | 1.412 | mixed (depth, v3) | measured |
| `trace-strong+v2+v3` | 0.717 | better | 0.711, not judged | 1.406 | mixed (depth, v3) | measured |
| `every+v2` | 0.767 | mixed | measured | 1.398 | better | 1.398, as judged |
| `every+v3` | 0.856 | worse | measured | 1.393 | worse | measured |
| `every+v2+v3` | 0.822 | worse | measured | 1.386 | worse | measured |

- Of the first eleven recipes the old rule kept 19 of 22 shapes, the new one 13.
- **The verdict on discs does not follow the truth.** The recipes it keeps are among the worst on truth and the ones it refuses among the best. The differences are 0.04 mm at most; two runs of the truth measure differ by about 0.01 mm.
- **What undid a gain was always the other depth and never a shift or a turn** (five times, always in the axial series). A quarter of a 4.5 mm slice is 1.1 mm, much more than the 0.4 mm of the shifts.
- A series that shows a small gain which does not last does more harm than one that shows none: `trace-strong` was refused for a gain of 0.080 in the axial series that another depth undoes, and `trace` passed because its 0.047 there did not count and was not tested.
- **The largest distance shows what the 95th percentile hides.** The kept discs of `every+v2` have a place 15.9 mm from the measured surface, with a 95th percentile of 1.2 mm. Nothing refuses that yet.
- Two structures kept from different recipes collide: vertebrae of `trace` with the measured discs overlap by 1.7 mm, and those of one recipe do not (`Bench.neighbours`).

The figures of `parts` with the new judge (`trace` against measured): both judges still see the gain on the walls that lie within a sagittal slice (+0.09 to +0.16, before +0.09 to +0.29) and none on the walls that face the next slice. Filling from the coronal series still helps the discs between the slices (+0.063), but its gain on the walls that face the next slice (+0.096, before +0.14) no longer counts: it would have to be 0.135. For the vertebrae the axial judge still calls the same filling worse, on three parts of four.

## What the agents asked for

Collected from the critiques of the Opus stand-ins, most wanted first: a recipe for one region (a slice range, a single vertebra or disc) with the judges' numbers for that region; reasons for a refusal that say where and by how much; a check of overlap and gaps between neighbours; a reliability weight per judge; absolute paths or the picture itself in the answer of `inspect`; fresh evidence in `keep` instead of the numbers of `build` repeated.
