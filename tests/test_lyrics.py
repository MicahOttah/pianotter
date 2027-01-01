import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))

from pianotter.lyrics import (
    ACCOUNT_LOGIN_ENDPOINT,
    ANON_LOGIN_ENDPOINT,
    LYRICS_ENDPOINT,
    SEARCH_ENDPOINT,
    AUTH_ACCOUNT,
    AUTH_ANONYMOUS,
    LyricsResult,
    PandoraLyricsClient,
    lyrics_from_payload,
    saved_credentials,
    select_track_id,
)
from pianotter.models import Song


class LyricsParsingTests(unittest.TestCase):
    def test_lyrics_from_payload(self):
        result = lyrics_from_payload(
            {
                "trackPandoraId": "TR:1",
                "lyricText": "Line one\r\nLine two  \r\n\r\nLast\r\n",
                "credits": "Songwriters: Someone",
            },
            "TR:1",
        )
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.text, "Line one\nLine two\n\nLast")
        self.assertEqual(result.credits, "Songwriters: Someone")
        self.assertEqual(result.track_id, "TR:1")

    def test_lyrics_from_payload_empty_and_invalid(self):
        self.assertEqual(lyrics_from_payload(None).status, "none")
        self.assertEqual(lyrics_from_payload({}).status, "none")
        self.assertEqual(
            lyrics_from_payload({"lyricText": "   \n"}).status, "none"
        )
        self.assertEqual(
            lyrics_from_payload({"lyricText": "Hi", "credits": None}).credits,
            "",
        )

    def test_select_track_id(self):
        payload = {
            "items": [
                {"type": "artist", "pandoraId": "AR:1", "name": "Queen"},
                {
                    "type": "track",
                    "pandoraId": "TR:1",
                    "name": "Bohemian Rhapsody",
                    "artistName": "Queen",
                },
                {
                    "type": "track",
                    "pandoraId": "TR:2",
                    "name": "Bohemian Rhapsody (Remaster)",
                    "artistName": "Queen",
                },
            ]
        }
        self.assertEqual(
            select_track_id(payload, "Bohemian Rhapsody", "Queen"), "TR:1"
        )
        self.assertEqual(
            select_track_id(payload, "Bohemian Rhapsody (Remaster)", "Queen"),
            "TR:2",
        )
        self.assertIsNone(select_track_id(payload, "Other", "Queen"))
        self.assertIsNone(select_track_id(payload, "Bohemian Rhapsody", "Other"))
        self.assertIsNone(select_track_id(None, "x", "y"))
        # Remaster suffix matches even when the search title is shorter.
        remaster = {
            "items": [
                {
                    "type": "track",
                    "pandoraId": "TR:9",
                    "name": "Here Comes The Sun (2019 Mix)",
                    "artistName": "The Beatles",
                }
            ]
        }
        self.assertEqual(
            select_track_id(remaster, "Here Comes The Sun", "The Beatles"),
            "TR:9",
        )


class SavedCredentialsTests(unittest.TestCase):
    def test_password_and_password_command(self):
        (ROOT / ".tmp").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / ".tmp") as tmp:
            path = Path(tmp) / "config"
            path.write_text("user = me@example.com\npassword = secret\n")
            self.assertEqual(
                saved_credentials(path), ("me@example.com", "secret")
            )
            path.write_text(
                "user = me@example.com\npassword_command = printf 'from-cmd\\n'\n"
            )
            self.assertEqual(
                saved_credentials(path), ("me@example.com", "from-cmd")
            )
            path.write_text("user = me@example.com\n")
            self.assertIsNone(saved_credentials(path))
            path.write_text("password = secret\n")
            self.assertIsNone(saved_credentials(path))
            path.write_text(
                "user = me@example.com\npassword_command = false\n"
            )
            self.assertIsNone(saved_credentials(path))
            self.assertIsNone(saved_credentials(Path(tmp) / "missing"))


class FakeApiLyricsClient(PandoraLyricsClient):
    """Uses the real session logic with an in-memory API."""

    def __init__(self, *, creds=None, account_ok=True, lyrics=None, search=None):
        super().__init__(credentials=lambda: creds)
        self.account_ok = account_ok
        self.lyrics = lyrics
        self.search = search
        self.calls = []
        self.logins = []
        self.lyrics_calls = 0

    def _connect(self):
        self._csrf = "test-csrf"
        self._opener = object()

    def _post_json(self, endpoint, payload, with_auth=True):
        self.calls.append((endpoint, payload, with_auth, self._token))
        if endpoint == ANON_LOGIN_ENDPOINT:
            self.logins.append(("anon", None, None))
            return 200, {"authToken": "anon-token"}
        if endpoint == ACCOUNT_LOGIN_ENDPOINT:
            self.logins.append(
                ("account", payload.get("username"), payload.get("password"))
            )
            if self.account_ok:
                return 200, {"authToken": "account-token"}
            return 400, {
                "errorString": "AUTH_INVALID_USERNAME_PASSWORD",
                "message": "Invalid username and/or password",
            }
        if endpoint == SEARCH_ENDPOINT:
            return 200, self.search if self.search is not None else {"items": []}
        if endpoint == LYRICS_ENDPOINT:
            self.lyrics_calls += 1
            if callable(self.lyrics):
                return self.lyrics(self.lyrics_calls)
            if self.lyrics is not None:
                return self.lyrics
            return 200, {
                "trackPandoraId": payload["trackPandoraId"],
                "lyricText": "Hello\nWorld",
                "credits": "Songwriters: Test",
            }
        return 404, None


