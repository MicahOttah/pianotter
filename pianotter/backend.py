"""Backends driving pianobar (real process) or a built-in demo simulation."""

from __future__ import annotations

import asyncio
import codecs
import datetime as _dt
import json
import os
import re
import secrets
import shutil
import socket
from pathlib import Path
from typing import Callable

from .bundled import find_pianobar
from .events import parse_payload, parse_queue, parse_song, parse_station_names
from .models import (
    RATING_BAN,
    RATING_LOVE,
    RATING_NONE,
    RATING_TIRED,
    HistoryEntry,
    PromptOption,
    Song,
    Station,
    WizardState,
)
from .output import (
    OutputParser,
    parse_numbered_options,
    parse_station_options,
)
from .paths import Paths
from .pconfig import (
    PianobarConfig,
    generate_managed,
)
from .storage import (
    load_history,
    load_state,
    parse_pianobar_state_file,
    save_history,
    save_state,
)

LOG_LIMIT = 300


class Backend:
    """Shared state and helpers for the real and demo backends."""

    is_demo = False

    def __init__(self, paths: Paths) -> None:
        self.paths = paths
        self.status = "starting"
        self.stations: list[Station] = []
        self.current_station: str | None = None
        self.song: Song | None = None
        self.queue: list[Song] = []
        self.elapsed = 0
        self.duration = 0
        # Set once pianobar reports how much of a song has been downloaded.
        self.can_seek = False
        self.buffered: int | None = None
        # like "AAC, 64 kbps, 44.1 kHz, mono", empty if not known
        self.audio_format = ""
        self.paused = False
        self.volume = 0
        self.wizard: WizardState | None = None
        self.logs: list[tuple[str, str]] = []

        self.history: list[HistoryEntry] = load_history(paths.history_file)
        self.app_state: dict = load_state(paths.app_state_file)
        config = PianobarConfig.load(paths.pianobar_config)
        try:
            default_volume = int(config.get("volume", "0").strip() or 0)
        except ValueError:
            default_volume = 0
        try:
            self.volume = int(self.app_state.get("volume", default_volume))
        except (TypeError, ValueError):
            self.volume = default_volume

        # Callbacks wired up by the UI (or tests).
        self.on_state: Callable[[], None] = lambda: None
        self.on_time: Callable[[], None] = lambda: None
        self.on_log: Callable[[str, str], None] = lambda level, text: None
        self.on_event: Callable[[str, dict[str, str]], None] = lambda name, fields: None
        self.on_wizard: Callable[[WizardState | None], None] = lambda wiz: None
        self.on_history: Callable[[], None] = lambda: None

    # -- shared plumbing --------------------------------------------------

    @staticmethod
    def _clean(text: str) -> str:
        return " ".join(text.replace("\x00", "").splitlines()).strip()

    def log(self, level: str, text: str) -> None:
        text = text.rstrip("\r\n")
        if not text:
            return
        self.logs.append((level, text))
        if len(self.logs) > LOG_LIMIT:
            del self.logs[: len(self.logs) - LOG_LIMIT]
        self.on_log(level, text)

    def notify_state(self) -> None:
        self.on_state()

    def notify_wizard(self) -> None:
        self.on_wizard(self.wizard)

    def set_status(self, status: str) -> None:
        if self.status != status:
            self.status = status
            self.notify_state()

    @property
    def current_station_obj(self) -> Station | None:
        if self.current_station is None:
            return None
        for station in self.stations:
            if station.name == self.current_station:
                return station
        return None

    def _replace_stations(self, names: list[str]) -> None:
        old_by_name = {station.name: station for station in self.stations}
        new_stations: list[Station] = []
        for index, name in enumerate(names):
            old = old_by_name.get(name)
            if old is not None:
                new_stations.append(
                    Station(
                        name=name,
                        index=index,
                        is_quickmix=old.is_quickmix,
                        use_quickmix=old.use_quickmix,
                        is_shared=old.is_shared,
                    )
                )
            else:
                new_stations.append(Station(name=name, index=index))
        self.stations = new_stations

    def _apply_station_options(self, options: list[PromptOption]) -> None:
        by_name = {station.name: station for station in self.stations}
        by_index = {station.index: station for station in self.stations}
        for option in options:
            station = by_name.get(option.label) or by_index.get(option.index)
            if station is None:
                continue
            station.is_quickmix = option.is_quickmix
            station.use_quickmix = option.use_quickmix
            station.is_shared = option.is_shared

    def _save_app_state(self) -> None:
        self.app_state["volume"] = int(self.volume)
        if self.current_station:
            self.app_state["last_station"] = self.current_station
        save_state(self.paths.app_state_file, self.app_state)

    def _record_song_start(self) -> None:
        if self.song is None or not self.song.has_metadata:
            return
        station = self.current_station or ""
        entry = HistoryEntry.from_song(
            self.song,
            station,
            _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        )
        self.history.insert(0, entry)
        if len(self.history) > 500:
            del self.history[500:]
        save_history(self.paths.history_file, self.history)
        self.on_history()

    def _update_history_rating(self, rating: int) -> None:
        if self.song is None or not self.history:
            return
        latest = self.history[0]
        if (
            latest.title == self.song.title
            and latest.artist == self.song.artist
            and latest.rating != rating
        ):
            latest.rating = rating
            save_history(self.paths.history_file, self.history)
            self.on_history()

    def _set_song(self, song: Song, queue: list[Song]) -> None:
        self.song = song
        self.queue = queue
        self.duration = song.duration
        self.elapsed = 0
        self.buffered = None
        self.audio_format = ""
        self.paused = False

    def _set_wizard(self, wizard: WizardState | None) -> None:
        self.wizard = wizard
        self.notify_wizard()

    def _finish_wizard(self, ok: bool, message: str) -> None:
        if self.wizard is None:
            return
        self.wizard.step = "done" if ok else "error"
        self.wizard.message = message
        self.notify_wizard()

    def clear_wizard(self) -> None:
        if self.wizard is not None:
            self.wizard = None
            self.notify_wizard()

    def set_volume(self, value: int) -> None:
        self.volume = int(value)
        self._save_app_state()
        self.notify_state()

    @property
    def lyrics_enabled(self) -> bool:
        return bool(self.app_state.get("lyrics_enabled", False))

    def set_lyrics_enabled(self, enabled: bool) -> None:
        self.app_state["lyrics_enabled"] = bool(enabled)
        save_state(self.paths.app_state_file, self.app_state)

    @property
    def lyrics_saved_credentials(self) -> bool:
        return bool(self.app_state.get("lyrics_saved_credentials", False))

    def set_lyrics_saved_credentials(self, enabled: bool) -> None:
        self.app_state["lyrics_saved_credentials"] = bool(enabled)
        save_state(self.paths.app_state_file, self.app_state)

    def clear_history(self) -> None:
        self.history = []
        save_history(self.paths.history_file, self.history)
        self.log("info", "History cleared.")
        self.on_history()

    # -- lifecycle --------------------------------------------------------

    async def start(self) -> None:
        raise NotImplementedError

    async def stop(self) -> None:
        raise NotImplementedError

    async def restart(self) -> None:
        raise NotImplementedError

    @property
    def buffering(self) -> bool:
        """Playback is waiting for the download to reach its position."""
        return (
            self.buffered is not None
            and self.buffered <= self.elapsed < self.duration
        )

    # -- playback actions -------------------------------------------------

    def seek(self, position: int) -> None:
        """Continue playing at ``position`` (seconds)."""
        if self.song is None or self.duration <= 0:
            return
        if not self.can_seek:
            self.log("warn", "This version of pianobar does not support seeking.")
            return
        # the end can only be reached by playing it
        self.elapsed = max(0, min(int(position), self.duration - 1))
        self._seek(self.elapsed)
        self.on_time()

    def _seek(self, position: int) -> None:
        raise NotImplementedError

    def pause(self) -> None:
        raise NotImplementedError

    def resume(self) -> None:
        raise NotImplementedError

    def toggle_pause(self) -> None:
        if self.paused:
            self.resume()
        else:
            self.pause()

    def next(self) -> None:
        raise NotImplementedError

    def love(self) -> None:
        raise NotImplementedError

    def ban(self) -> None:
        raise NotImplementedError

    def tired(self) -> None:
        raise NotImplementedError

    def bookmark(self, artist: bool) -> None:
        raise NotImplementedError

    def explain(self) -> None:
        raise NotImplementedError

    def song_debug(self) -> None:
        self.log("info", "No debug information in demo mode.")

    def volume_up(self) -> None:
        raise NotImplementedError

    def volume_down(self) -> None:
        raise NotImplementedError

    def volume_reset(self) -> None:
        raise NotImplementedError

    # -- stations ---------------------------------------------------------

    def select_station(self, index: int) -> None:
        raise NotImplementedError

    def rename_station(self, name: str) -> None:
        raise NotImplementedError

    def delete_station(self) -> None:
        raise NotImplementedError

    def quickmix_apply(self, toggles: list[int]) -> None:
        raise NotImplementedError

    def create_from_current(self, artist: bool) -> None:
        raise NotImplementedError

    def add_shared_station(self, station_id: str) -> None:
        raise NotImplementedError

    # -- search wizard ----------------------------------------------------

    def begin_search(self, kind: str, query: str) -> None:
        raise NotImplementedError

    def wizard_choose_type(self, letter: str) -> None:
        raise NotImplementedError

    def wizard_choose_option(self, index: int) -> None:
        raise NotImplementedError

    def wizard_cancel(self) -> None:
        raise NotImplementedError


