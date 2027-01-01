"""Album art fetching, decoding and terminal half-block rendering.

No hard third-party dependency is required: Pillow is used when importable,
otherwise ImageMagick or ffmpeg is invoked if present.  If no decoder exists
the UI keeps its procedural placeholder artwork.
"""

from __future__ import annotations

import colorsys
import hashlib
import math
import shutil
import subprocess
import urllib.parse
import urllib.request
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable

from .models import Song
from .otter import INSTRUMENTS, draw_otter

USER_AGENT = "pianotter/0.1 (pianobar TUI)"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
FETCH_TIMEOUT = 6.0


@dataclass(frozen=True)
class Artwork:
    width: int
    height: int
    data: bytes  # RGB, top-to-bottom


# ---------------------------------------------------------------------------
# Procedural placeholder artwork
# ---------------------------------------------------------------------------


def _palette(seed: str) -> tuple[tuple[int, int, int], ...]:
    digest = hashlib.sha256(seed.encode("utf-8", "replace")).digest()

    def rgb(offset: int, hue_shift: float, sat: float, val: float) -> tuple[int, int, int]:
        hue = ((digest[offset] / 255.0) + hue_shift) % 1.0
        r, g, b = colorsys.hsv_to_rgb(hue, sat, val)
        return (int(r * 255), int(g * 255), int(b * 255))

    base = digest[0] / 255.0
    c1 = rgb(1, 0.0, 0.62, 0.72)
    c2 = rgb(2, 0.08, 0.72, 0.38)
    accent = rgb(3, 0.5, 0.75, 0.95)
    _ = base
    return c1, c2, accent


@lru_cache(maxsize=32)
def placeholder_artwork(seed: str, size: int = 192) -> Artwork:
    """Generate the backup cover, with colours that depend on the seed."""
    c1, c2, accent = _palette(seed or "pianotter")
    digest = hashlib.sha256((seed or "pianotter").encode("utf-8", "replace")).digest()
    # Shape parameters derived from the seed.
    cx = 0.30 + (digest[5] / 255.0) * 0.40
    cy = 0.30 + (digest[6] / 255.0) * 0.40
    radius = 0.20 + (digest[7] / 255.0) * 0.16
    angle = (digest[9] / 255.0) * math.pi
    sin_a = math.sin(angle)
    cos_a = math.cos(angle)

    buf = bytearray(size * size * 3)
    pos = 0
    inv = 1.0 / size
    for y in range(size):
        fy = y * inv
        for x in range(size):
            fx = x * inv
            # Diagonal gradient
            t = (fx * cos_a + fy * sin_a) * 0.5 + 0.5
            t = min(1.0, max(0.0, t))
            r = c1[0] + (c2[0] - c1[0]) * t
            g = c1[1] + (c2[1] - c1[1]) * t
            b = c1[2] + (c2[2] - c1[2]) * t
            # Soft glow circle
            dx = fx - cx
            dy = (fy - cy) * 1.0
            dist = math.sqrt(dx * dx + dy * dy)
            glow = max(0.0, 1.0 - dist / (radius * 2.2))
            glow = glow * glow
            r += (accent[0] - r) * glow * 0.75
            g += (accent[1] - g) * glow * 0.75
            b += (accent[2] - b) * glow * 0.75
            buf[pos] = min(255, max(0, int(r)))
            buf[pos + 1] = min(255, max(0, int(g)))
            buf[pos + 2] = min(255, max(0, int(b)))
            pos += 3
    draw_otter(buf, size, INSTRUMENTS[digest[8] % len(INSTRUMENTS)])
    return Artwork(width=size, height=size, data=bytes(buf))


# ---------------------------------------------------------------------------
# Resampling and half-block conversion
# ---------------------------------------------------------------------------


def resize_rgb(
    data: bytes, sw: int, sh: int, dw: int, dh: int
) -> bytes:
    """Bilinear resize of packed RGB bytes."""
    if sw <= 0 or sh <= 0 or dw <= 0 or dh <= 0:
        return b""
    if sw == dw and sh == dh:
        return data
    out = bytearray(dw * dh * 3)
    x_ratio = sw / dw
    y_ratio = sh / dh
    pos = 0
    for y in range(dh):
        sy = (y + 0.5) * y_ratio - 0.5
        if sy < 0:
            sy = 0.0
        elif sy > sh - 1:
            sy = float(sh - 1)
        y0 = int(sy)
        y1 = y0 + 1 if y0 + 1 < sh else y0
        wy = sy - y0
        row0 = y0 * sw * 3
        row1 = y1 * sw * 3
        for x in range(dw):
            sx = (x + 0.5) * x_ratio - 0.5
            if sx < 0:
                sx = 0.0
            elif sx > sw - 1:
                sx = float(sw - 1)
            x0 = int(sx)
            x1 = x0 + 1 if x0 + 1 < sw else x0
            wx = sx - x0
            i00 = row0 + x0 * 3
            i01 = row0 + x1 * 3
            i10 = row1 + x0 * 3
            i11 = row1 + x1 * 3
            w00 = (1 - wx) * (1 - wy)
            w01 = wx * (1 - wy)
            w10 = (1 - wx) * wy
            w11 = wx * wy
            out[pos] = int(
                data[i00] * w00 + data[i01] * w01 + data[i10] * w10 + data[i11] * w11
                + 0.5
            )
            out[pos + 1] = int(
                data[i00 + 1] * w00
                + data[i01 + 1] * w01
                + data[i10 + 1] * w10
                + data[i11 + 1] * w11
                + 0.5
            )
            out[pos + 2] = int(
                data[i00 + 2] * w00
                + data[i01 + 2] * w01
                + data[i10 + 2] * w10
                + data[i11 + 2] * w11
                + 0.5
            )
            pos += 3
    return bytes(out)


