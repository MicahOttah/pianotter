"""Reading, editing and generating pianobar configuration files."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

from .models import ConfigValues
from .options import CONFIG_OPTIONS

# Keys that Pianotter overrides in the managed runtime config it launches
# pianobar with.  The user's own config file is never modified for these.
FIXED_MANAGED_KEYS = (
    "fifo",
    "event_command",
    "autostart_station",
    "format_msg_none",
    "format_msg_info",
    "format_msg_nowplaying",
    "format_msg_time",
    "format_msg_err",
    "format_msg_question",
    "format_msg_list",
    "format_time",
    "format_list_song",
    "format_nowplaying_song",
    "format_nowplaying_station",
)

# Default pianobar key bindings we pin in the managed config so that FIFO
# commands always mean the same thing regardless of the user's own bindings.
MANAGED_ACTIONS: dict[str, str] = {
    "act_help": "?",
    "act_songlove": "+",
    "act_songban": "-",
    "act_stationaddmusic": "a",
    "act_stationcreate": "c",
    "act_stationdelete": "d",
    "act_songexplain": "e",
    "act_stationaddbygenre": "g",
    "act_history": "h",
    "act_songinfo": "i",
    "act_addshared": "j",
    "act_songnext": "n",
    "act_songpausetoggle": "p",
    "act_songpausetoggle2": "disabled",
    "act_quit": "q",
    "act_stationrename": "r",
    "act_stationchange": "s",
    "act_songtired": "t",
    "act_upcoming": "u",
    "act_stationselectquickmix": "x",
    "act_debug": "$",
    "act_bookmark": "b",
    "act_voldown": "(",
    "act_volup": ")",
    "act_volreset": "^",
    "act_managestation": "=",
    "act_songplay": "P",
    "act_songpause": "S",
    "act_stationcreatefromsong": "v",
    "act_settings": "!",
    "act_songseekback": "<",
    "act_songseekforward": ">",
    "act_songseek": "@",
}

# Message markers parsed by the stdout reader and the format strings that
# go with them.
MANAGED_FORMATS: dict[str, str] = {
    "format_msg_none": "%s",
    "format_msg_info": "!I! %s",
    "format_msg_nowplaying": "!N! %s",
    "format_msg_time": "!T! %s",
    "format_msg_err": "!E! %s",
    "format_msg_question": "!Q! %s",
    "format_msg_list": "!L! %s",
    # %b (downloaded up to) and %f (audio format) only exist in the included
    # pianobar; other
    # versions print it literally.
    "format_time": "%e/%t/%b/%f",
    "format_list_song": "%i) %a - %t",
    # pianobar prints these two with format_msg_nowplaying
    "format_nowplaying_song": "%t - %a",
    "format_nowplaying_station": "%n",
}


class PianobarConfig:
    """Line-preserving editor for pianobar's ``key = value`` config."""

    def __init__(self, text: str = "") -> None:
        self.lines: list[str] = text.splitlines(keepends=True)

    @classmethod
    def load(cls, path: Path) -> "PianobarConfig":
        try:
            return cls(path.read_text(encoding="utf-8", errors="replace"))
        except (FileNotFoundError, IsADirectoryError, PermissionError):
            return cls("")

    def copy(self) -> "PianobarConfig":
        return PianobarConfig("".join(self.lines))

    def __str__(self) -> str:
        return "".join(self.lines)

    @staticmethod
    def parse_line(line: str) -> tuple[str, str] | None:
        """Parse a config line the way pianobar does.

        Returns ``(key, value)`` or ``None`` for comments/blank/invalid lines.
        """
        stripped = line.rstrip("\r\n")
        key_part = stripped
        leading = len(key_part) - len(key_part.lstrip())
        key_part = key_part[leading:]
        if not key_part or key_part.startswith("#"):
            return None
        if "=" not in key_part:
            return None
        key, value = key_part.split("=", 1)
        key = key.rstrip()
        if not key:
            return None
        # pianobar strips at most one leading space from the value
        if value.startswith(" "):
            value = value[1:]
        return key, value

    def key_of(self, line: str) -> str | None:
        parsed = self.parse_line(line)
        return parsed[0] if parsed else None

    def get(self, key: str, default: str = "") -> str:
        result = default
        for line in self.lines:
            parsed = self.parse_line(line)
            if parsed and parsed[0] == key:
                result = parsed[1]
        return result

    def get_optional(self, key: str) -> str | None:
        result: str | None = None
        for line in self.lines:
            parsed = self.parse_line(line)
            if parsed and parsed[0] == key:
                result = parsed[1]
        return result

    def has(self, key: str) -> bool:
        return self.get_optional(key) is not None

    def keys(self) -> list[str]:
        keys: list[str] = []
        for line in self.lines:
            parsed = self.parse_line(line)
            if parsed:
                keys.append(parsed[0])
        return keys

    def remove(self, key: str) -> None:
        self.lines = [
            line for line in self.lines if self.key_of(line) != key
        ]

    def set(self, key: str, value: str) -> None:
        self.remove(key)
        if self.lines and not self.lines[-1].endswith(("\n", "\r")):
            self.lines[-1] += "\n"
        self.lines.append(f"{key} = {value}\n")

    def set_or_remove(self, key: str, value: str | None) -> None:
        if value is None or value == "":
            self.remove(key)
        else:
            self.set(key, value)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
        text = str(self)
        if text and not text.endswith("\n"):
            text += "\n"
        tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.replace(tmp, path)
        finally:
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass

    # --- value helpers for the settings pane -----------------------------

    def values(self) -> ConfigValues:
        def _int(key: str, default: int) -> int:
            try:
                return int(self.get(key, str(default)).strip() or default)
            except ValueError:
                return default

        def _float(key: str, default: float) -> float:
            try:
                return float(self.get(key, str(default)).strip() or default)
            except ValueError:
                return default

        quality = self.get("audio_quality", "high").strip().lower()
        if quality not in ("low", "medium", "high"):
            quality = "high"
        sort = self.get("sort", "name_az").strip()
        if sort not in (
            "name_az",
            "name_za",
            "quickmix_01_name_az",
            "quickmix_01_name_za",
            "quickmix_10_name_az",
            "quickmix_10_name_za",
        ):
            sort = "name_az"
        password_cmd = self.get("password_command", "")
        password = self.get_optional("password")
        return ConfigValues(
            user=self.get("user", ""),
            password_set=bool(password),
            password_command=password_cmd,
            audio_quality=quality,
            proxy=self.get("proxy", ""),
            control_proxy=self.get("control_proxy", ""),
            sort=sort,
            volume=_int("volume", 0),
            history=_int("history", 5),
            autoselect=self.get("autoselect", "1").strip() != "0",
            gain_mul=_float("gain_mul", 1.0),
            options={option.key: self.get(option.key) for option in CONFIG_OPTIONS},
        )

    def credentials_present(self) -> bool:
        user = self.get("user", "").strip()
        password = self.get_optional("password")
        password_cmd = self.get_optional("password_command")
        return bool(user) and bool(password or password_cmd)


