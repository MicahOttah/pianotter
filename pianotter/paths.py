"""Filesystem locations used by Pianotter.

Everything is derived from XDG environment variables (with the usual
defaults under the user's home directory).  No machine specific paths are
hardcoded, and tests can build a ``Paths`` pointing at temporary
directories.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Paths:
    xdg_config: Path
    state_dir: Path
    cache_dir: Path
    runtime_dir: Path

    @property
    def pianobar_config(self) -> Path:
        return self.xdg_config / "pianobar" / "config"

    @property
    def history_file(self) -> Path:
        return self.state_dir / "history.json"

    @property
    def app_state_file(self) -> Path:
        return self.state_dir / "state.json"

    @property
    def art_cache(self) -> Path:
        return self.cache_dir / "art"

    @classmethod
    def from_env(cls, home: Path | None = None) -> "Paths":
        home = Path(home) if home is not None else Path.home()
        xdg_config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
        xdg_cache = Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache")
        xdg_state = Path(
            os.environ.get("XDG_STATE_HOME") or home / ".local" / "state"
        )
        runtime_env = os.environ.get("XDG_RUNTIME_DIR")
        if runtime_env:
            runtime = Path(runtime_env) / "pianotter"
        else:
            runtime = xdg_cache / "pianotter" / "run"
        return cls(
            xdg_config=xdg_config,
            state_dir=xdg_state / "pianotter",
            cache_dir=xdg_cache / "pianotter",
            runtime_dir=runtime,
        )

    def demo_paths(self) -> "Paths":
        """Isolated state/cache for --demo so real history stays clean."""
        return Paths(
            xdg_config=self.xdg_config,
            state_dir=self.state_dir / "demo",
            cache_dir=self.cache_dir / "demo",
            runtime_dir=self.runtime_dir / "demo",
        )
