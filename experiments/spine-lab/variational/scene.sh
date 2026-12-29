#!/bin/bash
# Run the reviewed studio template offline, with derived scene inputs only.
set -euo pipefail
umask 077
root="$(pwd -P)"
base="$root/data/spine-lab"
out="$(cd "${1:?private run}" && pwd -P)"
[[ "$out" == "$base/"* && "$out" =~ ^[a-zA-Z0-9_./-]+$ && -f "$out/scene-inputs.json" ]]
for file in scene.blend scene.blend@ scene.blend.sha256 checked; do
  [[ ! -e "$out/$file" && ! -L "$out/$file" ]]
done
[[ ! -L "$out/tmp" ]]
mkdir -p "$out/tmp"
cd "$out"
shasum -a 256 -c scene-inputs.sha256 >/dev/null
env -i HOME="$out/tmp" TMPDIR="$out/tmp" PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 \
 OMP_NUM_THREADS=2 VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
 /usr/bin/sandbox-exec -p "(version 1)
 (allow default)
 (deny network*)
 (deny file-read* (subpath \"$root/data\") (literal \"$root/.env\") (subpath \"$HOME/.ssh\"))
 (allow file-read-metadata (literal \"$root/data\") (literal \"$base\"))
 (allow file-read* (subpath \"$base/python\") (subpath \"$base/blender\") (subpath \"$out\"))
 (deny file-write* (subpath \"$root\"))
 (allow file-write* (subpath \"$out/tmp\") (literal \"$out/scene.blend@\")
   (literal \"$out/scene.blend\") (literal \"$out/checked\"))" \
 "$base/blender/bin/python" -I "$root/studio/scene_export.py"
[[ -f checked && ! -L checked && -s scene.blend && ! -L scene.blend ]]
shasum -a 256 -c scene-inputs.sha256 >/dev/null
set -C
shasum -a 256 scene.blend | cut -d ' ' -f 1 > scene.blend.sha256
