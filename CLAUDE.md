# CLAUDE.md

Guidance for coding agents working in this repository.

## Where the project stands

Planning phase. The documents under `docs/` are the product so far; no code exists. Start with [README.md](README.md), then [docs/decisions.md](docs/decisions.md) for what is settled and what is open, and [docs/roadmap.md](docs/roadmap.md) for what comes next.

## Rules that do not bend

1. **No patient data in git.** `data/` and all medical image, mesh and weight formats are ignored. Never weaken `.gitignore`, never paste header values, report text or identifiers from a real study into a document, commit message or prompt.
2. **Only the owner's own studies go on the lab server** (decision 17). Anyone else's stay off it until de-identification exists and is tested. They never leave the lab container or this machine.
3. **Language models never produce geometry, measurements, left/right, or findings.** Not in the product, and not as a shortcut during development. See decision 1.
4. **Nothing the product shows may name or hint at disease.** The excluded features are listed in [docs/risks-and-compliance.md](docs/risks-and-compliance.md).
5. **Blender scripts that shape a scene are reviewed templates.** A language model fills in a validated job description; it does not write production scripts.
6. **Do not copy code from GPL or AGPL projects into the core** (MedVault, Bioxel Nodes, MedBlend, Orthanc). Learn from them; keep the licences apart.
7. **Never claim a number that was not measured.** Published figures are cited as published. Measured figures name the hardware, the data and the version.

## Working with the documents

- One topic per file. Link to the other files instead of repeating them.
- A change of direction is a new entry at the end of [docs/decisions.md](docs/decisions.md) that supersedes the old one. Do not rewrite history.
- The files under `docs/research/` are dated reports with their own sources. Correct an error with a dated note; do not silently revise them.
- When Phase 1 produces a measurement, replace the published estimate in the main documents and say that it was measured.
- Plain, precise English. No marketing language.

## The lab server

The lab is a Proxmox node called Uranio. Its addresses, access and history live in a separate private Homelab repository, which has its own rules: verify live state before acting, plan before changing, and record every change in its logbook. Read that repository's `CLAUDE.md` and the node's page before touching the node. Nothing about the node's network belongs in this repository.

A headless Blender container already exists there. It is a sandbox for public data only.

## Before you finish any change

- Does it keep the product working with no language model, no Blender and no network?
- Does every new surface, number or sentence shown to a user trace back to the source images or to a measured fact?
- If it touches coordinates or export, does the asymmetric phantom still come out the right way round?
