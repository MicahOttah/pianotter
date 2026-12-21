import asyncio
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))

from pianotter.backend import PianobarBackend
from pianotter.models import RATING_BAN, RATING_LOVE, RATING_TIRED
from pianotter.paths import Paths
from pianotter.pconfig import PianobarConfig
from pianotter.storage import load_state, save_state

FAKE = str(ROOT / "tests" / "fake_pianobar.py")


async def wait_until(condition, timeout=4.0):
    loops = int(timeout / 0.03)
    for _ in range(loops):
        if condition():
            return True
        await asyncio.sleep(0.03)
    return False


class FakeBackendTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        base = ROOT / ".tmp"
        base.mkdir(exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="backend-", dir=base))
        # runs after the backend has stopped and saved its state
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.paths = Paths(
            xdg_config=self.tmp / "config",
            state_dir=self.tmp / "state",
            cache_dir=self.tmp / "cache",
            runtime_dir=self.tmp / "run",
        )

    def write_config(self, text):
        self.paths.pianobar_config.parent.mkdir(parents=True, exist_ok=True)
        self.paths.pianobar_config.write_text(text)

    def make_backend(self):
        backend = PianobarBackend(self.paths, pianobar_cmd=FAKE)
        backend.events = []
        backend.on_event = lambda name, fields: backend.events.append(
            (name, dict(fields))
        )
        backend.logs_seen = []
        backend.on_log = lambda level, text: backend.logs_seen.append(
            (level, text)
        )
        return backend

    def event_names(self, backend):
        return [name for name, _fields in backend.events]

    async def test_missing_credentials_needs_setup(self):
        backend = self.make_backend()
        await backend.start()
        self.assertEqual(backend.status, "needs_setup")
        self.assertIsNone(backend.proc)
        self.assertFalse(backend.fifo_path.exists())
        self.assertTrue(
            any("No Pandora credentials" in text for _lvl, text in backend.logs_seen)
        )
        await backend.stop()

    async def test_credentials_via_password_command(self):
        self.write_config("user = u@example.com\npassword_command = printf secret\n")
        backend = self.make_backend()
        await backend.start()
        self.addAsyncCleanup(backend.stop)
        self.assertTrue(
            await wait_until(lambda: backend.status == "selecting_station")
        )

    async def test_user_event_command(self):
        hook = self.tmp / "hook"
        log = self.tmp / "hook.log"
        hook.write_text(
            f'#!/bin/sh\necho "!E! not for the parser"\n'
            f'{{ echo "event=$1"; cat; }} >> "{log}"\n'
        )
        hook.chmod(0o755)
        self.write_config(
            f"user = test@example.com\npassword = secret\nevent_command = {hook}\n"
        )
        backend = self.make_backend()
        await backend.start()
        self.addAsyncCleanup(backend.stop)
        self.assertTrue(
            await wait_until(lambda: backend.status == "selecting_station")
        )
        self.assertTrue(
            await wait_until(
                lambda: log.exists() and "event=usergetstations" in log.read_text()
            )
        )
        self.assertIn("station0=", log.read_text())
        self.assertFalse([t for _, t in backend.logs_seen if "not for the" in t])

    async def test_full_interaction(self):
        self.write_config(
            "user = test@example.com\npassword = secret\n"
            "fifo = /wrong/fifo\nevent_command = /wrong/hook\n"
            "autostart_station = 999\nact_songlove = L\n"
        )
        backend = self.make_backend()
        await backend.start()
        self.addAsyncCleanup(backend.stop)

        self.assertTrue(
            await wait_until(lambda: backend.status == "selecting_station")
        )
        self.assertEqual(
            [s.name for s in backend.stations],
            ["Today's Mix", "Acoustic Chill", "Synthwave Drive", "QuickMix"],
        )
        self.assertTrue(
            await wait_until(
                lambda: any(s.is_quickmix for s in backend.stations)
            )
        )
        flags = {s.name: (s.is_quickmix, s.use_quickmix, s.is_shared) for s in backend.stations}
        self.assertEqual(flags["QuickMix"], (True, True, False))
        self.assertEqual(flags["Acoustic Chill"][1], True)
        self.assertEqual(flags["Synthwave Drive"][2], True)

        # Generated managed config lives in the private XDG dir.
        managed_path = backend.xdg_dir / "pianobar" / "config"
        self.assertTrue(managed_path.exists())
        self.assertEqual(managed_path.stat().st_mode & 0o777, 0o600)
        managed = PianobarConfig.load(managed_path)
        self.assertEqual(managed.get("fifo"), str(backend.fifo_path))
        self.assertEqual(managed.get("event_command"), str(backend.eventcmd_path))
        self.assertFalse(managed.has("autostart_station"))
        self.assertEqual(managed.get("act_songlove"), "+")
        self.assertEqual(managed.get("user"), "test@example.com")

        # Choose a station.
        backend.select_station(0)
        self.assertTrue(
            await wait_until(
                lambda: backend.status == "playing"
                and backend.song is not None
                and "songstart" in self.event_names(backend)
                and len(backend.history) == 1
            )
        )
        self.assertEqual(backend.current_station, "Today's Mix")
        self.assertEqual(backend.song.title, "Neon Harbour")
        self.assertEqual(backend.song.artist, "Midnight Cassette")
        self.assertEqual(backend.duration, 214)
        self.assertEqual(
            [s.title for s in backend.queue],
            ["Paper Lanterns", "Golden Static", "Slow Motion Summer"],
        )
        self.assertEqual(len(backend.history), 1)
        self.assertEqual(backend.history[0].title, "Neon Harbour")
        self.assertEqual(backend.history[0].station, "Today's Mix")

        # Time updates from stdout parser advance elapsed time.
        self.assertTrue(
            await wait_until(lambda: backend.elapsed > 0, timeout=3)
        )

        # Love updates rating and history.
        backend.love()
        self.assertEqual(backend.song.rating, RATING_LOVE)
        self.assertTrue(
            await wait_until(
                lambda: backend.history[0].rating == RATING_LOVE
                and "songlove" in self.event_names(backend)
            )
        )

        # Bookmark song and artist (single-character prompt protocol).
        backend.bookmark(False)
        self.assertTrue(
            await wait_until(
                lambda: "songbookmark" in self.event_names(backend)
            )
        )
        backend.bookmark(True)
        self.assertTrue(
            await wait_until(
                lambda: "artistbookmark" in self.event_names(backend)
            )
        )

        # Explain collects the info lines before the event.
        backend.explain()
        self.assertTrue(
            await wait_until(lambda: "explain" in self.event_names(backend))
        )
        explain_fields = [
            f for name, f in backend.events if name == "explain"
        ][-1]
        self.assertIn("fake explanation", explain_fields["text"])
        self.assertNotIn("Receiving explanation", explain_fields["text"])

        # Pause and resume.
        backend.toggle_pause()
        self.assertTrue(backend.paused)
        self.assertEqual(backend.status, "paused")
        backend.toggle_pause()
        self.assertFalse(backend.paused)
        self.assertEqual(backend.status, "playing")

        # Volume controls update state and app state.
        backend.volume_up()
        backend.volume_up()
        backend.volume_down()
        self.assertEqual(backend.volume, 1)
        backend.volume_reset()
        self.assertEqual(backend.volume, 0)

        # Next song.
        previous = backend.song.title
        backend.next()
        self.assertTrue(
            await wait_until(lambda: backend.song.title != previous)
        )
        self.assertEqual(backend.song.title, "Paper Lanterns")
        self.assertEqual(len(backend.history), 2)

        # Skip via ban (rating is recorded, song advances).
        backend.ban()
        self.assertTrue(
            await wait_until(lambda: backend.song.title == "Golden Static")
        )
        # history[0] is the new song; the banned entry is history[1]
        self.assertEqual(backend.history[1].rating, RATING_BAN)

        # Tired / shelf.
        backend.tired()
        self.assertTrue(
            await wait_until(lambda: backend.song.title == "Slow Motion Summer")
        )
        self.assertEqual(backend.history[1].rating, RATING_TIRED)

        # Create station wizard: artist branch.
        backend.begin_search("create", "hello")
        self.assertTrue(
            await wait_until(
                lambda: backend.wizard is not None
                and backend.wizard.step == "choose_type"
            )
        )
        self.assertEqual(backend.wizard.query, "hello")
        backend.wizard_choose_type("a")
        self.assertTrue(
            await wait_until(
                lambda: backend.wizard is not None
                and backend.wizard.step == "choose_artist"
            )
        )
        self.assertEqual(
            [o.label for o in backend.wizard.options],
            ["Fake Artist", "Other Artist"],
        )
        backend.wizard_choose_option(1)
        self.assertTrue(
            await wait_until(
                lambda: backend.wizard is not None
                and backend.wizard.step == "done"
            )
        )
        self.assertIn("Hello Radio", [s.name for s in backend.stations])
        backend.clear_wizard()
        self.assertIsNone(backend.wizard)

        # Create station wizard: song branch.
        backend.begin_search("create", "another")
        await wait_until(
            lambda: backend.wizard is not None
            and backend.wizard.step == "choose_type"
        )
        backend.wizard_choose_type("t")
        self.assertTrue(
            await wait_until(
                lambda: backend.wizard is not None
                and backend.wizard.step == "choose_song"
            )
        )
        self.assertEqual(
            [o.label for o in backend.wizard.options],
            ["Fake Artist - Fake Song", "Other Artist - Other Song"],
        )
        backend.wizard_choose_option(0)
        self.assertTrue(
            await wait_until(
                lambda: backend.wizard is not None
                and backend.wizard.step == "done"
            )
        )
        self.assertIn("Another Radio", [s.name for s in backend.stations])
        backend.clear_wizard()

        # Nothing found path.
        backend.begin_search("create", "none")
        self.assertTrue(
            await wait_until(
                lambda: backend.wizard is not None
                and backend.wizard.step == "error"
            )
        )
        self.assertIn("Nothing found", backend.wizard.message)
        backend.wizard_cancel()
        self.assertIsNone(backend.wizard)

        # Artist-only direct prompt (no type question).
        backend.begin_search("create", "artistonly")
        self.assertTrue(
            await wait_until(
                lambda: backend.wizard is not None
                and backend.wizard.step == "choose_artist"
            )
        )
        self.assertEqual(
            [o.label for o in backend.wizard.options],
            ["Only Artist", "Second Artist"],
        )
        backend.wizard_choose_option(0)
        await wait_until(
            lambda: backend.wizard is not None
            and backend.wizard.step == "done"
        )
        self.assertIn("Only Artist Radio", [s.name for s in backend.stations])
        backend.clear_wizard()

        # Song-only direct prompt.
        backend.begin_search("create", "songonly")
        self.assertTrue(
            await wait_until(
                lambda: backend.wizard is not None
                and backend.wizard.step == "choose_song"
            )
        )
        self.assertEqual(
            [o.label for o in backend.wizard.options],
            ["Only Artist - Only Song"],
        )
        backend.wizard_choose_option(0)
        await wait_until(
            lambda: backend.wizard is not None
            and backend.wizard.step == "done"
        )
        backend.clear_wizard()

        # Add music to current station.
        backend.begin_search("add", "hello")
        self.assertTrue(
            await wait_until(
                lambda: backend.wizard is not None
                and backend.wizard.step == "choose_type"
            )
        )
        backend.wizard_choose_type("a")
        await wait_until(
            lambda: backend.wizard is not None
            and backend.wizard.step == "choose_artist"
        )
        backend.wizard_choose_option(0)
        self.assertTrue(
            await wait_until(
                lambda: backend.wizard is not None
                and backend.wizard.step == "done"
            )
        )
        self.assertIn("stationaddmusic", self.event_names(backend))
        backend.clear_wizard()

        # Switch to the newly created station.
        index = [s.name for s in backend.stations].index("Another Radio")
        backend.select_station(index)
        self.assertTrue(
            await wait_until(
                lambda: backend.current_station == "Another Radio"
                and backend.status == "playing"
            )
        )

        # Rename current station.
        backend.rename_station("Renamed Radio")
        self.assertTrue(
            await wait_until(
                lambda: backend.current_station == "Renamed Radio"
            )
        )
        self.assertIn("Renamed Radio", [s.name for s in backend.stations])

        # Create station from current song, and shared station by id.
        backend.create_from_current(True)
        self.assertTrue(
            await wait_until(
                lambda: "Artist Seed Radio" in [s.name for s in backend.stations]
            )
        )
        backend.add_shared_station("sh123456")
        self.assertTrue(
            await wait_until(
                lambda: "Shared 123456" in [s.name for s in backend.stations]
            )
        )
        backend.add_shared_station("abc")
        self.assertTrue(
            any("numeric" in text for _lvl, text in backend.logs_seen)
        )

        # QuickMix station: apply toggles.
        qm_index = [s.name for s in backend.stations].index("QuickMix")
        backend.select_station(qm_index)
        self.assertTrue(
            await wait_until(lambda: backend.current_station == "QuickMix")
        )
        before = {s.name: s.use_quickmix for s in backend.stations}
        backend.quickmix_apply([0, 1])
        self.assertTrue(
            await wait_until(
                lambda: "stationquickmixtoggle" in self.event_names(backend)
            )
        )
        after = {s.name: s.use_quickmix for s in backend.stations}
        self.assertNotEqual(before, after)

        # Delete current station -> need_station and cleared current state.
        backend.delete_station()
        self.assertTrue(
            await wait_until(lambda: backend.current_station is None)
        )
        self.assertNotIn("QuickMix", [s.name for s in backend.stations])
        self.assertIn("need_station", self.event_names(backend))
        self.assertEqual(backend.status, "selecting_station")

        # Select a station directly after deletion uses the 's' command path.
        backend.select_station(0)
        self.assertTrue(
            await wait_until(
                lambda: backend.current_station is not None
                and backend.status == "playing"
            )
        )

        # Persisted state file records the current station and volume.
        self.assertTrue(await wait_until(self.paths.app_state_file.exists))
        state = load_state(self.paths.app_state_file)
        self.assertEqual(state.get("last_station"), backend.current_station)

        # Stop cleanly.
        await backend.stop()
        self.assertEqual(backend.status, "stopped")
        self.assertIsNone(backend.proc)
        self.assertFalse(backend.fifo_path.exists())
        self.assertTrue(self.paths.history_file.exists())

    async def test_resume_last_station_automatically(self):
        self.write_config("user = u@example.com\npassword = p\n")
        save_state(
            self.paths.app_state_file,
            {"last_station": "Acoustic Chill", "volume": -2},
        )
        backend = self.make_backend()
        await backend.start()
        self.addAsyncCleanup(backend.stop)
        self.assertTrue(
            await wait_until(
                lambda: backend.status == "playing"
                and backend.current_station == "Acoustic Chill",
                timeout=4,
            )
        )
        self.assertNotIn("need_station", self.event_names(backend))
        self.assertEqual(backend.song.title, "Neon Harbour")
        self.assertEqual(backend.volume, -2)
        self.assertEqual(backend.stations[1].name, "Acoustic Chill")

    async def start_playing(self):
        self.write_config("user = u@example.com\npassword = p\n")
        save_state(self.paths.app_state_file, {"last_station": "Acoustic Chill"})
        backend = self.make_backend()
        await backend.start()
        self.addAsyncCleanup(backend.stop)
        self.assertTrue(await wait_until(lambda: backend.elapsed >= 1))
        return backend

    async def test_seek(self):
        with mock.patch.dict(os.environ, {"FAKE_PIANOBAR_SEEK": "1"}):
            backend = await self.start_playing()
        self.assertTrue(backend.can_seek)
        self.assertEqual(backend.buffered, 50)
        self.assertEqual(backend.audio_format, "AAC, 64 kbps, 44.1 kHz, mono")
        self.assertFalse(backend.buffering)
        backend.seek(100)
        self.assertEqual(backend.elapsed, 100)
        self.assertTrue(backend.buffering)
        self.assertTrue(await wait_until(lambda: backend.elapsed >= 101))
        backend.seek(-5)
        self.assertEqual(backend.elapsed, 0)
        self.assertTrue(await wait_until(lambda: 1 <= backend.elapsed < 50))
        self.assertFalse(any("Seek to" in text for _, text in backend.logs_seen))

    async def test_song_and_station_are_logged_once(self):
        backend = await self.start_playing()
        self.assertTrue(
            await wait_until(
                lambda: any("Now playing" in text for _, text in backend.logs_seen)
            )
        )
        logs = [text for _, text in backend.logs_seen]
        self.assertFalse([text for text in logs if "!N!" in text or "!S!" in text])
        title = backend.song.title
        self.assertEqual(len([text for text in logs if title in text]), 1)

    async def test_seek_unsupported(self):
        backend = await self.start_playing()
        self.assertFalse(backend.can_seek)
        self.assertIsNone(backend.buffered)
        self.assertEqual(backend.audio_format, "")
        self.assertFalse(backend.buffering)
        before = backend.elapsed
        backend.seek(100)
        self.assertLess(backend.elapsed, before + 5)
        self.assertTrue(
            any("not support seeking" in text for _, text in backend.logs_seen)
        )

    async def test_restart_and_login_failure(self):
        self.write_config("user = u@example.com\npassword = p\n")
        backend = self.make_backend()
        await backend.start()
        self.addAsyncCleanup(backend.stop)
        self.assertTrue(
            await wait_until(lambda: backend.status == "selecting_station")
        )
        # Remove credentials and restart: should stop at needs_setup.
        self.paths.pianobar_config.write_text("")
        await backend.restart()
        self.assertEqual(backend.status, "needs_setup")
        # Restore credentials; restart again.
        self.write_config("user = u@example.com\npassword = p\n")
        await backend.restart()
        self.assertTrue(
            await wait_until(lambda: backend.status == "selecting_station")
        )


if __name__ == "__main__":
    unittest.main()
