#!/usr/bin/env python3
"""Launcher for Pianotter that works straight from the checkout.

It adds the bundled ``vendor`` directory (Textual and its pure-Python
dependencies) to the import path, so no installation or pip step is needed.
"""

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(ROOT, "vendor")
if os.path.isdir(VENDOR):
    sys.path.insert(0, VENDOR)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pianotter.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
