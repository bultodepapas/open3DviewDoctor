#!/bin/bash
# Restrict the temporary rendering session to the verified endpoint and plane grid.
set -euo pipefail
umask 077
root="$(pwd -P)"
data="$root/data/spine-lab"
tag="${1:?private output tag}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ && "$tag" != round[1-9] && "$tag" != base* && "$tag" != axial-fit* ]]
out="$data/$tag"
base="$data/round7"
for folder in "$root/data" "$data" "$base" "$out"; do
    [[ -d "$folder" && ! -L "$folder" ]]
done
for file in "$base/planes.json" "$out/anatomia.blend" "$out/combined.npz" "$out/reopened.json"; do
    [[ -f "$file" && ! -L "$file" && -f "$file.sha256" && ! -L "$file.sha256" ]]
done
for file in "$out/portrait.png" "$out/portrait.png.sha256" "$out/detail.png" "$out/detail.png.sha256"; do
    [[ ! -e "$file" && ! -L "$file" ]]
done
tmp="$out/portrait-temp"
[[ ! -L "$tmp" ]]
mkdir -p "$tmp"
cd "$out"
exec env -i HOME="$tmp" TMPDIR="$tmp" PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 \
    OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
    /usr/bin/sandbox-exec -p "(version 1)
 (allow default)
 (deny network*)
 (deny file-read* (subpath \"$root/data\") (literal \"$root/.env\") (subpath \"$HOME/.ssh\"))
 (allow file-read-metadata (literal \"$root/data\") (literal \"$data\") (literal \"$base\"))
 (allow file-read* (subpath \"$data/python\") (subpath \"$data/blender\") (subpath \"$out\")
    (literal \"$base/planes.json\") (literal \"$base/planes.json.sha256\"))
 (deny file-write* (subpath \"$root\"))
 (allow file-write* (subpath \"$tmp\") (literal \"$out/portrait.png\") (literal \"$out/portrait.png.sha256\")
    (literal \"$out/detail.png\") (literal \"$out/detail.png.sha256\"))" \
    "$data/blender/bin/python" -u "$root/experiments/spine-lab/v10/portrait10.py"
