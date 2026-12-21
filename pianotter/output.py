"""Streaming parser for pianobar's console output.

Pianotter launches pianobar with a pinned set of ``format_msg_*`` markers (see
``pconfig.MANAGED_FORMATS``) so prompts, lists, errors and playback time can
be recognized reliably.  pianobar still writes raw terminal control codes
(``ESC[2K`` clears a line, ``\\r`` ends a time update, ...); this parser
handles them and emits simple events via a callback.

Event kinds emitted:

``prompt``       partial question line, emitted once per line as soon as
                 ``!Q!`` is seen (text after the marker)
``line``         a complete line, as ``(kind, text)`` where kind is one of
                 ``question``, ``info``, ``error``, ``list``, ``playing``,
                 ``time`` or ``raw``
``time``         ``(elapsed_seconds, total_seconds)`` from a time update, followed
                 by ``downloaded_seconds`` if pianobar supports seeking
``format``       description of the audio stream like ``AAC, 64 kbps, 44.1 kHz,
                 mono`` with every time update, empty if not known yet
"""

from __future__ import annotations

import re
from typing import Callable

MARKERS = {
    "!Q! ": "question",
    "!I! ": "info",
    "!E! ": "error",
    "!L! ": "list",
    "!N! ": "playing",
    "!T! ": "time",
}

_TIME_RE = re.compile(r"^(\d+):(\d+)/(\d+):(\d+)(?:/(?:(\d+):(\d+)|%b))?(?:/(.*))?$")
_STATION_LINE_RE = re.compile(r"^\s*(\d+)\) (.*)$")


class OutputParser:
    def __init__(self, emit: Callable[..., None]) -> None:
        self.emit = emit
        self._buf: list[str] = []
        self._prompt_text: str | None = None
        self._esc_state = "normal"  # normal | esc | csi
        self._csi_params: list[str] = []

    # -- public API -------------------------------------------------------

    def feed(self, text: str) -> None:
        for char in text:
            self._char(char)
        self._maybe_emit_prompt()

    def finish(self) -> None:
        """Flush any pending partial line (e.g. at process exit)."""
        if self._esc_state != "normal":
            self._esc_state = "normal"
        if self._buf:
            self._finalize()

    # -- internals --------------------------------------------------------

    def _char(self, char: str) -> None:
        if self._esc_state == "esc":
            if char == "[":
                self._esc_state = "csi"
                self._csi_params = []
            else:
                self._esc_state = "normal"
            return
        if self._esc_state == "csi":
            if "@" <= char <= "~":
                params = "".join(self._csi_params)
                self._esc_state = "normal"
                if char == "K":
                    # erase-line: pianobar uses ESC[2K before every message
                    self._clear_line()
                # other CSI sequences (cursor moves etc.) are ignored
            else:
                self._csi_params.append(char)
            return

        if char == "\x1b":
            self._esc_state = "esc"
            return
        if char == "\r":
            self._finalize()
            return
        if char == "\n":
            # A \n directly after \r yields an empty buffer; ignore it.
            self._finalize()
            return
        self._buf.append(char)

    def _maybe_emit_prompt(self) -> None:
        if not self._buf:
            return
        text = self._text()
        if text.startswith("!Q! "):
            body = text[len("!Q! ") :]
            if body != self._prompt_text:
                self._prompt_text = body
                self.emit("prompt", body)

    def _text(self) -> str:
        return "".join(self._buf)

    def _clear_line(self) -> None:
        # If pianobar had printed an incomplete informational message that
        # is about to be overwritten, surface it before dropping the buffer.
        text = self._text()
        if text and not text.startswith("!Q! "):
            self._emit_line_text(text)
        self._buf = []
        self._prompt_text = None

    def _finalize(self) -> None:
        text = self._text()
        self._buf = []
        self._prompt_text = None
        if not text:
            return
        if text.startswith("!Q! "):
            # Question line completed (possibly after input was echoed).
            self.emit("line", "question", text[len("!Q! ") :])
            return
        self._emit_line_text(text)

    def _emit_line_text(self, text: str) -> None:
        for marker, kind in MARKERS.items():
            if text.startswith(marker):
                body = text[len(marker) :]
                if kind == "time":
                    match = _TIME_RE.match(body.strip())
                    if match:
                        elapsed = int(match.group(1)) * 60 + int(match.group(2))
                        total = int(match.group(3)) * 60 + int(match.group(4))
                        self.emit("line", "time", body.strip())
                        if match.group(5) is None:
                            self.emit("time", elapsed, total)
                        else:
                            buffered = int(match.group(5)) * 60 + int(
                                match.group(6)
                            )
                            self.emit("time", elapsed, total, buffered)
                        # other versions of pianobar print %f literally
                        if match.group(7) not in (None, "%f"):
                            self.emit("format", match.group(7).strip())
                        return
                self.emit("line", kind, body)
                return
        self.emit("line", "raw", text)


def parse_station_options(lines: list[str]) -> list:
    """Parse the station picker list pianobar prints.

    Lines look like `` 0)  Q  Station Name`` where the three marker
    characters mean quickmix-enabled, is-quickmix and shared.
    """
    from .models import PromptOption

    options = []
    for line in lines:
        match = _STATION_LINE_RE.match(line)
        if not match:
            continue
        index = int(match.group(1))
        rest = match.group(2)
        # BarUiSelectStation prints: "%2zi) %c%c%c %s"
        if len(rest) >= 4 and rest[3] == " ":
            flags = rest[:3]
            name = rest[4:].strip()
        else:
            flags = ""
            name = rest.strip()
        if not name:
            continue
        options.append(PromptOption(index=index, label=name, flags=flags))
    return options


def parse_numbered_options(lines: list[str]) -> list:
    """Parse simple `` 0) label`` lists (artists) or song lists."""
    from .models import PromptOption

    options = []
    for line in lines:
        stripped = line.strip()
        if ") " not in stripped:
            continue
        number_part, label = stripped.split(") ", 1)
        number_part = number_part.strip()
        if not number_part.isdigit():
            # width padding like " 0) x" is already stripped; still allow
            continue
        options.append(
            PromptOption(index=int(number_part), label=label.strip())
        )
    return options
