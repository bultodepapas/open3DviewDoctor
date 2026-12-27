#!/bin/bash
# Run from the repository root on the lab Mac. Use a new private directory per trial.
set -euo pipefail
umask 077
export VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
D=data/spine-lab
L=experiments/spine-lab
V=$L/v4
P=.venv/bin/python
prior=$D/round3
base=$D/base
axial=$D/axial-fit
action="${1:?stage, select or build}"
tag="${2:?new experiment name}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ ]]
out="$D/$tag"
[[ ! -L "$out" ]]
case "$action" in
 stage)
  study="${3:?private folder with enhanced DICOMs and the matching combined segmentation}"
  mkdir "$out"
  "$P" "$V/acquisition.py" "$study" "$base" "$axial" "$out"
  "$P" "$V/crossings.py" "$base" "$out" "$axial" --audit-rejected
  for item in columna.blend:v3.blend final.npz:baseline.npz reference.npz:reference.npz columna-con-cortes.blend:desk.blend; do
    src="$prior/${item%:*}"
    dst="$out/${item#*:}"
    cp "$src" "$dst"
    cp "$src.sha256" "$dst.sha256"
  done
  cp "$prior/finish.json" "$out/finish.json"
  bash "$V/local.sh" "$out" extract v3.blend baseline.npz previous.npz
  for mode in plane gauss box; do
    "$P" "$V/refine.py" "$mode" "$base" "$axial" "$out"
  done
  "$P" "$V/refine.py" score "$base" "$out"
  ;;
 select)
  [[ -f "$out/development.json" && ! -f "$out/selection.json" ]]
  "$P" "$V/decide.py" "$out" "${3:?fresh private stand-in exchange}"
  ;;
 build)
  [[ -f "$out/selection.json" && ! -e "$out/final.npz" ]]
  "$P" "$V/decide.py" "$out"
  bash "$L/blender_local.sh" "$out" inspect
  "$P" "$L/score.py" "$base" "$out" final
  "$P" "$L/round3_compare.py" "$base" "$out"
  "$P" "$L/round3_linecheck.py" "$base" "$out"
  "$P" "$L/deliver.py" publish "$base" "$out"
  bash "$L/blender_local.sh" "$out" render 1300 12 final-three_quarter
  bash "$L/blender_local.sh" "$out" reopen
  "$P" -c 'import sys; from trasluz.core.hashing import write_sidecar; write_sidecar(sys.argv[1])' "$out/columna.blend"
  bash "$V/local.sh" "$out" extract columna.blend final.npz blender4.npz
  "$P" "$V/synthetic.py" "$base" "$out"
  bash "$V/local.sh" "$out" muscle
  "$P" "$V/soft.py" "$base" "$axial" "$out"
  "$P" "$V/axial.py" "$base" "$axial" "$out"
  "$P" "$V/layers.py" "$base" "$out"
  "$P" "$V/broad.py" "$base" "$out"
  for scene in "$out" "$out/broad"; do
    bash "$V/local.sh" "$scene" scene
    "$P" "$V/export_model.py" "$base" "$scene"
    "$P" "$V/anatomy.py" "$scene"
  done
  "$P" "$V/muscle_audit.py" "$base" "$axial" "$out"
  "$P" "$V/locator.py" "$base" "$out"
  ;;
 *) exit 2;;
esac
