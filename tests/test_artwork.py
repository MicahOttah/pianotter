import shutil
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))

from pianotter.artwork import (
    Artwork,
    _decode_with_external,
    decode_artwork,
    download_bytes,
    halfblock_cells,
    load_artwork,
    placeholder_artwork,
    resize_rgb,
)
from pianotter.models import Song
from pianotter.otter import INSTRUMENTS, draw_otter


def make_png(width: int, height: int, color=(200, 40, 80)) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"".join(
        b"\x00" + bytes(color) * width for _ in range(height)
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


class ArtworkTests(unittest.TestCase):
    def test_placeholder_deterministic_and_sized(self):
        a = placeholder_artwork("Artist - Song", 64)
        b = placeholder_artwork("Artist - Song", 64)
        c = placeholder_artwork("Other - Song", 64)
        self.assertEqual(a, b)
        self.assertNotEqual(a.data, c.data)
        self.assertEqual(a.width, 64)
        self.assertEqual(len(a.data), 64 * 64 * 3)

    def test_halfblock_cells_pairs_pixels(self):
        art = Artwork(
            width=1,
            height=2,
            data=bytes([255, 0, 0, 0, 0, 255]),
        )
        cells = halfblock_cells(art, 1, 1)
        self.assertEqual(
            cells, [[((255, 0, 0), (0, 0, 255))]]
        )
        bigger = halfblock_cells(placeholder_artwork("seed", 32), 10, 5)
        self.assertEqual(len(bigger), 5)
        self.assertEqual(len(bigger[0]), 10)
        top, bottom = bigger[0][0]
        self.assertEqual(len(top), 3)
        self.assertEqual(len(bottom), 3)

    def test_resize_rgb_uniform_color(self):
        data = bytes([12, 34, 56] * 16)
        resized = resize_rgb(data, 4, 4, 7, 5)
        self.assertEqual(len(resized), 7 * 5 * 3)
        self.assertEqual(set(resized), {12, 34, 56})

    def test_decode_png_with_stdlib_builder(self):
        png = make_png(6, 4, (10, 20, 30))
        art = decode_artwork(png, 16)
        self.assertIsNotNone(art)
        assert art is not None
        self.assertEqual((art.width, art.height), (16, 16))
        self.assertEqual(len(art.data), 16 * 16 * 3)
        self.assertEqual(art.data[:3], bytes([10, 20, 30]))

    def test_decode_garbage_returns_none(self):
        self.assertIsNone(decode_artwork(b"not an image"))
        self.assertIsNone(decode_artwork(b""))

    def test_external_decoder_when_available(self):
        if not (shutil.which("magick") or shutil.which("convert") or shutil.which("ffmpeg")):
            self.skipTest("no external image decoder installed")
        png = make_png(8, 8, (90, 180, 20))
        art = _decode_with_external(png, 16)
        self.assertIsNotNone(art)
        assert art is not None
        self.assertEqual(len(art.data), 16 * 16 * 3)
        self.assertEqual(art.data[:3], bytes([90, 180, 20]))

    def test_download_bytes_rejects_non_http(self):
        self.assertIsNone(download_bytes("file:///etc/passwd"))
        self.assertIsNone(download_bytes(""))
        self.assertIsNone(download_bytes("not a url"))

    def test_load_artwork_caches_and_uses_injected_fetcher(self):
        png = make_png(8, 8)
        calls = []

        def fetcher(url, timeout):
            calls.append(url)
            if url == "http://pandora/cover.jpg":
                return png
            return None

        def decoder(data):
            if data == png:
                return Artwork(4, 4, bytes([1, 2, 3] * 16))
            return None

        song = Song(
            title="T", artist="A", album="B", cover_art="http://pandora/cover.jpg"
        )
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "art"
            art = load_artwork(song, cache, fetcher=fetcher, decoder=decoder)
            self.assertIsNotNone(art)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0], "http://pandora/cover.jpg")
            self.assertEqual(len(list(cache.iterdir())), 1)
            # Second load comes from cache without network access.
            art2 = load_artwork(song, cache, fetcher=fetcher, decoder=decoder)
            self.assertIsNotNone(art2)
            self.assertEqual(len(calls), 1)

    def test_load_artwork_only_asks_pandora(self):
        calls = []
        with tempfile.TemporaryDirectory() as tmp:
            for cover in ("", "http://pandora/cover.jpg"):
                song = Song(title="T", artist="A", album="B", cover_art=cover)
                art = load_artwork(
                    song, Path(tmp), fetcher=lambda url, timeout: calls.append(url)
                )
                self.assertIsNone(art)
        self.assertEqual(
            calls, ["http://pandora/cover.jpg", "https://pandora/cover.jpg"]
        )

    def test_backup_cover_shows_every_instrument(self):
        def draw(instrument, size=48):
            buf = bytearray(size * size * 3)
            draw_otter(buf, size, instrument)
            return bytes(buf)

        images = {instrument: draw(instrument) for instrument in INSTRUMENTS}
        self.assertEqual(len(set(images.values())), len(INSTRUMENTS))
        with mock.patch("pianotter.artwork.draw_otter") as drawn:
            for index in range(60):
                placeholder_artwork(f"instrument {index}", 8)
        used = {c.args[2] for c in drawn.mock_calls}
        self.assertEqual(used, set(INSTRUMENTS))
        placeholder_artwork.cache_clear()

    def test_draw_otter_rejects_unknown_instrument(self):
        buf = bytearray(16 * 16 * 3)
        with self.assertRaises(ValueError):
            draw_otter(buf, 16, "kazoo")

    def test_load_artwork_returns_none_when_nothing_works(self):
        song = Song(title="T", artist="A", album="B")
        with tempfile.TemporaryDirectory() as tmp:
            art = load_artwork(
                song,
                Path(tmp) / "art",
                fetcher=lambda url, timeout: None,
                decoder=lambda data: None,
            )
            self.assertIsNone(art)
        self.assertIsNone(
            load_artwork(Song(), Path("/nonexistent"), fetcher=lambda u, t: None)
        )


if __name__ == "__main__":
    unittest.main()
