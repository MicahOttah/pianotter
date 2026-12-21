import asyncio
import base64
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))

from rich.console import Console
from rich.color import Color
from rich.style import Style

from pianotter.artwork import Artwork, decode_artwork
from pianotter.terminal_image import (
    KITTY_DIACRITICS,
    KITTY_PLACEHOLDER,
    ImageConfig,
    ProbeResult,
    artwork_to_png,
    detect_image_config,
    encode_sixel,
    iterm2_sequence,
    kitty_delete_sequence,
    kitty_placeholder_color,
    kitty_placeholder_rows,
    kitty_placement_sequence,
    kitty_transmit_sequences,
    parse_probe_response,
    prepare_sixel_escape,
    protocol_grid,
    tmux_wrap,
)
from pianotter.widgets import ProtocolImage, _ProtocolStyled


def decode_sixel(sequence: str) -> tuple[int, int, list[list[tuple[int, int, int]]]]:
    """Small Sixel decoder used to verify our encoder output."""
    assert sequence.startswith("\x1bPq"), sequence[:10]
    body = sequence[3:-2]
    assert sequence.endswith("\x1b\\")
    match = re.search(r'"1;1;(\d+);(\d+)', body)
    assert match, "missing raster attributes"
    width, height = int(match.group(1)), int(match.group(2))
    palette: dict[int, tuple[int, int, int]] = {}
    pixels = [
        [(0, 0, 0) for _ in range(width)] for _ in range(height)
    ]
    pos = 0
    x = 0
    band = 0
    color = 0
    while pos < len(body):
        char = body[pos]
        if char == '"':
            pos += 1
            while pos < len(body) and body[pos] != "#":
                pos += 1
            continue
        if char == "#":
            pos += 1
            match = re.match(r"(\d+)", body[pos:])
            assert match
            color = int(match.group(1))
            pos += len(match.group(0))
            if pos < len(body) and body[pos] == ";":
                match = re.match(r";2;(\d+);(\d+);(\d+)", body[pos:])
                assert match
                r, g, b = (int(match.group(i)) for i in (1, 2, 3))
                palette[color] = (
                    round(r * 255 / 100),
                    round(g * 255 / 100),
                    round(b * 255 / 100),
                )
                pos += len(match.group(0))
            continue
        if char == "-":
            band += 6
            x = 0
            pos += 1
            continue
        if char == "$":
            x = 0
            pos += 1
            continue
        if char == "!":
            match = re.match(r"!(\d+)(.)", body[pos:], re.DOTALL)
            assert match
            count = int(match.group(1))
            sixel = ord(match.group(2)) - 63
            pos += len(match.group(0))
        else:
            count = 1
            sixel = ord(char) - 63
            pos += 1
        for _ in range(count):
            for bit in range(6):
                if sixel & (1 << bit):
                    yy = band + bit
                    if yy < height and x < width:
                        pixels[yy][x] = palette[color]
            x += 1
    return width, height, pixels


