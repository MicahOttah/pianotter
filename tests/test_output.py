import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))

from pianotter.output import (
    OutputParser,
    parse_numbered_options,
    parse_station_options,
)


def feed_all(chunks):
    events = []
    parser = OutputParser(lambda *args: events.append(args))
    for chunk in chunks:
        parser.feed(chunk)
    parser.finish()
    return events


class OutputParserTests(unittest.TestCase):
    def test_prompt_emitted_for_waiting_input_and_echo(self):
        events = []
        parser = OutputParser(lambda *a: events.append(a))
        parser.feed("\x1b[2K!Q! Select station: ")
        self.assertEqual(events, [("prompt", "Select station: ")])
        events.clear()
        parser.feed("1\n")
        self.assertEqual(
            events, [("line", "question", "Select station: 1")]
        )

    def test_ansi_line_clear_and_info_overwrite(self):
        events = []
        parser = OutputParser(lambda *a: events.append(a))
        parser.feed("\x1b[2K!I! Searching... \x1b[2K!Q! Is this an [a]rtist or [t]rack name? ")
        self.assertEqual(
            events,
            [
                ("line", "info", "Searching... "),
                ("prompt", "Is this an [a]rtist or [t]rack name? "),
            ],
        )

    def test_time_updates_carriage_return(self):
        events = feed_all(["\x1b[2K!T! 01:05/03:45\r\x1b[2K!T! 01:06/03:45\r"])
        self.assertIn(("time", 65, 225), events)
        self.assertIn(("time", 66, 225), events)
        self.assertIn(("line", "time", "01:05/03:45"), events)

    def test_time_updates_with_download_status(self):
        events = feed_all(["\x1b[2K!T! 01:05/03:45/02:10\r"])
        self.assertIn(("time", 65, 225, 130), events)
        # pianobar without seek support does not know %b
        events = feed_all(["\x1b[2K!T! 01:05/03:45/%b\r"])
        self.assertIn(("time", 65, 225), events)

    def test_time_updates_with_audio_format(self):
        events = feed_all(
            ["\x1b[2K!T! 01:05/03:45/02:10/AAC, 64 kbps, 44.1 kHz, mono\r"]
        )
        self.assertIn(("time", 65, 225, 130), events)
        self.assertIn(("format", "AAC, 64 kbps, 44.1 kHz, mono"), events)
        # not known yet
        events = feed_all(["\x1b[2K!T! 00:00/03:45/00:01/\r"])
        self.assertIn(("format", ""), events)
        # other versions of pianobar
        for text in ("02:10/%f", "%b/%f"):
            events = feed_all([f"\x1b[2K!T! 01:05/03:45/{text}\r"])
            self.assertIn("time", [event[0] for event in events])
            self.assertNotIn("format", [event[0] for event in events])

    def test_crlf_does_not_create_empty_lines(self):
        events = feed_all(["hello\r\n\x1b[2K!E! boom\r\n"])
        self.assertEqual(
            events, [("line", "raw", "hello"), ("line", "error", "boom")]
        )

    def test_list_and_other_markers(self):
        events = feed_all(
            [
                "\x1b[2K!L!  0) Fake Artist\n",
                "\x1b[2K!N! Song - Artist\n",
            ]
        )
        self.assertEqual(
            events,
            [
                ("line", "list", " 0) Fake Artist"),
                ("line", "playing", "Song - Artist"),
            ],
        )

    def test_chunk_boundaries(self):
        events = []
        parser = OutputParser(lambda *a: events.append(a))
        text = "\x1b[2K!I! Loaded 2 stations.\r\n\x1b[2K!Q! Select station: "
        # split into 3-char chunks; prompt is only complete in the final chunk
        for i in range(0, len(text), 3):
            parser.feed(text[i : i + 3])
        self.assertIn(("line", "info", "Loaded 2 stations."), events)
        self.assertIn(("prompt", "Select station: "), events)

    def test_finish_flushes_pending_partial(self):
        events = []
        parser = OutputParser(lambda *a: events.append(a))
        parser.feed("Welcome")
        self.assertEqual(events, [])
        parser.finish()
        self.assertEqual(events, [("line", "raw", "Welcome")])

    def test_parse_station_options_flags(self):
        # Format produced by BarUiSelectStation: "%2zi) %c%c%c %s"
        def station_line(index, name, flags):
            return f"{index:2d}) {flags[0]}{flags[1]}{flags[2]} {name}"

        lines = [
            station_line(0, "Today's Mix", "   "),
            station_line(1, "Acoustic Chill", "q  "),
            station_line(2, "QuickMix", " Q "),
            station_line(3, "Synthwave Drive", "  S"),
            station_line(10, "Both", "qQ "),
        ]
        options = parse_station_options(lines)
        self.assertEqual([o.label for o in options], [
            "Today's Mix",
            "Acoustic Chill",
            "QuickMix",
            "Synthwave Drive",
            "Both",
        ])
        self.assertFalse(options[0].use_quickmix)
        self.assertTrue(options[1].use_quickmix)
        self.assertTrue(options[2].is_quickmix)
        self.assertTrue(options[3].is_shared)
        self.assertTrue(options[4].is_quickmix and options[4].use_quickmix)

    def test_parse_numbered_options(self):
        options = parse_numbered_options(
            [
                " 0) Fake Artist",
                " 1) Artist - Track",
                "garbage",
                " 2)NoSep",
                "short) nope",
            ]
        )
        self.assertEqual(
            [(o.index, o.label) for o in options],
            [(0, "Fake Artist"), (1, "Artist - Track")],
        )


if __name__ == "__main__":
    unittest.main()
