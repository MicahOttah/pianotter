"""Find the pianobar executable to run.

Pianotter ships a pianobar with seek support in ``pianotter/bin``.  It is a
native program linked against the system's libraries, so it may not run
everywhere.  In that case the installed pianobar is used.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from importlib import resources
from pathlib import Path

SYSTEM_PIANOBAR = "pianobar"


def is_usable(path: Path) -> bool:
    """Check that the dynamic loader finds everything ``path`` needs."""
    try:
        # The loader lists the libraries instead of running the program.
        proc = subprocess.run(
            [str(path)],
            env={**os.environ, "LD_TRACE_LOADED_OBJECTS": "1"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0 and b"not found" not in proc.stdout


def _extract(data: bytes, cache_dir: Path) -> Path:
    """Programs cannot be run from inside the zipapp, so unpack them."""
    directory = cache_dir / "bin"
    target = directory / f"pianobar-{hashlib.sha256(data).hexdigest()[:16]}"
    try:
        if target.read_bytes() == data and os.access(target, os.X_OK):
            return target
    except OSError:
        pass
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / f".{target.name}.{os.getpid()}"
    try:
        temporary.write_bytes(data)
        temporary.chmod(0o700)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    for old in directory.glob("pianobar-*"):
        if old != target:
            old.unlink(missing_ok=True)
    return target


def find_pianobar(cache_dir: Path, bundled=None) -> tuple[str, bool]:
    """Return the command to run and whether the bundled one had to be skipped."""
    if bundled is None:
        bundled = resources.files(__package__) / "bin" / "pianobar"
    if not bundled.is_file():
        return SYSTEM_PIANOBAR, False
    try:
        if isinstance(bundled, Path) and os.access(bundled, os.X_OK):
            path = bundled
        else:
            path = _extract(bundled.read_bytes(), cache_dir)
    except OSError:
        return SYSTEM_PIANOBAR, True
    if is_usable(path):
        return str(path), False
    return SYSTEM_PIANOBAR, True
