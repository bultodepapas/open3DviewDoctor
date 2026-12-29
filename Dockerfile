# syntax=docker/dockerfile:1
ARG EDITION=viewer
FROM python:3.12-slim-bookworm AS viewer
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates libgl1 libglib2.0-0 libgomp1 libsm6 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 trasluz \
    && useradd -u 10001 -g 10001 -M -d /tmp -s /usr/sbin/nologin trasluz \
    && install -d -o 10001 -g 10001 -m 700 /var/lib/trasluz/library
WORKDIR /opt/trasluz
COPY deploy/app.txt deploy/app.txt
RUN python -m pip install --only-binary=:all: -r deploy/app.txt \
    && python -c "import gdcm, SimpleITK; from vtkmodules.vtkFiltersCore import vtkSurfaceNets3D"

# The optional engine is installed as a separate program. Download only at
# build time, before there is a volume containing any application data.
FROM viewer AS full
ARG TORCH_BACKEND=cpu
RUN test "$(dpkg --print-architecture)" = amd64 || { echo "Full builds require Linux amd64"; exit 1; }
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl xz-utils libxi6 libxfixes3 libxxf86vm1 libxrandr2 libxcursor1 \
        libegl1 libxkbcommon0 libwayland-client0 libdbus-1-3 libfontconfig1 \
        libxinerama1 libxss1 libpulse0 libasound2 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fSL --retry 3 https://download.blender.org/release/Blender5.2/blender-5.2.6-linux-x64.tar.xz -o /tmp/blender.tar.xz \
    && echo 'cb46b4a3f2cb033e4a1813d024ca5b184bd8738194e5aca8e6d313cd8a4cde4e  /tmp/blender.tar.xz' | sha256sum -c - \
    && mkdir /opt/blender && tar -xJf /tmp/blender.tar.xz --strip-components=1 -C /opt/blender \
    && rm /tmp/blender.tar.xz && /opt/blender/blender --version
COPY --chmod=644 deploy/segment.txt deploy/cuda.txt deploy/totalseg.json deploy/
RUN set -eu; \
    case "$TORCH_BACKEND" in cpu) extra="" ;; cu132) extra="-r deploy/cuda.txt" ;; *) exit 1 ;; esac; \
    python -m venv /opt/seg; \
    /opt/seg/bin/pip install --no-deps --index-url "https://download.pytorch.org/whl/$TORCH_BACKEND" \
        "torch==2.16.0+$TORCH_BACKEND" "torchvision==0.29.2+$TORCH_BACKEND"; \
    /opt/seg/bin/pip install -r deploy/segment.txt $extra; \
    /opt/seg/bin/pip check; \
    /opt/seg/bin/python -I -c "import torch, torchvision, totalsegmentator"; \
    install -d -o 10001 -g 10001 /opt/weights
ENV TRASLUZ_BLENDER=/opt/blender/blender \
    TRASLUZ_SEG_PYTHON=/opt/seg/bin/python \
    TRASLUZ_TOTALSEG_BIN=/opt/seg/bin/TotalSegmentator \
    TOTALSEG_HOME_DIR=/tmp/totalseg TOTALSEG_WEIGHTS_PATH=/opt/weights
USER 10001:10001
RUN mkdir -p "$TOTALSEG_HOME_DIR" && cp deploy/totalseg.json "$TOTALSEG_HOME_DIR/config.json" \
    && /opt/seg/bin/totalseg_download_weights -t total \
    && /opt/seg/bin/totalseg_download_weights -t total_mr \
    && /opt/seg/bin/totalseg_download_weights -t vertebrae_mr

# Keep the checkout layout. The static file server and studio locate their
# resources relative to src/trasluz, including in child processes.
FROM ${EDITION} AS app
USER root
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src/trasluz/ src/trasluz/
COPY web/ web/
COPY design/ design/
COPY studio/ studio/
COPY deploy/entrypoint.sh deploy/check_models.py deploy/
RUN chmod -R a+rX /opt/trasluz && python -m pip install --no-deps -e . && python -m pip check
USER 10001:10001
ENV HOME=/tmp
RUN python -c 'from trasluz.app import make_app' \
    && if [ -n "${TRASLUZ_SEG_PYTHON:-}" ]; then \
        python deploy/check_models.py \
        && "$TRASLUZ_BLENDER" -b --offline-mode --factory-startup --disable-autoexec \
            --python-exit-code 1 --python-expr 'import bpy, OpenImageIO, numpy, mathutils'; \
    fi
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/session', timeout=3).read()"]
ENTRYPOINT ["/bin/sh", "/opt/trasluz/deploy/entrypoint.sh"]
