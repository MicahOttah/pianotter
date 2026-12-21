"""Command line entry point for Pianotter."""

from __future__ import annotations

import argparse
import os
import sys

from . import APP_NAME, __version__
from .backend import DemoBackend, PianobarBackend
from .paths import Paths
from .terminal_image import PROTOCOLS, detect_image_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pianotter",
        description="Terminal UI wrapper for pianobar (Pandora radio).",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="run the built-in simulated player (no Pandora account needed)",
    )
    parser.add_argument(
        "--pianobar",
        metavar="PATH",
        help="path to the pianobar executable (default: $PIANOTTER_PIANOBAR, the bundled "
            "pianobar or the installed one)",
    )
    parser.add_argument(
        "--image-protocol",
        choices=("auto",) + PROTOCOLS,
        default=None,
        help=(
            "terminal graphics protocol for album art (default: auto, or "
            "$PIANOTTER_IMAGE_PROTOCOL); halfblock is the portable fallback"
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    paths = Paths.from_env()
    if args.demo:
        paths = paths.demo_paths()
        backend = DemoBackend(paths)
    else:
        backend = PianobarBackend(paths, pianobar_cmd=args.pianobar)

    image_config = detect_image_config(args.image_protocol)
    if image_config.protocol == "kitty":
        # Kitty placeholders encode the image id in the cell foreground
        # colour; it must be emitted as exact 24-bit RGB.
        os.environ.pop("NO_COLOR", None)
        os.environ["COLORTERM"] = "truecolor"
    from .app import Pianotter

    app = Pianotter(backend, paths, image_config=image_config)
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
