#!/bin/sh
set -eu
umask 077

# TotalSegmentator updates its counter. Keep the config ephemeral and the weights
# on the read-only image, separate from the persistent library.
if [ -n "${TOTALSEG_HOME_DIR:-}" ]; then
    mkdir -p "$TOTALSEG_HOME_DIR"
    cp /opt/trasluz/deploy/totalseg.json "$TOTALSEG_HOME_DIR/config.json"
fi

# Unpacking a ZIP can exceed the memory available to the /tmp filesystem.
export TMPDIR=/var/lib/trasluz/library
exec trasluz app --host 0.0.0.0 --port 8080 --data "$TMPDIR" "$@"
