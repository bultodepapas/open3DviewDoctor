"""Read local Git evidence without refreshing refs, updating indexes or reading a study.

Run from the repository root with a private output folder inside data/spine-lab.
Labels are reviewed summaries. New commit messages, author names, arbitrary ref names,
worktree locations, emails and raw diffs never enter the report.
"""

import argparse
import html
import json
import os
import re
import subprocess
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LAB = ROOT / "data/spine-lab"
# The index also works on subsequent revisions. Unknown IDs get a path-based summary.
REVIEWED = dict(
    line.split(" ", 1)
    for line in """
ef939dc Project outline, inputs and verification design
2886712 Early pipeline, common contracts and test data tools
dea8ae5 Separate private study material from public tests and documentation
3c3fc79 Share anatomical colours and trust indicators across rendering stages
50149a7 Local server and build-free 3D viewer
9d0cc7e Typed tools, MCP server and function adapters
fc8f3ae Record how runs finish and merge excluded labels
3456ced Studio licence information and private output modes
a1ab5bd CLI imports
3619051 Choose study skills from technical evidence
569a8e0 Fill gaps while preserving sampled labels
533de93 Report interpolation experiments
9aee91b Blender templates and a check for vertex changes
75c96fb Add studio controls, fixed wording and stop handling
3a13f06 Surface extraction, bounded decimation and detail levels
e363826 Propagate warnings and tighten checks on inputs and wording
85cca78 Compare mesh levels to labels with gate 5
97366d3 Separate Blender proposals from deterministic acceptance
208e186 Agent loop with live and stand-in providers
2664505 Public ingestion exercise covering 206 runs
fb637d8 Correct ingestion after the public exercise
6b1752d Retain finer triangles when the coarse level fails
f99cc07 Avoid duplicate evaluation of the finest mesh
639d5e4 Correct two segmentation codes
7dc833b Add the Blender modelling agent and checks
ad123ea Web workflow from upload to reviewed surface
feb240c Stop segmentation and clean up copied inputs
bcbd88d Attribute verification messages to software outlines
5c30403 Document outcomes of the second chat trial
91b22f7 Evaluate the modelling agent on public data
1ab0893 Make agent modelling optional
e2ab1dc Clarify which model produced each reported figure
95bc3b5 Draft controls, approvals and mesh stages in the application
038ab9a Allow agent modelling on selected studies
0597d5f Select interpolation reach with hidden slices
dfaece1 Speed up mesh levels and check longer fills
ec7cfff Review a live modeller and auditor session
7638534 Serve illustrations separately and revise forwarded host handling
c832bc3 Document forwarded names
2c130b8 Keep objections open until the underlying part changes
4fca5a9 Add a local inbox for studies
3f20dab Document the experimental phase
f50a4b9 Set priorities for geometry, modelling and viewing
1b0032e Resolve false alarms in the second modelling session
a927bba Record run provenance and compare two runs
4c472eb Improve materials, lighting and framing
71328a0 Set default visibility for fidelity markings
d58ef0a Separate personal and professional exam workflows
24329d2 Store model versions, provenance and comparisons
8d464b6 Retain processing history and expose model choices
a755fc0 Give both agents pictures, a reference model and surface classes
ef98946 Wait for the selected run in the application test
98c0b97 Wait for auditor status to clear in tests
78e58f6 Review boundary methods, image quality and agent tools
f53b06c Consider subscription-based model access
c037a93 Fix four false alarms in Spanish output
d58396b Layer skills and identify the study before modelling
962ce1d Clarify accepted wording and refusal behaviour
4ef85ce Align skill precedence in the tool and documentation
bdaf5a8 Refine boundaries and use companion scans between slices
51b03ba Test surface recipes against reserved slices
7f19852 Use a second MR model to separate vertebrae and discs
31c354a Add subscription-based model access
9552a34 Test skills with two DeepSeek models
453b8e4 Prefer sagittal spine slices and display a translucent canal
8a0932c Accept correctly attributed views, levels and quoted wording
4934108 Combine interpolation experiments, app changes and studio looks
33e3598 Integrate boundary refinement and fusion into processing
3d4d090 Add run remarks, browser sign-in and modelling pictures
437a49c Add named looks, inferred parts and reuse of earlier runs
fb779ab Merge the parallel application and lab changes
1c95982 Require inferred parts to stay separate and report their evaluation
e688496 Collect spine lab V1–V6 alongside segmentation, modelling, studio and app changes
""".strip().splitlines()
)
SOURCE = re.compile(
    r"(?:src/trasluz|experiments|tests|studio|web|design|skills|docs)/"
    r"(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_.-]+\.(?:py|js|css|html|md|sh|json|toml|svg|txt|csv)$"
)
# Unpublished files may include private filenames. Only disclose reviewed additions.
ADDITIONS = {
    "src/trasluz/modeler/regions.py",
    "tests/modeler/test_modeler_regions.py",
    "tests/modeler/test_modeler_repairs.py",
    *(
        f"experiments/spine-lab/v7/{name}"
        for name in (
            "blender.sh",
            "bone_fit.py",
            "history.py",
            "legacy.py",
            "link.py",
            "planes7.py",
            "portrait.py",
            "README.md",
            "report7.py",
            "run.sh",
            "studio7.py",
            "test_bone_fit.py",
            "test_trial.py",
            "trial.py",
            "viewer.html",
            "viewer.js",
        )
    ),
}
ENTRY = {"main", "origin/main", "origin/HEAD"}


