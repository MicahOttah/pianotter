#!/bin/sh
# Rebuild vendor/ and dist/pianotter.pyz.
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$DIR/build.py" "$@"
