#!/bin/bash
set -euo pipefail
umask 077
root="$(pwd -P)"
base="$root/data/spine-lab"
tag="${1:?private tag}"
mode="${2:?build, posterior, previous, spine or section}"
[[ "$tag" =~ ^[A-Za-z0-9_-]+$ ]] || exit 2
script=scene06
case "$mode" in
  build) outputs=(gold06.blend checked.json) ;;
  posterior|previous|spine|section) outputs=("$mode.png") ;;
  *) exit 2 ;;
esac
out="$base/$tag"
for dir in "$root/data" "$base" "$out"; do
  [[ -d "$dir" && ! -L "$dir" ]] || exit 2
done
allow=""
for file in "${outputs[@]}"; do
  for target in "$out/$file" "$out/$file.sha256"; do
    [[ ! -e "$target" && ! -L "$target" ]] || exit 2
    allow="$allow (literal \"$target\")"
  done
done
[[ ! -L "$out/stage-tmp" ]] || exit 2
mkdir -p "$out/stage-tmp"
cd "$out"
exec env -i HOME="$out/stage-tmp" TMPDIR="$out/stage-tmp" PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 \
 OMP_NUM_THREADS=3 VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
 /usr/bin/sandbox-exec -p "(version 1)
 (allow default)
 (deny network*)
 (deny file-read* (subpath \"$root/data\") (literal \"$root/.env\") (subpath \"$HOME/.ssh\"))
 (allow file-read-metadata (literal \"$root/data\") (literal \"$base\"))
 (allow file-read* (subpath \"$base/python\") (subpath \"$base/blender\") (subpath \"$out\"))
 (deny file-write* (subpath \"$root\"))
 (allow file-write* (subpath \"$out/stage-tmp\") $allow)" \
 "$base/blender/bin/python" -u "$root/experiments/spine-lab/gold06/$script.py" "$mode"
