#!/bin/bash
# Local macOS Blender runtime. Allow only one private V11 workspace and dependencies.
set -euo pipefail
umask 077
root="$(pwd -P)"
data="$root/data/spine-lab"
tag="${1:?private V11 tag}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ ]]
case "$tag" in round[0-9]|round10|base*|axial-fit*|blender|python) exit 2 ;; esac
out="$data/$tag"
for dir in "$root/data" "$data" "$out"; do
    [[ -d "$dir" && ! -L "$dir" ]]
done
for path in "$out/baseline.npz" "$out/candidate.npz" "$out/guide.json"; do
    [[ -f "$path" && ! -L "$path" && -f "$path.sha256" && ! -L "$path.sha256" ]]
done
for path in "$out/anatomia.blend" "$out/reopened.json"; do
    [[ ! -e "$path" && ! -L "$path" && ! -e "$path.sha256" && ! -L "$path.sha256" ]]
done
[[ ! -L "$out/temp" ]]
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
 (allow file-write* (subpath \"$out/temp\") (literal \"$out/anatomia.blend\")
    (literal \"$out/anatomia.blend.sha256\") (literal \"$out/reopened.json\")
    (literal \"$out/reopened.json.sha256\"))" \
    "$data/blender/bin/python" -u "$root/experiments/spine-lab/v11/studio11.py"
