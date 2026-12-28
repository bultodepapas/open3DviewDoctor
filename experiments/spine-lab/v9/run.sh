#!/bin/bash
# Launch only on the local macOS lab with the archived runs and offline tools.
set -euo pipefail
umask 077
export VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1 OMP_NUM_THREADS=1
D=data/spine-lab
L=experiments/spine-lab
W="$L/v9"
P=.venv/bin/python
tag="${1:?Choose a new output tag}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ && "$tag" != round[1-8] && "$tag" != base* && "$tag" != axial-fit* ]]
[[ ! -L data && ! -L "$D" ]]
out="$D/$tag"
mkdir "$out"
"$P" "$W/fit9.py" prepare "$D" "$out"
bash "$W/modifiers.sh" "$tag"
"$P" "$W/fit9.py" develop "$D" "$out"
"$P" "$W/compare9.py" select "$D" "$out"
"$P" "$W/compare9.py" evaluate "$D" "$out"
"$P" "$W/sections9.py" project "$D" "$out"
"$P" "$W/sections9.py" audit "$D" "$out"
"$P" "$W/slabs9.py" "$D" "$out"
bash "$W/blender.sh" "$tag"
PYTHONPATH="$L:$L/v4" "$P" "$L/v4/export_model.py" "$D/base" "$out"
bash "$W/portrait9.sh" "$tag"
"$P" "$W/web9.py" "$D" "$out"
"$P" "$W/report9.py" "$out"