def git(*args, where=ROOT):
    return subprocess.check_output(
        ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", *args],
        cwd=where,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"},
    ).decode(errors="replace")


def area(path):
    for name, roots in (
        ("Spine lab", ("experiments/spine-lab/",)),
        ("Model and audit", ("modeler", "simulate", "agent-modeller", "bench")),
        (
            "Pipeline",
            ("segment", "prepare", "mesh", "fuse", "run.py", "verify", "thick-slice", "ingest"),
        ),
        ("Skills and agents", ("skills", "skill-evals", "agent", "tools")),
        ("Viewing", ("web/js/", "web/css/", "studio/", "design/", "serve")),
        ("Application", ("app", "compare", "web/")),
        ("Documentation", ("docs/",)),
    ):
        if any(path.startswith(r) if "/" in r else r in path.split("/") for r in roots):
            return name
    return "Project"


def history():
    raw = git(
        "log",
        "--all",
        "--reverse",
        "--topo-order",
        "--no-renames",
        "--numstat",
        "--diff-merges=first-parent",
        "-z",
        "--format=@%H %cs %P",
    )
    commits = []
    for part in raw.split("\0"):
        if part.startswith("@"):
            sha, date, *parents = part[1:].split()
            row = {
                "id": sha,
                "date": date,
                "parents": parents,
                "title": REVIEWED.get(sha[:7]),
                "groups": Counter(),
                "additions": 0,
                "deletions": 0,
                "files": 0,
            }
            commits.append(row)
        elif part:
            adds, removes, path = part.lstrip("\n").split("\t", 2)
            row["groups"][area(path)] += 1
            row["files"] += 1
            row["additions"] += int(adds) if adds.isdigit() else 0
            row["deletions"] += int(removes) if removes.isdigit() else 0
    for row in commits:
        if not row["title"]:
            row["title"] = "Update to " + ", ".join(sorted(row["groups"]))
    return commits


def names():
    # Branch and tag names can include identifying information.
    rows = git("for-each-ref", "--format=%(objectname) %(refname)").splitlines()
    return {
        full: {
            "alias": name
            if (name := full.split("/", 2)[-1]) in ENTRY
            else f"{full.split('/')[1]} ref {i}",
            "id": sha,
        }
        for i, (sha, full) in enumerate((line.split() for line in rows), 1)
    }


def tree_blobs(sha):
    result = {}
    for part in git("ls-tree", "-rz", sha).split("\0"):
        if part:
            entry, name = part.split("\t", 1)
            if SOURCE.fullmatch(name) and entry.startswith("100"):
                result[name] = entry.split()[2]
    return result


