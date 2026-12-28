#!/bin/bash
# Run from the repository root. A fresh tag keeps all historical runs immutable.
set -euo pipefail
umask 077
export VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1
D=data/spine-lab
V=experiments/spine-lab/v6
P=.venv/bin/python
action="${1:?prepare, validate_scene, publish or all}"
tag="${2:?new lab tag}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ ]]
out="$D/$tag"
[[ ! -L "$out" && "$out" != "$D"/round[1-5] && "$out" != "$D"/base* && "$out" != "$D"/axial-fit* ]]
case "$action" in all|prepare|validate_scene|publish) ;; *) exit 2;; esac
if [[ "$action" == prepare || "$action" == all ]]; then
    mkdir "$out"
    "$P" "$V/stage6.py" "$D/base" "$D/axial-fit" "$D/round5" "$out"
    "$P" "$V/distances.py" "$out/v4.npz" "$out/v5.npz" "$out"
    "$P" "$V/distances.py" --controls "$out"
    "$P" "$V/support_map.py" "$D/base" "$D/axial-fit" "$out/v5.npz" "$out"
    "$P" "$V/fairing.py" "$out/v5.npz" "$out"
    "$P" "$V/propose.py" "$out"
    "$P" "$V/propose.py" "$D/base" "$out"
    "$P" "$V/stress.py" "$D/base" "$out" v5 v4 fair_uniform fair_feature paired damped
    "$P" "$V/cuts.py" "$out"
fi
if [[ "$action" == validate_scene || "$action" == all ]]; then
    [[ -f "$out/frozen.json" ]]
    bash "$V/blender.sh" "$out" validate_scene
fi
if [[ "$action" == publish || "$action" == all ]]; then
    [[ -f "$out/preflight.json" && ! -f "$out/review.blend" ]]
    "$P" "$V/review_agent.py" "$out" triage > "$out/triage.json"
    bash "$V/blender.sh" "$out" build_scene
    "$P" "$V/inspect_web.py" "$out"
fi