def generate_managed(
    user_config: PianobarConfig,
    fifo_path: str,
    event_command_path: str,
    volume: int | None = None,
) -> str:
    """Create pianobar's runtime config from the user's config plus overrides."""
    override_keys: set[str] = set(FIXED_MANAGED_KEYS) | set(MANAGED_ACTIONS)
    override_keys |= set(MANAGED_FORMATS)
    if volume is not None:
        override_keys.add("volume")

    lines: list[str] = []
    for line in user_config.lines:
        key = user_config.key_of(line)
        if key is not None and (key in override_keys or key.startswith("act_")):
            continue
        lines.append(line if line.endswith(("\n", "\r")) else line + "\n")

    lines.append("# --- managed by pianotter; overrides settings above ---\n")

    def add(key: str, value: str) -> None:
        lines.append(f"{key} = {value}\n")

    add("fifo", fifo_path)
    add("event_command", event_command_path)
    if volume is not None:
        add("volume", str(int(volume)))
    for key, value in MANAGED_FORMATS.items():
        add(key, value)
    for key, value in MANAGED_ACTIONS.items():
        add(key, value)
    return "".join(lines)


def update_config_from_values(
    config: PianobarConfig,
    values: ConfigValues,
    new_password: str | None = None,
    clear_password: bool = False,
) -> PianobarConfig:
    """Apply the settings form values to a copy of ``config``."""
    result = config.copy()
    result.set_or_remove("user", values.user.strip() or None)
    if clear_password:
        result.remove("password")
    if new_password:
        result.set("password", new_password)
    result.set_or_remove(
        "password_command", values.password_command.strip() or None
    )
    result.set("audio_quality", values.audio_quality)
    result.set_or_remove("proxy", values.proxy.strip() or None)
    result.set_or_remove("control_proxy", values.control_proxy.strip() or None)
    result.set("sort", values.sort)
    result.set("volume", str(int(values.volume)))
    result.set("history", str(max(0, int(values.history))))
    result.set("autoselect", "1" if values.autoselect else "0")
    result.set("gain_mul", str(values.gain_mul))
    for key, value in values.options.items():
        if value != result.get(key):
            result.set_or_remove(key, value)
    return result


def iter_lines_for_display(text: str) -> Iterable[str]:
    return text.splitlines()