def changes(work, active, known):
    rows = []
    status = git(
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        "--no-renames",
        "--ignore-submodules=none",
        where=work,
    )
    for item in status.split("\0"):
        if not item:
            continue
        xy, path = item[:2], item[3:]
        entry = {"status": xy, "path": "Undisclosed path", "comparison": "Uncompared"}
        if path.startswith(".claude/worktrees/"):
            entry["path"] = "Nested checkout link"
        elif path in known:
            entry["path"] = path
            file = work / path
            if not file.exists():
                entry["comparison"] = "Removed" if path in active else "Absent in both"
            elif file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(work):
                blob = git("hash-object", "--no-filters", "--", path, where=work).strip()
                entry["comparison"] = (
                    "New" if path not in active else "Same" if active[path] == blob else "Different"
                )
        elif path.startswith("experiments/spine-lab/v7/"):
            entry["path"] = "V7 experiment in progress"
        rows.append(entry)
    return rows


def inventory():
    head = git("rev-parse", "HEAD").strip()
    refs = names()
    active = tree_blobs(head)
    commits = history()
    baseline = next((c["id"] for c in commits if c["id"].startswith("e688496")), None)
    known = ADDITIONS | (set(tree_blobs(baseline)) if baseline else set())
    trees = []
    for record in git("worktree", "list", "--porcelain", "-z").strip("\0").split("\0\0"):
        fields = dict(s.split(" ", 1) for s in record.split("\0") if " " in s)
        folder = Path(fields["worktree"]).resolve()
        tree = {
            "name": "Active checkout" if folder == ROOT else f"Checkout {len(trees) + 1}",
            "head": fields.get("HEAD"),
            "ref": refs.get(fields.get("branch"), {}).get("alias", "Detached"),
            "locked": "locked" in record.split("\0") or "locked" in fields,
            "available": folder.is_dir() and "HEAD" in fields,
            "changes": [],
        }
        if tree["available"]:
            tree["changes"] = changes(folder, active, known)
        tree["counts"] = Counter(item["comparison"] for item in tree["changes"])
        trees.append(tree)
    if head != git("rev-parse", "HEAD").strip() or refs != names():
        raise RuntimeError("Git references changed during the scan. Run the inventory again.")
    return {
        "timestamp_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "head": head,
        "refs": list(refs.values()),
        "worktrees": trees,
        "commits": commits,
        "method": "Local Git refs only. Per-commit totals use the first parent. Renames count as removal and addition. Worktree comparisons use unfiltered file content against the active committed revision. Unknown names and raw messages are omitted.",
    }


