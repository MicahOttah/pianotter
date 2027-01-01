"""Lyrics lookup through Pandora's own lyrics service.

The Pandora web player requests full lyrics from
``/api/v4/catalog/getFullLyricsV2`` and displays them with the credit
"Lyrics Licensed & Provided by LyricFind".  The endpoint works with an
anonymous Pandora listener token; optionally the saved pianobar account
credentials can be used to sign in instead.

The track's ``pandoraId`` (``TR:...``) comes from pianobar's event payload.
If an older pianobar does not provide it, the title and artist are searched
through Pandora's search endpoint as a fallback.
"""

from __future__ import annotations

import http.cookiejar
import json
import re
import subprocess
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from . import APP_NAME, __version__
from .models import Song
from .pconfig import PianobarConfig

HOME_URL = "https://www.pandora.com/"
API_URL = "https://www.pandora.com/api/"
USER_AGENT = f"{APP_NAME}/{__version__}"
ANON_LOGIN_ENDPOINT = "v1/auth/anonymousLogin"
ACCOUNT_LOGIN_ENDPOINT = "v1/auth/login"
SEARCH_ENDPOINT = "v1/search/fullSearch"
LYRICS_ENDPOINT = "v4/catalog/getFullLyricsV2"
LYRICS_CREDIT = "Lyrics Licensed & Provided by LyricFind"
AUTH_ANONYMOUS = "anonymous"
AUTH_ACCOUNT = "account"


@dataclass(frozen=True)
class LyricsResult:
    """Outcome of one lyrics lookup."""

    status: str = "none"  # "ok", "none" or "error"
    text: str = ""
    credits: str = ""
    track_id: str = ""
    auth: str = ""
    error: str = ""


