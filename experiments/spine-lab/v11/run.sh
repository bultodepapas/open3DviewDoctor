#!/bin/bash
# Dispatch one stage at a time. A new visual decision must exist before resume.
set -euo pipefail
umask 077
tool=experiments/spine-lab/v11
python=.venv/bin/python
export OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VTK_SMP_MAX_THREADS=1
case "${1:-}" in
  start)
    [[ $# == 4 ]]
    "$python" "$tool/first11.py" "$2" "$3" "$4"
    echo "Stop here. Give the independent reviewer the request and its named sheets."
    ;;
  resume)
    [[ $# == 2 ]]
    tag="$2"
    "$python" "$tool/second11.py" correct "$tag"
    "$python" "$tool/second11.py" audit "$tag"
    "$python" "$tool/witness11.py" local "$tag"
    "$python" "$tool/context11.py" "$tag"
    bash "$tool/blender.sh" "$tag"
    "$python" "$tool/witness11.py" export "$tag"
    bash "$tool/render.sh" "$tag"
    "$python" "$tool/web11.py" "data/spine-lab/$tag"
    ;;
  *) echo "Usage: bash run.sh start SOURCE NEW_TAG PLAN.json | resume NEW_TAG" >&2; exit 2 ;;
esac
