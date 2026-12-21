#!/bin/sh
# Build an RPM package: tools/build_rpm.sh [output directory, default: dist]
# Requires rpmbuild. Packs the files known to git, as they are right now.
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
DEST=${1:-$DIR/dist}
TOP=$DIR/.tmp/rpm
VERSION=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$DIR/pianotter/__init__.py")
mkdir -p "$DEST" "$TOP/SOURCES" "$TOP/tmp"
DEST=$(CDPATH= cd -- "$DEST" && pwd)
cd "$DIR"
git ls-files -z | tar --null -T - --owner=0 --group=0 \
    --transform "s,^,pianotter-$VERSION/," \
    -czf "$TOP/SOURCES/pianotter-$VERSION.tar.gz"
rpmbuild -bb --quiet \
    --define "_topdir $TOP" --define "_tmppath $TOP/tmp" \
    --define "_rpmdir $DEST" --define "_build_name_fmt %%{NAME}-%%{VERSION}-%%{RELEASE}.%%{ARCH}.rpm" \
    --define "_buildhost localhost" --define "pianotter_version $VERSION" \
    packaging/pianotter.spec
echo "Created $DEST/pianotter-$VERSION-1.x86_64.rpm"