def halfblock_cells(
    art: Artwork, cols: int, rows: int
) -> list[list[tuple[tuple[int, int, int], tuple[int, int, int]]]]:
    """Resize artwork to ``cols`` x ``rows*2`` pixels and pair rows.

    Each returned cell is ``(top_rgb, bottom_rgb)`` for the upper half block
    character (``▀``): foreground = top pixel, background = bottom pixel.
    """
    cols = max(1, cols)
    rows = max(1, rows)
    scaled = resize_rgb(art.data, art.width, art.height, cols, rows * 2)
    cells: list[list[tuple[tuple[int, int, int], tuple[int, int, int]]]] = []
    for row in range(rows):
        out_row: list[tuple[tuple[int, int, int], tuple[int, int, int]]] = []
        top_base = (row * 2) * cols * 3
        bottom_base = (row * 2 + 1) * cols * 3
        for col in range(cols):
            ti = top_base + col * 3
            bi = bottom_base + col * 3
            top = (scaled[ti], scaled[ti + 1], scaled[ti + 2])
            bottom = (scaled[bi], scaled[bi + 1], scaled[bi + 2])
            out_row.append((top, bottom))
        cells.append(out_row)
    return cells


# ---------------------------------------------------------------------------
# Decoding
# ---------------------------------------------------------------------------


def _decode_with_pillow(data: bytes, size: int) -> Artwork | None:
    try:
        from io import BytesIO

        from PIL import Image, ImageOps  # type: ignore
    except Exception:
        return None
    try:
        with Image.open(BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")
            img = ImageOps.fit(
                img, (size, size), method=Image.Resampling.LANCZOS
            )
            return Artwork(width=size, height=size, data=img.tobytes())
    except Exception:
        return None


def _decode_with_external(data: bytes, size: int) -> Artwork | None:
    expected = size * size * 3
    magick = shutil.which("magick") or shutil.which("convert")
    if magick:
        cmd = [
            magick,
            "-",
            "-auto-orient",
            "-resize",
            f"{size}x{size}^",
            "-gravity",
            "center",
            "-extent",
            f"{size}x{size}",
            "-depth",
            "8",
            "rgb:-",
        ]
        try:
            proc = subprocess.run(
                cmd,
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0 and len(proc.stdout) >= expected:
                return Artwork(
                    width=size, height=size, data=proc.stdout[:expected]
                )
        except (OSError, subprocess.SubprocessError):
            pass
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        cmd = [
            ffmpeg,
            "-v",
            "error",
            "-i",
            "pipe:0",
            "-vf",
            f"scale={size}:{size}:force_original_aspect_ratio=increase,"
            f"crop={size}:{size}",
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
        try:
            proc = subprocess.run(
                cmd,
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0 and len(proc.stdout) >= expected:
                return Artwork(
                    width=size, height=size, data=proc.stdout[:expected]
                )
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def decode_artwork(data: bytes, size: int = 256) -> Artwork | None:
    if not data:
        return None
    art = _decode_with_pillow(data, size)
    if art is not None:
        return art
    return _decode_with_external(data, size)


# ---------------------------------------------------------------------------
# Fetching (Pandora coverArt URL)
# ---------------------------------------------------------------------------


def _is_http_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def download_bytes(url: str, timeout: float = FETCH_TIMEOUT) -> bytes | None:
    if not _is_http_url(url):
        return None
    try:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "image/*,*/*;q=0.5",
            },
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(MAX_IMAGE_BYTES + 1)
            if len(data) > MAX_IMAGE_BYTES:
                return None
            return data or None
    except Exception:
        return None


def _candidate_urls(song: Song) -> list[str]:
    urls: list[str] = []
    cover = (song.cover_art or "").strip()
    if cover.startswith("//"):
        cover = "https:" + cover
    if _is_http_url(cover):
        urls.append(cover)
        if cover.startswith("http://"):
            urls.append("https://" + cover[len("http://") :])
    return urls


def _cache_key(song: Song) -> str:
    raw = "\x1f".join(
        (
            song.artist.strip().casefold(),
            song.album.strip().casefold(),
            song.title.strip().casefold(),
        )
    )
    return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:32]


def load_artwork(
    song: Song,
    cache_dir: Path,
    timeout: float = FETCH_TIMEOUT,
    fetcher: Callable[[str, float], bytes | None] | None = None,
    decoder: Callable[[bytes], Artwork | None] | None = None,
) -> Artwork | None:
    """Fetch and decode album art, caching the raw image bytes on success."""
    if not song.has_metadata:
        return None
    fetch = fetcher or download_bytes
    decode = decoder or decode_artwork

    cache_dir = Path(cache_dir)
    cache_file = cache_dir / f"{_cache_key(song)}.img"
    try:
        if cache_file.is_file():
            cached = decode(cache_file.read_bytes())
            if cached is not None:
                return cached
    except OSError:
        pass

    candidates = _candidate_urls(song)
    tried_urls: set[str] = set()
    for url in candidates:
        if url in tried_urls:
            continue
        tried_urls.add(url)
        data = fetch(url, timeout)
        if not data:
            continue
        art = decode(data)
        if art is not None:
            _store_cache(cache_dir, cache_file, data)
            return art
    return None


def _store_cache(cache_dir: Path, cache_file: Path, data: bytes) -> None:
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_bytes(data)
    except OSError:
        pass