SHIM_SOURCE = '''#!/usr/bin/env python3
"""Generated by Pianotter: forwards pianobar events to the TUI."""
import json
import os
import socket
import subprocess
import sys

EVENT = sys.argv[1] if len(sys.argv) > 1 else ""
MODE = {mode}
ADDR = {addr}
TOKEN = {token}
USER_COMMAND = {user_command}


def send(payload):
    message = json.dumps({{"event": EVENT, "payload": payload, "token": TOKEN}})
    data = message.encode("utf-8")
    try:
        if MODE == "unix":
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.5)
                sock.connect(ADDR)
                sock.sendall(data)
        else:
            host, port = ADDR
            with socket.create_connection((host, port), timeout=0.5) as sock:
                sock.sendall(data)
    except OSError:
        pass


if __name__ == "__main__":
    raw = sys.stdin.buffer.read(2000000)
    send(raw.decode("utf-8", "replace"))
    if USER_COMMAND:
        # stdout belongs to Pianotter
        try:
            subprocess.run(
                [os.path.expanduser(USER_COMMAND), EVENT],
                input=raw,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            pass
'''


class PianobarBackend(Backend):
    """Runs pianobar as a child process and talks FIFO + event_command."""

    is_demo = False

    def __init__(
        self, paths: Paths, pianobar_cmd: str | None = None
    ) -> None:
        super().__init__(paths)
        self.pianobar_cmd = (
            pianobar_cmd
            or os.environ.get("PIANOTTER_PIANOBAR")
            or None  # decided when starting
        )
        self.proc: asyncio.subprocess.Process | None = None
        self.server: asyncio.AbstractServer | None = None
        self._server_mode = "unix"
        self._server_addr: object = ""
        self._token = secrets.token_hex(16)
        self._tasks: list[asyncio.Task] = []
        self._stopping = False
        self._awaiting_initial = False
        self._list_buffer: list[str] = []
        self._pending_explain: list[str] | None = None
        self._pending_debug: list[str] | None = None
        self._prompt_last_text: str | None = None
        self._prompt_handled = False
        self._parser = OutputParser(self._on_output)
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")

    # -- runtime paths ----------------------------------------------------

    @property
    def fifo_path(self) -> Path:
        return self.paths.runtime_dir / "ctl"

    @property
    def eventcmd_path(self) -> Path:
        return self.paths.runtime_dir / "eventcmd"

    @property
    def xdg_dir(self) -> Path:
        return self.paths.runtime_dir / "xdg"

    @property
    def socket_path(self) -> Path:
        return self.paths.runtime_dir / "events.sock"

    # -- lifecycle --------------------------------------------------------

    async def start(self) -> None:
        self._stopping = False
        self.paths.runtime_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.paths.runtime_dir, 0o700)
        except OSError:
            pass

        user_config = PianobarConfig.load(self.paths.pianobar_config)
        if not user_config.credentials_present():
            self.status = "needs_setup"
            self.log(
                "error",
                "No Pandora credentials configured. Open Settings (3) and "
                f"add your email and password in {self.paths.pianobar_config}",
            )
            self.notify_state()
            return

        self.status = "starting"
        if self.pianobar_cmd is None:
            self.pianobar_cmd, skipped = find_pianobar(self.paths.cache_dir)
            if skipped:
                self.log(
                    "warn",
                    "The bundled pianobar does not run on this system, using "
                    "the installed one (no seeking).",
                )
        self.log("info", f"Starting {self.pianobar_cmd} ...")
        try:
            await self._start_server()
            self._write_shim(user_config.get("event_command"))
            self._prepare_fifo()
            self._write_managed_config(user_config)
        except OSError as exc:
            self.status = "error"
            self.log("error", f"Could not prepare runtime files: {exc}")
            self.notify_state()
            return

        env = os.environ.copy()
        env["XDG_CONFIG_HOME"] = str(self.xdg_dir)
        # Prepare state before spawning: a fast pianobar (or a test double) can
        # emit events before create_subprocess_exec returns, and those events
        # must not be overwritten by a later status reset.
        self._parser = OutputParser(self._on_output)
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._awaiting_initial = False
        self._list_buffer = []
        self._pending_explain = None
        self._pending_debug = None
        self._prompt_last_text = None
        self._prompt_handled = False
        self.status = "logging_in"
        self.notify_state()
        try:
            self.proc = await asyncio.create_subprocess_exec(
                self.pianobar_cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
        except (OSError, ValueError) as exc:
            self.status = "error"
            self.log("error", f"Could not launch {self.pianobar_cmd}: {exc}")
            await self._close_server()
            self.notify_state()
            return

        assert self.proc.stdout is not None and self.proc.stderr is not None
        self._tasks = [
            asyncio.create_task(self._read_stdout(self.proc.stdout)),
            asyncio.create_task(self._read_stderr(self.proc.stderr)),
            asyncio.create_task(self._wait_proc()),
        ]

    def _write_shim(self, user_command: str) -> None:
        mode = json.dumps(self._server_mode)
        addr = json.dumps(self._server_addr)
        token = json.dumps(self._token)
        source = SHIM_SOURCE.format(
            mode=mode,
            addr=addr,
            token=token,
            user_command=json.dumps(user_command),
        )
        tmp = self.eventcmd_path.with_name(".eventcmd.tmp")
        tmp.write_text(source, encoding="utf-8")
        os.chmod(tmp, 0o755)
        os.replace(tmp, self.eventcmd_path)

    def _prepare_fifo(self) -> None:
        try:
            self.fifo_path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass
        os.mkfifo(self.fifo_path, 0o600)

    def _write_managed_config(self, user_config: PianobarConfig) -> None:
        pianobar_dir = self.xdg_dir / "pianobar"
        if pianobar_dir.exists():
            shutil.rmtree(pianobar_dir, ignore_errors=True)
        pianobar_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.xdg_dir, 0o700)
            os.chmod(pianobar_dir, 0o700)
        except OSError:
            pass
        text = generate_managed(
            user_config,
            str(self.fifo_path),
            str(self.eventcmd_path),
            volume=self.volume,
        )
        config_path = pianobar_dir / "config"
        fd = os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)

    async def _start_server(self) -> None:
        use_unix = (
            os.name != "nt"
            and hasattr(socket, "AF_UNIX")
            and hasattr(asyncio, "start_unix_server")
        )
        socket_file = self.socket_path
        if use_unix:
            try:
                socket_file.unlink()
            except OSError:
                pass
            if len(str(socket_file).encode("utf-8")) < 100:
                self.server = await asyncio.start_unix_server(
                    self._handle_conn, path=str(socket_file)
                )
                self._server_mode = "unix"
                self._server_addr = str(socket_file)
                try:
                    os.chmod(socket_file, 0o600)
                except OSError:
                    pass
                return
        self.server = await asyncio.start_server(
            self._handle_conn, host="127.0.0.1", port=0
        )
        sock = self.server.sockets[0]
        host, port = sock.getsockname()[:2]
        self._server_mode = "tcp"
        self._server_addr = [host, port]

    async def _close_server(self) -> None:
        if self.server is not None:
            self.server.close()
            try:
                await self.server.wait_closed()
            except Exception:
                pass
            self.server = None
        if self._server_mode == "unix":
            try:
                self.socket_path.unlink()
            except OSError:
                pass

    async def stop(self) -> None:
        self._stopping = True
        proc = self.proc
        if proc is not None and proc.returncode is None:
            try:
                self._send("q")
            except OSError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                try:
                    proc.terminate()
                except ProcessLookupError:
                    pass
                try:
                    await asyncio.wait_for(proc.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
                    try:
                        await proc.wait()
                    except Exception:
                        pass
        if proc is not None:
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
        self._read_volume_from_state()
        self._save_app_state()
        tasks = self._tasks
        self._tasks = []
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self._close_server()
        try:
            self.fifo_path.unlink()
        except OSError:
            pass
        self.proc = None
        self.status = "stopped"
        self.notify_state()

    async def restart(self) -> None:
        await self.stop()
        self.stations = []
        self.current_station = None
        self.song = None
        self.queue = []
        self.elapsed = 0
        self.duration = 0
        self.can_seek = False
        self.buffered = None
        self.audio_format = ""
        self.paused = False
        self.wizard = None
        self._awaiting_initial = False
        self._list_buffer = []
        self._pending_explain = None
        await self.start()

    # -- subprocess IO ----------------------------------------------------

    async def _read_stdout(self, stream: asyncio.StreamReader) -> None:
        try:
            while True:
                chunk = await stream.read(4096)
                if not chunk:
                    break
                text = self._decoder.decode(chunk)
                if text:
                    self._parser.feed(text)
            tail = self._decoder.decode(b"", final=True)
            if tail:
                self._parser.feed(tail)
            self._parser.finish()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            self.log("error", f"stdout reader stopped: {exc}")

    async def _read_stderr(self, stream: asyncio.StreamReader) -> None:
        buf = ""
        try:
            while True:
                chunk = await stream.read(4096)
                if not chunk:
                    break
                buf += chunk.decode("utf-8", "replace")
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    line = line.rstrip("\r")
                    if line.strip():
                        self.log("stderr", line)
            if buf.strip():
                self.log("stderr", buf)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    async def _wait_proc(self) -> None:
        proc = self.proc
        if proc is None:
            return
        code = await proc.wait()
        if self._stopping:
            return
        self._read_volume_from_state()
        self._save_app_state()
        if code == 0 and self.status not in ("error",):
            self.status = "stopped"
            self.log("warn", "pianobar exited.")
        elif self.status != "needs_setup":
            self.status = "error"
            self.log("error", f"pianobar exited with status {code}.")
        self.on_event("process_exit", {"code": str(code)})
        self.notify_state()

    def _read_volume_from_state(self) -> None:
        state_path = self.xdg_dir / "pianobar" / "state"
        data = parse_pianobar_state_file(state_path)
        if "volume" in data:
            try:
                self.volume = int(data["volume"])
            except ValueError:
                pass

    # -- event socket -----------------------------------------------------

    async def _handle_conn(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = await reader.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > 4_000_000:
                    return
                chunks.append(chunk)
            raw = b"".join(chunks)
            if not raw:
                return
            message = json.loads(raw.decode("utf-8", "replace"))
            if message.get("token") != self._token:
                return
            event = str(message.get("event", ""))
            payload = str(message.get("payload", ""))
            self._handle_event(event, payload)
        except Exception as exc:  # pragma: no cover - defensive
            self.log("error", f"Event handling error: {exc}")
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    # -- FIFO output ------------------------------------------------------

    def _send(self, data: str) -> None:
        if self.proc is None or self.proc.returncode is not None:
            self.log("warn", "pianobar is not running.")
            return
        raw = data.encode("utf-8")
        try:
            fd = os.open(self.fifo_path, os.O_WRONLY | os.O_NONBLOCK)
            try:
                os.write(fd, raw)
            finally:
                os.close(fd)
        except OSError as exc:
            self.log("error", f"Could not write control fifo: {exc}")

    # -- console output parsing -------------------------------------------

    def _on_output(self, kind: str, *args: object) -> None:
        if kind == "prompt":
            self._handle_prompt(str(args[0]))
        elif kind == "line":
            self._handle_line(str(args[0]), str(args[1]) if len(args) > 1 else "")
        elif kind == "time":
            elapsed = int(args[0])  # type: ignore[arg-type]
            total = int(args[1])  # type: ignore[arg-type]
            self.elapsed = elapsed
            if total > 0:
                self.duration = total
            if len(args) > 2:
                self.can_seek = True
                self.buffered = int(args[2])  # type: ignore[arg-type]
            self.on_time()
        elif kind == "format":
            if self.audio_format != str(args[0]):
                self.audio_format = str(args[0])
                self.on_time()

    _KNOWN_PROMPTS = (
        "Is this an [a]rtist or [t]rack name? ",
        "Select artist: ",
        "Select song: ",
        "Select station: ",
        "Toggle QuickMix for station: ",
        "Email: ",
        "Password: ",
        "Create station from artist or title: ",
        "Add artist or title to station: ",
        "New name: ",
        "Really delete ",
        "Bookmark [s]ong or [a]rtist? ",
        "Create station from [s]ong or [a]rtist? ",
        "Station id: ",
        "Seek to: ",
    )

    def _handle_prompt(self, prompt: str) -> None:
        last = self._prompt_last_text
        if last is not None and prompt.startswith(last):
            if self._prompt_handled:
                self._prompt_last_text = prompt
                return
        else:
            self._prompt_handled = False
        self._prompt_last_text = prompt
        state = self._dispatch_prompt(prompt)
        if state == "handled":
            self._prompt_handled = True
        elif state == "unknown":
            # Unknown prompt: drop pending list lines so they don't leak.
            self._list_buffer = []

    def _dispatch_prompt(self, prompt: str) -> str:
        wizard = self.wizard
        if wizard is not None and wizard.step in (
            "searching",
            "loading",
            "choose_type",
            "choose_artist",
            "choose_song",
        ):
            if prompt.startswith("Is this an"):
                wizard.step = "choose_type"
                wizard.options = []
                self._list_buffer = []
                self.notify_wizard()
                return "handled"
            if prompt.startswith("Select artist:"):
                wizard.step = "choose_artist"
                wizard.options = parse_numbered_options(self._list_buffer)
                self._list_buffer = []
                self.notify_wizard()
                return "handled"
            if prompt.startswith("Select song:"):
                wizard.step = "choose_song"
                wizard.options = parse_numbered_options(self._list_buffer)
                self._list_buffer = []
                self.notify_wizard()
                return "handled"
        if prompt.startswith("Select station:"):
            options = parse_station_options(self._list_buffer)
            self._list_buffer = []
            if options:
                self._apply_station_options(options)
                self.notify_state()
            return "handled"
        if prompt.startswith("Toggle QuickMix"):
            self._list_buffer = []
            return "handled"
        if prompt.startswith("Email:") or prompt.startswith("Password:"):
            self.status = "needs_setup"
            self.log(
                "error",
                "pianobar asked for login credentials. Open Settings (3) "
                "and add your email and password.",
            )
            self.notify_state()
            return "handled"
        if prompt in ("", " ") or any(
            known.startswith(prompt) for known in self._KNOWN_PROMPTS
        ):
            # The prompt text is still arriving (or is a prompt we answer
            # directly through the FIFO without parsing output).
            return "pending"
        if any(prompt.startswith(known) for known in self._KNOWN_PROMPTS):
            return "handled"
        return "unknown"

    def _handle_line(self, kind: str, text: str) -> None:
        if kind == "info":
            cleaned = text.strip()
            if not cleaned:
                return
            if self._pending_explain is not None:
                if not cleaned.startswith("Receiving explanation"):
                    self._pending_explain.append(cleaned)
            if self.wizard is not None and "Nothing found" in cleaned:
                self.wizard.step = "error"
                self.wizard.message = "Nothing found for that search."
                self.notify_wizard()
            self.log("info", cleaned)
            self.on_event("info", {"text": cleaned})
        elif kind == "error":
            cleaned = text.strip()
            if not cleaned:
                return
            self.log("error", cleaned)
            if self.wizard is not None and self.wizard.step not in ("done", "error"):
                self.wizard.step = "error"
                self.wizard.message = cleaned
                self.notify_wizard()
            self.on_event("error", {"text": cleaned})
        elif kind == "list":
            self._list_buffer.append(text)
            if len(self._list_buffer) > 1000:
                del self._list_buffer[:500]
        elif kind == "question":
            # Completed question line (after input was echoed).  The still
            # unanswered prompt was already handled when it arrived.
            self._prompt_last_text = None
            self._prompt_handled = False
            body = text.strip()
            if body and not body.startswith("Seek to:"):
                self.log("cmd", body)
        elif kind == "playing":
            # songs and stations are logged when their events arrive
            pass
        elif kind == "raw":
            cleaned = text.strip()
            if self._pending_debug is not None and re.match(
                r"[A-Za-z]+:\t", text.lstrip()
            ):
                self._pending_debug.append(cleaned)
                if cleaned.startswith("trackToken:"):
                    # the last line
                    lines = "\n".join(self._pending_debug)
                    self._pending_debug = None
                    self.on_event("song_debug", {"text": lines})
            elif cleaned:
                self.log("raw", cleaned)

    # -- pianobar events --------------------------------------------------

    def _handle_event(self, event: str, payload_text: str) -> None:
        fields = parse_payload(payload_text)
        ok = fields.get("pRet", "1") in ("1", "")
        p_ret = fields.get("pRet", "")
        p_ret_str = fields.get("pRetStr", "")

        if event != "userlogin" and "stationCount" in fields:
            count = 0
            try:
                count = int(fields.get("stationCount", "0") or 0)
            except ValueError:
                count = 0
            if count > 0 or event in ("usergetstations", "stationdelete"):
                self._replace_stations(parse_station_names(fields))

        if not ok:
            message = f"{event} failed: {p_ret_str or 'error'} (code {p_ret})"
            if event == "userlogin":
                self.status = "error"
                self.log(
                    "error",
                    f"Login failed: {p_ret_str or 'error'} (code {p_ret}). "
                    "Check your credentials in Settings (3).",
                )
                self.on_event("login_failed", fields)
            else:
                self.log("error", message)
                if event in ("stationcreate", "stationaddmusic") and self.wizard is not None:
                    self._finish_wizard(False, p_ret_str or "Request failed")
                self.on_event("error", {"text": message})
            self.on_event(event, fields)
            self.notify_state()
            return

        if event == "userlogin":
            self.log("info", "Logged in to Pandora.")
            self.status = "loading"
        elif event == "usergetstations":
            names = [station.name for station in self.stations]
            self.log("info", f"Loaded {len(names)} station(s).")
            if not names:
                self.status = "no_stations"
                self.on_event("no_stations", fields)
            else:
                self._awaiting_initial = True
                self.status = "selecting_station"
                saved = self.app_state.get("last_station")
                saved_index = None
                if isinstance(saved, str):
                    for station in self.stations:
                        if station.name == saved:
                            saved_index = station.index
                            break
                if saved_index is not None:
                    self.log("info", f"Resuming station: {saved}")
                    self._send(f"{saved_index}\n")
                else:
                    self.on_event("need_station", fields)
        elif event == "stationfetchplaylist":
            song = parse_song(fields)
            queue = parse_queue(fields)
            self._awaiting_initial = False
            station_name = fields.get("stationName", "") or self.current_station or ""
            if station_name:
                self.current_station = station_name
                self._save_app_state()
            if song.has_metadata:
                self._set_song(song, queue)
            self.paused = False
            self.status = "playing"
            self.log("info", f"Station: {self.current_station or '?'}")
            self.on_event("station_ready", {"station": self.current_station or ""})
        elif event == "songstart":
            song = parse_song(fields)
            queue = parse_queue(fields)
            station_name = fields.get("stationName", "") or self.current_station or ""
            if station_name:
                self.current_station = station_name
                self._save_app_state()
            if song.has_metadata:
                self._set_song(song, queue)
                try:
                    self.elapsed = int(fields.get("songPlayed", "0") or 0)
                except ValueError:
                    self.elapsed = 0
                self._record_song_start()
                self.log("info", f"Now playing: {song.artist} - {song.title}")
            self.paused = False
            self.status = "playing"
            self.on_event("songstart", fields)
        elif event == "songfinish":
            if self.song is not None and self.duration > 0:
                self.elapsed = self.duration
            self.log("cmd", f"Finished: {self.song.label if self.song else ''}")
            self.on_event("songfinish", fields)
        elif event in ("songlove", "songban", "songshelf"):
            if self.song is not None and self._song_matches(fields):
                try:
                    rating = int(fields.get("rating", ""))
                except ValueError:
                    rating = {
                        "songlove": RATING_LOVE,
                        "songban": RATING_BAN,
                        "songshelf": RATING_TIRED,
                    }[event]
                if rating == RATING_NONE:
                    rating = {
                        "songlove": RATING_LOVE,
                        "songban": RATING_BAN,
                        "songshelf": RATING_TIRED,
                    }[event]
                self.song.rating = rating
                self._update_history_rating(rating)
            labels = {
                "songlove": "Loved",
                "songban": "Banned",
                "songshelf": "Shelved",
            }
            self.log("info", labels[event])
            self.on_event(event, fields)
        elif event == "stationcreate":
            if self.wizard is not None and self.wizard.kind == "create":
                self._finish_wizard(True, "Station created.")
            self.log("info", "Station created.")
            self.on_event(event, fields)
        elif event == "stationaddmusic":
            if self.wizard is not None and self.wizard.kind == "add":
                self._finish_wizard(True, "Music added to station.")
            self.log("info", "Music added to station.")
            self.on_event(event, fields)
        elif event == "stationrename":
            new_name = fields.get("stationName", "")
            if new_name:
                self.current_station = new_name
                self._save_app_state()
                self.log("info", f"Renamed station to: {new_name}")
            self.on_event(event, fields)
        elif event == "stationdelete":
            self.current_station = None
            self.song = None
            self.queue = []
            self.elapsed = 0
            self.duration = 0
            self.paused = False
            self._awaiting_initial = False
            if "last_station" in self.app_state:
                del self.app_state["last_station"]
            self._save_app_state()
            self.log("info", "Station deleted.")
            if self.stations:
                self.status = "selecting_station"
                self.on_event("need_station", fields)
            else:
                self.status = "no_stations"
                self.on_event("no_stations", fields)
            self.on_event(event, fields)
        elif event == "stationquickmixtoggle":
            self.log("info", "QuickMix updated.")
            self.on_event(event, fields)
        elif event == "songbookmark":
            self.log("info", "Bookmarked song.")
            self.on_event(event, fields)
        elif event == "artistbookmark":
            self.log("info", "Bookmarked artist.")
            self.on_event(event, fields)
        elif event == "songexplain":
            explanation = ""
            if self._pending_explain is not None:
                explanation = "\n".join(self._pending_explain).strip()
                self._pending_explain = None
            if not explanation:
                explanation = "No explanation provided."
            self.on_event("explain", {"text": explanation})
            self.on_event(event, fields)
        elif event == "stationaddshared":
            self.log("info", "Shared station added.")
            self.on_event(event, fields)
        else:
            self.on_event(event, fields)

        self.notify_state()

    def _song_matches(self, fields: dict[str, str]) -> bool:
        if self.song is None:
            return False
        title = fields.get("title", "")
        artist = fields.get("artist", "")
        if not title and not artist:
            return False
        return title == self.song.title and artist == self.song.artist

    # -- playback actions -------------------------------------------------

    def pause(self) -> None:
        if self.paused:
            return
        self._send("S")
        self.paused = True
        self.status = "paused"
        self.notify_state()

    def resume(self) -> None:
        if not self.paused:
            return
        self._send("P")
        self.paused = False
        self.status = "playing"
        self.notify_state()

    def next(self) -> None:
        self._send("n")

    def _seek(self, position: int) -> None:
        self._send(f"@{position}\n")

    def love(self) -> None:
        if self.song is None:
            self.log("warn", "No song playing.")
            return
        self._send("+")
        self.song.rating = RATING_LOVE
        self._update_history_rating(RATING_LOVE)
        self.notify_state()

    def ban(self) -> None:
        if self.song is None:
            self.log("warn", "No song playing.")
            return
        self._send("-")
        self.song.rating = RATING_BAN
        self._update_history_rating(RATING_BAN)
        self.notify_state()

    def tired(self) -> None:
        if self.song is None:
            self.log("warn", "No song playing.")
            return
        self._send("t")
        self.song.rating = RATING_TIRED
        self._update_history_rating(RATING_TIRED)
        self.notify_state()

    def bookmark(self, artist: bool) -> None:
        if self.song is None:
            self.log("warn", "No song playing.")
            return
        self._send("b" + ("a" if artist else "s"))

    def explain(self) -> None:
        if self.song is None:
            self.log("warn", "No song playing.")
            return
        self._pending_explain = []
        self._send("e")

    def song_debug(self) -> None:
        self._pending_debug = []
        self._send("$")

    def volume_up(self) -> None:
        self._send(")")
        self.volume += 1
        self._save_app_state()
        self.notify_state()

    def volume_down(self) -> None:
        self._send("(")
        self.volume -= 1
        self._save_app_state()
        self.notify_state()

    def volume_reset(self) -> None:
        self._send("^")
        self.volume = 0
        self._save_app_state()
        self.notify_state()

    # -- stations ---------------------------------------------------------

    def select_station(self, index: int) -> None:
        if not (0 <= index < len(self.stations)):
            self.log("error", "Invalid station selection.")
            return
        name = self.stations[index].name
        if self._awaiting_initial:
            self._send(f"{index}\n")
        else:
            self._send(f"s{index}\n")
            self.status = "buffering"
        self.log("info", f"Switching to station: {name}")
        self.notify_state()

    def rename_station(self, name: str) -> None:
        name = self._clean(name)
        if not name:
            self.log("error", "Station name cannot be empty.")
            return
        if not self.current_station:
            self.log("error", "No station selected.")
            return
        self._send(f"r{name}\n")

    def delete_station(self) -> None:
        if not self.current_station:
            self.log("error", "No station selected.")
            return
        self._send("dy")

    def quickmix_apply(self, toggles: list[int]) -> None:
        if self._awaiting_initial:
            return
        indices = [i for i in toggles if 0 <= i < len(self.stations)]
        payload = "x" + "".join(f"{i}\n" for i in indices) + "\n"
        self._send(payload)
        for i in indices:
            self.stations[i].use_quickmix = not self.stations[i].use_quickmix
        if indices:
            self.log("info", "Updating QuickMix stations.")
        self.notify_state()

    def create_from_current(self, artist: bool) -> None:
        if self.song is None:
            self.log("warn", "No song playing.")
            return
        self._send("v" + ("a" if artist else "s"))

    def add_shared_station(self, station_id: str) -> None:
        cleaned = "".join(ch for ch in station_id if ch.isdigit())
        if not cleaned:
            self.log("error", "Shared station id must be numeric.")
            return
        self._send(f"j{cleaned}\n")

    # -- search wizard ----------------------------------------------------

    def begin_search(self, kind: str, query: str) -> None:
        query = self._clean(query)
        if not query:
            return
        if kind == "add" and not self.current_station:
            self.log("error", "Select a station before adding music.")
            return
        self.wizard = WizardState(kind=kind, step="searching", query=query)
        self._list_buffer = []
        self.notify_wizard()
        key = "c" if kind == "create" else "a"
        self._send(f"{key}{query}\n")

    def wizard_choose_type(self, letter: str) -> None:
        if self.wizard is None or self.wizard.step != "choose_type":
            return
        if letter not in ("a", "t"):
            return
        self.wizard.step = "loading"
        self.notify_wizard()
        # Single-character prompt: BAR_RL_FULLRETURN returns without newline.
        self._send(letter)

    def wizard_choose_option(self, index: int) -> None:
        if self.wizard is None or self.wizard.step not in (
            "choose_artist",
            "choose_song",
        ):
            return
        self.wizard.step = "loading"
        self.notify_wizard()
        self._send(f"{index}\n")

    def wizard_cancel(self) -> None:
        wizard = self.wizard
        if wizard is None:
            return
        if wizard.step not in ("done", "error"):
            # Empty line backs out of whichever prompt is pending.
            self._send("\n")
        self.wizard = None
        self.notify_wizard()


# ---------------------------------------------------------------------------
# Demo backend
# ---------------------------------------------------------------------------

_DEMO_CATALOG: dict[str, list[tuple[str, str, str, int]]] = {
    "Today's Mix": [
        ("Neon Harbour", "Midnight Cassette", "Afterglow", 214),
        ("Paper Lanterns", "The Quiet Hours", "Small Rooms", 198),
        ("Golden Static", "Mira Vale", "Signals", 241),
        ("Slow Motion Summer", "Coastline Club", "Tidal", 226),
    ],
    "Acoustic Chill": [
        ("Worn Strings", "Elena Marsh", "Porchlight", 187),
        ("River Stone", "Northbound", "Open Water", 203),
        ("Harbour Lights", "Ivy & Oak", "Lanterns", 222),
        ("Morning Rain", "Tomas Reed", "Window Seat", 176),
    ],
    "Synthwave Drive": [
        ("Chrome Horizon", "Pulse Driver", "Night Grid", 231),
        ("Laser Bloom", "VHS Dreams", "Arcade Sky", 205),
        ("Coastline 84", "Retro Tangent", "Sunset Run", 248),
        ("After Midnight", "Neon Palms", "Mirage", 219),
    ],
    "Jazz & Coffee": [
        ("Blue Hour", "Theo Quartet", "Corner Table", 264),
        ("Two Sugars", "Mina Brooks", "Espresso", 192),
        ("Late Set", "Harbor Street Trio", "Live at Nine", 283),
        ("Velvet Rain", "Oscar Lane", "Umbrella", 238),
    ],
    "Indie Discoveries": [
        ("Glass Gardens", "Fern & Fable", "Greenhouse", 212),
        ("Postcards", "Small Town Radio", "Maps", 199),
        ("Static Hearts", "Juniper Row", "Analog", 225),
        ("Copper Wires", "The Attic Choir", "Attic", 207),
    ],
    "QuickMix": [],
}

_DEMO_ARTISTS = [
    ("Midnight Cassette", ["Neon Harbour", "Glass Gardens"]),
    ("Mira Vale", ["Golden Static", "Static Hearts"]),
    ("The Quiet Hours", ["Paper Lanterns"]),
    ("Elena Marsh", ["Worn Strings", "Morning Rain"]),
    ("Pulse Driver", ["Chrome Horizon", "Coastline 84"]),
]

_DEMO_SONGS = [
    ("Chrome Horizon", "Pulse Driver", "Night Grid"),
    ("Glass Gardens", "Fern & Fable", "Greenhouse"),
    ("Blue Hour", "Theo Quartet", "Corner Table"),
    ("River Stone", "Northbound", "Open Water"),
    ("Golden Static", "Mira Vale", "Signals"),
    ("Neon Harbour", "Midnight Cassette", "Afterglow"),
]


# Seconds of music a demo song "downloads" per second.
DEMO_DOWNLOAD_SPEED = 20
DEMO_FORMATS = (
    "AAC, 64 kbps, 44.1 kHz, stereo",
    "AAC, 64 kbps, 44.1 kHz, mono",
)


class DemoBackend(Backend):
    """In-process simulation so the UI can be explored without an account."""

    is_demo = True

    def __init__(self, paths: Paths) -> None:
        super().__init__(paths)
        self._tick_task: asyncio.Task | None = None
        self._stopping = False
        self._station_songs: dict[str, list[Song]] = {}
        self._station_cycle: dict[str, int] = {}
        self._songs_played = 0
        self._reset_catalog()

    def _reset_catalog(self) -> None:
        self._station_songs = {}
        for name, entries in _DEMO_CATALOG.items():
            self._station_songs[name] = [
                Song(
                    title=title,
                    artist=artist,
                    album=album,
                    duration=duration,
                )
                for title, artist, album, duration in entries
            ]
        self._station_cycle = {}

    async def start(self) -> None:
        self._stopping = False
        self._reset_catalog()
        self.can_seek = True
        self.status = "loading"
        self.log("info", "Demo mode: simulating pianobar (no Pandora connection).")
        stations: list[Station] = []
        for index, name in enumerate(_DEMO_CATALOG.keys()):
            stations.append(
                Station(
                    name=name,
                    index=index,
                    is_quickmix=(name == "QuickMix"),
                    use_quickmix=(name != "QuickMix"),
                )
            )
        self._replace_stations([station.name for station in stations])
        # preserve hand-set flags for QuickMix (the event data has no flags)
        for station in self.stations:
            if station.name == "QuickMix":
                station.is_quickmix = True
                station.use_quickmix = False
            else:
                station.use_quickmix = True
        saved = self.app_state.get("last_station")
        if isinstance(saved, str) and any(s.name == saved for s in self.stations):
            choice = saved
        else:
            choice = self.stations[0].name
        self._start_playback(choice, log_switch=True)
        self._tick_task = asyncio.create_task(self._tick_loop())
        self.notify_state()

    async def stop(self) -> None:
        self._stopping = True
        if self._tick_task is not None:
            self._tick_task.cancel()
            await asyncio.gather(self._tick_task, return_exceptions=True)
            self._tick_task = None
        self._save_app_state()
        self.status = "stopped"

    async def restart(self) -> None:
        await self.stop()
        await self.start()
        self.log("info", "Demo mode: simulated player restarted.")

    async def _tick_loop(self) -> None:
        try:
            while not self._stopping:
                await asyncio.sleep(1.0)
                if self._stopping:
                    break
                if self.song is None or self.paused or self.duration <= 0:
                    continue
                self.buffered = min(
                    self.duration, (self.buffered or 0) + DEMO_DOWNLOAD_SPEED
                )
                if self.buffering:
                    self.on_time()
                    continue
                self.elapsed += 1
                if self.elapsed >= self.duration:
                    self.next()
                else:
                    self.on_time()
        except asyncio.CancelledError:
            raise

    # -- demo helpers -----------------------------------------------------

    def _set_song(self, song: Song, queue: list[Song]) -> None:
        super()._set_song(song, queue)
        self.audio_format = DEMO_FORMATS[self._songs_played % len(DEMO_FORMATS)]
        self._songs_played += 1

    def _next_song_for(self, station: str) -> Song:
        if station == "QuickMix":
            playing = [
                s.name
                for s in self.stations
                if s.use_quickmix and not s.is_quickmix
            ] or ["Today's Mix"]
            # rotate through quickmix stations
            cycle = self._station_cycle.get("__qm__", 0)
            chosen = playing[cycle % len(playing)]
            self._station_cycle["__qm__"] = cycle + 1
            station = chosen
        songs = self._station_songs.get(station) or self._station_songs["Today's Mix"]
        cycle = self._station_cycle.get(station, 0)
        base = songs[cycle % len(songs)]
        self._station_cycle[station] = cycle + 1
        song = base.copy()
        song.song_station = station if self.current_station == "QuickMix" else ""
        return song

    def _start_playback(self, station: str, log_switch: bool) -> None:
        self.current_station = station
        self._save_app_state()
        songs = self._station_songs.get(station) or self._station_songs["Today's Mix"]
        if station == "QuickMix":
            queue = [self._next_song_for(station) for _ in range(4)]
        else:
            start = self._station_cycle.get(station, 0)
            self._station_cycle[station] = start + 1
            queue = [
                songs[(start + i) % len(songs)].copy()
                for i in range(4)
            ]
        current = queue.pop(0)
        self._set_song(current, queue)
        self.paused = False
        self.status = "playing"
        self._record_song_start()
        if log_switch:
            self.log("info", f"Station: {station}")
        self.log("info", f"Now playing: {current.artist} - {current.title}")

    def _seek(self, position: int) -> None:
        pass  # the tick loop continues from the new position

    def _finish_demo_rating(self, rating: int, label: str) -> None:
        if self.song is None:
            self.log("warn", "No song playing.")
            return
        self.song.rating = rating
        self._update_history_rating(rating)
        self.log("info", label)
        self.notify_state()

    # -- playback ---------------------------------------------------------

    def pause(self) -> None:
        if not self.paused:
            self.paused = True
            self.status = "paused"
            self.notify_state()

    def resume(self) -> None:
        if self.paused:
            self.paused = False
            self.status = "playing"
            self.notify_state()

    def next(self) -> None:
        if self.current_station is None:
            return
        if self.queue:
            song = self.queue.pop(0)
            self._set_song(song, self.queue)
            self._record_song_start()
            self.log("info", f"Now playing: {song.artist} - {song.title}")
        else:
            self._start_playback(self.current_station, log_switch=False)
        self.status = "playing" if not self.paused else "paused"
        self.notify_state()

    def love(self) -> None:
        self._finish_demo_rating(RATING_LOVE, "Loved")

    def ban(self) -> None:
        self._finish_demo_rating(RATING_BAN, "Banned")
        self.next()

    def tired(self) -> None:
        self._finish_demo_rating(RATING_TIRED, "Shelved")
        self.next()

    def bookmark(self, artist: bool) -> None:
        if self.song is None:
            self.log("warn", "No song playing.")
            return
        if artist:
            self.log("info", f"Bookmarked artist: {self.song.artist}")
        else:
            self.log("info", f"Bookmarked song: {self.song.title}")

    def explain(self) -> None:
        if self.song is None:
            self.log("warn", "No song playing.")
            return
        artist = self.song.artist or "This artist"
        station = self.current_station or "your station"
        text = (
            f"We're playing \"{self.song.title}\" by {artist} because it shares "
            f"musical traits with other music on {station} (demo explanation)."
        )
        self.on_event("explain", {"text": text})

    def volume_up(self) -> None:
        self.volume += 1
        self._save_app_state()
        self.log("info", f"Volume: {self.volume:+d} dB")
        self.notify_state()

    def volume_down(self) -> None:
        self.volume -= 1
        self._save_app_state()
        self.log("info", f"Volume: {self.volume:+d} dB")
        self.notify_state()

    def volume_reset(self) -> None:
        self.volume = 0
        self._save_app_state()
        self.log("info", "Volume: 0 dB")
        self.notify_state()

    # -- stations ---------------------------------------------------------

    def select_station(self, index: int) -> None:
        if not (0 <= index < len(self.stations)):
            return
        self._start_playback(self.stations[index].name, log_switch=True)
        self.notify_state()

    def rename_station(self, name: str) -> None:
        name = self._clean(name)
        if not name or not self.current_station:
            return
        old = self.current_station
        for station in self.stations:
            if station.name == old:
                station.name = name
                break
        if old in self._station_songs and old != "QuickMix":
            self._station_songs[name] = self._station_songs.pop(old)
        self.current_station = name
        self._save_app_state()
        self.log("info", f"Renamed station to: {name}")
        self.notify_state()

    def delete_station(self) -> None:
        if not self.current_station:
            return
        old = self.current_station
        self._station_songs.pop(old, None)
        self.stations = [s for s in self.stations if s.name != old]
        for idx, station in enumerate(self.stations):
            station.index = idx
        self.current_station = None
        self.song = None
        self.queue = []
        self.elapsed = 0
        self.duration = 0
        if "last_station" in self.app_state:
            del self.app_state["last_station"]
        self._save_app_state()
        self.log("info", f"Deleted station: {old}")
        if self.stations:
            self.status = "selecting_station"
            self.on_event("need_station", {})
        else:
            self.status = "no_stations"
            self.on_event("no_stations", {})
        self.notify_state()

    def quickmix_apply(self, toggles: list[int]) -> None:
        for index in toggles:
            if 0 <= index < len(self.stations):
                self.stations[index].use_quickmix = not self.stations[index].use_quickmix
        self.log("info", "QuickMix updated.")
        self.notify_state()

    def create_from_current(self, artist: bool) -> None:
        if self.song is None:
            return
        seed = self.song.artist if artist else self.song.title
        name = f"{seed} Radio"
        if any(s.name == name for s in self.stations):
            self.log("info", f"Station already exists: {name}")
            return
        self.stations.append(Station(name=name, index=len(self.stations)))
        self._station_songs[name] = [
            self.song.copy(),
            *[s.copy() for s in self.queue[:3]],
        ] or [self.song.copy()]
        self.log("info", f"Created station: {name}")
        self.notify_state()

    def add_shared_station(self, station_id: str) -> None:
        cleaned = "".join(ch for ch in station_id if ch.isdigit())
        if not cleaned:
            self.log("error", "Shared station id must be numeric.")
            return
        name = f"Shared station {cleaned}"
        if not any(s.name == name for s in self.stations):
            self.stations.append(Station(name=name, index=len(self.stations), is_shared=True))
            self._station_songs[name] = [s.copy() for s in self._station_songs["Today's Mix"]]
        self.log("info", f"Added shared station: {name}")
        self.notify_state()

    # -- search wizard ----------------------------------------------------

    def begin_search(self, kind: str, query: str) -> None:
        query = self._clean(query)
        if not query:
            return
        if kind == "add" and not self.current_station:
            self.log("error", "Select a station before adding music.")
            return
        self.wizard = WizardState(kind=kind, step="loading", query=query)
        self.notify_wizard()

        def matches() -> tuple[list[PromptOption], list[PromptOption]]:
            q = query.casefold()
            artists = [
                PromptOption(index=i, label=name)
                for i, (name, _songs) in enumerate(_DEMO_ARTISTS)
                if q in name.casefold()
            ]
            songs = [
                PromptOption(index=i, label=f"{artist} - {title}")
                for i, (title, artist, _album) in enumerate(_DEMO_SONGS)
                if q in title.casefold() or q in artist.casefold()
            ]
            if not artists and not songs:
                # Show everything so the demo stays explorable.
                artists = [
                    PromptOption(index=i, label=name)
                    for i, (name, _songs) in enumerate(_DEMO_ARTISTS)
                ]
                songs = [
                    PromptOption(index=i, label=f"{artist} - {title}")
                    for i, (title, artist, _album) in enumerate(_DEMO_SONGS)
                ]
            return artists, songs

        self._demo_matches = matches
        artists, songs = matches()
        if artists and songs:
            self.wizard.step = "choose_type"
        elif artists:
            self.wizard.step = "choose_artist"
            self.wizard.options = artists
        else:
            self.wizard.step = "choose_song"
            self.wizard.options = songs
        self.notify_wizard()

    def wizard_choose_type(self, letter: str) -> None:
        if self.wizard is None or self.wizard.step != "choose_type":
            return
        artists, songs = self._demo_matches()
        if letter == "a":
            self.wizard.step = "choose_artist"
            self.wizard.options = artists
        elif letter == "t":
            self.wizard.step = "choose_song"
            self.wizard.options = songs
        self.notify_wizard()

    def wizard_choose_option(self, index: int) -> None:
        if self.wizard is None or self.wizard.step not in (
            "choose_artist",
            "choose_song",
        ):
            return
        option = next((o for o in self.wizard.options if o.index == index), None)
        if option is None:
            return
        if self.wizard.kind == "create":
            name = f"{option.label} Radio"
            if not any(s.name == name for s in self.stations):
                self.stations.append(Station(name=name, index=len(self.stations)))
                base_songs = self._station_songs["Today's Mix"]
                self._station_songs[name] = [s.copy() for s in base_songs]
            self._finish_wizard(True, f"Station created: {name}")
        else:
            self._finish_wizard(True, f"Added to station: {option.label}")

    def wizard_cancel(self) -> None:
        if self.wizard is not None and self.wizard.step not in ("done", "error"):
            self.wizard.step = "error"
            self.wizard.message = "Cancelled."
            self.notify_wizard()
        self.wizard = None
        self.notify_wizard()


__all__ = [
    "Backend",
    "PianobarBackend",
    "DemoBackend",
    "SHIM_SOURCE",
]
