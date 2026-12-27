#!/bin/bash
# Run from the repository root. Keep patient sources and credentials out of Blender.
set -euo pipefail
umask 077
dir="$(cd "$1" && pwd -P)"
shift
script=round3_keys.py
if [[ "${1:-}" == "planes" ]]; then script=round3_cards.py; fi
root="$(pwd -P)"
python="$root/data/spine-lab/blender/bin/python"
[[ "$dir" == "$root"/data/spine-lab/* && "$dir" != "$root"/data/spine-lab/base* && -f "$dir/inspected.json" ]]
mkdir -p "$dir/temp"
cd "$dir"
exec env -i PATH=/usr/bin:/bin HOME="$dir/temp" TMPDIR="$dir/temp" PYTHONDONTWRITEBYTECODE=1 \
 /usr/bin/sandbox-exec -p "(version 1)
 (allow default)
 (deny network*)
 (deny file-read* (subpath \"$root/data\") (literal \"$root/.env\") (subpath \"$HOME/.ssh\"))
 (allow file-read* (subpath \"$root/data/spine-lab/blender\")
   (subpath \"$root/data/spine-lab/python\") (subpath \"$dir\"))
 (deny file-write* (subpath \"$root\"))
 (allow file-write* (subpath \"$dir\"))" \
 "$python" -u "$root/experiments/spine-lab/$script" "$@"
