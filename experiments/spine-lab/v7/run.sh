#!/bin/bash
# Reproduce the geometry and offline viewer without overwriting an existing run.
set -euo pipefail
umask 077
export VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
D=data/spine-lab
L=experiments/spine-lab
V="$L/v7"
P=.venv/bin/python
tag="${1:?Use a new run tag}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ && "$tag" != round[1-6] && "$tag" != base* && "$tag" != axial-fit* ]]
out="$D/$tag"
mkdir "$out"
"$P" "$V/history.py" "$out"
"$P" "$V/trial.py" stage "$D/base" "$out" "$D/round6"
"$P" "$V/legacy.py" data/own-exams "$D/base" "$D/round6" "$out"
"$P" "$V/bone_fit.py" "$D/base" "$out/v5.npz" "$out/fit"
"$P" "$V/trial.py" check "$D/base" "$out"
bash "$V/blender.sh" "$tag" preflight
"$P" "$V/trial.py" evaluate "$D/base" "$out"
"$P" "$V/link.py" combine "$out"
"$P" "$L/v6/support_map.py" "$D/base" "$D/axial-fit" "$out/v7.npz" "$out"
"$P" "$L/v6/distances.py" "$out/v5.npz" "$out/v7.npz" "$out"
for model in images v5 legacy display v7; do
    "$P" "$V/planes7.py" "$D/base" "$out" "$model"
done
bash "$V/blender.sh" "$tag" build
PYTHONPATH="$L:$L/v4" "$P" "$L/v4/export_model.py" "$D/base" "$out"
bash "$V/blender.sh" "$tag" portrait
"$P" "$V/link.py" pack "$out"
"$P" "$V/report7.py" "$out"