FINDINGS = """
<section id="findings"><header>01 &nbsp; / &nbsp; Code review</header>
<h2>What each workflow contributes</h2>
<div class="pair"><article>
<h3>Application and modelling bench</h3>
<p><code>7f19852</code> separates vertebrae, discs and the canal. <code>33e3598</code>
connects refinement and registered companions to the run. At <code>e688496</code>
the code in <code>src/trasluz/run.py</code> already calls fusion despite the earlier
status note. The bench keeps other slices back and builds neighbouring structures
together. Testing discs in isolation had allowed them to grow into room occupied by bone.</p>
<p class="cite">src/trasluz/bench/build.py · bench/score.py · experiments/agent-bench/README.md,
rounds 2–4</p>
<p>The studio can show a before/after view, the worst spot and a cutaway.
The synthetic slice in <code>simulate/looks.py</code> uses each part’s median from
the displayed image. Its correlation can help visual inspection. That shared input
prevents its use as independent validation.</p>
</article><article>
<h3>Spine lab</h3>
<p><code>experiments/spine-lab/stage.py</code> already stages the model’s 1 mm labels.
Using the same map again supplies a prior from the same source. V5 compares
disc profiles across registered orientations and models slice thickness.
V6 measures gaps to triangles, distinguishes conflicting edges from missing
support and retests changes after six small translations.</p>
<p class="cite">v5/fit.py · v6/distances.py · v6/support_map.py · v6/stress.py · v6/mr_review.py</p>
<p>For V7, compare the same planes and neighbours, retain adverse local results
and verify that a gain survives changes of registration. A second contour
algorithm checks software consistency. The underlying image remains the same.</p>
</article></div>
<h3>What the public experiments established</h3>
<p>These figures come from repository reports. The revision inventory does not repeat
the experiments. The studies, metrics and controls differ between rows.</p>
<div class="scroll"><table><thead><tr><th>Experiment</th><th>Reported result</th><th>Interpretation</th></tr></thead>
<tbody><tr><th>Gap fill<br><small>experiments/thick-slice/README.md</small></th>
<td>Mean disc surface error fell from 0.605 to 0.590 mm on 31 discs from four held-back cases.
Canal error fell from 0.766 to 0.709 mm on nine cases including development cases.</td>
<td>Simulated thick series from SPIDER. The model was trained on this collection.
The thin-image edge check was inconclusive for discs.</td></tr>
<tr><th>Agent edits<br><small>experiments/agent-modeller/README.md</small></th>
<td>Mean distance fell from 0.342 to 0.338 mm over 121 structures in ten held-back cases.
The vertebral 95th percentile rose from 1.217 to 1.225 mm.</td>
<td>A smaller global average can conceal a worse tail. These public experiments
used simulated slices and ideal outlines.</td></tr>
<tr><th>Inferred anatomy<br><small>docs/decisions.md §34</small></th>
<td>With actual segmentation outlines, 9 of 403 proposed additions were accepted.
The reference judged five mostly right and four mostly wrong.</td>
<td>Keep inferred parts separately switchable and excluded from measurements.
The deliberate missing-process control was easier.</td></tr></tbody></table></div>
<h3>Work observed in parallel</h3>
<p>During this review the resolution checkout included <code>segment/handover.py</code>
and <code>fuse/own.py</code>. The former resamples before segmentation and reads
labels back at acquired slices. The latter uses the spine model’s finer map between
slices for selected structures. Both already appear in <code>e688496</code>.</p>
<p>The modelling checkout included a proposed body/arch split based on the canal
in <code>modeler/regions.py</code>, local retreat, notch repair and bounded reference
fitting in <code>studio/modeler/operations.py</code>, and a dry run for scripts.
It skips the regional split when the canal or split is unreliable. The active checkout
also had work on a text-only retry after a withheld answer, in
<code>src/trasluz/agent/session.py</code>. These observations describe code seen in
progress. Availability in a checkout does not demonstrate a working deployment.</p>
<p>The active checkout also tests how a shape might continue beyond the acquired
volume. <code>experiments/agent-modeller/beyond.py</code> compares symmetry and a
reference shape over several transition lengths. <code>studio/modeler/reference.py</code>
ties the transition to the outer face of the last slice. V7 keeps the imaged extent.
It does not promote these extrapolations to measured geometry.</p>
<p>For visual inspection, <code>simulate/spot.py</code> brings a tangential cut
slightly inward to show a visible section. V7 deliberately keeps the exact acquired
plane centre in both cutters. The portrait tool in the application now frames the
neighbouring structure as well. The linked V7 images retain neighbouring contours
when a single 3D mesh is isolated.</p>
</section>
"""

