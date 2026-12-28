#!/bin/bash
set -euo pipefail
umask 077
root="$(pwd -P)"
base="$root/data/spine-lab"
tag="${1:?private tag}"
mode="${2:?extract or pack}"
[[ "$tag" =~ ^[A-Za-z0-9_-]+$ ]] || exit 2
case "$mode" in
  extract) outputs=(world.npz extracted.json) ;;
  pack) outputs=(scanner.blend reopened.json) ;;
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
   (literal \"$out/world.npz\") (literal \"$out/world.npz.sha256\")
   (literal \"$out/extracted.json\") (literal \"$out/extracted.json.sha256\")
   (literal \"$out/scanner.blend\") (literal \"$out/scanner.blend.sha256\")
   (literal \"$out/reopened.json\") (literal \"$out/reopened.json.sha256\"))" \
 "$base/blender/bin/python" -u "$root/experiments/spine-lab/mrscan/blender_scan.py" "$mode"
