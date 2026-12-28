#!/bin/bash
set -euo pipefail
umask 077
root="$(pwd -P)"
base="$root/data/spine-lab"
tag="${1:?private tag}"
mode="${2:?build, paths, exits or detail}"
[[ "$tag" =~ ^[A-Za-z0-9_-]+$ ]] || exit 2
case "$mode" in
  build) outputs=(neural.blend checked.json) ;;
  paths|exits|detail) outputs=("$mode.png") ;;
  *) exit 2 ;;
esac
out="$base/$tag"
for path in "$root/data" "$base" "$out"; do
  [[ -d "$path" && ! -L "$path" ]] || exit 2
done
for file in "${outputs[@]}"; do
  for target in "$out/$file" "$out/$file.sha256"; do
    [[ ! -e "$target" && ! -L "$target" ]] || exit 2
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
 (allow file-write* (subpath \"$out/stage-tmp\")
   (literal \"$out/neural.blend\") (literal \"$out/neural.blend.sha256\")
   (literal \"$out/checked.json\") (literal \"$out/checked.json.sha256\")
   (literal \"$out/detail.png\") (literal \"$out/detail.png.sha256\")
   (literal \"$out/paths.png\") (literal \"$out/paths.png.sha256\")
   (literal \"$out/exits.png\") (literal \"$out/exits.png.sha256\"))" \
 "$base/blender/bin/python" -u "$root/experiments/spine-lab/neural03/scene03.py" "$mode"
