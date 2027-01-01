"""Plain data models shared by the backend and the UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

RATING_NONE = 0
RATING_LOVE = 1
RATING_BAN = 2
RATING_TIRED = 3

RATING_LABELS = {
    RATING_NONE: "",
    RATING_LOVE: "Loved",
    RATING_BAN: "Banned",
    RATING_TIRED: "Tired",
}


@dataclass
class Song:
    title: str = ""
    artist: str = ""
    album: str = ""
    cover_art: str = ""
    rating: int = RATING_NONE
    detail_url: str = ""
    pandora_id: str = ""
    duration: int = 0
    song_station: str = ""

    @property
    def label(self) -> str:
        artist = self.artist or "Unknown artist"
        title = self.title or "Unknown title"
        return f"{artist} - {title}"

    @property
    def has_metadata(self) -> bool:
        return bool(self.title or self.artist)

    def copy(self) -> "Song":
        return Song(
            title=self.title,
            artist=self.artist,
            album=self.album,
            cover_art=self.cover_art,
            rating=self.rating,
            detail_url=self.detail_url,
            pandora_id=self.pandora_id,
            duration=self.duration,
            song_station=self.song_station,
        )


@dataclass
class Station:
    name: str
    index: int = 0
    is_quickmix: bool = False
    use_quickmix: bool = False
    is_shared: bool = False

    @property
    def flags(self) -> str:
        return "".join(
            (
                "q" if self.use_quickmix else " ",
                "Q" if self.is_quickmix else " ",
                "S" if self.is_shared else " ",
            )
        )


@dataclass
class HistoryEntry:
    timestamp: str
    title: str
    artist: str
    album: str
    station: str
    rating: int = RATING_NONE
    duration: int = 0
    song_station: str = ""

    @classmethod
    def from_song(
        cls, song: Song, station: str, timestamp: str
    ) -> "HistoryEntry":
        return cls(
            timestamp=timestamp,
            title=song.title,
            artist=song.artist,
            album=song.album,
            station=station,
            rating=song.rating,
            duration=song.duration,
            song_station=song.song_station,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "title": self.title,
            "artist": self.artist,
            "album": self.album,
            "station": self.station,
            "rating": self.rating,
            "duration": self.duration,
            "song_station": self.song_station,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HistoryEntry":
        def _int(value: Any) -> int:
            try:
                return int(value)
            except (TypeError, ValueError):
                return 0

        return cls(
            timestamp=str(data.get("timestamp", "")),
            title=str(data.get("title", "")),
            artist=str(data.get("artist", "")),
            album=str(data.get("album", "")),
            station=str(data.get("station", "")),
            rating=_int(data.get("rating", 0)),
            duration=_int(data.get("duration", 0)),
            song_station=str(data.get("song_station", "")),
        )


@dataclass
class PromptOption:
    index: int
    label: str
    flags: str = ""

    @property
    def is_quickmix(self) -> bool:
        return len(self.flags) > 1 and self.flags[1] == "Q"

    @property
    def use_quickmix(self) -> bool:
        return len(self.flags) > 0 and self.flags[0] == "q"

    @property
    def is_shared(self) -> bool:
        return len(self.flags) > 2 and self.flags[2] == "S"


@dataclass
class WizardState:
    kind: str  # "create" or "add"
    step: str  # searching, loading, choose_type, choose_artist, choose_song, done, error
    query: str = ""
    options: list[PromptOption] = field(default_factory=list)
    message: str = ""


@dataclass
class ConfigValues:
    """Editable subset of pianobar's config plus presence flags."""

    user: str = ""
    password_set: bool = False
    password_command: str = ""
    audio_quality: str = "high"
    proxy: str = ""
    control_proxy: str = ""
    sort: str = "name_az"
    volume: int = 0
    history: int = 5
    autoselect: bool = True
    gain_mul: float = 1.0
    # values of options.CONFIG_OPTIONS by key, empty means pianobar's default
    options: dict[str, str] = field(default_factory=dict)
