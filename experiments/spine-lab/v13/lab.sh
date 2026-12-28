#!/bin/bash
set -euo pipefail
umask 077
root="$(pwd -P)"
base="$root/data/spine-lab"
tag="${1:?private tag}"
mode="${2:?check, build or render}"
[[ "$tag" =~ ^[A-Za-z0-9_-]+$ ]]
case "$mode" in check|build|render|volume|old|fit|close|side) ;; *) exit 2 ;; esac
out="$base/$tag"
for path in "$root/data" "$base" "$out"; do
  [[ -d "$path" && ! -L "$path" ]]
done
for file in assembly.npz guide.json volumes.json cards.json; do
  [[ -f "$out/$file" && ! -L "$out/$file" && ! -L "$out/$file.sha256" ]]
done
[[ ! -L "$out/stage-tmp" ]]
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
   (literal \"$out/anatomia.blend\") (literal \"$out/anatomia.blend.sha256\")
   (literal \"$out/portrait.png\") (literal \"$out/portrait.png.sha256\")
   (literal \"$out/old.png\") (literal \"$out/old.png.sha256\")
   (literal \"$out/fit.png\") (literal \"$out/fit.png.sha256\")
   (literal \"$out/close.png\") (literal \"$out/close.png.sha256\")
   (literal \"$out/side.png\") (literal \"$out/side.png.sha256\")
   (literal \"$out/signal.png\") (literal \"$out/signal.png.sha256\")
   (literal \"$out/crossings.json\") (literal \"$out/crossings.json.sha256\")
   (literal \"$out/reopened.json\") (literal \"$out/reopened.json.sha256\"))" \
   "$base/blender/bin/python" -u "$root/experiments/spine-lab/v13/studio13.py" "$mode"
