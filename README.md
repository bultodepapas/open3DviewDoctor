# open3DviewDoctor

Explore an imaging exam alongside its source slices and take a checked 3D representation into Blender. Individuals can organize their own exams. Clinicians can group exams by patient and explain anatomy using the same images and measurements. The self-hosted app supports English and Spanish.

**[Agent instructions](AGENTS.md)** · [Task index](docs/guide/index.md) · [Current capabilities](docs/status.md) · [Technical references](docs/README.md)

## Try it locally

From a source checkout on Linux or macOS with Python 3.12, run

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/trasluz app --data "$(mktemp -d)"
```

Open [localhost](http://127.0.0.1:8080), enter the one-time code from the terminal and set a password. Choose a view. **Explore in 3D** opens the [public GOLD spine demo](docs/guide/library.md#public-gold-demo). The first use downloads the checked display from GitHub. For an offline synthetic exam select **Add a test object** on the upload page. Neither requires a GPU for segmentation, a provider or Blender. The temporary directory is for this demo. Use a dedicated private directory for a [persistent installation](docs/app.md#start-it).

## Work with an exam

1. [Check the input](docs/guide/inputs.md). Eligible CT and MRI volumes support reconstruction with a local segmenter or matching labels. An eligible X-ray can become a flat reference in Blender.
2. Choose a [modelling recipe](docs/guide/model.md). Inspect the [fidelity report](docs/guide/verification.md) for each structure. A run can finish without a visible surface.
3. [Export a Blender scene](docs/guide/blender.md) or [connect an agent](docs/guide/agents.md) to review a copy. Each step is optional.

> open3DviewDoctor is research and educational software. It is not a medical device, has not been cleared or approved by any authority, and must not be used for diagnosis, treatment or any clinical decision.

Keep studies, exports and credentials out of git. Read the [privacy rules](docs/guide/contributing.md) before using real data.
