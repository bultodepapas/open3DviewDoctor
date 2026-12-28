#!/bin/bash
# Execute the review builder offline. Only allow the prior scene, frozen geometry and grid.
set -euo pipefail
umask 077
root="$(pwd -P)"
data="$root/data/spine-lab"
tag="${1:?private output tag}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ && "$tag" != round[1-9] && "$tag" != base* && "$tag" != axial-fit* ]]
out="$data/$tag"
base="$data/round7"
guide="$data/round8"
for folder in "$root/data" "$data" "$base" "$guide" "$out"; do
    [[ -d "$folder" && ! -L "$folder" ]]
done
for file in "$base/combined.npz" "$base/planes.json" "$guide/anatomia.blend" "$guide/reopened.json" "$out/combined.npz" "$out/v10_cuts.npz"; do
    [[ -f "$file" && ! -L "$file" && -f "$file.sha256" && ! -L "$file.sha256" ]]
done
for name in anatomia.blend reopened.json inspection_all.json; do
    [[ ! -e "$out/$name" && ! -L "$out/$name" && ! -e "$out/$name.sha256" && ! -L "$out/$name.sha256" ]]
done
[[ ! -L "$out/temp" ]]
mkdir -p "$out/temp"
cd "$out"
exec env -i HOME="$out/temp" TMPDIR="$out/temp" PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1   /usr/bin/sandbox-exec -p "(version 1)
 (allow default)
 (deny network*)
 (deny file-read* (subpath \"$root/data\") (literal \"$root/.env\") (subpath \"$HOME/.ssh\"))
 (allow file-read-metadata (literal \"$root/data\") (literal \"$data\") (literal \"$base\") (literal \"$guide\"))
 (allow file-read* (subpath \"$data/python\") (subpath \"$data/blender\") (subpath \"$out\")
    (literal \"$guide/anatomia.blend\") (literal \"$guide/anatomia.blend.sha256\")
    (literal \"$guide/reopened.json\") (literal \"$guide/reopened.json.sha256\")
    (literal \"$base/combined.npz\") (literal \"$base/combined.npz.sha256\")
    (literal \"$base/planes.json\") (literal \"$base/planes.json.sha256\"))
 (deny file-write* (subpath \"$root\"))
 (allow file-write* (subpath \"$out\"))"  "$data/blender/bin/python" -u "$root/experiments/spine-lab/v10/studio10.py"