class TerminalImageDetectionTests(unittest.TestCase):
    def test_explicit_protocols_and_env(self):
        self.assertEqual(
            detect_image_config("halfblock", env={}, is_tty=False).protocol,
            "halfblock",
        )
        cfg = detect_image_config(
            "kitty", env={"TMUX": "/tmp/tmux-1"}, is_tty=False
        )
        self.assertEqual(cfg.protocol, "kitty")
        self.assertTrue(cfg.tmux)
        cfg = detect_image_config(
            None,
            env={"PIANOTTER_IMAGE_PROTOCOL": "sixel"},
            is_tty=False,
        )
        self.assertEqual(cfg.protocol, "sixel")
        self.assertFalse(cfg.tmux)
        self.assertEqual(
            detect_image_config("bogus", env={}, is_tty=False).protocol,
            "halfblock",
        )

    def test_auto_detection_with_probe(self):
        cfg = detect_image_config(
            "auto",
            env={"TERM": "xterm-256color"},
            stdin=type("S", (), {"isatty": lambda self: True})(),
            stdout=type("S", (), {"isatty": lambda self: True})(),
            is_tty=True,
            probe=lambda: ProbeResult(tgp=True, cell=(9, 18)),
        )
        self.assertEqual(cfg.protocol, "kitty")
        self.assertEqual((cfg.cell_width, cfg.cell_height), (9, 18))

        cfg = detect_image_config(
            "auto",
            env={"TERM": "xterm-256color"},
            is_tty=True,
            probe=lambda: ProbeResult(sixel=True),
        )
        self.assertEqual(cfg.protocol, "sixel")

        cfg = detect_image_config(
            "auto",
            env={"TERM": "xterm-256color", "TERM_PROGRAM": "iTerm.app"},
            is_tty=True,
            probe=lambda: ProbeResult(),
        )
        self.assertEqual(cfg.protocol, "iterm2")

        cases = [
            ({"KITTY_WINDOW_ID": "1"}, "kitty"),
            ({"GHOSTTY_RESOURCES_DIR": "/x"}, "kitty"),
            ({"TERM": "xterm-kitty"}, "kitty"),
            ({"KONSOLE_VERSION": "230000"}, "sixel"),
            ({"WEZTERM_EXECUTABLE": "/bin/wezterm"}, "sixel"),
            ({"TERM": "foot"}, "sixel"),
            ({"TERM": "xterm-256color"}, "halfblock"),
        ]
        for env, expected in cases:
            cfg = detect_image_config(
                "auto",
                env=env,
                is_tty=True,
                probe=lambda: ProbeResult(),
            )
            self.assertEqual(cfg.protocol, expected, env)

    def test_tgp_reply_without_placeholder_support_uses_sixel(self):
        cases = [
            ({"KONSOLE_VERSION": "260803"}, "sixel"),
            ({"TERM_PROGRAM": "WezTerm"}, "sixel"),
            # Kitty started from a Konsole shell inherits its variables.
            ({"KONSOLE_VERSION": "260803", "KITTY_WINDOW_ID": "1"}, "kitty"),
        ]
        for env, expected in cases:
            cfg = detect_image_config(
                "auto",
                env={"TERM": "xterm-256color", **env},
                is_tty=True,
                probe=lambda: ProbeResult(tgp=True, sixel=True),
            )
            self.assertEqual(cfg.protocol, expected, env)

    def test_dumb_terminal_and_non_tty_fall_back(self):
        cfg = detect_image_config(
            "auto",
            env={"TERM": "dumb"},
            is_tty=True,
            probe=lambda: ProbeResult(tgp=True),
        )
        self.assertEqual(cfg.protocol, "halfblock")
        cfg = detect_image_config(
            "auto",
            env={"TERM": "xterm-kitty"},
            is_tty=False,
            probe=lambda: ProbeResult(tgp=True),
        )
        self.assertEqual(cfg.protocol, "halfblock")

    def test_tmux_passthrough_handling(self):
        env = {"TERM": "xterm-kitty", "KITTY_WINDOW_ID": "1", "TMUX": "/tmp/x"}
        blocked = detect_image_config(
            "auto",
            env=env,
            is_tty=True,
            probe=lambda: ProbeResult(),
            passthrough=lambda: False,
        )
        self.assertEqual(blocked.protocol, "halfblock")
        allowed = detect_image_config(
            "auto",
            env=env,
            is_tty=True,
            probe=lambda: ProbeResult(),
            passthrough=lambda: True,
        )
        self.assertEqual(allowed.protocol, "kitty")
        self.assertTrue(allowed.tmux)

    def test_parse_probe_response(self):
        text = (
            "\x1b_Gi=31;OK\x1b\\"
            "\x1b[6;20;10t"
            "\x1b[?62;4;22c"
        )
        result = parse_probe_response(text)
        self.assertTrue(result.tgp)
        self.assertTrue(result.sixel)
        self.assertEqual(result.cell, (10, 20))
        empty = parse_probe_response("\x1b[?62;22c")
        self.assertFalse(empty.tgp)
        self.assertFalse(empty.sixel)
        self.assertIsNone(empty.cell)


