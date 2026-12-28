#!/bin/bash
# Render one private portrait in a disposable Blender session.
set -euo pipefail
umask 077
root="$(pwd -P)"
data="$root/data/spine-lab"
tag="${1:?private transfer tag}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ ]]
case "$tag" in round[0-9]|round10|base*|axial-fit*|blender|python) exit 2 ;; esac
out="$data/$tag"
for dir in "$root/data" "$data" "$out"; do
    [[ -d "$dir" && ! -L "$dir" ]]
done
for path in "$out/anatomia.blend" "$out/reopened.json" "$out/guide.json"; do
    [[ -f "$path" && ! -L "$path" && -f "$path.sha256" && ! -L "$path.sha256" ]]
done
for path in "$out/portrait.png" "$out/portrait.png.sha256"; do
    [[ ! -e "$path" && ! -L "$path" ]]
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
 (allow file-read-metadata (literal \"$root/data\") (literal \"$data\") (literal \"$out\"))
 (allow file-read* (literal \"$out\") (subpath \"$data/python\") (subpath \"$data/blender\") (subpath \"$tmp\")
    (literal \"$out/anatomia.blend\") (literal \"$out/anatomia.blend.sha256\")
    (literal \"$out/guide.json\") (literal \"$out/guide.json.sha256\")
    (literal \"$out/reopened.json\") (literal \"$out/reopened.json.sha256\")
    (literal \"$out/portrait.png\") (literal \"$out/portrait.png.sha256\"))
 (deny file-write* (subpath \"$root\"))
 (allow file-write* (subpath \"$tmp\") (literal \"$out/portrait.png\") (literal \"$out/portrait.png.sha256\"))" \
    "$data/blender/bin/python" -u "$root/experiments/spine-lab/transfer10/render.py"