STYLE = """
:root{color-scheme:dark;--mint:#74dfc6;--dim:#b1c6d0;--edge:#2b414e}
*{box-sizing:border-box}body{margin:auto;padding:0 34px;max-width:1190px;background:#0d171e;
font:16px/1.55 system-ui,sans-serif;color:#e8f1f5}nav,footer,.controls{display:flex;flex-wrap:wrap;
align-items:center;gap:12px 22px}nav,footer{padding:22px 0;font-size:14px}nav strong{margin-right:auto}
a{color:var(--mint);text-underline-offset:4px}header{color:var(--mint);font-size:12px;
text-transform:uppercase;font-weight:650;letter-spacing:.14em}section{padding:38px 0;
border-top:1px solid var(--edge)}h1,h2,h3{letter-spacing:-.035em;line-height:1.17;margin:12px 0}
h1{font-size:clamp(39px,5vw,62px)}h2{font-size:clamp(28px,3vw,37px)}h3{margin-top:23px;
font-size:22px}p{color:var(--dim);max-width:85ch;margin:12px 0}code{color:#d2efe8;
font-size:.92em;overflow-wrap:anywhere}.pair{display:grid;grid-template-columns:1fr 1fr;gap:32px}
.cite,small{font-size:13px;color:#9eb6c3}.scroll{overflow:auto}table{width:100%;border-collapse:collapse;
font-size:15px}td,th{border-bottom:1px solid var(--edge);text-align:left;vertical-align:top;
padding:14px 12px}td{color:#c4d6df}th{font-weight:570}thead{background:#142630}
strong{color:#eef5f9}.controls{margin:18px 0}input,select{padding:11px 12px;border-radius:7px;
border:1px solid #4a626e;background:#152630;font:inherit;min-width:0;max-width:100%}
input{flex:auto}output,.mint{color:var(--mint)}[hidden]{display:none}details{margin:12px 0;
border:1px solid var(--edge);border-radius:10px;padding:12px 16px}summary{cursor:pointer}
.timeline{padding:0;list-style:none}li{padding:16px 0;display:grid;grid-template-columns:125px 1fr 110px;
gap:16px;border-bottom:1px solid var(--edge)}li span:last-child{text-align:right;font-size:14px}
li small{display:block;margin-top:5px}li code{color:var(--mint)}.badges{display:flex;gap:9px;
flex-wrap:wrap;margin:20px 0}.badge{padding:6px 10px;background:#172933;
border-radius:5px;font-size:14px}article{min-width:0}.status{white-space:pre;font-family:monospace}
@media(max-width:740px){body{padding:0 18px}.pair{grid-template-columns:1fr;gap:0}
li{grid-template-columns:1fr;gap:4px}li span:last-child{text-align:left}li small{display:inline-block;
margin:2px 6px 0 0}td,th{padding:9px 7px;font-size:14px}.controls>*{flex-basis:100%}nav strong{width:100%}
section{padding:28px 0}.scroll table{min-width:570px}}
"""
SCRIPT = """
const query=document.querySelector('#query'), area=document.querySelector('#area');
const rows=[...document.querySelectorAll('li')];
function filter(){
  const words=query.value.trim().toLowerCase().split(/\\s+/);
  let count=0;
  rows.forEach(row=>{
    const text=(row.textContent+' '+row.dataset.id).toLowerCase();
    row.hidden=!(words.every(w=>text.includes(w)) &&
      (!area.value || row.dataset.groups.split('|').includes(area.value)));
    if(!row.hidden)count++;
  });
  document.querySelector('output').textContent=count+' of '+rows.length;
}
query.addEventListener('input',filter);
area.addEventListener('change',filter);
filter();
"""


def checkout(tree):
    esc = html.escape
    status = " · locked" if tree["locked"] else ""
    rows = "".join(
        f'<tr><td class="status">{esc(i["status"])}</td><td><code>{esc(i["path"])}</code></td>'
        f"<td>{esc(i['comparison'])}</td></tr>"
        for i in tree["changes"]
    )
    counts = " · ".join(f"{n} {label.lower()}" for label, n in tree["counts"].items())
    if not rows:
        counts = "No pending changes" if tree["available"] else "Unavailable"
    return f"""
    <details><summary><strong>{esc(tree["name"])}</strong> · {esc(tree["ref"])}{status}
    · <code>{(tree["head"] or "")[:7]}</code>
    <br><small>{len(tree["changes"])} entries &nbsp; {counts}</small></summary>
    <div class="scroll"><table><thead><tr><th>Git</th><th>Path</th><th>vs active HEAD</th></tr></thead>
    <tbody>{rows}</tbody></table></div></details>"""


def timeline(row):
    groups = " · ".join(f"{k} ({v})" for k, v in row["groups"].most_common())
    parents = " + ".join(sha[:7] for sha in row["parents"]) or "root"
    return f"""<li data-id="{row["id"]}" data-groups="{"|".join(row["groups"])}">
    <span><code>{row["id"][:7]}</code> <small>{row["date"]}</small></span>
    <span><strong>{html.escape(row["title"])}</strong><br><small>{groups} · From {parents}</small></span>
    <span>{row["files"]} files <small>+{row["additions"]:,} −{row["deletions"]:,}</small></span></li>"""