def saved_credentials(config_path: Path) -> tuple[str, str] | None:
    """Read email and password from pianobar's config for account login.

    Supports both ``password`` and ``password_command``.  The values are
    only returned to the caller and are never logged.
    """
    try:
        config = PianobarConfig.load(config_path)
    except Exception:
        return None
    user = config.get("user", "").strip()
    if not user:
        return None
    password = config.get_optional("password")
    if password:
        return user, password
    command = config.get_optional("password_command")
    if not command:
        return None
    try:
        proc = subprocess.run(
            ["/bin/sh", "-c", command],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    except Exception:
        return None
    if proc.returncode != 0:
        return None
    secret = proc.stdout.decode("utf-8", "replace").rstrip("\r\n")
    if not secret:
        return None
    return user, secret


class LyricsError(Exception):
    """Internal failure with a message that is safe to show."""


def _clean_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return text.strip()


def lyrics_from_payload(payload: object, track_id: str = "") -> LyricsResult:
    """Turn a ``getFullLyricsV2`` response into a :class:`LyricsResult`."""
    if not isinstance(payload, dict):
        return LyricsResult("none", track_id=track_id)
    text = _clean_text(payload.get("lyricText"))
    if not text:
        return LyricsResult("none", track_id=track_id)
    credits = _clean_text(payload.get("credits"))
    return LyricsResult(
        "ok", text=text, credits=credits, track_id=track_id
    )


def _normalise_match(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def select_track_id(
    payload: object, title: str, artist: str
) -> str | None:
    """Pick the best matching track id from a fullSearch response."""
    if not isinstance(payload, dict):
        return None
    items = payload.get("items")
    if not isinstance(items, list):
        return None
    want_title = _normalise_match(title)
    want_artist = _normalise_match(artist)
    if not want_title:
        return None
    best_id: str | None = None
    best_score = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        if str(item.get("type", "")).casefold() != "track":
            continue
        track_id = str(item.get("pandoraId", "")).strip()
        if not track_id.startswith("TR:"):
            continue
        cand_title = _normalise_match(
            str(item.get("songTitle") or item.get("name") or "")
        )
        cand_artist = _normalise_match(str(item.get("artistName") or ""))
        if not cand_title:
            continue
        score = 0
        if cand_title == want_title and cand_artist == want_artist:
            score = 100
        elif (
            want_artist
            and cand_artist == want_artist
            and (
                cand_title.startswith(want_title + " ")
                or want_title.startswith(cand_title + " ")
            )
        ):
            score = 60
        elif (
            want_artist
            and cand_title == want_title
            and (
                cand_artist.startswith(want_artist + " ")
                or want_artist.startswith(cand_artist + " ")
            )
        ):
            score = 50
        if score > best_score:
            best_score = score
            best_id = track_id
    return best_id


class PandoraLyricsClient:
    """Fetch lyrics from Pandora with an anonymous or account session."""

    def __init__(
        self,
        timeout: float = 8.0,
        credentials: Callable[[], tuple[str, str] | None] | None = None,
    ) -> None:
        self.timeout = timeout
        self._credentials = credentials
        self._lock = threading.Lock()
        self._cookie_jar: http.cookiejar.CookieJar | None = None
        self._opener: urllib.request.OpenerDirector | None = None
        self._csrf: str | None = None
        self._token: str | None = None
        self._token_mode: str | None = None

    # -- session handling -------------------------------------------------

    def _reset_session(self) -> None:
        self._cookie_jar = None
        self._opener = None
        self._csrf = None
        self._token = None
        self._token_mode = None

    def _connect(self) -> None:
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar)
        )
        opener.addheaders = [
            ("User-Agent", USER_AGENT),
            ("Accept", "application/json, text/html;q=0.8, */*;q=0.5"),
        ]
        request = urllib.request.Request(HOME_URL, method="GET")
        with opener.open(request, timeout=self.timeout) as response:
            response.read(1024)
        csrf = next((c.value for c in jar if c.name == "csrftoken"), "")
        if not csrf:
            raise LyricsError("The lyrics service did not start a session.")
        self._cookie_jar = jar
        self._opener = opener
        self._csrf = csrf

    def _post_json(
        self, endpoint: str, payload: dict, with_auth: bool = True
    ) -> tuple[int, object]:
        if self._opener is None or self._csrf is None:
            raise LyricsError("The lyrics service is not connected.")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-CsrfToken": self._csrf,
            "Cookie": f"csrftoken={self._csrf}",
        }
        if with_auth and self._token:
            headers["X-AuthToken"] = self._token
        request = urllib.request.Request(
            API_URL + endpoint,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers=headers,
        )
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                status = int(getattr(response, "status", 200))
                raw = response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            try:
                raw = exc.read().decode("utf-8", "replace")
            except Exception:
                raw = ""
        try:
            data = json.loads(raw) if raw.strip() else None
        except ValueError:
            data = None
        return status, data

    def _store_token(self, data: object, status: int, mode: str) -> None:
        token = data.get("authToken") if isinstance(data, dict) else None
        if status != 200 or not isinstance(token, str) or not token:
            raise LyricsError("The lyrics service refused the session.")
        # Kept in memory only, never logged or displayed.
        self._token = token
        self._token_mode = mode

    def _anonymous_login(self) -> None:
        status, data = self._post_json(
            ANON_LOGIN_ENDPOINT, {}, with_auth=False
        )
        self._store_token(data, status, AUTH_ANONYMOUS)

    def _account_login(self, username: str, password: str) -> None:
        status, data = self._post_json(
            ACCOUNT_LOGIN_ENDPOINT,
            {
                "username": username,
                "password": password,
                "existingAuthToken": None,
                "keepLoggedIn": True,
            },
            with_auth=False,
        )
        self._store_token(data, status, AUTH_ACCOUNT)

    def _ensure_session(self, use_account: bool) -> None:
        mode = AUTH_ACCOUNT if use_account else AUTH_ANONYMOUS
        if self._opener is None or self._csrf is None:
            self._connect()
        if self._token is not None and self._token_mode == mode:
            return
        self._token = None
        self._token_mode = None
        if mode == AUTH_ACCOUNT and self._credentials is not None:
            creds = None
            try:
                creds = self._credentials()
            except Exception:
                creds = None
            if creds:
                try:
                    self._account_login(*creds)
                    return
                except LyricsError:
                    # Fall back to an anonymous session below.
                    self._token = None
                    self._token_mode = None
        self._anonymous_login()

    def _post_authed(
        self, endpoint: str, payload: dict, use_account: bool
    ) -> tuple[int, object]:
        status, data = self._post_json(endpoint, payload)
        if status in (401, 403) or (status == 200 and data is None):
            self._reset_session()
            self._ensure_session(use_account)
            status, data = self._post_json(endpoint, payload)
        return status, data

    # -- lookups ----------------------------------------------------------

    def _search_track_id(
        self, title: str, artist: str, use_account: bool
    ) -> str | None:
        query = " ".join(part for part in (artist, title) if part).strip()
        if not query:
            return None
        status, data = self._post_authed(
            SEARCH_ENDPOINT,
            {"query": query, "types": ["TR"], "count": 10},
            use_account,
        )
        if status != 200:
            return None
        return select_track_id(data, title, artist)

    def fetch(
        self,
        song: Song,
        return_explicit: bool = True,
        use_saved_credentials: bool = False,
    ) -> LyricsResult:
        """Look up the lyrics for ``song``. Never raises."""
        track_id = (song.pandora_id or "").strip()
        title = (song.title or "").strip()
        artist = (song.artist or "").strip()
        has_id = track_id.startswith("TR:")
        if not has_id and not (title and artist):
            return LyricsResult("none")
        with self._lock:
            try:
                self._ensure_session(use_saved_credentials)
                if not has_id:
                    track_id = (
                        self._search_track_id(
                            title, artist, use_saved_credentials
                        )
                        or ""
                    )
                    if not track_id:
                        return LyricsResult("none")
                status, data = self._post_authed(
                    LYRICS_ENDPOINT,
                    {
                        "trackPandoraId": track_id,
                        "returnExplicit": bool(return_explicit),
                    },
                    use_saved_credentials,
                )
                if status != 200:
                    return LyricsResult(
                        "error",
                        track_id=track_id,
                        auth=self._token_mode or "",
                        error="The lyrics service returned an error.",
                    )
                if data is None:
                    return LyricsResult(
                        "error",
                        track_id=track_id,
                        auth=self._token_mode or "",
                        error="The lyrics service rejected the request.",
                    )
                result = lyrics_from_payload(data, track_id)
                return replace(result, auth=self._token_mode or "")
            except Exception:
                return LyricsResult(
                    "error",
                    track_id=track_id,
                    auth=self._token_mode or "",
                    error="Could not load lyrics.",
                )