class KittyProtocolTests(unittest.TestCase):
    def test_placeholder_rows_and_color(self):
        image_id = 0x123456
        rows = kitty_placeholder_rows(3, 2, image_id)
        self.assertEqual(len(rows), 2)
        for row_index, row in enumerate(rows):
            self.assertEqual(len(row), 3 * 4)
            for col in range(3):
                cell = row[col * 4 : (col + 1) * 4]
                self.assertEqual(cell[0], KITTY_PLACEHOLDER)
                self.assertEqual(
                    ord(cell[1]), KITTY_DIACRITICS[row_index]
                )
                self.assertEqual(ord(cell[2]), KITTY_DIACRITICS[col])
                self.assertEqual(ord(cell[3]), KITTY_DIACRITICS[0])
        self.assertEqual(
            kitty_placeholder_color(image_id), (0x12, 0x34, 0x56)
        )
        with self.assertRaises(ValueError):
            kitty_placeholder_rows(len(KITTY_DIACRITICS) + 1, 1, 1)

    def test_transmit_placement_delete_and_tmux(self):
        payload = bytes(range(256)) * 2
        sequences = kitty_transmit_sequences(
            payload, 0xABCDEF, tmux=False, chunk_size=100
        )
        self.assertEqual(len(sequences), 7)
        self.assertTrue(
            sequences[0].startswith("\x1b_Ga=t,f=100,q=2,i=11259375,m=1;")
        )
        self.assertTrue(sequences[-1].startswith("\x1b_Gm=0;"))
        for seq in sequences[1:-1]:
            self.assertTrue(seq.startswith("\x1b_Gm=1;"))
        encoded = "".join(
            seq.split(";", 1)[1][:-2] for seq in sequences
        )
        self.assertEqual(base64.b64decode(encoded), payload)
        placement = kitty_placement_sequence(7, 30, 15)
        self.assertEqual(
            placement, "\x1b_Ga=p,i=7,U=1,c=30,r=15,q=2\x1b\\"
        )
        self.assertEqual(
            kitty_delete_sequence(7), "\x1b_Ga=d,i=7,q=2\x1b\\"
        )
        wrapped = kitty_transmit_sequences(
            payload, 7, tmux=True, chunk_size=1000
        )[0]
        self.assertTrue(wrapped.startswith("\x1bPtmux;"))
        self.assertTrue(wrapped.endswith("\x1b\\"))
        self.assertIn("\x1b\x1b_G", wrapped)


class PngAndGeometryTests(unittest.TestCase):
    def test_artwork_to_png_roundtrip(self):
        data = bytes(
            component
            for index in range(16)
            for component in ((index * 15) % 256, 40, 200)
        )
        art = Artwork(4, 4, data)
        png = artwork_to_png(art)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        decoded = decode_artwork(png, 4)
        self.assertIsNotNone(decoded)
        assert decoded is not None
        self.assertEqual((decoded.width, decoded.height), (4, 4))
        self.assertEqual(decoded.data, data)

    def test_protocol_grid(self):
        self.assertEqual(
            protocol_grid(30, 15, 10, 20), (30, 15, 0, 0, 300, 300)
        )
        self.assertEqual(
            protocol_grid(16, 9, 10, 20), (16, 8, 0, 0, 160, 160)
        )
        cols, rows, pad_l, pad_t, pw, ph = protocol_grid(40, 20, 20, 40)
        self.assertEqual((cols, rows), (19, 9))
        self.assertEqual((pad_l, pad_t), (10, 5))
        self.assertEqual((pw, ph), (380, 360))


class SixelAndItermTests(unittest.TestCase):
    def test_cube_sixel_roundtrip(self):
        red = (255, 0, 0)
        blue = (0, 0, 255)
        width, height = 4, 8
        pixels = []
        for y in range(height):
            for x in range(width):
                pixels.append(red if (x + y) % 2 == 0 else blue)
        rgb = bytes(component for p in pixels for component in p)
        sequence = encode_sixel(rgb, width, height, use_pillow=False)
        self.assertTrue(sequence.startswith('\x1bPq"1;1;4;8'))
        self.assertTrue(sequence.endswith("\x1b\\"))
        self.assertIn("#180;2;100;0;0", sequence)
        self.assertIn("#5;2;0;0;100", sequence)
        self.assertIn("-", sequence)
        dw, dh, decoded = decode_sixel(sequence)
        self.assertEqual((dw, dh), (width, height))
        flat = [p for row in decoded for p in row]
        self.assertEqual(flat, pixels)

    def test_sixel_rle_and_palette(self):
        rgb = bytes([255, 0, 0] * 10)
        sequence = encode_sixel(rgb, 10, 1, use_pillow=False)
        self.assertIn("!10", sequence)
        _, _, decoded = decode_sixel(sequence)
        self.assertEqual(decoded, [[(255, 0, 0)] * 10])

    def test_prepare_sixel_escape_tmux(self):
        art = Artwork(4, 4, bytes([0, 255, 0] * 16))
        cfg = ImageConfig("sixel", cell_width=8, cell_height=8)
        seq = prepare_sixel_escape(art, 8, 8, cfg)
        self.assertTrue(seq.startswith("\x1bPq"))
        cfg_tmux = ImageConfig("sixel", 8, 8, tmux=True)
        wrapped = prepare_sixel_escape(art, 8, 8, cfg_tmux)
        self.assertTrue(wrapped.startswith("\x1bPtmux;"))
        self.assertTrue(wrapped.endswith("\x1b\\"))
        self.assertIn("\x1b\x1bPq", wrapped)
        self.assertEqual(
            tmux_wrap("\x1bX\x1b\\"), "\x1bPtmux;\x1b\x1bX\x1b\x1b\\\x1b\\"
        )

    def test_iterm2_sequence(self):
        png = b"pngbytes"
        seq = iterm2_sequence(png, 12, 6)
        self.assertTrue(seq.startswith("\x1b]1337;File=inline=1;size=8;"))
        self.assertIn("width=12;height=6", seq)
        self.assertIn(base64.b64encode(png).decode(), seq)
        self.assertTrue(seq.endswith("\x07"))
        wrapped = iterm2_sequence(png, 12, 6, tmux=True)
        self.assertTrue(wrapped.startswith("\x1bPtmux;"))


