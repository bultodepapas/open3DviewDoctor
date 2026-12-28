#!/bin/bash
# Local macOS workflow with a new private destination for every experiment.
set -euo pipefail
umask 077
export VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1 OMP_NUM_THREADS=1
D=data/spine-lab
L=experiments/spine-lab
K="$L/v10"
P=.venv/bin/python
tag="${1:?Choose a new output tag}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ && "$tag" != round[1-9] && "$tag" != base* && "$tag" != axial-fit* ]]
[[ ! -L data && ! -L "$D" ]]
out="$D/$tag"
mkdir "$out"
"$P" "$K/fusion10.py" "$D" "$out"
"$P" "$K/choose10.py" select "$D" "$out"
"$P" "$K/choose10.py" audit "$D" "$out"
"$P" "$K/sections10.py" project "$D" "$out"
"$P" "$K/sections10.py" audit "$D" "$out"
bash "$K/blender.sh" "$tag"
PYTHONPATH="$L:$L/v4" "$P" "$L/v4/export_model.py" "$D/base" "$out"
bash "$K/portrait10.sh" "$tag"
"$P" "$K/web10.py" "$D" "$out"
"$P" "$K/report10.py" "$out"
"$P" "$K/seal10.py" "$out"
