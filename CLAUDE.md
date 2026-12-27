# CLAUDE.md

Guidance for coding agents working in this repository.

## Where the project stands

Experimental and private (decision 31): the effort goes into the tool, its accuracy and its AI agents; the larger security, licence and wording reviews wait. The code is under `src/trasluz/` (the package name is provisional, see decision 20). Start with [docs/status.md](docs/status.md) for what exists, who works on what and what is next; then [README.md](README.md) and [docs/decisions.md](docs/decisions.md) for what is settled and why. [docs/roadmap.md](docs/roadmap.md) is the long-term plan.

## Rules that do not bend

1. **No patient data in git.** `data/` and all medical image, mesh and weight formats are ignored. Never weaken `.gitignore`, never paste header values, report text or identifiers from a real study into a document, commit message or prompt. This repository is public. Nothing in it may describe a private study, the owner's included: not that it exists, not its body region, date, provider or folder name, not its matrix, spacing, slice or series counts, and not results measured on it. Tests and notes about a private study live under `data/` or in the lab only; documents and tests here use public datasets, phantoms or invented values.
2. **Only the owner's own studies go on the lab server** (decision 17). Anyone else's stay off it until de-identification exists and is tested. They never leave the lab container or this machine.
3. **Language models never produce measurements, left/right, or findings, and never decide what counts as measured.** An agent may model in Blender (decision 28), but what it makes is a candidate: deterministic scripts compare it with the scan, and anything the scan does not confirm is rejected or shown as modelled by the AI, never as measured. A language model can lower trust; only scripts can raise it.
4. **Nothing the product shows may name or hint at disease.** The excluded features are listed in [docs/risks-and-compliance.md](docs/risks-and-compliance.md).
5. **Pictures of the measured model come from reviewed templates** filled in through a validated job description. Free-form Blender scripting by an agent happens only in the sandboxed modelling workspace of decision 28: no network, no original study files, and every result goes through the checks before anyone sees it.
6. **Do not copy code from GPL or AGPL projects into the core** (MedVault, Bioxel Nodes, MedBlend, Orthanc). Learn from them; keep the licences apart.
7. **Never claim a number that was not measured.** Published figures are cited as published. Measured figures name the hardware, the data and the version.

## Working with the documents

- One topic per file. Link to the other files instead of repeating them.
- A change of direction is a new entry at the end of [docs/decisions.md](docs/decisions.md) that supersedes the old one. Do not rewrite history.
- The files under `docs/research/` are dated reports with their own sources. Correct an error with a dated note; do not silently revise them.
- When Phase 1 produces a measurement, replace the published estimate in the main documents and say that it was measured.
- Plain, precise English. No marketing language.

## Working with the code

- Python 3.12. Local environment: `.venv/` at the repository root (`.venv/bin/python -m pytest`, `.venv/bin/ruff check src tests`). Tests that need the GPU, model weights or a local study carry the `lab` marker and skip themselves elsewhere.
- `src/trasluz/core/` is the shared contract: `Volume` (voxel index to patient LPS millimetres), the coordinate rule, the structure table, `GateResult`, the fidelity report. Stages import from it and never from each other's internals. Change it deliberately and run every test afterwards.
- One package per stage under `src/trasluz/`, tests under `tests/<stage>/`. Each stage reads files and writes files.
- Expected values in tests come from a phantom's definition or from a labelled measurement. Never from a guess.
- Segmentation models run as a subprocess in their own environment, never imported into the pipeline's process.
- New dependencies must allow commercial use (decision 18) and go in `pyproject.toml`.
- The owner has given standing permission to commit and push to `main` (2026-12-27; a solo repository). Commit finished, tested pieces with a plain message. Before each commit, look at what is staged: no data, no run output, nothing about the lab's network.

## The lab server

The lab is a Proxmox node called Uranio. Its addresses, access and history live in a separate private Homelab repository, which has its own rules: verify live state before acting, plan before changing, and record every change in its logbook. Read that repository's `CLAUDE.md` and the node's page before touching the node. Nothing about the node's network belongs in this repository.

A headless Blender container already exists there. It is a sandbox for public data only.

The project's own lab container is the proving ground (decision 31): finished work is deployed to the application instance there, so that results are seen in the tool. Write code and run phantom tests wherever it is fastest.

## Before you finish any change

- Does it keep the product working with no language model, no Blender and no network?
- Does every new surface, number or sentence shown to a user trace back to the source images or to a measured fact?
- If it touches coordinates or export, does the asymmetric phantom still come out the right way round?
