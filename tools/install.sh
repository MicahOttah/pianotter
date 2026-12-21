#!/bin/sh
# Install the self-contained zipapp, e.g. tools/install.sh ~/.local/bin/pianotter
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
SRC="$DIR/dist/pianotter.pyz"
DEST="${1:-${XDG_BIN_HOME:-$HOME/.local/bin}/pianotter}"
if [ ! -f "$SRC" ]; then
    echo "Missing $SRC; run tools/build.sh first." >&2
    exit 1
fi
mkdir -p "$(dirname -- "$DEST")"
cp "$SRC" "$DEST"
chmod 755 "$DEST"
echo "Installed $DEST"
