---
name: mr-candidate-audit
description: Decide which experimental Blender MR surface candidates merit independent review using paired mesh, pose and image checks. Use for candidate triage after fitting.
---

# Audit a surface edit

Use the V6 lab in `experiments/spine-lab/v6`. Read only the relevant rows of the private run's `preflight.json`, `quality.json`, `distances.json` and `stress.json`, or the equivalent supplied records. Verify digests with the local scripts. Keep the original intact.

First separate hard failures from missing evidence.

- **Reject** an invalid transform, stale identity, changed connectivity when correspondence is required, an intersection, or an observed motion above the job budget. A hard failure takes priority over a missing check.
- **Hold** when coverage differs between candidates, an expected orientation is missing, a surface is truncated, the check participated in fitting, or the gain changes sign under plausible pose shifts. A held edit stays separate. Ask the local tools for the missing evidence.
- **Advance** for human review only when geometry passes, the matched validation views all beat their own offset controls and all paired gains remain positive across the tested poses. A tie supports retaining the baseline.

Use the same acquisition planes and structures in each comparison. Inspect the worst direction and smallest gain first. Keep distance to the nearest triangle distinct from motion of an indexed vertex. A remesh alone can change vertex distances. A focal outlier can disappear from HD95. Inspect the maximum against the applicable limit.

The V6 stress command reports signed fractions above a shifted control. Multiply by 100 for percentage points. A thin set of tested poses is a sensitivity check. It cannot yield a confidence interval or an anatomical error bound. Never turn an advance into a measured structure.