class ProtocolRenderingTests(unittest.TestCase):
    def test_protocol_image_preserves_control_segments_when_styled(self):
        image = ProtocolImage(10, 3, 1, 0, "\x1bPqFAKE\x1b\\")
        wrapped = _ProtocolStyled(image, Style(color="white"))
        console = Console(width=10, force_terminal=True)
        options = console.options.update_width(10).update(height=3)
        segments = list(console.render(wrapped, options))
        texts = "".join(segment.text for segment in segments)
        self.assertIn("\x1bPqFAKE\x1b\\", texts)
        fake_segments = [
            s for s in segments if "FAKE" in s.text
        ]
        self.assertTrue(fake_segments)
        self.assertTrue(all(s.control for s in fake_segments))
        self.assertTrue(all(s.style is not None for s in segments))

    def test_sixel_spill_cells_are_repainted(self):
        style = Style(bgcolor=Color.from_rgb(1, 2, 3))
        blank = "\x1b[48;2;1;2;3m"
        image = ProtocolImage(5, 3, 1, 0, "IMG", (2, 2, style))
        self.assertEqual(
            image._repaint_sequence(),
            f"\x1b8\x1b[2A\x1b[2D{blank} \x1b[0m"
            f"\x1b8\x1b[1A\x1b[2D{blank} \x1b[0m"
            f"\x1b8\x1b[4D{blank}   \x1b[0m",
        )
        # Nothing is painted outside the widget when there is no room.
        full = ProtocolImage(2, 2, 0, 0, "IMG", (2, 2, style))
        self.assertEqual(full._repaint_sequence(), "")

    def test_album_art_widget_kitty_and_sixel(self):
        from textual.app import App, ComposeResult

        from pianotter.widgets import AlbumArt

        captured: list[str] = []
        art = Artwork(4, 4, bytes([10, 20, 30] * 16))

        class KittyApp(App):
            def compose(self) -> ComposeResult:
                yield AlbumArt(
                    id="art",
                    image_config=ImageConfig("kitty"),
                    sequence_writer=captured.append,
                )

        async def run_kitty():
            app = KittyApp()
            async with app.run_test(size=(40, 20)) as pilot:
                widget = app.query_one("#art", AlbumArt)
                widget.show_artwork(art)
                await pilot.pause()
                rendered = widget.render()
                self.assertIn(KITTY_PLACEHOLDER, rendered.plain)
                self.assertIsNotNone(widget.kitty_image_id)
                joined = "".join(captured)
                self.assertIn("\x1b_Ga=t", joined)
                self.assertIn("\x1b_Ga=p", joined)
                image_id = widget.kitty_image_id
                _r, _g, _b = kitty_placeholder_color(image_id)
                expected = f"38;2;{_r};{_g};{_b}"
                # Rich style on the placeholder text carries the image id.
                spans = [s.style for s in rendered.spans if s.style]
                self.assertTrue(spans)
                self.assertEqual(
                    spans[0].color.triplet,
                    type(spans[0].color.triplet)(_r, _g, _b),
                )
                _ = expected
                widget.cleanup()
                self.assertIn("\x1b_Ga=d", "".join(captured))
                self.assertIsNone(widget.kitty_image_id)

        class SixelApp(App):
            def compose(self) -> ComposeResult:
                yield AlbumArt(
                    id="art",
                    image_config=ImageConfig("sixel", 8, 8),
                    sequence_writer=lambda s: None,
                )

        async def run_sixel():
            app = SixelApp()
            async with app.run_test(size=(40, 20)) as pilot:
                widget = app.query_one("#art", AlbumArt)
                widget.show_artwork(art)
                await pilot.pause()
                rendered = widget.render()
                self.assertIsInstance(rendered, ProtocolImage)
                self.assertTrue(rendered.sequence.startswith("\x1bPq"))
                # Textual's line rendering must keep the escape sequence.
                strips = widget.render_lines(widget.region)
                text = "".join(
                    segment.text
                    for strip in strips
                    for segment in strip
                )
                self.assertIn("\x1bPq", text)

        asyncio.run(run_kitty())
        asyncio.run(run_sixel())


if __name__ == "__main__":
    unittest.main()