# ---------------------------------------------------------------------------
# Demo mode lyrics
# ---------------------------------------------------------------------------

_DEMO_LYRICS: dict[str, tuple[str, str]] = {
    "Neon Harbour": (
        "Lights across the water, a city waking slow\n"
        "Every window humming with a radio\n"
        "We were only passing, we were only passing through\n"
        "Neon harbour, neon harbour, calling out to you\n"
        "\n"
        "Midnight on the boardwalk, footsteps in the rain\n"
        "Every little signal running through my brain\n"
        "Hold the line, hold the light\n"
        "Keep the dial turned towards the night\n"
        "\n"
        "Neon harbour, neon harbour, calling out to you\n"
        "Every colour bleeding through the blue\n"
        "Neon harbour, neon harbour, calling out to you\n"
        "We were only passing through\n"
        "\n"
        "Morning comes in whispers, the lanterns fade away\n"
        "Still I hear the static of another day\n"
        "Neon harbour, neon harbour, calling out to you\n"
        "Keep the light on, keep the light on",
        "Songwriters: Pianotter demo",
    ),
    "Worn Strings": (
        "Old guitar against the wall\n"
        "Six worn strings and a porch light glow\n"
        "Every song I ever knew\n"
        "Started somewhere here with you",
        "Songwriters: Pianotter demo",
    ),
    "Chrome Horizon": (
        "Chrome horizon, digital sky\n"
        "Tail lights trailing as the years go by\n"
        "Press the pedal, chase the glow\n"
        "Night grid highway, radio",
        "Songwriters: Pianotter demo",
    ),
    "Blue Hour": (
        "Coffee cooling on the corner table\n"
        "Blue hour settling over town\n"
        "Brush and snare in no big hurry\n"
        "Let the quiet sax come down",
        "Songwriters: Pianotter demo",
    ),
}


class DemoLyricsClient:
    """Offline lyrics for the fictional songs used by ``--demo``."""

    def fetch(
        self,
        song: Song,
        return_explicit: bool = True,
        use_saved_credentials: bool = False,
    ) -> LyricsResult:
        entry = _DEMO_LYRICS.get(song.title)
        if entry is None:
            return LyricsResult("none", track_id=song.pandora_id)
        text, credits = entry
        return LyricsResult(
            "ok",
            text=text,
            credits=credits,
            track_id=song.pandora_id,
        )
