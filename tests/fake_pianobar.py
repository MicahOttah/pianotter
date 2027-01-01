#!/usr/bin/env python3
"""A tiny pianobar stand-in for tests and UI development.

It speaks the same console protocol that Pianotter relies on: it reads its
managed config from $XDG_CONFIG_HOME/pianobar/config, listens on the
configured FIFO, prints output using the pinned !I!/!Q!/!L!/!T! markers, and
runs event_command with key=value payloads on stdin.  No network is used.
"""

from __future__ import annotations

import os
import select
import subprocess
import sys
import time
from pathlib import Path

CONFIG_DIR = Path(os.environ["XDG_CONFIG_HOME"]) / "pianobar"
CONFIG_PATH = CONFIG_DIR / "config"
STATE_PATH = CONFIG_DIR / "state"


def parse_config(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return result
    for line in lines:
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if value.startswith(" "):
            value = value[1:]
        result[key] = value.rstrip("\r\n")
    return result


cfg = parse_config(CONFIG_PATH)
FIFO = cfg.get("fifo", str(CONFIG_DIR / "ctl"))
EVENT_CMD = cfg.get("event_command")

STATION_FLAGS = {
    "Today's Mix": (" ", " ", " "),
    "Acoustic Chill": ("q", " ", " "),
    "Synthwave Drive": (" ", " ", "S"),
    "QuickMix": ("q", "Q", " "),
}

SONGS = [
    ("Neon Harbour", "Midnight Cassette", "Afterglow", 214),
    ("Paper Lanterns", "The Quiet Hours", "Small Rooms", 198),
    ("Golden Static", "Mira Vale", "Signals", 241),
    ("Slow Motion Summer", "Coastline Club", "Tidal", 226),
]


class Fake:
    def __init__(self) -> None:
        self.stations: list[str] = list(STATION_FLAGS.keys())
        self.current_station: str | None = None
        self.song_index = 0
        self.rating = 0
        self.volume = int(cfg.get("volume", "0") or 0)
        self.paused = False
        self.elapsed = 0
        # behave like a pianobar with/without seek support
        self.can_seek = "FAKE_PIANOBAR_SEEK" in os.environ
        self.history: list[tuple[str, str, int]] = []
        self.fifo_fd = -1
        self.buf = bytearray()
        self.next_tick = time.monotonic() + 0.25
        self.quit = False

    # -- output helpers ---------------------------------------------------

    def out(self, text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()

    def info(self, text: str) -> None:
        self.out(f"\x1b[2K!I! {text}")

    def playing(self, text: str) -> None:
        # used for songs and stations, which also have formats of their own
        message = cfg["format_msg_nowplaying"].replace("%s", text)
        self.out(f"\x1b[2K{message}\n")

    def error(self, text: str) -> None:
        self.out(f"\x1b[2K!E! {text}")

    def question(self, text: str) -> None:
        self.out(f"\x1b[2K!Q! {text}")

    def list_line(self, text: str) -> None:
        self.out(f"\x1b[2K!L! {text}\n")

    def clear(self) -> None:
        self.out("\x1b[2K")

    # -- events -----------------------------------------------------------

    def payload(self, event: str, **extra: str) -> str:
        fields: dict[str, str] = {
            "stationName": self.current_station or extra.pop("stationName", ""),
            "songStationName": "",
            "pRet": "1",
            "pRetStr": "OK",
            "wRet": "0",
            "wRetStr": "No error",
            "songPlayed": str(self.elapsed),
        }
        if self.current_station is not None or "song" in extra:
            title, artist, album, duration = SONGS[self.song_index % len(SONGS)]
            fields.update(
                {
                    "artist": artist,
                    "title": title,
                    "album": album,
                    "coverArt": "",
                    "rating": str(self.rating),
                    "detailUrl": "https://example.invalid/song",
                    "pandoraId": f"TR:{200000 + self.song_index % len(SONGS)}",
                    "songDuration": str(duration),
                }
            )
            for offset in range(1, 4):
                index = (self.song_index + offset) % len(SONGS)
                nt, na, nalb, nd = SONGS[index]
                suffix = f"Next{offset - 1}"
                fields.update(
                    {
                        f"artist{suffix}": na,
                        f"title{suffix}": nt,
                        f"album{suffix}": nalb,
                        f"coverArt{suffix}": "",
                        f"rating{suffix}": "0",
                        f"detailUrl{suffix}": "https://example.invalid/song",
                        f"pandoraId{suffix}": f"TR:{200000 + index}",
                        f"songDuration{suffix}": str(nd),
                    }
                )
        fields.update(extra)
        fields["stationCount"] = str(len(self.stations))
        for index, name in enumerate(self.stations):
            fields[f"station{index}"] = name
        return "".join(f"{key}={value}\n" for key, value in fields.items())

    def emit(self, event: str, **extra: str) -> None:
        if not EVENT_CMD:
            return
        text = self.payload(event, **extra)
        try:
            subprocess.run(
                [EVENT_CMD, event],
                input=text.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass

    # -- input helpers ----------------------------------------------------

    def read_char(self, timeout: float | None = None) -> str | None:
        while True:
            if self.buf:
                char = chr(self.buf.pop(0))
                if char == "\x04":
                    return "\n"
                return char
            ready, _, _ = select.select(
                [self.fifo_fd], [], [], 0.1 if timeout is None else timeout
            )
            if ready:
                try:
                    data = os.read(self.fifo_fd, 4096)
                except OSError:
                    data = b""
                self.buf.extend(data)
            else:
                if timeout is not None:
                    return None

    def read_line(self, echo: bool = True) -> str:
        chars: list[str] = []
        while True:
            char = self.read_char()
            assert char is not None
            if char in ("\n", "\r"):
                break
            chars.append(char)
        line = "".join(chars)
        if echo:
            self.out(line + "\n")
        return line

    def read_one(self, mask: str | None = None) -> str:
        while True:
            char = self.read_char()
            assert char is not None
            if char in ("\n", "\r"):
                if mask is None:
                    self.out("\n")
                    return ""
                self.out("\n")
                return ""
            if mask is not None and char not in mask:
                continue
            self.out(char + "\n")
            return char

    # -- output pieces ----------------------------------------------------

    def print_station_list(self) -> None:
        for index, name in enumerate(self.stations):
            flags = STATION_FLAGS.get(name, (" ", " ", " "))
            self.list_line(f"{index:2d}) {flags[0]}{flags[1]}{flags[2]} {name}")

    def print_song_list(self, songs: list[tuple[str, str]]) -> None:
        for index, (title, artist) in enumerate(songs):
            self.list_line(f"{index:2d}) {artist} - {title}")

    def start_song(self, event: bool = True) -> None:
        self.elapsed = 0
        self.paused = False
        if self.current_station is not None:
            title, artist, _album, _duration = SONGS[self.song_index % len(SONGS)]
            text = cfg["format_nowplaying_song"].replace("%t", title)
            self.playing(text.replace("%a", artist))
            if event:
                self.emit("songstart")

    def switch_station(self, station: str) -> None:
        self.current_station = station
        self.playing(cfg["format_nowplaying_station"].replace("%n", station))
        self.emit("stationfetchplaylist")
        self.start_song()

    # -- command handling -------------------------------------------------

    def handle_select_station(self) -> None:
        self.print_station_list()
        self.question("Select station: ")
        choice = self.read_line()
        if choice.strip().isdigit():
            index = int(choice.strip())
            if 0 <= index < len(self.stations):
                self.switch_station(self.stations[index])
                return
        # No valid selection: ask again.
        self.handle_select_station()

    def search_flow(self) -> bool:
        """Run pianobar's search prompts; return True when a seed was chosen."""
        self.question("Is this an [a]rtist or [t]rack name? ")
        kind = self.read_one(mask="at")
        if kind not in ("a", "t"):
            return False
        if kind == "a":
            artists = [("Fake Artist", "Fake Artist"), ("Other Artist", "Other Artist")]
            for index, (name, _artist) in enumerate(artists):
                self.list_line(f"{index:2d}) {name}")
            self.question("Select artist: ")
            choice = self.read_line()
            return choice.strip().isdigit() and 0 <= int(choice.strip()) < len(artists)
        songs = [("Fake Song", "Fake Artist"), ("Other Song", "Other Artist")]
        self.print_song_list(songs)
        self.question("Select song: ")
        choice = self.read_line()
        return choice.strip().isdigit() and 0 <= int(choice.strip()) < len(songs)

    def make_station(self, name: str) -> None:
        if name not in self.stations:
            self.stations.append(name)
            STATION_FLAGS[name] = (" ", " ", " ")

    def handle_create(self, event: str) -> None:
        kind = "create" if event == "stationcreate" else "add"
        prompt = (
            "Create station from artist or title: "
            if kind == "create"
            else "Add artist or title to station: "
        )
        self.question(prompt)
        query = self.read_line().strip()
        self.info("Searching... ")
        if query.casefold() == "none":
            self.clear()
            self.info("Nothing found...\n")
            return
        if query.casefold().startswith("artistonly"):
            self.clear()
            self.list_line(" 0) Only Artist")
            self.list_line(" 1) Second Artist")
            self.question("Select artist: ")
            choice = self.read_line()
            if not choice.strip().isdigit():
                return
            self.make_station("Only Artist Radio")
            self.emit(event)
            return
        if query.casefold().startswith("songonly"):
            self.clear()
            self.print_song_list([("Only Song", "Only Artist")])
            self.question("Select song: ")
            choice = self.read_line()
            if not choice.strip().isdigit():
                return
            self.make_station("Only Song Radio")
            self.emit(event)
            return
        self.clear()
        if not self.search_flow():
            return
        label = query.title() if query else "New"
        self.make_station(f"{label} Radio")
        self.emit(event)

    def handle_command(self, char: str) -> None:
        if char == "p":
            self.paused = not self.paused
        elif char == "S":
            self.paused = True
        elif char == "P":
            self.paused = False
        elif char == "n":
            if self.current_station is not None:
                if self.current_station == "QuickMix" or self.history:
                    pass
                self.emit("songfinish")
                self.song_index += 1
                self.start_song()
        elif char in ("+", "-", "t"):
            if self.current_station is None:
                return
            event, rating = {
                "+": ("songlove", 1),
                "-": ("songban", 2),
                "t": ("songshelf", 3),
            }[char]
            self.rating = rating
            title, artist, _album, _dur = SONGS[self.song_index % len(SONGS)]
            self.history.insert(0, (title, artist, rating))
            self.emit(event)
            if char in ("-", "t"):
                self.emit("songfinish")
                self.song_index += 1
                self.start_song()
        elif char == "b":
            self.question("Bookmark [s]ong or [a]rtist? ")
            choice = self.read_one(mask="sa")
            if choice == "s":
                self.emit("songbookmark")
            elif choice == "a":
                self.emit("artistbookmark")
        elif char == "$" and cfg.get("act_debug") == "$":
            self.out(f"\x1b[2Kalbum:\t[Fake]\naudioUrl:\thttp://example.com/{"0123456789" * 200}\ntrackToken:\tend\n")
        elif char == "e":
            self.info("Receiving explanation... ")
            self.clear()
            self.info("Because you liked similar tracks (fake explanation).\n")
            self.emit("songexplain")
        elif char == "c":
            self.handle_create("stationcreate")
        elif char == "a":
            if self.current_station:
                self.handle_create("stationaddmusic")
        elif char == "r":
            if self.current_station:
                self.question("New name: ")
                name = self.read_line().strip()
                if name:
                    old = self.current_station
                    index = self.stations.index(old)
                    self.stations[index] = name
                    STATION_FLAGS[name] = STATION_FLAGS.pop(old, (" ", " ", " "))
                    self.current_station = name
                    self.emit("stationrename")
        elif char == "d":
            if self.current_station:
                self.question(f'Really delete "{self.current_station}"? [yN] ')
                answer = self.read_one(mask="yYnN")
                if answer in ("y", "Y"):
                    old = self.current_station
                    self.stations.remove(old)
                    self.current_station = None
                    self.emit("stationdelete")
        elif char == "x":
            if self.current_station is None or STATION_FLAGS.get(
                self.current_station, (" ", " ", " ")
            )[1] != "Q":
                self.error("Please select a QuickMix station first.\n")
                return
            while True:
                self.print_station_list()
                self.question("Toggle QuickMix for station: ")
                choice = self.read_line()
                if not choice.strip().isdigit():
                    break
                index = int(choice.strip())
                if 0 <= index < len(self.stations):
                    name = self.stations[index]
                    flags = list(STATION_FLAGS.get(name, (" ", " ", " ")))
                    flags[0] = " " if flags[0] == "q" else "q"
                    STATION_FLAGS[name] = tuple(flags)
            self.info("Setting QuickMix stations... ")
            self.clear()
            self.emit("stationquickmixtoggle")
        elif char == "s":
            self.handle_select_station()
        elif char == "v":
            if self.current_station:
                self.question("Create station from [s]ong or [a]rtist? ")
                choice = self.read_one(mask="sa")
                if choice in ("s", "a"):
                    name = "Song Seed Radio" if choice == "s" else "Artist Seed Radio"
                    self.make_station(name)
                    self.emit("stationcreate")
        elif char == "j":
            self.question("Station id: ")
            digits = self.read_line().strip()
            if digits.isdigit():
                self.make_station(f"Shared {digits}")
                self.emit("stationaddshared")
        elif char == "@" and self.can_seek:
            self.question("Seek to: ")
            self.elapsed = int(self.read_line())
        elif char == ")":
            self.volume += 1
        elif char == "(":
            self.volume -= 1
        elif char == "^":
            self.volume = 0
        elif char == "q":
            self.quit = True

    # -- main loop --------------------------------------------------------

    def run(self) -> int:
        self.fifo_fd = os.open(FIFO, os.O_RDWR | os.O_NONBLOCK)
        try:
            self.out("Welcome to pianobar (fake)!\n")
            self.info("Login... ")
            self.clear()
            self.emit("userlogin")
            self.info("Get stations... ")
            self.clear()
            self.emit("usergetstations")
            self.handle_select_station()

            while not self.quit:
                timeout = max(0.0, self.next_tick - time.monotonic())
                ready, _, _ = select.select([self.fifo_fd], [], [], timeout)
                if ready:
                    try:
                        data = os.read(self.fifo_fd, 4096)
                    except OSError:
                        data = b""
                    self.buf.extend(data)
                    while self.buf:
                        char = chr(self.buf.pop(0))
                        if char in ("\n", "\r"):
                            continue
                        self.handle_command(char)
                        if self.quit:
                            break
                now = time.monotonic()
                if now >= self.next_tick:
                    self.next_tick = now + 0.25
                    if (
                        self.current_station is not None
                        and not self.paused
                        and self.elapsed < SONGS[self.song_index % len(SONGS)][3]
                    ):
                        self.elapsed += 1
                        minutes, seconds = divmod(self.elapsed, 60)
                        total = SONGS[self.song_index % len(SONGS)][3]
                        tmin, tsec = divmod(total, 60)
                        buffered = (
                            "00:50/AAC, 64 kbps, 44.1 kHz, mono"
                            if self.can_seek
                            else "%b/%f"
                        )
                        self.out(
                            f"\x1b[2K!T! {minutes:02d}:{seconds:02d}/{tmin:02d}:{tsec:02d}/{buffered}\r"
                        )
        finally:
            try:
                os.close(self.fifo_fd)
            except OSError:
                pass
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            with open(STATE_PATH, "w", encoding="utf-8") as handle:
                handle.write(f"volume = {self.volume}\n")
                if self.current_station:
                    station_id = "12345"
                    handle.write(f"autostart_station = {station_id}\n")
        return 0


if __name__ == "__main__":
    sys.exit(Fake().run())