def page(doc):
    items = doc["commits"]
    trees = doc["worktrees"]
    refs = "".join(
        f'<span class="badge">{html.escape(r["alias"])} <code>{r["id"][:7]}</code></span>'
        for r in doc["refs"]
    )
    groups = sorted({g for c in items for g in c["groups"]})
    choices = "".join(f"<option>{g}</option>" for g in groups)
    reviewed = sum(c["id"][:7] in REVIEWED for c in items)
    notes = FINDINGS if any(c["id"].startswith("e688496") for c in items) else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
    <title>Spine Lab V7 · Repository review</title><style>{STYLE}</style></head>
    <body id="top"><nav><strong>Spine Lab / V7</strong><a href="#branches">Worktrees</a>
    <a href="#log">Commit history</a><a href="history.json">JSON</a></nav>
    <section><header>Local repository review</header><h1>Two paths to a better surface</h1>
    <p><strong>{len(items)} commits</strong> across {len(doc["refs"])} local references and
    {len(trees)} worktrees. Snapshot taken at {doc["timestamp_utc"]} against
    <code>{doc["head"][:7]}</code>. No remote query or checkout was needed.</p>
    <p>The 73 revisions reviewed through <code>e688496</code> share one author label.
    File history shows what the teams worked on. It cannot tell who wrote each change.
    The merge <code>fb779ab</code> joins <code>4934108</code> and <code>437a49c</code>.
    The later mixed commit <code>e688496</code> includes 143 spine lab files out of 275.
    The six lab rounds entered Git together. They have no individual commit sequence.</p></section>
    {notes}
    <section id="branches"><header>02 &nbsp; / &nbsp; References and worktrees</header>
    <h2>Which changes are already here?</h2><div class="badges">{refs}</div>
    <p>Each checkout reports Git status against its own base. The last column compares
    the file on disk with the active committed tree, including pending and untracked code.
    “Same” means byte-identical. “Different” can also reflect an older base.
    New paths have no entry at the active revision. Locked worktrees may still change.</p>
    {"".join(checkout(t) for t in trees)}
    <p class="cite">The two Git status positions describe the index and working tree.
    M means modified, A added, D deleted and ?? untracked. Aliases protect branch and
    workspace names. The nested checkout link is listed separately from its files.
    The scan excludes ignored outputs and omits unpublished names outside the reviewed list.
    It is a sequential snapshot of active development.</p></section>
    <section id="log"><header>03 &nbsp; / &nbsp; Timeline</header>
    <h2>Search the history</h2>
    <p>{reviewed} revisions have reviewed English summaries. Other entries use file categories.
    The newest revisions appear first in topological order. Each group counts touched files
    for that commit. Merges compare to the first parent, so summing all rows double-counts work.</p>
    <div class="controls"><input type="search" id="query" aria-label="Search history"
    placeholder="Search by commit, topic or date"><select id="area" aria-label="File group">
    <option value="">All file groups</option>{choices}</select><output aria-live="polite"></output></div>
    <ol class="timeline">{"".join(timeline(c) for c in reversed(items))}</ol></section>
    <footer><a href="#top">Back to top ↑</a><small>Spine Lab · V7 · Local history</small></footer>
    <script>{SCRIPT}</script></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    folder = parser.parse_args().out.resolve()
    if not folder.is_relative_to(LAB) or folder == LAB:
        parser.error("Choose a private run inside data/spine-lab")
    os.umask(0o077)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if git("check-ignore", "--", str(folder.relative_to(ROOT))) == "":
        raise ValueError("An ignored output directory is required")
    doc = inventory()
    output = {"history.json": json.dumps(doc, indent=2) + "\n", "history.html": page(doc)}
    for name, body in output.items():
        with (folder / name).open("x", encoding="utf-8") as file:
            file.write(body)
    print(len(doc["commits"]), "commits,", len(doc["worktrees"]), "worktrees")


if __name__ == "__main__":
    main()
