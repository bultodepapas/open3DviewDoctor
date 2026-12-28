#!/bin/bash
# Run from the repository root. The only study inputs are three V7 files and their digests.
set -euo pipefail
umask 077
root="$(pwd -P)"
data="$root/data/spine-lab"
tag="${1:?private output tag}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ && "$tag" != round[1-7] && "$tag" != base* && "$tag" != axial-fit* ]]
out="$data/$tag"
src="$data/round7"
[[ ! -L "$root/data" && ! -L "$data" && ! -L "$src" && ! -L "$out" ]]
mkdir -p "$out"
for f in anatomia.blend combined.npz planes.json; do
    [[ -f "$src/$f" && ! -L "$src/$f" && -f "$src/$f.sha256" && ! -L "$src/$f.sha256" ]]
done
for name in anatomia.blend reopened.json; do
    [[ ! -e "$out/$name" && ! -e "$out/$name.sha256" ]]
done
[[ ! -L "$out/temp" ]]
mkdir -p "$out/temp"
cd "$out"
exec env -i HOME="$out/temp" TMPDIR="$out/temp" PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 \
 /usr/bin/sandbox-exec -p "(version 1)
 (allow default)
 (deny network*)
 (deny file-read* (subpath \"$root/data\") (literal \"$root/.env\") (subpath \"$HOME/.ssh\"))
 (allow file-read-metadata (literal \"$root/data\") (literal \"$data\") (literal \"$src\"))
 (allow file-read* (subpath \"$data/python\") (subpath \"$data/blender\") (subpath \"$out\")
    (literal \"$src/anatomia.blend\") (literal \"$src/anatomia.blend.sha256\")
    (literal \"$src/combined.npz\") (literal \"$src/combined.npz.sha256\")
    (literal \"$src/planes.json\") (literal \"$src/planes.json.sha256\"))
 (deny file-write* (subpath \"$root\"))
 (allow file-write* (subpath \"$out\"))" \
 "$data/blender/bin/python" -u "$root/experiments/spine-lab/v8/studio8.py"
