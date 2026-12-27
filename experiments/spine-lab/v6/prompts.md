# Prompt study

Use [inspector](prompts/inspector.txt) to start a read-only inspection and [modeller](prompts/modeller.txt) to start a bounded change. The [revised review prompt](prompts/revised.txt) makes the priority of hard failures explicit. The [skill-guided prompt](prompts/skilled.txt) includes the [audit skill](skills/mr-candidate-audit/SKILL.md) when sent by the harness.

The experiment uses synthetic records. No study, measurements, private filenames or patient images are included. Each independent stand-in sees a system prompt, the same user request within a deck and a constrained ranking tool through the application's stand-in provider. The expected actions are computed locally by `oracle`. Each session submits a single batch of answers. A recorded model label does not prove the identity of an agent.

```bash
umask 077
V=experiments/spine-lab/v6
exchange=$(mktemp -d /private/tmp/mr-audit-XXXXXXXX)
.venv/bin/python "$V/bench_prompts.py" direct "$exchange" "$OUT"
```

Start a fresh model following [STANDIN.md](../../../src/trasluz/agent/STANDIN.md) with access to only that protocol and the new exchange folder. Use a different empty directory for every call. Preserve exchanges privately. Repeat with `skeptic` and `skilled`. The second deck adds `--transfer` and compares `direct`, `skeptic` and `revised`. After preserving the outputs, review any false advances separately from conservative errors.

The first deck revealed that a calibration failure could be treated as missing evidence in a partial field. The revised prompt explicitly checks invalid calibration, topology and geometry before evidence sufficiency. The second deck exercises this distinction in additional combinations. It is a targeted regression check after learning from the first deck. One batch per role cannot estimate an agent's reliability or clinical performance. The score measures agreement with a written rule. The rule is deliberately supplied more explicitly in some conditions.