class PandoraLyricsClientTests(unittest.TestCase):
    def test_anonymous_lookup_by_id(self):
        client = FakeApiLyricsClient()
        result = client.fetch(
            Song(title="T", artist="A", pandora_id="TR:123")
        )
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.text, "Hello\nWorld")
        self.assertEqual(result.auth, AUTH_ANONYMOUS)
        self.assertEqual(client.logins, [("anon", None, None)])
        lyrics_payload = [
            call for call in client.calls if call[0] == LYRICS_ENDPOINT
        ][0]
        self.assertEqual(
            lyrics_payload[1],
            {"trackPandoraId": "TR:123", "returnExplicit": True},
        )
        self.assertEqual(lyrics_payload[3], "anon-token")

    def test_account_login_when_toggle_enabled(self):
        client = FakeApiLyricsClient(creds=("me@example.com", "secret"))
        result = client.fetch(
            Song(title="T", artist="A", pandora_id="TR:123"),
            use_saved_credentials=True,
        )
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.auth, AUTH_ACCOUNT)
        self.assertEqual(
            client.logins, [("account", "me@example.com", "secret")]
        )
        lyrics_payload = [
            call for call in client.calls if call[0] == LYRICS_ENDPOINT
        ][0]
        self.assertEqual(lyrics_payload[3], "account-token")
        # No credential or token ever appears in the result.
        self.assertNotIn("secret", repr(result))
        self.assertNotIn("account-token", repr(result))

    def test_account_login_failure_falls_back_to_anonymous(self):
        client = FakeApiLyricsClient(
            creds=("me@example.com", "wrong"), account_ok=False
        )
        result = client.fetch(
            Song(title="T", artist="A", pandora_id="TR:123"),
            use_saved_credentials=True,
        )
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.auth, AUTH_ANONYMOUS)
        self.assertEqual(client.logins[0][0], "account")
        self.assertEqual(client.logins[1][0], "anon")
        lyrics_payload = [
            call for call in client.calls if call[0] == LYRICS_ENDPOINT
        ][0]
        self.assertEqual(lyrics_payload[3], "anon-token")

    def test_missing_credentials_uses_anonymous(self):
        client = FakeApiLyricsClient(creds=None)
        result = client.fetch(
            Song(title="T", artist="A", pandora_id="TR:123"),
            use_saved_credentials=True,
        )
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.auth, AUTH_ANONYMOUS)
        self.assertEqual(client.logins, [("anon", None, None)])

    def test_switching_auth_mode_relogs_in(self):
        client = FakeApiLyricsClient(creds=("u", "p"))
        song = Song(title="T", artist="A", pandora_id="TR:1")
        first = client.fetch(song)
        second = client.fetch(song, use_saved_credentials=True)
        third = client.fetch(song)
        self.assertEqual(first.auth, AUTH_ANONYMOUS)
        self.assertEqual(second.auth, AUTH_ACCOUNT)
        self.assertEqual(third.auth, AUTH_ANONYMOUS)
        self.assertEqual([entry[0] for entry in client.logins], ["anon", "account", "anon"])

    def test_token_expiry_retries_once(self):
        calls = {"n": 0}

        def lyrics(_count):
            calls["n"] += 1
            if calls["n"] == 1:
                return 200, None
            return 200, {"lyricText": "Again", "credits": ""}

        client = FakeApiLyricsClient(lyrics=lyrics)
        result = client.fetch(Song(title="T", artist="A", pandora_id="TR:1"))
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.text, "Again")
        self.assertEqual(len(client.logins), 2)
        self.assertEqual(client.lyrics_calls, 2)

    def test_no_lyrics_and_errors(self):
        client = FakeApiLyricsClient(lyrics=(200, {}))
        result = client.fetch(Song(title="T", artist="A", pandora_id="TR:1"))
        self.assertEqual(result.status, "none")
        self.assertEqual(client.lyrics_calls, 1)

        client = FakeApiLyricsClient(lyrics=(500, {}))
        result = client.fetch(Song(title="T", artist="A", pandora_id="TR:1"))
        self.assertEqual(result.status, "error")
        self.assertNotIn("token", result.error)

        def boom(_count):
            raise RuntimeError("network down")

        client = FakeApiLyricsClient(lyrics=boom)
        result = client.fetch(Song(title="T", artist="A", pandora_id="TR:1"))
        self.assertEqual(result.status, "error")
        self.assertEqual(result.error, "Could not load lyrics.")

    def test_search_fallback_for_missing_pandora_id(self):
        search = {
            "items": [
                {
                    "type": "track",
                    "pandoraId": "TR:55",
                    "name": "My Song",
                    "artistName": "My Artist",
                }
            ]
        }
        client = FakeApiLyricsClient(search=search)
        result = client.fetch(Song(title="My Song", artist="My Artist"))
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.track_id, "TR:55")
        search_call = [
            call for call in client.calls if call[0] == SEARCH_ENDPOINT
        ][0]
        self.assertEqual(search_call[1]["query"], "My Artist My Song")
        lyrics_call = [
            call for call in client.calls if call[0] == LYRICS_ENDPOINT
        ][0]
        self.assertEqual(lyrics_call[1]["trackPandoraId"], "TR:55")

    def test_search_no_match_returns_none(self):
        client = FakeApiLyricsClient(search={"items": []})
        result = client.fetch(Song(title="Song", artist="Artist"))
        self.assertEqual(result.status, "none")
        self.assertEqual(client.lyrics_calls, 0)

    def test_missing_metadata_returns_none(self):
        client = FakeApiLyricsClient()
        self.assertEqual(client.fetch(Song()).status, "none")
        self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
