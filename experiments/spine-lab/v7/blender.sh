#!/bin/bash
# Constrain Blender to a private run with verified, derived files.
set -euo pipefail
umask 077
root="$(pwd -P)"
data="$root/data/spine-lab"
tag="${1:?private run tag}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ && "$tag" != round[1-6] && "$tag" != base* && "$tag" != axial-fit* ]]
out="$data/$tag"
[[ -d "$out" && ! -L "$out" && -f "$out/frozen.json" && -f "$out/input.blend" ]]
case "$2" in
 preflight) code=v6/validate_scene.py ;;
 build) code=v7/studio7.py ;;
 portrait) code=v7/portrait.py ;;
 *) exit 2 ;;
esac
mkdir -p "$out/temp"
cd "$out"
exec env -i HOME="$out/temp" TMPDIR="$out/temp" PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 \
 /usr/bin/sandbox-exec -p "(version 1)
 (allow default)
 (deny network*)
 (deny file-read* (subpath \"$root/data\") (literal \"$root/.env\") (subpath \"$HOME/.ssh\"))
 (allow file-read-metadata (literal \"$root/data\") (literal \"$data\"))
 (allow file-read* (subpath \"$data/python\") (subpath \"$data/blender\") (subpath \"$out\"))
 (deny file-write* (subpath \"$root\"))
 (allow file-write* (subpath \"$out\"))" \
 "$data/blender/bin/python" -u "$root/experiments/spine-lab/$code"
