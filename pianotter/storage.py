"""Small JSON persistence helpers for history and UI state."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .models import HistoryEntry

MAX_HISTORY = 500


def load_history(path: Path, max_entries: int = MAX_HISTORY) -> list[HistoryEntry]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    entries: list[HistoryEntry] = []
    for item in raw:
        if isinstance(item, dict):
            entries.append(HistoryEntry.from_dict(item))
        if len(entries) >= max_entries:
            break
    return entries


def save_history(path: Path, entries: list[HistoryEntry]) -> None:
    data = [entry.to_dict() for entry in entries[:MAX_HISTORY]]
    _write_json(path, data)


def load_state(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def save_state(path: Path, state: dict[str, Any]) -> None:
    _write_json(path, state)


def _write_json(path: Path, payload: Any) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
            handle.write("\n")
        os.replace(tmp, path)
    except OSError:
        pass


def parse_pianobar_state_file(path: Path) -> dict[str, str]:
    """Read pianobar's own ``state`` file (volume, autostart_station)."""
    result: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return result
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key.strip()] = value.strip()
    return result
