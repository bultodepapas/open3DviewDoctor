#!/bin/bash
# Offline post-processing of an already verified layered scene.
set -euo pipefail
umask 077
root="$(pwd -P)"
data="$root/data/spine-lab"
out="$(cd "$1" && pwd -P)"
[[ "$out" == "$data"/* && "$out" != "$data"/round5 && "$out" != "$data"/base* && "$out" != "$data"/axial-fit* ]]
case "$2" in validate_scene|build_scene|preview) ;; *) exit 2;; esac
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
 "$data/blender/bin/python" -u "$root/experiments/spine-lab/v6/$2.py"
