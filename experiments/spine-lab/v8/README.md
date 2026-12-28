# Spine Lab V8 · MRI reading context

This is an isolated prompt experiment. The main application does not discover these skills. It retains the same V7 candidate geometry to separate a change in reading instructions from a mesh revision. All teaching notes and starting prompts are in English. See [the agent kit](AGENT-KIT.md) for examples.

## Choose a guide

| Skill | Scope | Example evidence questions |
| --- | --- | --- |
| [MR signal](skills/mr-signal/SKILL.md) | S01–S10 | What does this acquisition encode? Could display polarity, motion, mixed tissue or ringing explain the stripe? |
| [Bone and disc](skills/mr-bone-disc/SKILL.md) | B01–B10 | Does the interface persist in both planes? Does the visible edge resolve separate layers? |
| [Muscle map](skills/mr-muscle-map/SKILL.md) | M01–M10 | Which fascia or bony landmark anchors the compartment? Is the edge cropped? |
| [Neurovascular anatomy](skills/mr-neurovascular/SKILL.md) | N01–N10 | What space contains the candidate? Can it be followed to a foramen or vascular branch? |

Each field guide ties an observation to a check or a decision to leave geometry unresolved. Source links and illustrated examples stay in the guide. The agent receives the role, the relevant skill instructions and selected field notes in one request. Its answer is advisory. Do not raise confidence, derive measurements or authorize mesh edits from its output.

## Reproduce in a separate private directory

Run from the repository root with the lab virtual environment. The guide and synthetic tests work independently of the private scene. The scene build additionally depends on verified V7 outputs, accepted base and axial registrations, the V6 acquisition audit and the isolated local Blender environment. Create a fresh tag for every build. Never reuse a previous output directory.

```bash
umask 077
V=experiments/spine-lab/v8
D=data/spine-lab
P=.venv/bin/python
tag="v8-$(date +%Y%m%d-%H%M%S)"
out="$D/$tag"
mkdir "$out" || exit 1
"$P" "$V/guide8.py" "$out/guide.html"
"$P" "$V/context8.py" reader S03 B08 N05
"$P" -m pytest -q -o addopts='' "$V"
```

For an operator exercise, use the local [stand-in protocol](../../../src/trasluz/agent/STANDIN.md) with one fresh, independent agent per request. Each command waits for an atomic response in its own exchange folder. Give the stand-in only its request and protocol. Keep the answer key and source code out of its context. No external API or patient data is required.

```bash
for role in v7 brief full; do
  "$P" "$V/bench8.py" "$role" "$out"
done
"$P" "$V/trace8.py" "$out"
```

The first experiment holds the synthetic deck and output schema fixed across three prompts. Its scoring key is a lab policy. The second checks whether the full reader can select a relevant field note and next action together. Both are small exercises with one response per prompt. Neither measures clinical performance, generalization or the accuracy of anatomical surfaces. The model name in the local request is a protocol label.

```bash
bash "$V/blender.sh" "$tag"
"$P" "$V/native8.py" "$D" "$out"
"$P" "$V/link8.py" "$D" "$out"
"$P" "$V/report8.py" "$out"
```

The report consumes both synthetic results and the scene verification. Open its `report.html` locally. Only the allowlisted `v8-agent-kit.zip` is independent of the study. Keep all study derivatives in the ignored private directory.

## What to inspect

- The browser adds accepted native T1 planes to the previous images. It compares projected V7 core and contextual outlines against the corresponding slice. V5 and archived application references can be toggled separately. Use the selector to jump to a section with a substantial interior. Its reference point is for navigation only.
- The gray readout is the nearest displayed pixel in a per-stack window. The second readout summarizes the selected mesh interior over the entire current plane. It uses the midrank within that frame's original pixel distribution including background. The color palette is a presentation convention. See [S05–S10](skills/mr-signal/references/field.md) before interpreting this signal.
- Three mesh sections inside a nominal slab and a fixed boundary exclusion reduce edge mixing. These are experimental sampling rules. They cannot establish a pure tissue class or a calibrated physical quantity.
- The section check matches the small vertex tie displacement used by the native cutter before comparing with VTK. Agreement is numerical consistency only. T1 acquisitions may already contribute to fitting. Never count their review as an independent holdout.
- In Blender open the embedded `mr_review8.py` in the Text Editor and run it manually. In Layout expand the sidebar with N and select **MR Review**. Object-specific topic buttons and the full catalog are available. Native T1 additions and relative signal readouts are in the browser. Blender retains the previous image cards and contours. The scene builder checks text, geometry, images and controls after reopening in headless Blender.
