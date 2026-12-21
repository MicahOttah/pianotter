#!/usr/bin/env python3
"""Rebuild the vendored pure-Python dependencies and the zipapp executable."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIREMENTS = ROOT / "requirements.txt"
VENDOR = ROOT / "vendor"
TMP = ROOT / ".tmp"
STAGE = TMP / "vendor-stage"
BUILD_STAGE = TMP / "build-stage"
DIST = ROOT / "dist"
TARGET = DIST / "pianotter.pyz"
PIANOBAR_BIN = ROOT / "pianotter" / "bin"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")


def refresh_vendor() -> None:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--quiet",
        "--disable-pip-version-check",
        "--no-compile",
        "--target",
        str(STAGE),
        "-r",
        str(REQUIREMENTS),
    ]
    print("Installing pinned dependencies into vendor/ ...")
    subprocess.run(cmd, check=True)
    if VENDOR.exists():
        shutil.rmtree(VENDOR)
    shutil.copytree(
        STAGE,
        VENDOR,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", "bin"),
    )
    print(f"Vendor directory ready: {VENDOR.relative_to(ROOT)}")


def bundle_pianobar(source: Path) -> None:
    """Copy a compiled pianobar and the licenses from a directory."""
    PIANOBAR_BIN.mkdir(exist_ok=True)
    for name, target in (
        ("pianobar", "pianobar"),
        ("COPYING", "COPYING.pianobar"),
        ("COPYING.ffmpeg", "COPYING.ffmpeg"),
    ):
        if name == "COPYING.ffmpeg" and not (source / name).exists():
            # not linked into the program
            (PIANOBAR_BIN / target).unlink(missing_ok=True)
            continue
        # replace instead of overwriting, it may be running right now
        temporary = PIANOBAR_BIN / f".{target}"
        shutil.copy2(source / name, temporary)
        os.replace(temporary, PIANOBAR_BIN / target)
    print(f"Bundled pianobar from {source}")


def build_zipapp() -> None:
    if not VENDOR.is_dir():
        raise SystemExit("vendor/ is missing; run without --skip-vendor first")
    if BUILD_STAGE.exists():
        shutil.rmtree(BUILD_STAGE)
    BUILD_STAGE.mkdir(parents=True)

    for item in VENDOR.iterdir():
        if item.name in ("bin", "__pycache__"):
            continue
        destination = BUILD_STAGE / item.name
        if item.is_dir():
            shutil.copytree(item, destination, ignore=IGNORE)
        else:
            shutil.copy2(item, destination)

    shutil.copytree(ROOT / "pianotter", BUILD_STAGE / "pianotter", ignore=IGNORE)
    (BUILD_STAGE / "__main__.py").write_text(
        "import sys\n"
        "from pianotter.__main__ import main\n\n"
        "if __name__ == '__main__':\n"
        "    sys.exit(main())\n",
        encoding="utf-8",
    )

    DIST.mkdir(exist_ok=True)
    zipapp.create_archive(
        BUILD_STAGE,
        TARGET,
        interpreter="/usr/bin/env python3",
        compressed=True,
    )
    os.chmod(TARGET, 0o755)
    print(
        f"Built {TARGET.relative_to(ROOT)} "
        f"({TARGET.stat().st_size // 1024} KiB)"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-vendor",
        action="store_true",
        help="reuse the existing vendor/ directory instead of running pip",
    )
    parser.add_argument(
        "--pianobar",
        metavar="DIR",
        type=Path,
        help="bundle the compiled pianobar in this directory",
    )
    args = parser.parse_args(argv)
    TMP.mkdir(exist_ok=True)
    if not args.skip_vendor:
        refresh_vendor()
    if args.pianobar is not None:
        bundle_pianobar(args.pianobar)
    build_zipapp()
    return 0


if __name__ == "__main__":
    sys.exit(main())
