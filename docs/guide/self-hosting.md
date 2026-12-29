# Self-host open3DviewDoctor

[Task index](index.md) · [Instalación en español](../instalacion.es.md) · [Manual de uso](../manual.es.md) · [Server options](../app.md#start-it)

For a private, single-account installation, use a dedicated Linux machine or a Linux VM on [Proxmox VE](https://pve.proxmox.com/pve-docs/pve-admin-guide.pdf). Run Docker **inside the guest**. The project does not need access to the hypervisor, host filesystem or Docker socket. A GPU is optional. On Proxmox a dedicated GPU needs PCI passthrough and a working driver inside the guest.

## Install

Use [Docker Engine with the Compose plugin](https://docs.docker.com/engine/install/debian/) on the server. Use Engine 28 or newer for [loopback port isolation](https://docs.docker.com/engine/network/port-publishing/). The following commands assume access to Docker. On a clean Debian installation, prefix Docker commands with `sudo`. For an installation from the source bundle, replace the clone step with `tar -xzf open3DviewDoctor-compose.tar.gz` in a fresh directory.

```sh
git clone https://github.com/bultodepapas/open3DviewDoctor.git
cd open3DviewDoctor
docker compose up -d --build --wait
docker compose port app 8080
docker compose logs --tail 20 app
```

The default build supports the [public GOLD demo](library.md#public-gold-demo), library, viewer and [synthetic workflow](../manual.es.md#crear-un-examen-de-prueba). A clean installation needs no keys, GPU, database or model weights. Open [localhost](http://127.0.0.1:8080), enter the latest one-time code from the server logs and set a password of at least ten characters. Keep those logs private. For remote access run the following on your computer, then open [the tunnel](http://127.0.0.1:8088).

```sh
ssh -N -L 127.0.0.1:8088:127.0.0.1:8080 user@server
```

Use **Add a test object** to process an example without network access. Opening the public demo initially contacts GitHub and checks its digest. Chat is optional and can send data to a selected provider with consent. Keep credentials, studies and exports private. Both library modes use the same account. The app has no de-identification or per-patient access control. [Research and educational use only](../risks-and-compliance.md#wording).

## Enable reconstruction

For automatic segmentation and Blender use **Linux x86-64**. Choose one override. Copy it into the checkout as `compose.override.yaml` before the first build or when upgrading an existing installation. Compose [merges it with the base file](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/). If it already contains local settings, merge those by hand. Remove GPU device reservations when moving back to CPU.

| Edition | Override | Additional requirements |
| --- | --- | --- |
| CPU | [deploy/cpu.yaml](../../deploy/cpu.yaml) | Enough RAM and disk for the input, intermediate volumes and outputs |
| NVIDIA | [deploy/gpu.yaml](../../deploy/gpu.yaml) | One [GPU reservation](https://docs.docker.com/compose/how-tos/gpu-support/), a CUDA 13.2 compatible driver and [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) configured for Docker |

```sh
cp -i deploy/cpu.yaml compose.override.yaml
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec app python deploy/check_models.py
```

For NVIDIA substitute `deploy/gpu.yaml` in the copy command. Confirm that `nvidia-smi` works on the server and run `docker compose exec app /opt/seg/bin/python -c 'import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))'` after startup. Check **Settings** for both tools. A passing health probe only indicates that the HTTP service can answer.

Builds require Internet access. Allow several gigabytes for downloads in addition to image layers, uncompressed archives, intermediate files, saved runs and backups. Uploads and repeat runs check for 5 GiB of free space. See [planning estimates](../instalacion.es.md#preparar-el-equipo) and [individual lab runs](../app.md#measured) for context. Use a single service per library. Its queue handles one study at a time.

## Components

The [Dockerfile](../../Dockerfile) installs an editable checkout because the app locates the viewer, design assets and studio relative to the Python sources. The [build allowlist](../../.dockerignore) excludes the library, working directories and credentials. The service runs as UID/GID 10001 with a read-only root filesystem. Uploaded ZIPs unpack on the data volume. The Compose project owns its named volume. There is no automatic import from an existing native installation.

| Component | Source and boundary |
| --- | --- |
| Viewer and reconstruction | Python 3.12 with [pinned runtime packages](../../deploy/app.txt) from [pyproject.toml](../../pyproject.toml). See [NOTICE](../../NOTICE) and [browser licences](../../web/vendor/VERSIONS.md). |
| Segmenter | [TotalSegmentator](https://github.com/wasserth/TotalSegmentator) 2.18.0, nnU-Net 2.9.2, PyTorch 2.16.0 and torchvision 0.29.2 in a separate environment. [Common pins](../../deploy/segment.txt) and [additional CUDA pins](../../deploy/cuda.txt) keep the segmenter's VTK separate from the application's VTK. |
| Open tasks | `total` (CT), `total_mr` (MRI), `vertebrae_mr` (optional MRI helper). The full build downloads their weights from the upstream releases and checks for checkpoints. These tasks require no licence key. TotalSpineSeg, paid tasks and the optional fast preview are outside this build. |
| Studio | [Blender 5.2.6 for Linux x64](https://download.blender.org/release/Blender5.2/) with a pinned SHA-256, run separately using the [reviewed templates](../../studio/README.md). Blender and the studio are GPL. The core is Apache-2.0. |

The container initializes [usage statistics to false](../../deploy/totalseg.json) before installing weights and again on each start. The writable counter lives in temporary storage. The weights remain in the image under `/opt/weights`. The service has outbound network access. Enforce any required egress policy on your server. This package is for local builds. Review upstream terms including CUDA, weights and the [project notices](../../NOTICE) before redistributing an image.

## Private HTTPS

The default mapping is `127.0.0.1:8080` on the host. Set `TRASLUZ_PORT` in a local `.env` to change the published port. The app's warning about listening on all addresses refers to its container network. Avoid public exposure.

For a TLS proxy on the same host, keep the loopback mapping. Add the following under the existing `services.app` entry in `compose.override.yaml`. Substitute the exact private DNS name.

```yaml
services:
  app:
    command: ["--behind-https", "--allow-host", "viewer.example.internal"]
```

Have the proxy terminate HTTPS, preserve the original Host, replace any client-supplied forwarded host headers, and forward the entire origin to `http://127.0.0.1:8080`. Set upload size and timeout limits deliberately. Apply with `docker compose up -d --wait`. Use the HTTPS URL because the session cookie is now secure. [Host and session behavior](../app.md#start-it).

## Operations

- **Stop or restart** with `docker compose stop` and `docker compose up -d --wait`. Allow active jobs to finish first. Interrupted work needs an explicit retry.
- **Reset the password** while stopped with `docker compose run --rm --no-deps app --set-password`. Restart the service. This invalidates all sessions.
- **Back up** the entire `library` directory under `/var/lib/trasluz` with the service stopped. Keep the archive encrypted and outside the checkout. It includes authentication data, originals and derivatives. Save the source revision and local override separately.
- **Restore** into an empty volume under a new project name. Check login and a downloaded result. The [copy and restore commands](../instalacion.es.md#copias-de-seguridad) use the application image itself and the same non-root user.
- **Upgrade** after a verified backup. Keep the project name and overrides, then run `git pull --ff-only`, `docker compose build --pull` and `docker compose up -d --wait`. Check `docker compose ps`. For a source bundle, replace the Git pull with extraction of the new package into a fresh directory of the same name and restore your local configuration. A rollback should pair the old checkout with its matching backup. Removing volumes with `down -v` destroys the library.

## Verification

From the checkout, run `python3 deploy/smoke.py` with a local Docker engine. It selects a random project and port, explicitly ignores the local edition override, validates both full configurations and builds the viewer. It checks access control, creates a synthetic model and report, recreates the container, and compares the downloaded GLB after a cold backup and restore. Cleanup targets its own disposable project.

On 2026-12-29 this check passed on a Debian 13 ARM64 VM with Docker Engine 29.10.2 and Compose 5.8.1. Both full overrides passed Compose configuration and BuildKit checks. The Blender archive matched its published digest and the upstream weight URLs responded. The full x86-64 images, segmentation on CPU or NVIDIA, GPU passthrough and Proxmox itself were not run in that test. For acceptance on a target server, confirm the installed tools and process an authorized public input through [the web workflow](../manual.es.md#importar-imágenes). Check the report and open the exported scene before relying on the installation.
