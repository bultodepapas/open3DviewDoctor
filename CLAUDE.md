# Repository instructions

Read [AGENTS.md](AGENTS.md) and follow the [seven safeguards](docs/guide/contributing.md#seven-safeguards) and [working rules](docs/guide/contributing.md#make-a-change). Use the [task index](docs/guide/index.md) to load only the relevant guide. The application is experimental and privately operated. Treat this repository as public.

## Publishing

The owner has given standing permission to commit and push to `main` (2026-12-27, solo repository). Commit finished, tested pieces with a plain message. Before each commit inspect the staged diff. Exclude all patient data, run output, credentials and lab network information.

## Where to compute

The owner's computer is an M1 Mac with limited RAM. Use it as the repository: edit, review, run light checks and commit. Run heavy work in the project container on the lab node, which has more RAM and disk. That includes segmentation, reconstruction, model weights, batch experiments and long test suites. Heavy Blender renders of public data go to the separate Blender container. Keep large outputs there and copy back only what is needed. If the container is unreachable, say so and ask before running heavy work here. The data rules below still apply.

## Lab operations

The lab is a Proxmox node called Uranio. Its addresses, access and history belong in the private Homelab repository. Before touching the node read that repository's `CLAUDE.md` and the node's page. Verify live state, plan changes and record them in its logbook.

Use the project container for the application and deploy finished work there for evaluation. Only the owner's own studies may go there until de-identification exists and passes tests. The separate headless Blender container is for public data only.

## Before finishing

- Run the [checks](docs/guide/testing.md) for the affected components.
- Preserve local operation without a language model, Blender or network.
- Trace every displayed surface, number and statement to the source images or a measured fact. Verify orientation after coordinate or export changes.
