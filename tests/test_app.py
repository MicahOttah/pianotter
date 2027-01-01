import asyncio
import json
import re
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))

from textual.screen import ModalScreen
from textual.widgets import (
    DataTable,
    Input,
    OptionList,
    Select,
    Static,
    Switch,
    TabbedContent,
)

from pianotter.app import Pianotter
from pianotter.artwork import Artwork
from pianotter.backend import DemoBackend, PianobarBackend
from pianotter.lyrics import LyricsResult
from pianotter.modals import (
    ChoiceModal,
    ConfirmModal,
    CreateWizardModal,
    ExplainModal,
    HelpModal,
    QuickMixModal,
    SleepTimerModal,
    SongDebugModal,
    StationPickerModal,
    TextPromptModal,
)
from pianotter.options import CONFIG_OPTIONS
from pianotter.paths import Paths
from pianotter.pconfig import PianobarConfig
from pianotter.widgets import (
    ActivityLog,
    AlbumArt,
    AudioFormat,
    CompactButton,
    SeekBar,
    WrappedText,
)

FAKE = str(ROOT / "tests" / "fake_pianobar.py")


class AppTestBase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        base = ROOT / ".tmp"
        base.mkdir(exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="app-", dir=base))
        self.paths = Paths(
            xdg_config=self.tmp / "config",
            state_dir=self.tmp / "state",
            cache_dir=self.tmp / "cache",
            runtime_dir=self.tmp / "run",
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    async def wait_for(self, pilot, condition, timeout=5.0, label=""):
        loops = int(timeout / 0.04)
        for _ in range(loops):
            if condition():
                return True
            await pilot.pause(0.04)
        self.fail(f"condition not met: {label or condition}")

    def make_demo_app(self, art_loader=None):
        backend = DemoBackend(self.paths.demo_paths())
        return Pianotter(backend, self.paths.demo_paths(), art_loader=art_loader)

    def demo_paths(self):
        return self.paths.demo_paths()

    def write_config(self, text):
        self.paths.pianobar_config.parent.mkdir(parents=True, exist_ok=True)
        self.paths.pianobar_config.write_text(text)

    def make_fake_app(self, art_loader=None):
        backend = PianobarBackend(self.paths, pianobar_cmd=FAKE)
        return Pianotter(backend, self.paths, art_loader=art_loader)


def contrast(first, second):
    """WCAG contrast ratio of two Rich colours."""

    def luminance(color):
        channels = [value / 255 for value in color.get_truecolor()]
        red, green, blue = (
            value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
            for value in channels
        )
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    dark, light = sorted((luminance(first), luminance(second)))
    return (light + 0.05) / (dark + 0.05)


class DemoAppTests(AppTestBase):
    async def test_player_controls_and_overlays(self):
        app = self.make_demo_app()
        async with app.run_test(size=(110, 34)) as pilot:
            backend = app.backend
            await self.wait_for(
                pilot,
                lambda: backend.status == "playing" and backend.song is not None,
            )
            await self.wait_for(
                pilot, lambda: app.query_one("#album-art", AlbumArt)._art is not None
            )
            self.assertEqual(backend.song.title, "Neon Harbour")
            title = app.query_one("#np-title", WrappedText)
            self.assertIn("Neon Harbour", str(title.render()))
            topbar = app.query_one("#topbar-status", Static)
            text = str(topbar.render())
            self.assertIn("Playing", text)
            self.assertIn("DEMO", text)
            self.assertIn("Today's Mix", text)
            self.assertIn("6 stations", str(app.query_one("#station-count", Static).render()))
            queue_text = str(app.query_one("#queue-list", Static).render())
            self.assertIn("Paper Lanterns", queue_text)
            station_list = app.query_one("#station-list", OptionList)
            self.assertEqual(station_list.option_count, 6)

            # Next song
            await pilot.press("n")
            await self.wait_for(
                pilot, lambda: backend.song.title == "Paper Lanterns"
            )
            self.assertIn("Paper Lanterns", str(title.render()))

            # Love
            await pilot.press("l")
            await pilot.pause()
            self.assertEqual(backend.song.rating, 1)
            self.assertEqual(backend.history[0].rating, 1)

            # Ban -> rating recorded and song advances
            await pilot.press("b")
            await self.wait_for(
                pilot, lambda: backend.song.title == "Golden Static"
            )
            self.assertEqual(backend.history[1].rating, 2)

            # Tired -> rating recorded and song advances
            await pilot.press("t")
            await self.wait_for(
                pilot, lambda: backend.song.title == "Slow Motion Summer"
            )
            self.assertEqual(backend.history[1].rating, 3)

            # Bookmark song and artist
            await pilot.press("m")
            await pilot.press("M")
            await pilot.pause()
            logs = " ".join(text for _lvl, text in backend.logs)
            self.assertIn("Bookmarked song", logs)
            self.assertIn("Bookmarked artist", logs)

            # Pause / resume via space and button label
            await pilot.press("space")
            await pilot.pause()
            self.assertTrue(backend.paused)
            self.assertEqual(backend.status, "paused")
            self.assertEqual(
                app.query_one("#btn-pause", CompactButton).label, "Resume"
            )
            await pilot.press("space")
            await pilot.pause()
            self.assertFalse(backend.paused)
            self.assertEqual(backend.status, "playing")
            self.assertEqual(
                app.query_one("#btn-pause", CompactButton).label, "Pause"
            )

            # Volume keys
            self.assertEqual(backend.volume, 0)
            await pilot.press("plus")
            await pilot.press("plus")
            await pilot.press("minus")
            await pilot.pause()
            self.assertEqual(backend.volume, 1)
            await pilot.press("0")
            await pilot.pause()
            self.assertEqual(backend.volume, 0)

            # Explain dialog
            await pilot.press("e")
            await pilot.pause()
            self.assertIsInstance(app.screen, ExplainModal)
            self.assertIn(
                "demo explanation",
                str(app.screen.query_one("#explain-text", Static).render()),
            )
            await pilot.press("escape")
            await pilot.pause()
            self.assertNotIsInstance(app.screen, ModalScreen)

            # Help dialog
            await pilot.press("question_mark")
            await pilot.pause()
            self.assertIsInstance(app.screen, HelpModal)
            await pilot.press("escape")
            await pilot.pause()
            self.assertNotIsInstance(app.screen, ModalScreen)

            # Clicking the mouse on a button also works
            await pilot.click("#btn-love")
            await pilot.pause()
            self.assertEqual(backend.song.rating, 1)

    async def test_stations_history_and_settings(self):
        app = self.make_demo_app()
        async with app.run_test(size=(110, 34)) as pilot:
            backend = app.backend
            await self.wait_for(pilot, lambda: backend.status == "playing")

            # Focus station list, move down and switch station.
            await pilot.press("f")
            await pilot.pause()
            self.assertEqual(app.focused.id, "station-list")
            await pilot.press("down")
            await pilot.press("enter")
            await self.wait_for(
                pilot, lambda: backend.current_station == "Acoustic Chill"
            )
            self.assertEqual(backend.song.title, "Worn Strings")

            # New station wizard (artist branch).
            await pilot.press("c")
            await pilot.pause()
            self.assertIsInstance(app.screen, CreateWizardModal)
            await pilot.press(*"midnight")
            await pilot.press("enter")
            await self.wait_for(
                pilot,
                lambda: isinstance(app.screen, CreateWizardModal)
                and app.screen._wizard is not None
                and app.screen._wizard.step == "choose_type",
                label="wizard choose_type",
            )
            await pilot.click("#wizard-type-artist")
            await self.wait_for(
                pilot,
                lambda: app.screen._wizard.step == "choose_artist"
                and app.screen._wizard.options,
                label="wizard choose_artist",
            )
            self.assertEqual(app.screen._wizard.options[0].label, "Midnight Cassette")
            await pilot.press("enter")
            await self.wait_for(
                pilot,
                lambda: "Midnight Cassette Radio"
                in [s.name for s in backend.stations],
                label="station created",
            )
            await self.wait_for(
                pilot,
                lambda: not isinstance(app.screen, ModalScreen)
                or isinstance(app.screen, StationPickerModal),
                label="wizard closed",
            )
            self.assertNotIsInstance(app.screen, CreateWizardModal)

            # Rename current station via prompt dialog.
            await pilot.press("r")
            await pilot.pause()
            self.assertIsInstance(app.screen, TextPromptModal)
            prompt_input = app.screen.query_one("#prompt-input", Input)
            prompt_input.value = "Chill Zone"
            await pilot.press("enter")
            await self.wait_for(
                pilot, lambda: backend.current_station == "Chill Zone"
            )
            self.assertIn("Chill Zone", [s.name for s in backend.stations])

            # QuickMix toggling on the QuickMix station.
            qm_index = [s.name for s in backend.stations].index("QuickMix")
            backend.select_station(qm_index)
            await self.wait_for(pilot, lambda: backend.current_station == "QuickMix")
            before = backend.stations[0].use_quickmix
            await pilot.press("x")
            await pilot.pause()
            self.assertIsInstance(app.screen, QuickMixModal)
            await pilot.press("enter")
            await pilot.click("#quickmix-apply")
            await pilot.pause()
            self.assertNotEqual(backend.stations[0].use_quickmix, before)

            # Attempting QuickMix on a non-QuickMix station shows a warning
            # and does not open the dialog.
            backend.select_station(0)
            await self.wait_for(pilot, lambda: backend.current_station != "QuickMix")
            await pilot.press("x")
            await pilot.pause()
            self.assertNotIsInstance(app.screen, QuickMixModal)

            # Delete current station -> picker appears -> choose first.
            count_before = len(backend.stations)
            await pilot.press("d")
            await pilot.pause()
            self.assertIsInstance(app.screen, ConfirmModal)
            await pilot.click("#confirm-ok")
            await self.wait_for(
                pilot,
                lambda: isinstance(app.screen, StationPickerModal),
                label="station picker after delete",
            )
            self.assertEqual(len(backend.stations), count_before - 1)
            await pilot.press("enter")
            await self.wait_for(
                pilot,
                lambda: backend.current_station is not None
                and backend.status == "playing",
            )

            # History tab and clear history.
            await pilot.press("2")
            await pilot.pause()
            table = app.query_one("#history-table", DataTable)
            self.assertEqual(table.row_count, len(backend.history))
            self.assertGreater(len(backend.history), 0)
            await pilot.click("#btn-clear-history")
            await pilot.pause()
            self.assertIsInstance(app.screen, ConfirmModal)
            await pilot.click("#confirm-ok")
            await self.wait_for(pilot, lambda: len(backend.history) == 0)
            self.assertEqual(table.row_count, 0)

            # Settings tab: form loaded from (missing) config.
            await pilot.press("3")
            await pilot.pause()
            self.assertEqual(
                app.query_one("#tabs", TabbedContent).active, "tab-settings"
            )
            app.query_one("#set-user", Input).value = "demo@example.com"
            app.query_one("#set-password", Input).value = "secret"
            app.query_one("#set-quality", Select).value = "medium"
            app.query_one("#set-volume", Input).value = "-3"
            app.query_one("#set-history", Input).value = "8"
            app.query_one("#set-gain", Input).value = "0.5"
            app.query_one("#set-autoselect", Switch).value = False
            app.query_one("#set-proxy", Input).value = "http://proxy:8080"
            app.query_one("#set-control-proxy", Input).value = ""
            app.query_one("#set-sort", Select).value = "name_za"
            await pilot.click("#btn-save")
            await self.wait_for(
                pilot, lambda: self.paths.pianobar_config.exists()
            )
            cfg = PianobarConfig.load(self.paths.pianobar_config)
            self.assertEqual(cfg.get("user"), "demo@example.com")
            self.assertEqual(cfg.get("password"), "secret")
            self.assertEqual(cfg.get("audio_quality"), "medium")
            self.assertEqual(cfg.get("volume"), "-3")
            self.assertEqual(cfg.get("history"), "8")
            self.assertEqual(cfg.get("gain_mul"), "0.5")
            self.assertEqual(cfg.get("autoselect"), "0")
            self.assertEqual(cfg.get("proxy"), "http://proxy:8080")
            self.assertEqual(cfg.get("sort"), "name_za")
            self.assertEqual(backend.volume, -3)
            # Password field is cleared and marked as saved.
            self.assertEqual(app.query_one("#set-password", Input).value, "")
            status_text = str(
                app.query_one("#set-password-status", Static).render()
            )
            self.assertIn("Stored password: yes", status_text)

            # Invalid numeric field is rejected without writing.
            app.query_one("#set-volume", Input).value = "loud"
            await pilot.click("#btn-save")
            await pilot.pause()
            self.assertEqual(PianobarConfig.load(self.paths.pianobar_config).get("volume"), "-3")
            self.assertEqual(app.focused.id, "set-volume")
            app.query_one("#set-volume", Input).value = "-3"
            app.query_one("#settings-tabs", TabbedContent).active = "settings-account"
            await pilot.pause()

            # Clear password button removes it on save.
            await pilot.click("#btn-clear-password")
            await pilot.pause()
            self.assertIn(
                "removed",
                str(app.query_one("#set-password-status", Static).render()),
            )
            await pilot.click("#btn-save")
            await self.wait_for(
                pilot,
                lambda: not PianobarConfig.load(
                    self.paths.pianobar_config
                ).has("password"),
            )

            # Save & restart applies to the demo backend.
            await pilot.click("#btn-save-restart")
            await self.wait_for(
                pilot,
                lambda: backend.status == "playing",
                label="demo restart",
            )

    async def test_config_options(self):
        config = self.paths.pianobar_config
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text("timeout = 10\n")
        app = self.make_demo_app()
        async with app.run_test(size=(110, 34)) as pilot:
            await pilot.press("3")
            await pilot.pause()
            for option in CONFIG_OPTIONS:
                field = app.query_one(f"#{option.widget_id}", Input)
                expected = "10" if option.key == "timeout" else ""
                self.assertEqual(field.value, expected)
            app.query_one("#opt-buffer-seconds", Input).value = "soon"
            app.query_one("#opt-timeout", Input).value = ""
            await pilot.click("#btn-save")
            await pilot.pause()
            self.assertEqual(config.read_text(), "timeout = 10\n")
            self.assertEqual(app.focused.id, "opt-buffer-seconds")
            tabs = app.query_one("#settings-tabs", TabbedContent)
            self.assertEqual(tabs.active, "settings-playback")
            for option in CONFIG_OPTIONS:
                app._show_settings_field(app.query_one(f"#{option.widget_id}", Input))
                await pilot.pause()
                self.assertEqual(tabs.active, f"settings-{option.section.lower()}")
                self.assertEqual(app.focused.id, option.widget_id)
            app.query_one("#opt-buffer-seconds", Input).value = "8"
            await pilot.click("#btn-save")
            await self.wait_for(
                pilot, lambda: "buffer_seconds = 8\n" in config.read_text()
            )
            self.assertNotIn("timeout", config.read_text())
            self.assertNotIn("rpc_host", config.read_text())

    async def test_activity_log_wraps(self):
        app = self.make_demo_app()
        async with app.run_test(size=(110, 34)) as pilot:
            await pilot.pause()
            log = app.query_one("#activity-log", ActivityLog)
            message = "0123456789" * 8
            log.add_entry("raw", message)
            log.add_entry("info", "last")
            rows = log.render().plain.split("\n")
            self.assertEqual(len(rows), log.size.height)
            self.assertTrue(all(len(row) <= log.size.width for row in rows))
            self.assertEqual(rows[-1], "· last")
            self.assertIn(message, "".join(row[2:] for row in rows))

    async def test_song_debug_fits_small_terminal(self):
        app = self.make_demo_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            info = "audioUrl:\thttp://example.com/" + "0123456789" * 100
            app.backend.on_event("song_debug", {"text": info})
            await pilot.pause()
            dialog = app.screen.query_one("#debug-dialog")
            for name in ("copy", "copy-all", "close"):
                button = app.screen.query_one(f"#debug-{name}")
                self.assertTrue(dialog.region.contains_region(button.region))
            with mock.patch("pianotter.modals.copy_text", return_value=True) as copy:
                await pilot.click("#debug-copy-all")
                await pilot.pause()
                copy.assert_called_once_with(info)

    async def test_long_station_names_stay_aligned(self):
        app = self.make_demo_app()
        async with app.run_test(size=(110, 34)) as pilot:
            await pilot.pause()
            app.backend._replace_stations(
                ["00s, 10s, and Today's Alternative Hits Radio"]
                + [f"Station {number}" for number in range(30)]
            )
            app._refresh_all()
            await pilot.pause()
            stations = app.query_one("#station-list", OptionList)
            rows = [
                "".join(segment.text for segment in stations.render_line(y))
                for y in range(3)
            ]
            self.assertEqual([row[:4].strip(" ◇") for row in rows], ["", "", ""])
            self.assertEqual(
                " ".join(row[4:].strip() for row in rows[:2]),
                "00s, 10s, and Today's Alternative Hits Radio",
            )
            self.assertEqual(rows[2][4:].strip(), "Station 0")
            self.assertTrue(stations.show_vertical_scrollbar)
            self.assertEqual(stations.scrollbar_size_vertical, 1)

    async def test_selected_station_is_readable(self):
        app = self.make_demo_app()
        async with app.run_test(size=(110, 34)) as pilot:
            await pilot.press("f")
            await pilot.pause()
            stations = app.query_one("#station-list", OptionList)
            stations.highlighted = [s.name for s in app.backend.stations].index(
                app.backend.current_station
            )
            await pilot.pause()
            row = stations.render_line(stations.highlighted)
            seen = {}
            for segment in row:
                if segment.text.strip() and segment.style.bgcolor:
                    seen[segment.text.strip()] = contrast(
                        segment.style.color, segment.style.bgcolor
                    )
            self.assertGreaterEqual(seen[app.backend.current_station], 7)
            self.assertGreaterEqual(seen["●"], 3)

    async def test_long_track_and_album_names(self):
        app = self.make_demo_app()
        async with app.run_test(size=(101, 33)) as pilot:
            await pilot.pause()

            async def rows(title, album):
                app.backend.song.title = title
                app.backend.song.album = album
                app._refresh_now_playing()
                await pilot.pause()
                result = []
                for name in ("#np-title", "#np-album"):
                    label = app.query_one(name, WrappedText)
                    lines = label.render().plain.split("\n")
                    if label.display:
                        self.assertEqual(label.size.height, len(lines))
                        for line in lines:
                            self.assertLessEqual(len(line), label.size.width)
                    result.append(lines)
                # nothing is pushed out of the panel
                last = app.query_one("#np-format")
                self.assertEqual(last.size.height, 2)
                self.assertTrue(last.parent.region.contains_region(last.region))
                return result

            app.backend.song.rating = 1
            self.assertEqual(
                await rows("Song [Live]", ""), [["Song [Live]"], [""]]
            )
            # the longest names that fit are complete
            title = "A long title that needs three rows because it goes on and on, really on"
            album = "Women in Technology (25th Anniversary Edition)"
            wrapped = await rows(title, album)
            self.assertEqual([len(lines) for lines in wrapped], [3, 2])
            self.assertEqual([" ".join(lines) for lines in wrapped], [title, album])
            # longer ones are cut off visibly
            wrapped = await rows(title * 3, album * 3)
            self.assertEqual([len(lines) for lines in wrapped], [3, 2])
            for lines in wrapped:
                self.assertTrue(lines[-1].endswith("…"))

            await pilot.resize_terminal(80, 24)
            await pilot.pause()
            wrapped = await rows(title * 3, album)
            self.assertTrue(wrapped[0][-1].endswith("…"))

    async def test_audio_format(self):
        app = self.make_demo_app()
        async with app.run_test(size=(110, 34)) as pilot:
            await pilot.pause()
            label = app.query_one("#np-format", AudioFormat)

            def styles():
                text = label.render()
                return {
                    text.plain[span.start : span.end].strip(): str(span.style)
                    for span in text.spans
                }

            # from the left to the right end of the seek bar, with equal gaps
            line = label.render().plain
            self.assertEqual(
                re.split(r" {2,}", line), ["Stereo", "AAC", "64 kbps", "44.1 kHz"]
            )
            self.assertEqual(len(line), app.query_one("#np-progress").size.width)
            gaps = [len(gap) for gap in re.findall(r" {2,}", line)]
            self.assertLessEqual(max(gaps) - min(gaps), 1)
            self.assertEqual(styles()["Stereo"], AudioFormat.STYLES["stereo"])

            await pilot.press("n")
            await pilot.pause()
            self.assertEqual(styles()["MONO"], AudioFormat.STYLES["mono"])

            # wraps if there is not enough space
            await pilot.resize_terminal(80, 24)
            await pilot.pause()
            app.backend.audio_format = "HE-AACv2, 128 kbps, 44.1 kHz, mono"
            app.backend.on_time()
            await pilot.pause()
            rows = label.render().plain.split("\n")
            self.assertEqual(
                [row.split(maxsplit=1) for row in rows],
                [["MONO", "HE-AACv2"], ["128", "kbps" + rows[1][8:]]],
            )
            self.assertEqual(rows[0].index("HE-AACv2"), rows[1].index("44.1 kHz"))
            self.assertEqual(label.size.height, 2)
            self.assertTrue(label.parent.region.contains_region(label.region))

            app.backend.audio_format = ""
            app.backend.on_time()
            self.assertEqual(label.render().plain, "")

    async def test_seeking(self):
        app = self.make_demo_app()
        async with app.run_test(size=(110, 34)) as pilot:
            backend = app.backend
            await self.wait_for(pilot, lambda: (backend.buffered or 0) >= 20)
            bar = app.query_one("#np-progress", SeekBar)
            self.assertEqual(bar.duration, backend.duration)
            styles = [span.style for span in bar.render().spans]
            self.assertIn(SeekBar.BUFFERED, styles)
            self.assertEqual(len(bar.render().plain), bar.size.width)

            # Freeze the demo clock so the seek keys are the only changes.
            backend.pause()
            await pilot.pause()
            backend.elapsed = 0
            backend.on_time()
            await pilot.press("full_stop")
            self.assertEqual(backend.elapsed, 10)
            await pilot.press("comma")
            await pilot.press("comma")
            self.assertEqual(backend.elapsed, 0)

            # Not downloaded yet (still paused so the demo clock does not
            # finish the download during the simulated click).
            backend.buffered = 20
            await pilot.click("#np-progress", offset=(bar.size.width // 2, 0))
            await pilot.pause()
            self.assertAlmostEqual(
                backend.elapsed, backend.duration // 2, delta=backend.duration // 20
            )
            self.assertTrue(backend.buffering)
            time_text = app.query_one("#np-time", Static)
            self.assertIn("Buffering", str(time_text.render()))
            position = backend.elapsed
            backend.resume()
            await pilot.pause()
            await self.wait_for(
                pilot, lambda: backend.elapsed > position, timeout=20
            )
            self.assertNotIn("Buffering", str(time_text.render()))

            backend.pause()
            await pilot.pause()
            backend.can_seek = False
            position = backend.elapsed
            await pilot.press("full_stop")
            self.assertEqual(backend.elapsed, position)

    async def test_sleep_timer_and_station_from_song(self):
        app = self.make_demo_app()
        async with app.run_test(size=(110, 34)) as pilot:
            backend = app.backend
            await self.wait_for(pilot, lambda: backend.status == "playing")

            # Set a 15 minute timer (first option in the list).
            await pilot.press("z")
            await pilot.pause()
            self.assertIsInstance(app.screen, SleepTimerModal)
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsNotNone(app._sleep_deadline)
            topbar = str(app.query_one("#topbar-status", Static).render())
            self.assertIn("sleep", topbar)

            # Cancel the timer (last option).
            await pilot.press("z")
            await pilot.pause()
            await pilot.press("end")
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsNone(app._sleep_deadline)
            topbar = str(app.query_one("#topbar-status", Static).render())
            self.assertNotIn("sleep", topbar)

            # Expiry pauses playback.
            app._sleep_deadline = time.monotonic() - 1
            app._on_tick()
            await pilot.pause()
            self.assertTrue(backend.paused)
            self.assertIsNone(app._sleep_deadline)
            await pilot.press("space")
            await pilot.pause()

            # Create station from current song (song choice).
            await pilot.press("v")
            await pilot.pause()
            self.assertIsInstance(app.screen, ChoiceModal)
            await pilot.click("#choice-1")
            await self.wait_for(
                pilot,
                lambda: "Neon Harbour Radio" in [s.name for s in backend.stations],
                label="station from song",
            )

            # Add music dialog opens and cancels cleanly.
            await pilot.press("a")
            await pilot.pause()
            self.assertIsInstance(app.screen, CreateWizardModal)
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsNone(backend.wizard)
            self.assertNotIsInstance(app.screen, ModalScreen)

    async def test_missing_setup_directs_to_settings(self):
        # In demo mode the app starts regardless, but the form points at the
        # configured path and reload button works.
        app = self.make_demo_app()
        async with app.run_test(size=(110, 34)) as pilot:
            await pilot.pause()
            await pilot.press("3")
            await pilot.pause()
            await pilot.click("#btn-reload")
            await pilot.pause()
            self.assertEqual(
                app.query_one("#set-user", Input).value, ""
            )


class LyricsAppTests(AppTestBase):
    async def test_toggle_default_off_and_lyrics_panel(self):
        app = self.make_demo_app()
        async with app.run_test(size=(110, 30)) as pilot:
            backend = app.backend
            await self.wait_for(
                pilot, lambda: backend.status == "playing" and backend.song is not None
            )
            self.assertFalse(app._lyrics_enabled)
            self.assertFalse(backend.lyrics_enabled)
            self.assertFalse(app.query_one("#set-lyrics", Switch).value)
            self.assertFalse(
                app.query_one("#set-lyrics-account", Switch).value
            )
            self.assertEqual(
                str(app.query_one("#queue-title", Static).render()), "UP NEXT"
            )
            self.assertNotIn(
                "hidden", app.query_one("#queue-list").classes
            )
            self.assertIn(
                "hidden", app.query_one("#lyrics-scroll").classes
            )

            # Turn lyrics on from the Settings > Lyrics switch.
            await pilot.press("3")
            await pilot.pause()
            tabs = app.query_one("#settings-tabs", TabbedContent)
            tabs.active = "settings-lyrics"
            await pilot.pause()
            await pilot.click("#set-lyrics")
            await self.wait_for(
                pilot,
                lambda: app._lyrics_enabled
                and app._lyrics_result is not None
                and "Lights across the water"
                in str(app.query_one("#lyrics-text", Static).render()),
                label="lyrics shown",
            )
            self.assertTrue(backend.lyrics_enabled)
            await pilot.press("1")
            await pilot.pause()
            self.assertEqual(
                str(app.query_one("#queue-title", Static).render()), "LYRICS"
            )
            self.assertIn(
                "hidden", app.query_one("#queue-list").classes
            )
            self.assertIn(
                "hidden", app.query_one("#queue-count").classes
            )
            self.assertNotIn(
                "hidden", app.query_one("#lyrics-scroll").classes
            )
            self.assertIn("lyrics-mode", app.screen.classes)
            self.assertEqual(
                str(app.query_one("#lyrics-meta", Static).render()),
                "LyricFind",
            )
            lyrics = str(app.query_one("#lyrics-text", Static).render())
            self.assertIn("LyricFind", lyrics)
            self.assertIn("Songwriters: Pianotter demo", lyrics)
            state = json.loads(
                self.paths.demo_paths().app_state_file.read_text()
            )
            self.assertTrue(state["lyrics_enabled"])
            self.assertFalse(
                state.get("lyrics_saved_credentials", False)
            )

            # A song without lyrics shows the empty message.
            await pilot.press("n")
            await self.wait_for(
                pilot,
                lambda: backend.song.title == "Paper Lanterns"
                and "No lyrics available"
                in str(app.query_one("#lyrics-text", Static).render()),
                label="no lyrics message",
            )

            # Turning the toggle off restores Up Next.
            app.query_one("#set-lyrics", Switch).value = False
            await self.wait_for(
                pilot, lambda: not app._lyrics_enabled
            )
            await pilot.pause()
            self.assertEqual(
                str(app.query_one("#queue-title", Static).render()), "UP NEXT"
            )
            self.assertNotIn(
                "hidden", app.query_one("#queue-list").classes
            )
            self.assertIn(
                "hidden", app.query_one("#lyrics-scroll").classes
            )
            state = json.loads(
                self.paths.demo_paths().app_state_file.read_text()
            )
            self.assertFalse(state["lyrics_enabled"])

            # The saved-account toggle persists too and defaults to off.
            app.query_one("#set-lyrics-account", Switch).value = True
            await self.wait_for(
                pilot, lambda: app._lyrics_saved_credentials
            )
            self.assertTrue(backend.lyrics_saved_credentials)
            state = json.loads(
                self.paths.demo_paths().app_state_file.read_text()
            )
            self.assertTrue(state["lyrics_saved_credentials"])
            # Leave both toggles on for the persistence check below.
            app.query_one("#set-lyrics", Switch).value = True
            await self.wait_for(pilot, lambda: app._lyrics_enabled)

        # A fresh app on the same state has both switches restored.
        backend = DemoBackend(self.paths.demo_paths())
        app2 = Pianotter(backend, self.paths.demo_paths())
        async with app2.run_test(size=(110, 30)) as pilot:
            await pilot.pause()
            self.assertTrue(app2._lyrics_enabled)
            self.assertTrue(app2._lyrics_saved_credentials)
            self.assertTrue(app2.query_one("#set-lyrics", Switch).value)
            self.assertTrue(
                app2.query_one("#set-lyrics-account", Switch).value
            )
            self.assertEqual(
                str(app2.query_one("#queue-title", Static).render()), "LYRICS"
            )

    async def test_fake_lyrics_client_auth_switch_and_song_changes(self):
        class FakeLyrics:
            def __init__(self):
                self.calls = []
                self.responses = {}

            def fetch(
                self,
                song,
                return_explicit=True,
                use_saved_credentials=False,
            ):
                self.calls.append(
                    (song.title, song.pandora_id, use_saved_credentials)
                )
                return self.responses.get(
                    song.title, LyricsResult("none")
                )

        fake = FakeLyrics()
        fake.responses["Neon Harbour"] = LyricsResult(
            "ok",
            text="First line\nSecond line",
            credits="Songwriters: Tester",
            track_id="TR:1",
            auth="anonymous",
        )
        fake.responses["Paper Lanterns"] = LyricsResult(
            "ok",
            text="Another song",
            credits="",
            track_id="TR:2",
            auth="account",
        )
        fake.responses["Golden Static"] = LyricsResult(
            "error", error="Could not load lyrics."
        )
        backend = DemoBackend(self.paths.demo_paths())
        backend.set_lyrics_enabled(True)
        app = Pianotter(
            backend, self.paths.demo_paths(), lyrics_client=fake
        )
        async with app.run_test(size=(110, 30)) as pilot:
            await self.wait_for(
                pilot,
                lambda: backend.status == "playing"
                and backend.song is not None
                and app._lyrics_result is not None,
                label="initial lyrics",
            )
            self.assertEqual(fake.calls[-1][0], "Neon Harbour")
            self.assertFalse(fake.calls[-1][2])
            text = str(app.query_one("#lyrics-text", Static).render())
            self.assertIn("First line", text)
            self.assertIn("Songwriters: Tester", text)

            # Enabling account auth clears the cache and refetches.
            app.query_one("#set-lyrics-account", Switch).value = True
            await self.wait_for(
                pilot,
                lambda: len(fake.calls) >= 2
                and fake.calls[-1][2] is True
                and app._lyrics_result is not None,
                label="account refetch",
            )
            self.assertTrue(backend.lyrics_saved_credentials)

            await pilot.press("n")
            await self.wait_for(
                pilot,
                lambda: backend.song.title == "Paper Lanterns"
                and "Another song"
                in str(app.query_one("#lyrics-text", Static).render()),
                label="second song lyrics",
            )
            self.assertEqual(fake.calls[-1][0], "Paper Lanterns")

            await pilot.press("n")
            await self.wait_for(
                pilot,
                lambda: backend.song.title == "Golden Static"
                and "Could not load lyrics"
                in str(app.query_one("#lyrics-text", Static).render()),
                label="lyrics error state",
            )
            count = len(fake.calls)
            app.query_one("#set-lyrics", Switch).value = False
            await self.wait_for(pilot, lambda: not app._lyrics_enabled)
            await pilot.press("n")
            await self.wait_for(
                pilot, lambda: backend.song.title == "Slow Motion Summer"
            )
            self.assertEqual(len(fake.calls), count)
            self.assertNotIn("hidden", app.query_one("#queue-list").classes)


class FakePianobarAppTests(AppTestBase):
    async def test_setup_then_choose_station_and_control(self):
        feedback = []

        def stub_loader(song, cache_dir, timeout):
            feedback.append(song.label)
            return Artwork(4, 4, bytes([10, 20, 30] * 16))

        app = self.make_fake_app(art_loader=stub_loader)
        backend = app.backend
        async with app.run_test(size=(110, 34)) as pilot:
            await self.wait_for(
                pilot, lambda: backend.status == "needs_setup"
            )
            self.assertEqual(
                app.query_one("#tabs", TabbedContent).active, "tab-settings"
            )
            # Enter credentials and save & restart.
            app.query_one("#set-user", Input).value = "user@example.com"
            app.query_one("#set-password", Input).value = "secret"
            await pilot.click("#btn-save-restart")
            await self.wait_for(
                pilot,
                lambda: isinstance(app.screen, StationPickerModal),
                label="station picker after login",
            )
            picker = app.screen
            option_list = picker.query_one("#picker-list", OptionList)
            self.assertEqual(option_list.option_count, 4)
            # Pick first station with Enter.
            await pilot.press("enter")
            await self.wait_for(
                pilot,
                lambda: backend.status == "playing"
                and backend.song is not None
                and backend.song.title == "Neon Harbour"
                and not isinstance(app.screen, ModalScreen),
                label="playing after station pick",
            )
            await self.wait_for(
                pilot,
                lambda: app.query_one("#album-art", AlbumArt)._art is not None
                and feedback,
                label="artwork loaded",
            )
            self.assertEqual(feedback[-1], "Midnight Cassette - Neon Harbour")
            art = app.query_one("#album-art", AlbumArt)._art
            self.assertEqual(art.data, bytes([10, 20, 30] * 16))
            # not visible, the settings are still shown
            title = app.query_one("#np-title", WrappedText).text
            self.assertEqual(title, "Neon Harbour")
            artist = str(app.query_one("#np-artist", Static).render())
            self.assertIn("Midnight Cassette", artist)
            self.assertIn(
                "Today's Mix",
                str(app.query_one("#np-station", Static).render()),
            )
            self.assertEqual(len(backend.history), 1)
            self.assertEqual(backend.song.pandora_id, "TR:200000")

            # Love via key updates state and history.
            await pilot.press("dollar_sign")
            await self.wait_for(
                pilot,
                lambda: isinstance(app.screen, SongDebugModal),
                label="debug info",
            )
            await pilot.pause()
            self.assertFalse([t for _, t in backend.logs if "audioUrl" in t])
            lines = app.screen.query_one("#debug-list", OptionList)
            self.assertEqual(lines.option_count, 3)
            self.assertIn("[Fake]", str(lines.get_option_at_index(0).prompt))
            self.assertGreater(lines.max_scroll_y, 0)
            url = "http://example.com/" + "0123456789" * 200
            with (
                mock.patch("pianotter.modals.copy_text", return_value=True) as copy,
                mock.patch.object(app, "copy_to_clipboard") as terminal_copy,
            ):
                # the URL is selected at first
                await pilot.click("#debug-copy")
                await pilot.pause()
                copy.assert_called_once_with(url)
                await pilot.press("shift+tab", "up")
                await pilot.click("#debug-copy-all")
                await pilot.pause()
                copy.assert_called_with(
                    f"album:\t[Fake]\naudioUrl:\t{url}\ntrackToken:\tend"
                )
                terminal_copy.assert_not_called()
                copy.return_value = False
                # a button ignores clicks while it is still shown as pressed
                await pilot.pause(0.4)
                await pilot.click("#debug-copy")
                await pilot.pause()
                terminal_copy.assert_called_once_with("[Fake]")
            await pilot.press("escape")
            await pilot.pause()
            await pilot.press("l")
            await self.wait_for(pilot, lambda: backend.song.rating == 1)

            # New station search via real stdout prompt parsing.
            await pilot.press("c")
            await pilot.pause()
            await pilot.press(*"hello")
            await pilot.press("enter")
            await self.wait_for(
                pilot,
                lambda: isinstance(app.screen, CreateWizardModal)
                and app.screen._wizard is not None
                and app.screen._wizard.step == "choose_type",
                label="fake wizard type",
            )
            await pilot.click("#wizard-type-artist")
            await self.wait_for(
                pilot,
                lambda: isinstance(app.screen, CreateWizardModal)
                and app.screen._wizard is not None
                and app.screen._wizard.step == "choose_artist",
                label="fake wizard artist list",
            )
            await pilot.press("enter")
            await self.wait_for(
                pilot,
                lambda: "Hello Radio" in [s.name for s in backend.stations],
                label="fake station created",
            )
            await self.wait_for(
                pilot,
                lambda: not isinstance(app.screen, CreateWizardModal),
                label="fake wizard closed",
            )

            # Rename station through prompt modal.
            await pilot.press("r")
            await pilot.pause()
            self.assertIsInstance(app.screen, TextPromptModal)
            app.screen.query_one("#prompt-input", Input).value = "My Mix"
            await pilot.press("enter")
            await self.wait_for(
                pilot, lambda: backend.current_station == "My Mix"
            )

            # Switching stations from the list.
            await pilot.press("f")
            await pilot.press("down")
            await pilot.press("enter")
            await self.wait_for(
                pilot,
                lambda: backend.current_station != "My Mix"
                and backend.status == "playing",
            )

            # Quit stops the fake pianobar process cleanly.
            await pilot.press("q")
            for _ in range(80):
                if backend.status == "stopped":
                    break
                await asyncio.sleep(0.03)
            self.assertIsNone(backend.proc)


if __name__ == "__main__":
    unittest.main()
