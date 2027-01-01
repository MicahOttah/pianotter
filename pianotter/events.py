"""Parsing of the key=value payload pianobar sends to event_command."""

from __future__ import annotations

from .models import Song


def _get_song_field(fields: dict[str, str], key: str, suffix: str) -> str:
    return fields.get(f"{key}{suffix}", "")


def _to_int(value: str, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def parse_payload(text: str) -> dict[str, str]:
    """Turn pianobar's event payload into a dict.

    Lines are ``key=value``; values may contain ``=`` and only the first
    one splits.  Lines without ``=`` are kept with an empty value.
    """
    fields: dict[str, str] = {}
    for line in text.splitlines():
        if not line:
            continue
        if "=" in line:
            key, value = line.split("=", 1)
            fields[key] = value
        else:
            fields[line] = ""
    return fields


def parse_song(fields: dict[str, str], suffix: str = "") -> Song:
    """Parse one song from the payload.

    ``suffix`` is used for playlist entries: pianobar sends the current song
    with bare keys and queued songs as ``artistNext0``, ``titleNext0``, ...
    """
    duration = _to_int(_get_song_field(fields, "songDuration", suffix), 0)
    if not duration and suffix:
        # Queued songs carry their duration in songDuration too, but older
        # pianobar versions pass length there as well; keep the fallback.
        duration = _to_int(fields.get(f"length{suffix}", ""), 0)
    return Song(
        title=_get_song_field(fields, "title", suffix),
        artist=_get_song_field(fields, "artist", suffix),
        album=_get_song_field(fields, "album", suffix),
        cover_art=_get_song_field(fields, "coverArt", suffix),
        rating=_to_int(_get_song_field(fields, "rating", suffix), 0),
        detail_url=_get_song_field(fields, "detailUrl", suffix),
        pandora_id=_get_song_field(fields, "pandoraId", suffix),
        duration=duration,
        song_station=fields.get("songStationName", ""),
    )


def parse_queue(fields: dict[str, str]) -> list[Song]:
    """Parse Next0, Next1, ... songs from the payload."""
    queue: list[Song] = []
    index = 0
    while True:
        suffix = f"Next{index}"
        if not any(
            f"{key}{suffix}" in fields
            for key in (
                "title", "artist", "album", "coverArt", "detailUrl",
                "pandoraId",
            )
        ):
            break
        song = parse_song(fields, suffix)
        if song.has_metadata:
            queue.append(song)
        index += 1
    return queue


def parse_station_names(fields: dict[str, str]) -> list[str]:
    """Parse the sorted station name list from the payload."""
    count = _to_int(fields.get("stationCount", "0"), 0)
    if count < 0:
        count = 0
    names: list[str] = []
    for index in range(count):
        name = fields.get(f"station{index}", "")
        if name != "":
            names.append(name)
    return names
