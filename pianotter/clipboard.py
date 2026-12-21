"""Copying text with the desktop's own clipboard program."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Mapping


def clipboard_commands(env: Mapping[str, str]) -> list[list[str]]:
    commands = []
    if env.get("WAYLAND_DISPLAY"):
        commands.append(["wl-copy"])
    if env.get("DISPLAY"):
        commands.append(["xclip", "-selection", "clipboard"])
        commands.append(["xsel", "--clipboard", "--input"])
    commands.append(["pbcopy"])
    return commands


def copy_text(text: str) -> bool:
    """Return whether a clipboard program took ``text``."""
    for command in clipboard_commands(os.environ):
        if shutil.which(command[0]) is None:
            continue
        try:
            # these stay in the background, which must not hold our pipes
            subprocess.run(
                command,
                input=text.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
                check=True,
            )
            return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False
