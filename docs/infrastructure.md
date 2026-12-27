# Infrastructure plan: the lab on Uranio

Where the project is developed and benchmarked, what the hardware allows, and what must be true before any number measured there is trusted.

Network addresses, SSH aliases and host fingerprints are deliberately not in this repository. They live in the private Homelab repository (`docs/assets/proxmox/nodes/uranio/`), which is also where any change to the node is planned and logged.

## The host, as verified

Read-only check over SSH on 2026-12-26 21:14 (America/Bogota), before the lab container was created.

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

## The lab container

Created on 2026-12-26 after the owner's go-ahead ([decision 17](decisions.md)), following the node's existing pattern. It is named `viewdoctor-uranio` after the project's working name and will be renamed with it ([decision 19](decisions.md)). Its address, access and change history are in the Homelab repository.

| Field | Value | Reasoning |
| --- | --- | --- |
| Type | Unprivileged LXC, Debian 13, `nesting=1` | A VM would need the whole GPU, and the other guests would lose it |
| CPU | 10 vCPU, low `cpuunits` | Home Assistant on the same host must stay responsive |
| RAM | 24 GiB limit, 4 GiB swap | Full-resolution whole-body segmentation and resampling of a large CT are RAM-hungry. A container limit is a ceiling, not a reservation |
| Root disk | 60 GiB on `local-lvm` | OS and Blender |
| Data volume | 250 GiB on `local-lvm`, mounted at `/srv/viewdoctor` | Python environments, model weights, public datasets, the owner's studies, derived artefacts. Separate so the root can be rebuilt |
| GPU | The same six device nodes and group IDs as CT 611; user-space driver libraries 620.70.10, pinned to the host's version | Proven on this node. The driver in the container must be updated together with the host's |
| User | One unprivileged user, no sudo, no password, key-only SSH with no tunnels | Root only from the host |
| Blender | Its own copy of 5.2.6 LTS, same build and checksum as CT 611 | Keeps patient-derived geometry inside one container with one egress policy |
| GPU queue | A `gpu-run` wrapper that takes a file lock | One GPU job at a time inside the container |
| Start on boot | No | A lab, not a service |

Two things found while building it:

- NVIDIA's `nvidia-smi` package for this driver series is an empty transitional package, and the package that carries the binary also pulls in kernel-side components that do not belong in a container. The container therefore has no `nvidia-smi`. GPU state is read with `nvidia-ml-py` inside the container and with `nvidia-smi` on the host.
- TotalSegmentator creates its configuration with usage statistics switched on. The configuration file was written by hand, with `send_usage_stats` set to false, before the first run.

### Network policy

| Phase | Egress | Why |
| --- | --- | --- |
| Lab: public data and the owner's own studies (current) | Internet open, private networks blocked. Verified from inside on 2026-12-26 | Model weights and datasets must be downloaded. No external API is configured, so nothing sends a study anywhere |
| Anyone else's study | Deny by default. Allow-list only the LLM provider endpoints the operator has enabled | The local-first rule in [concept.md](concept.md) is enforced by the firewall, not by good intentions in the code |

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

## Measured in the lab

First measurements, 2026-12-26. Hardware: the lab container (10 vCPU of a Ryzen 5 5500, 24 GiB limit) with the shared RTX 3060 Ti 8 GiB, driver 620.70.10, no other container using the card. Software: TotalSegmentator 2.18.0, PyTorch 2.16.0 with CUDA 13.2, nnU-Net 2.9.2, Blender 5.2.6 LTS, `trasluz` 0.0.1. Each figure is one run unless it says otherwise; decision 17 asks for a second run before a figure is quoted outside this repository.

| What | Data | Time | Peak GPU memory | Peak RAM | GPU temperature |
| --- | --- | --- | --- | --- | --- |
| TotalSegmentator `total`, full resolution (1.5 mm model) | Public CT, chest-abdomen-pelvis, 512 × 512 × 624 at 0.82 × 0.82 × 1.0 mm (CMB-LCA, CC BY 4.0, see [research/07-public-data.md](research/07-public-data.md)) | 100 s | 6.8 GiB | 9.6 GiB | 38 → 55 °C |
| TotalSegmentator `total_mr` | One thick-slice series of a private MRI study. Its details are kept out of this repository; the row will be replaced by a run on a public series | 21 s | 2.4 GiB | 3.6 GiB | 37 → 43 °C |
| Whole pipeline, DICOM to GLB and fidelity report | The same private MRI study, given as the complete study folder | 65 s, of which segmentation 20 s and gate 5 30 s | — | — | — |
| Whole pipeline, DICOM to GLB and fidelity report | The same public CT, given as the complete study folder (7 series) | 7 min 24 s: ingest 41 s, segmentation 110 s, gates 2–3 9 s, meshing 64 s, gate 5 on 108 structures 212 s, export 7 s | as above | not measured | — |
| Blender Cycles with OptiX, 1920 × 1080, 256 samples | A test scene | 11 s | — | — | — |

GPU memory is read for the whole card, so it includes the 0.3 GiB that was in use before the job started.

The CT run produced 108 structures (87 consistent, 20 to check with care, 1 not reliable) and a GLB of 211 MB. The delivery target is 8 MB for the first download, so decimation and levels of detail are the next meshing work; gate 5 is the slowest stage and has not been optimised.

**What this settles.** The published range for TotalSegmentator's default mode is 6.1–11.4 GB. On this card and this CT the full-resolution model ran without any memory-saving option, with about 1.2 GiB to spare. That margin disappears if Frigate or another container is using the card, so the runner still reads free memory first and keeps its fallback order.

## Capacity planning

Sources for the remaining estimates are in [research/01-segmentation-models.md](research/01-segmentation-models.md).

| Resource | Budget | Note |
| --- | --- | --- |
| VRAM per job | 7 GiB needed for full-resolution CT (measured above) | The earlier 6 GiB working ceiling was too low for the default mode |
| GPU concurrency | One GPU job at a time, node-wide where possible | A file lock inside the container is not enough when other containers use the card; check free VRAM as well |
| Model weights | 1.8 GiB so far (`total` and `total_mr`); 20–40 GiB planned | Several segmentation task models plus one interactive model |
| Public datasets | 6.5 GiB so far; 100–150 GiB planned | A golden set, not full training corpora |
| Derived artefacts per study | 0.5–3 GiB (estimate) | Resampled volume, masks, meshes at several levels of detail, renders |
| GPU temperature | 55 °C after 100 s of segmentation | The fan curve was calibrated for Frigate's load. Watch on the first job that lasts many minutes |
| Internet at the site | About 1 MB/s on the evening of 2026-12-26, against 526 Mb/s measured two days earlier | Large downloads were routed through another connection that night. Cause not investigated |

## Running elsewhere

Uranio is the lab, not a requirement. The architecture ([architecture.md](architecture.md)) keeps every stage a plain process with files in and files out, so the same pipeline can run on a workstation with a larger GPU or on a rented GPU for a one-off benchmark of a model that does not fit in 8 GiB. Rented compute is acceptable only for public datasets.

## How the container was created

Creation was a change to the node, so it followed the Homelab repository's rules, not this one's: a plan with the live checks repeated on the day, the acceptance tests, a logbook entry and an asset page. This repository records only what the project needs: versions, measured timings and memory peaks.
