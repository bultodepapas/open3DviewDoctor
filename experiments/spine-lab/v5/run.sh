#!/bin/bash
# One private run at a time. Existing outputs are never used as a fresh run.
set -euo pipefail
umask 077
export VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
D=data/spine-lab
L=experiments/spine-lab
V=$L/v5
A=$L/v4
P=.venv/bin/python
base=$D/base
axial=$D/axial-fit
prior=$D/round4
action="${1:?stage, select, build or camera}"
tag="${2:?new private run name}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ ]]
out="$D/$tag"
[[ ! -L "$out" && "$out" != "$prior" && "$out" != "$base" && "$out" != "$axial" ]]
case "$action" in
 stage)
   mkdir "$out"
   "$P" "$V/pose.py" "$base" "$axial" "$out"
   "$P" "$V/fit.py" stage "$prior" "$out"
   "$P" "$V/fit.py" fit "$base" "$axial" "$out"
   "$P" "$V/develop.py" "$base" "$out"
   "$P" "$V/simulate.py" data/public/spider "$out"
   ;;
 select)
   [[ -f "$out/development.json" && ! -e "$out/selection.json" ]]
   "$P" "$V/select_v5.py" "$out" "${3:?private exchange directory}"
   ;;
 build)
   [[ -f "$out/selection.json" && ! -e "$out/final.npz" ]]
   "$P" "$V/select_v5.py" "$out"
   "$P" "$V/fit.py" combine "$base" "$out"
   bash "$L/blender_local.sh" "$out" inspect
   "$P" "$L/score.py" "$base" "$out" final
   "$P" "$L/round3_compare.py" "$base" "$out"
   "$P" "$L/round3_linecheck.py" "$base" "$out"
   "$P" "$L/deliver.py" publish "$base" "$out"
   "$P" "$V/simulate.py" data/public/spider "$out" --axes
   "$P" "$V/roots.py" "$base" "$out"
   "$P" "$V/discs.py" "$base" "$out"
   "$P" "$A/locator.py" "$base" "$out"
   "$P" -c 'import sys; from pathlib import Path;sys.path.insert(0,sys.argv[1]);from round3_fit import clone;clone(Path(sys.argv[2]),Path(sys.argv[3]))' "$L" "$prior/axiales.html" "$out/axiales.html"
   view=$("$P" -c 'import sys,json;print(json.load(open(sys.argv[1]))["arguments"]["view"])' "$out/finish.json")
   case "$view" in three_quarter|posterior|lateral|detail) ;; *) exit 2;; esac
   bash "$L/blender_local.sh" "$out" render 1400 16 "final-$view"
   bash "$L/blender_local.sh" "$out" reopen
   "$P" -c 'import sys;from trasluz.core.hashing import write_sidecar;write_sidecar(sys.argv[1])' "$out/columna.blend"
   bash "$A/local.sh" "$out" extract columna.blend final.npz blender5.npz
   bash "$A/local.sh" "$out" scene
   bash "$V/blender.sh" "$out"
   "$P" "$A/export_model.py" "$base" "$out"
   "$P" "$V/view.py" anatomy "$out"
   "$P" "$V/view.py" project "$base" "$out"
   "$P" "$V/audit.py" "$base" "$out"
   ;;
 camera)
   # One fixed, generic external request. Never include study-dependent text in that prompt.
   [[ -f "$out/audit.json" && ! -e "$out/camera" ]]
   "$P" "$V/finish.py" "$out/camera"
   view=$("$P" -c 'import json,sys;print(json.load(open(sys.argv[1]))["arguments"]["view"])' "$out/camera/finish.json")
   case "$view" in lateral|posterior|detail) ;; *) exit 2;; esac
   bash "$L/blender_local.sh" "$out" render 1380 16 "final-$view"
   ;;
 *) exit 2;;
esac
