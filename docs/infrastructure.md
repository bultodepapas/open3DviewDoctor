# Infrastructure plan: the lab on Uranio

Where the project is developed and benchmarked, what the hardware allows, and what must be true before any number measured there is trusted.

Network addresses, SSH aliases and host fingerprints are deliberately not in this repository. They live in the private Homelab repository (`docs/assets/proxmox/nodes/uranio/`), which is also where any change to the node is planned and logged.

## The host, as verified

Read-only check over SSH on 2026-12-26 21:14 (America/Bogota). Nothing was changed on the node.

| Item | Value | Consequence for this project |
| --- | --- | --- |
| Hypervisor | Proxmox VE 9.3.1, kernel 7.0.14-31-pve, Debian 13 | LXC containers with shared GPU are the established pattern on this node |
| CPU | AMD Ryzen 5 5500, 6 cores / 12 threads | CPU-only segmentation is possible but slow; meshing and registration are CPU-bound |
| RAM | 46 GiB visible, 41 GiB available at the time of the check. Four mixed non-ECC DIMMs (16+16+8+8) at 3200 MT/s | See [host memory](#host-memory-a-known-risk-accepted) |
| GPU | NVIDIA RTX 3060 Ti, 8 GiB VRAM, driver 620.70.10, idle (1 MiB used) | The single hardest constraint. Every model choice is made against 8 GiB |
| Fast storage | `local-lvm` (NVMe thin pool): 632 GiB free of 794 GiB | Enough for the lab, model weights and public datasets |
| Other storage | 120 GB SATA SSD (`pny-ssd`, used by Frigate); one 18 TB HDD with no active filesystem | The HDD is a former member of a ZFS pool. Using it means wiping it, which is the operator's decision. Not assumed in this plan |
| Backups | None on this node | Code lives in git. Anything else in the lab must be reproducible from public sources |
| Uptime | 1 day, 0 kernel memory errors in this boot | Too short to draw a conclusion |

### Neighbours that share the GPU

The GPU is passed to several containers at once as device nodes. There is no scheduler between them.

| Guest | Role | State on 2026-12-26 | Effect on us |
| --- | --- | --- | --- |
| CT 601 Frigate | Camera detection | Stopped | When running, holds VRAM permanently and loses frames if the GPU is saturated |
| CT 603 | Godot test lab | Running | Bursty CPU and GPU load |
| CT 606 | Remote development | Stopped | Occasional GPU use |
| CT 611 Blender | Headless Blender 5.2.6 LTS for AI agents | Stopped (starts on demand, shuts down after 60 idle minutes) | See below |

A job in this project must therefore read free VRAM before it starts and pick its mode accordingly (full resolution, reduced resolution, or CPU). It must never assume it owns the card.

## What already exists: CT 611

A headless Blender container was built and accepted on 2026-12-25, one day before this project started:

- Blender 5.2.6 LTS, Cycles with OptiX on the RTX 3060 Ti (1080p, 512 samples in 18 s), EEVEE headless through Vulkan.
- The official Blender Lab MCP server v1.0.3, reached over SSH. Only the `*_for_cli` tools work, because there is no permanent Blender session; each call is capped at 120 s.
- A `blender-render` wrapper that queues GPU renders one at a time.
- An unprivileged user with no sudo, blocked from the private network, with open Internet access.

**Decision: CT 611 is the sandbox for early Blender experiments with public data only.** It is not the production home of the pipeline, for three reasons:

1. Its user can reach the Internet and runs arbitrary agent-written Python. That is acceptable for a sandbox and wrong for a container that will hold patient studies.
2. It shuts itself down when idle and has no service that outlives an SSH session.
3. It is shared with unrelated agent work.

## The lab container to create (Phase 1)

A dedicated unprivileged container, following the node's existing pattern. The numbers are a starting point to be corrected by the Phase 1 measurements.

| Field | Proposed value | Reasoning |
| --- | --- | --- |
| ID and name | Next free ID in the node's 6xx range, `viewdoctor-uranio` | Confirm the ID is free at creation time |
| Type | Unprivileged LXC, Debian 13, `nesting=1` | A VM would need the whole GPU, and the other guests would lose it |
| CPU | 10 vCPU, low `cpuunits` | Home Assistant on the same host must stay responsive |
| RAM | 24 GiB limit, 4 GiB swap | Full-resolution whole-body segmentation and resampling of a large CT are RAM-hungry. A container limit is a ceiling, not a reservation |
| Root disk | 60 GiB on `local-lvm` | OS, Python environments, Blender |
| Data volume | 250 GiB on `local-lvm`, separate mount | Model weights, public datasets, derived artefacts. Separate so the root can be rebuilt |
| GPU | Same six device nodes and group IDs as CT 611; user-space driver libraries pinned to the host's version | Proven on this node. The driver in the container must be updated together with the host's |
| Blender | Its own copy of 5.2.6 LTS, same build as CT 611 | Keeps patient-derived geometry inside one container with one egress policy |
| Start on boot | No | A lab, not a service |

### Network policy

| Phase | Egress | Why |
| --- | --- | --- |
| Lab (public data only) | Internet open, private networks blocked | Model weights and datasets must be downloaded |
| Any real patient study | Deny by default. Allow-list only the LLM provider endpoints the operator has enabled | The local-first rule in [concept.md](concept.md) is enforced by the firewall, not by good intentions in the code |

### What never goes into the lab

- Secrets other than the LLM API keys the pipeline needs, stored outside the repository.
- Host mounts.
- Other people's studies, until the de-identification step exists and is tested and egress is deny-by-default. The owner's own studies are allowed ([decision 17](decisions.md)).

## Host memory: a known risk, accepted

The Homelab logbook records repeated kernel crashes on this node in December 2026, all with one flipped bit in allocator pointers. On 2026-12-24 the operator's tests showed:

- four DIMMs at 2400 MT/s: no errors;
- four DIMMs at 3200 MT/s with the original set: errors within seconds;
- four DIMMs at 3200 MT/s with one module replaced: 1 error in about 50 minutes of stress.

The node runs that last configuration, which the logbook calls "not validated for continuous use".

**The owner decided on 2026-12-26 that this does not gate the project** ([decision 17](decisions.md)). The first version of this plan made memory validation a precondition; that is withdrawn.

Why it is still written down: a flipped bit during a long segmentation or a mesh write does not necessarily crash anything. It can produce a slightly wrong mask or a corrupted file that still opens. So the inexpensive protections stay:

| Protection | Purpose |
| --- | --- |
| Every artefact is written with a content hash, and the hash is checked on read | A corrupted file is detected instead of used |
| A measurement that will be quoted is run twice | A one-off error shows up as a disagreement |
| CPU stages must give identical output on a repeat run; segmentation masks must agree within a stated tolerance (GPU inference can differ slightly between runs) | Separates hardware faults from ordinary numerical noise |

If an unexplained disagreement appears, the first suspect is the memory, and the logbook entry of 2026-12-24 lists the settings that passed.

## Capacity planning

Figures to be replaced by measurements in Phase 1. Sources for the estimates are in [research/01-segmentation-models.md](research/01-segmentation-models.md).

| Resource | Budget | Note |
| --- | --- | --- |
| VRAM per job | 6 GiB working ceiling | Leaves headroom for a neighbour and for fragmentation |
| GPU concurrency | One GPU job at a time, node-wide where possible | A file lock inside the container is not enough when other containers use the card; check free VRAM as well |
| Model weights | 20–40 GiB | Several segmentation task models plus one interactive model |
| Public datasets | 100–150 GiB | A golden set, not full training corpora |
| Derived artefacts per study | 0.5–3 GiB | Resampled volume, masks, meshes at several levels of detail, renders |
| GPU temperature | Watch on the first long job | The fan curve was calibrated for Frigate's load, and the Blender test saw the temperature still rising at 57 °C after 59 s at 136 W |

## Running elsewhere

Uranio is the lab, not a requirement. The architecture ([architecture.md](architecture.md)) keeps every stage a plain process with files in and files out, so the same pipeline can run on a workstation with a larger GPU or on a rented GPU for a one-off benchmark of a model that does not fit in 8 GiB. Rented compute is acceptable only for public datasets.

## Procedure when the container is created

Creation is a change to the node, so it follows the Homelab repository's rules, not this one's:

1. Write the plan under the Homelab's Proxmox plans, with the live checks repeated on the day.
2. Create the container and run the acceptance tests (GPU visible, PyTorch sees CUDA, one segmentation on a public CT, one Blender render, egress policy verified from inside).
3. Record the result in the Homelab logbook and add the guest's asset page.
4. Record in this repository only what the project needs: versions, measured timings and VRAM peaks.
