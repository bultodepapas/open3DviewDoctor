#!/bin/bash
# Isolate the throwaway Blender session from the originals and all other runs.
set -euo pipefail
umask 077
root="$(pwd -P)"
data="$root/data/spine-lab"
tag="${1:?private output tag}"
[[ "$tag" =~ ^[a-zA-Z0-9_-]+$ && "$tag" != round[1-8] && "$tag" != base* && "$tag" != axial-fit* ]]
out="$data/$tag"
src="$data/round7"
[[ ! -L "$root/data" && ! -L "$data" && ! -L "$src" && ! -L "$out" ]]
[[ -f "$src/v7.npz" && ! -L "$src/v7.npz" && -f "$src/v7.npz.sha256" && ! -L "$src/v7.npz.sha256" ]]
mkdir -p "$out"
for name in modifiers.npz modifiers.json modifiers.npz.sha256 modifiers.json.sha256; do
    [[ ! -e "$out/$name" && ! -L "$out/$name" ]]
done
tmp="$out/modifier-temp"
[[ ! -L "$tmp" ]]
mkdir -p "$tmp"
cd "$out"
exec env -i HOME="$tmp" TMPDIR="$tmp" PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1  /usr/bin/sandbox-exec -p "(version 1)
 (allow default)
 (deny network*)
 (deny file-read* (subpath \"$root/data\") (literal \"$root/.env\") (subpath \"$HOME/.ssh\"))
 (allow file-read-metadata (literal \"$root/data\") (literal \"$data\") (literal \"$src\") (literal \"$out\"))
 (allow file-read* (subpath \"$data/python\") (subpath \"$data/blender\") (subpath \"$tmp\")
    (literal \"$out/modifiers.npz\") (literal \"$out/modifiers.json\")
    (literal \"$src/v7.npz\") (literal \"$src/v7.npz.sha256\"))
 (deny file-write* (subpath \"$root\"))
 (allow file-write* (subpath \"$tmp\") (literal \"$out/modifiers.npz\") (literal \"$out/modifiers.json\")
    (literal \"$out/modifiers.npz.sha256\") (literal \"$out/modifiers.json.sha256\"))"  "$data/blender/bin/python" -u "$root/experiments/spine-lab/v9/modifiers9.py"
