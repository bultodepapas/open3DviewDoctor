# What the tool is for

[Task index](guide/index.md) · [Supported inputs](guide/inputs.md) · [Product limits](risks-and-compliance.md)

A person should be able to bring an imaging exam and see how the structures in it fit together. A clinician can use the same view to explain anatomy. The browser connects the representation to the original slices. Blender provides a scene for closer inspection and presentation. The product makes no clinical judgments.

## Why it works this way

| Decision | Reason |
| --- | --- |
| Route each exam before building | Different acquisitions contain different evidence. A flat X-ray reference must stay flat. |
| Reuse a [recipe](guide/model.md) across exams | Instructions, passes and tools transfer. Geometry and patient-specific decisions belong to one exam. |
| Give agents [typed tools](guide/agents.md) and [selected skills](guide/skills.md) | A lumbar MRI needs different instructions from a chest CT. A small, relevant tool context also limits exposure. |
| Keep labels and source images alongside surfaces | A smooth surface can hide a gap. [Checks](guide/verification.md) can show what supports each structure. |
| Model on a copy | An agent can try a correction while the original remains available for comparison. |
| Keep the pipeline local | Processing and viewing must remain usable without a cloud account or a working network. |
| Share results across [two views](guide/library.md) | People need different navigation and vocabulary for the same facts. |
