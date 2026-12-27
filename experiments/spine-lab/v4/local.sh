#!/bin/bash
# Isolate local inference and authoring on the lab Mac. No credentials or network.
set -euo pipefail
umask 077
here="$(pwd -P)"
data="$here/data/spine-lab"
out="$(cd "$1" && pwd -P)"
[[ "$out" == "$data"/* && "$out" != "$data"/base* && "$out" != "$data"/axial-fit* ]]
mode="$2"
shift 2
mkdir -p "$out/temp"
extra=""
case "$mode" in
 muscle)
  py="$data/muscle-env/bin/python"
  extra="(allow file-read* (subpath \"$data/muscle-env\") (subpath \"$data/muscle-weights\") (subpath \"$data/base\") (subpath \"$data/axial-fit\"))"
  ;;
 scene|extract) py="$data/blender/bin/python";;
 *) exit 2;;
esac
cd "$out"
exec env -i HOME="$out/temp" TMPDIR="$out/temp" PATH=/usr/bin:/bin HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 PYTHONDONTWRITEBYTECODE=1 \
 /usr/bin/sandbox-exec -p "(version 1)
 (allow default)
 (deny network*)
 (deny file-read* (subpath \"$here/data\") (literal \"$here/.env\") (subpath \"$HOME/.ssh\"))
 (allow file-read-metadata (literal \"$here/data\") (literal \"$data\"))
 (allow file-read* (subpath \"$data/python\") (subpath \"$data/blender\") (subpath \"$out\"))
 $extra
 (deny file-write* (subpath \"$here\"))
 (allow file-write* (subpath \"$out\"))" \
 "$py" -u "$here/experiments/spine-lab/v4/$mode.py" "$@"
