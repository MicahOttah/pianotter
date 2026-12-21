"""Terminal graphics protocols for displaying real images.

Pianotter can hand album art to the terminal using one of:

* ``kitty``: the Kitty graphics protocol with Unicode placeholders
  (Kitty, Ghostty and other TGP-capable terminals).
* ``sixel``: a self-contained Sixel encoder (foot, WezTerm, Konsole,
  xterm with sixel enabled, mlterm, contour, ...).
* ``iterm2``: iTerm2's OSC 1337 inline image protocol.
* ``halfblock``: the portable truecolor upper-half-block renderer.

The protocol is auto-detected before Textual takes over the terminal and can
be forced with ``--image-protocol`` or ``$PIANOTTER_IMAGE_PROTOCOL``.
"""

from __future__ import annotations

import base64
import os
import re
import select
import struct
import sys
import time
import zlib
from dataclasses import dataclass
from typing import Callable, NamedTuple

from .artwork import Artwork, resize_rgb

PROTOCOLS = ("halfblock", "kitty", "sixel", "iterm2")
MAX_PROTOCOL_PIXELS = 384

TMUX_PREFIX = "\x1bPtmux;"
TMUX_SUFFIX = "\x1b\\"


@dataclass(frozen=True)
class ImageConfig:
    protocol: str = "halfblock"
    cell_width: int = 10
    cell_height: int = 20
    tmux: bool = False

    @property
    def graphical(self) -> bool:
        return self.protocol in ("kitty", "sixel", "iterm2")


class ProbeResult(NamedTuple):
    tgp: bool = False
    sixel: bool = False
    cell: tuple[int, int] | None = None


# ---------------------------------------------------------------------------
# Protocol detection
# ---------------------------------------------------------------------------

_TGP_QUERY = b"\x1b_Gi=31,s=1,v=1,a=q,t=d,f=24;AAAA\x1b\\"
_CELL_SIZE_QUERY = b"\x1b[16t"
_DA1_QUERY = b"\x1b[c"
_DA1_RE = re.compile(r"\x1b\[\?([0-9;]*)c")
_CELL_RE = re.compile(r"\x1b\[6;(\d+);(\d+)t")


def parse_probe_response(text: str) -> ProbeResult:
    tgp = False
    if "\x1b_G" in text:
        # A TGP response looks like ESC _ G i=31;OK ESC \ (or ...;OK in
        # some terminals).  Accept any response containing an OK status.
        for match in re.finditer(r"\x1b_G(.*?)\x1b\\", text, re.DOTALL):
            body = match.group(1)
            if ";" in body and body.rsplit(";", 1)[1].strip() == "OK":
                tgp = True
                break
    sixel = False
    da_match = _DA1_RE.search(text)
    if da_match:
        params = da_match.group(1).split(";")
        sixel = "4" in params
    cell = None
    cell_match = _CELL_RE.search(text)
    if cell_match:
        height = int(cell_match.group(1))
        width = int(cell_match.group(2))
        if width > 0 and height > 0:
            cell = (width, height)
    return ProbeResult(tgp=tgp, sixel=sixel, cell=cell)


def _cell_size_from_ioctl(stream) -> tuple[int, int] | None:
    try:
        import fcntl
        import termios

        fd = stream.fileno()
        packed = fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\x00" * 8)
        rows, cols, xpixel, ypixel = struct.unpack("HHHH", packed)
        if rows > 0 and cols > 0 and xpixel > 0 and ypixel > 0:
            width = max(1, int(xpixel / cols))
            height = max(1, int(ypixel / rows))
            return width, height
    except Exception:
        pass
    return None


def _real_probe(stdin, stdout, timeout: float = 0.35) -> ProbeResult:
    try:
        import termios

        fd = stdin.fileno()
        out_fd = stdout.fileno()
        old = termios.tcgetattr(fd)
    except Exception:
        return ProbeResult()
    try:
        new = termios.tcgetattr(fd)
        new[3] &= ~(termios.ICANON | termios.ECHO | termios.ISIG)
        new[6][termios.VMIN] = 0
        new[6][termios.VTIME] = 0
        termios.tcsetattr(fd, termios.TCSADRAIN, new)
        os.write(out_fd, _TGP_QUERY + _CELL_SIZE_QUERY + _DA1_QUERY)
        buffer = bytearray()
        deadline = time.monotonic() + timeout
        saw_da = False
        while time.monotonic() < deadline:
            remaining = max(0.0, deadline - time.monotonic())
            ready, _, _ = select.select([fd], [], [], remaining)
            if not ready:
                break
            chunk = os.read(fd, 4096)
            if not chunk:
                break
            buffer.extend(chunk)
            if _DA1_RE.search(buffer.decode("utf-8", "replace")):
                saw_da = True
                break
        _ = saw_da
        return parse_probe_response(buffer.decode("utf-8", "replace"))
    except Exception:
        return ProbeResult()
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        except Exception:
            pass


def _tmux_allow_passthrough() -> bool:
    try:
        import subprocess

        proc = subprocess.run(
            ["tmux", "show-options", "-gv", "allow-passthrough"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=0.3,
            check=False,
            text=True,
        )
        return proc.stdout.strip().lower() in ("on", "all", "1")
    except Exception:
        return False


def _env_protocol(env) -> str | None:
    term = str(env.get("TERM", "")).lower()
    term_program = str(env.get("TERM_PROGRAM", "")).lower()
    lc_terminal = str(env.get("LC_TERMINAL", "")).lower()
    if term_program in ("iterm.app", "iterm2") or "iterm" in lc_terminal:
        return "iterm2"
    if (
        env.get("KITTY_WINDOW_ID")
        or "kitty" in term
        or env.get("GHOSTTY_RESOURCES_DIR")
        or term_program == "ghostty"
    ):
        return "kitty"
    if env.get("WEZTERM_EXECUTABLE") or term_program == "wezterm":
        return "sixel"
    if env.get("KONSOLE_VERSION") or "konsole" in term_program:
        return "sixel"
    if "foot" in term or "mlterm" in term or "contour" in term or "sixel" in term:
        return "sixel"
    return None


def detect_image_config(
    requested: str = "auto",
    *,
    env=None,
    stdin=None,
    stdout=None,
    is_tty: bool | None = None,
    probe: Callable[[], ProbeResult] | None = None,
    passthrough: Callable[[], bool] | None = None,
) -> ImageConfig:
    env = os.environ if env is None else env
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    requested = (requested or env.get("PIANOTTER_IMAGE_PROTOCOL") or "auto").lower()
    if requested == "blocks":
        requested = "halfblock"
    if requested not in PROTOCOLS and requested != "auto":
        requested = "auto"

    in_tmux = bool(env.get("TMUX"))
    cell = _cell_size_from_ioctl(stdin) or (10, 20)
    if requested != "auto":
        return ImageConfig(
            protocol=requested,
            cell_width=cell[0],
            cell_height=cell[1],
            tmux=in_tmux,
        )

    if is_tty is None:
        try:
            is_tty = bool(stdin.isatty() and stdout.isatty())
        except Exception:
            is_tty = False
    if not is_tty or str(env.get("TERM", "")).lower() == "dumb":
        return ImageConfig("halfblock", cell[0], cell[1], False)

    if probe is None:
        try:
            result = _real_probe(stdin, stdout)
        except Exception:
            result = ProbeResult()
    else:
        result = probe()
    if result.cell:
        cell = result.cell

    env_proto = _env_protocol(env)
    # Konsole and WezTerm answer the TGP query but do not implement Unicode
    # placeholders: the image lands at the cursor and the placeholder cells
    # show up as text.  A terminal known to need Sixel overrides the query.
    if result.tgp and env_proto != "sixel":
        protocol = "kitty"
    else:
        if env_proto == "iterm2":
            protocol = "iterm2"
        elif result.sixel:
            protocol = "sixel"
        elif env_proto is not None:
            protocol = env_proto
        else:
            protocol = "halfblock"

    tmux = False
    if in_tmux and protocol != "halfblock":
        allowed = passthrough() if passthrough is not None else _tmux_allow_passthrough()
        if allowed:
            tmux = True
        else:
            protocol = "halfblock"
    return ImageConfig(protocol, cell[0], cell[1], tmux)


# ---------------------------------------------------------------------------
# Common helpers
# ---------------------------------------------------------------------------


def tmux_wrap(sequence: str) -> str:
    return TMUX_PREFIX + sequence.replace("\x1b", "\x1b\x1b") + TMUX_SUFFIX


def maybe_tmux(sequence: str, tmux: bool) -> str:
    return tmux_wrap(sequence) if tmux else sequence


def default_sequence_writer(stream=None) -> Callable[[str], None]:
    def write(sequence: str) -> None:
        target = stream if stream is not None else sys.__stdout__
        if target is None:
            return
        try:
            target.write(sequence)
            target.flush()
        except Exception:
            pass

    return write


def artwork_to_png(art: Artwork) -> bytes:
    """Encode raw RGB artwork as a PNG using only the standard library."""
    width, height = art.width, art.height
    stride = width * 3
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filter type: None
        raw.extend(art.data[y * stride : (y + 1) * stride])

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + chunk(b"IEND", b"")
    )


def protocol_grid(
    width: int,
    height: int,
    cell_width: int,
    cell_height: int,
    max_pixels: int = MAX_PROTOCOL_PIXELS,
) -> tuple[int, int, int, int, int, int]:
    """Fit a square pixel image into a cell grid.

    Returns ``(cols_cells, rows_cells, pad_left, pad_top, pixel_w, pixel_h)``.
    """
    width = max(1, width)
    height = max(1, height)
    cell_width = max(1, cell_width)
    cell_height = max(1, cell_height)
    max_w_px = min(width * cell_width, max_pixels)
    max_h_px = min(height * cell_height, max_pixels)
    side = max(1, min(max_w_px, max_h_px))
    cols_cells = max(1, min(width, side // cell_width))
    rows_cells = max(1, min(height, side // cell_height))
    pixel_w = cols_cells * cell_width
    pixel_h = rows_cells * cell_height
    pad_left = max(0, (width - cols_cells) // 2)
    pad_top = max(0, (height - rows_cells) // 2)
    return cols_cells, rows_cells, pad_left, pad_top, pixel_w, pixel_h


# ---------------------------------------------------------------------------
# Kitty graphics protocol (Unicode placeholders)
# ---------------------------------------------------------------------------

KITTY_PLACEHOLDER = "\U0010EEEE"

# Combining diacritics table from the Kitty graphics protocol specification.
KITTY_DIACRITICS = (
    0x0305, 0x030D, 0x030E, 0x0310, 0x0312, 0x033D, 0x033E, 0x033F, 0x0346, 0x034A,
    0x034B, 0x034C, 0x0350, 0x0351, 0x0352, 0x0357, 0x035B, 0x0363, 0x0364, 0x0365,
    0x0366, 0x0367, 0x0368, 0x0369, 0x036A, 0x036B, 0x036C, 0x036D, 0x036E, 0x036F,
    0x0483, 0x0484, 0x0485, 0x0486, 0x0487, 0x0592, 0x0593, 0x0594, 0x0595, 0x0597,
    0x0598, 0x0599, 0x059C, 0x059D, 0x059E, 0x059F, 0x05A0, 0x05A1, 0x05A8, 0x05A9,
    0x05AB, 0x05AC, 0x05AF, 0x05C4, 0x0610, 0x0611, 0x0612, 0x0613, 0x0614, 0x0615,
    0x0616, 0x0617, 0x0657, 0x0658, 0x0659, 0x065A, 0x065B, 0x065D, 0x065E, 0x06D6,
    0x06D7, 0x06D8, 0x06D9, 0x06DA, 0x06DB, 0x06DC, 0x06DF, 0x06E0, 0x06E1, 0x06E2,
    0x06E4, 0x06E7, 0x06E8, 0x06EB, 0x06EC, 0x0730, 0x0732, 0x0733, 0x0735, 0x0736,
    0x073A, 0x073D, 0x073F, 0x0740, 0x0741, 0x0743, 0x0745, 0x0747, 0x0749, 0x074A,
    0x07EB, 0x07EC, 0x07ED, 0x07EE, 0x07EF, 0x07F0, 0x07F1, 0x07F3, 0x0816, 0x0817,
    0x0818, 0x0819, 0x081B, 0x081C, 0x081D, 0x081E, 0x081F, 0x0820, 0x0821, 0x0822,
    0x0823, 0x0825, 0x0826, 0x0827, 0x0829, 0x082A, 0x082B, 0x082C, 0x082D, 0x0951,
    0x0953, 0x0954, 0x0F82, 0x0F83, 0x0F86, 0x0F87, 0x135D, 0x135E, 0x135F, 0x17DD,
    0x193A, 0x1A17, 0x1A75, 0x1A76, 0x1A77, 0x1A78, 0x1A79, 0x1A7A, 0x1A7B, 0x1A7C,
    0x1B6B, 0x1B6D, 0x1B6E, 0x1B6F, 0x1B70, 0x1B71, 0x1B72, 0x1B73, 0x1CD0, 0x1CD1,
    0x1CD2, 0x1CDA, 0x1CDB, 0x1CE0, 0x1DC0, 0x1DC1, 0x1DC3, 0x1DC4, 0x1DC5, 0x1DC6,
    0x1DC7, 0x1DC8, 0x1DC9, 0x1DCB, 0x1DCC, 0x1DD1, 0x1DD2, 0x1DD3, 0x1DD4, 0x1DD5,
    0x1DD6, 0x1DD7, 0x1DD8, 0x1DD9, 0x1DDA, 0x1DDB, 0x1DDC, 0x1DDD, 0x1DDE, 0x1DDF,
    0x1DE0, 0x1DE1, 0x1DE2, 0x1DE3, 0x1DE4, 0x1DE5, 0x1DE6, 0x1DFE, 0x20D0, 0x20D1,
    0x20D4, 0x20D5, 0x20D6, 0x20D7, 0x20DB, 0x20DC, 0x20E1, 0x20E7, 0x20E9, 0x20F0,
    0x2CEF, 0x2CF0, 0x2CF1, 0x2DE0, 0x2DE1, 0x2DE2, 0x2DE3, 0x2DE4, 0x2DE5, 0x2DE6,
    0x2DE7, 0x2DE8, 0x2DE9, 0x2DEA, 0x2DEB, 0x2DEC, 0x2DED, 0x2DEE, 0x2DEF, 0x2DF0,
    0x2DF1, 0x2DF2, 0x2DF3, 0x2DF4, 0x2DF5, 0x2DF6, 0x2DF7, 0x2DF8, 0x2DF9, 0x2DFA,
    0x2DFB, 0x2DFC, 0x2DFD, 0x2DFE, 0x2DFF, 0xA66F, 0xA67C, 0xA67D, 0xA6F0, 0xA6F1,
    0xA8E0, 0xA8E1, 0xA8E2, 0xA8E3, 0xA8E4, 0xA8E5, 0xA8E6, 0xA8E7, 0xA8E8, 0xA8E9,
    0xA8EA, 0xA8EB, 0xA8EC, 0xA8ED, 0xA8EE, 0xA8EF, 0xA8F0, 0xA8F1, 0xAAB0, 0xAAB2,
    0xAAB3, 0xAAB7, 0xAAB8, 0xAABE, 0xAABF, 0xAAC1, 0xFE20, 0xFE21, 0xFE22, 0xFE23,
    0xFE24, 0xFE25, 0xFE26, 0x10A0F, 0x10A38, 0x1D185, 0x1D186, 0x1D187, 0x1D188, 0x1D189,
    0x1D1AA, 0x1D1AB, 0x1D1AC, 0x1D1AD, 0x1D242, 0x1D243, 0x1D244,
)


def kitty_placeholder_rows(cols: int, rows: int, image_id: int) -> list[str]:
    """Return one placeholder string per row for a virtual placement."""
    if not (0 < cols <= len(KITTY_DIACRITICS) and 0 < rows <= len(KITTY_DIACRITICS)):
        raise ValueError("image too large for Kitty placeholder encoding")
    high_index = ((image_id >> 24) & 0xFF) % len(KITTY_DIACRITICS)
    high = chr(KITTY_DIACRITICS[high_index])
    out_rows: list[str] = []
    for row in range(rows):
        row_diacritic = chr(KITTY_DIACRITICS[row])
        cells = [
            KITTY_PLACEHOLDER
            + row_diacritic
            + chr(KITTY_DIACRITICS[col])
            + high
            for col in range(cols)
        ]
        out_rows.append("".join(cells))
    return out_rows


def kitty_placeholder_color(image_id: int) -> tuple[int, int, int]:
    return ((image_id >> 16) & 0xFF, (image_id >> 8) & 0xFF, image_id & 0xFF)


def kitty_transmit_sequences(
    png: bytes, image_id: int, tmux: bool = False, chunk_size: int = 4096
) -> list[str]:
    encoded = base64.b64encode(png).decode("ascii")
    chunks = [encoded[i : i + chunk_size] for i in range(0, len(encoded), chunk_size)] or [""]
    sequences: list[str] = []
    for index, chunk in enumerate(chunks):
        more = 1 if index < len(chunks) - 1 else 0
        if index == 0:
            header = f"a=t,f=100,q=2,i={image_id},m={more}"
        else:
            header = f"m={more}"
        sequence = f"\x1b_G{header};{chunk}\x1b\\"
        sequences.append(maybe_tmux(sequence, tmux))
    return sequences


def kitty_placement_sequence(
    image_id: int, cols: int, rows: int, tmux: bool = False
) -> str:
    sequence = f"\x1b_Ga=p,i={image_id},U=1,c={cols},r={rows},q=2\x1b\\"
    return maybe_tmux(sequence, tmux)


def kitty_delete_sequence(image_id: int, tmux: bool = False) -> str:
    sequence = f"\x1b_Ga=d,i={image_id},q=2\x1b\\"
    return maybe_tmux(sequence, tmux)


# ---------------------------------------------------------------------------
# Sixel
# ---------------------------------------------------------------------------

_BAYER4 = (
    (0, 8, 2, 10),
    (12, 4, 14, 6),
    (3, 11, 1, 9),
    (15, 7, 13, 5),
)
_CUBE_LEVELS = (0, 51, 102, 153, 204, 255)
_CUBE_PERCENT = (0, 20, 40, 60, 80, 100)


def _quantize_cube(
    rgb: bytes, width: int, height: int
) -> tuple[list[tuple[int, int, int]], bytes]:
    """Pure-Python quantization to a 6x6x6 colour cube with Bayer dithering."""
    palette = [
        (_CUBE_LEVELS[r], _CUBE_LEVELS[g], _CUBE_LEVELS[b])
        for r in range(6)
        for g in range(6)
        for b in range(6)
    ]
    indices = bytearray(width * height)
    stride = width * 3
    scale = 5.0 / 255.0
    spread = (255.0 / 5.0) * 0.5
    for y in range(height):
        row = _BAYER4[y & 3]
        row_base = y * stride
        out_base = y * width
        for x in range(width):
            offset = row_base + x * 3
            delta = ((row[x & 3] + 0.5) / 16.0 - 0.5) * spread
            r = int((rgb[offset] + delta) * scale + 0.5)
            g = int((rgb[offset + 1] + delta) * scale + 0.5)
            b = int((rgb[offset + 2] + delta) * scale + 0.5)
            r = 0 if r < 0 else (5 if r > 5 else r)
            g = 0 if g < 0 else (5 if g > 5 else g)
            b = 0 if b < 0 else (5 if b > 5 else b)
            indices[out_base + x] = r * 36 + g * 6 + b
    return palette, bytes(indices)


def _quantize_pillow(
    rgb: bytes, width: int, height: int, colors: int = 216
) -> tuple[list[tuple[int, int, int]], bytes] | None:
    try:
        from PIL import Image  # type: ignore
    except Exception:
        return None
    try:
        image = Image.frombytes("RGB", (width, height), rgb)
        quantized = image.quantize(
            colors=colors,
            method=Image.Quantize.MEDIANCUT,
            dither=Image.Dither.FLOYDSTEINBERG,
        )
        raw_palette = quantized.getpalette() or []
        palette = []
        for index in range(256):
            base = index * 3
            if base + 2 < len(raw_palette):
                palette.append(
                    (
                        raw_palette[base],
                        raw_palette[base + 1],
                        raw_palette[base + 2],
                    )
                )
            else:
                palette.append((0, 0, 0))
        return palette, quantized.tobytes()
    except Exception:
        return None


def _sixel_rle(values: bytes | bytearray) -> str:
    """Run-length encode a row of 6-bit masks."""
    parts: list[str] = []
    length = len(values)
    x = 0
    while x < length:
        value = values[x]
        char = chr(63 + value)
        run = 1
        x += 1
        while x < length and values[x] == value:
            run += 1
            x += 1
        if run >= 4:
            parts.append(f"!{run}{char}")
        else:
            parts.append(char * run)
    return "".join(parts)


def encode_sixel_indices(
    palette: list[tuple[int, int, int]],
    indices: bytes,
    width: int,
    height: int,
) -> str:
    """Encode a palettized image as a Sixel DCS sequence."""
    parts: list[str] = ["\x1bPq", f'"1;1;{width};{height}']
    used = sorted(set(indices))
    for color_index in used:
        r, g, b = palette[color_index]
        parts.append(
            f"#{color_index};2;"
            f"{int(round(r * 100 / 255))};"
            f"{int(round(g * 100 / 255))};"
            f"{int(round(b * 100 / 255))}"
        )
    for y0 in range(0, height, 6):
        band_height = min(6, height - y0)
        masks: dict[int, bytearray] = {}
        for dy in range(band_height):
            row = (y0 + dy) * width
            bit = 1 << dy
            for x in range(width):
                color_index = indices[row + x]
                arr = masks.get(color_index)
                if arr is None:
                    arr = bytearray(width)
                    masks[color_index] = arr
                arr[x] |= bit
        for color_pos, (color_index, arr) in enumerate(masks.items()):
            if color_pos:
                parts.append("$")  # graphics carriage return: back to x=0
            parts.append(f"#{color_index}")
            parts.append(_sixel_rle(arr))
        if y0 + 6 < height:
            parts.append("-")
    parts.append("\x1b\\")
    return "".join(parts)


def encode_sixel(
    rgb: bytes,
    width: int,
    height: int,
    *,
    use_pillow: bool | None = None,
) -> str:
    """Encode packed RGB pixels as a Sixel DCS sequence."""
    quantized = None
    if use_pillow is not False:
        quantized = _quantize_pillow(rgb, width, height)
    if quantized is None:
        quantized = _quantize_cube(rgb, width, height)
    palette, indices = quantized
    # Trim the palette to used indices while keeping index numbering valid.
    needed = max(indices) + 1 if indices else 1
    if needed < len(palette):
        palette = palette[:needed]
    else:
        while len(palette) < needed:
            palette.append((0, 0, 0))
    return encode_sixel_indices(palette, indices, width, height)


def prepare_sixel_escape(
    art: Artwork, pixel_width: int, pixel_height: int, config: ImageConfig
) -> str:
    pixel_width = max(1, pixel_width)
    pixel_height = max(1, pixel_height)
    rgb = resize_rgb(
        art.data, art.width, art.height, pixel_width, pixel_height
    )
    sequence = encode_sixel(rgb, pixel_width, pixel_height)
    return maybe_tmux(sequence, config.tmux)


# ---------------------------------------------------------------------------
# iTerm2 inline images
# ---------------------------------------------------------------------------


def iterm2_sequence(
    png: bytes, cols: int, rows: int, tmux: bool = False
) -> str:
    encoded = base64.b64encode(png).decode("ascii")
    sequence = (
        "\x1b]1337;File=inline=1;"
        f"size={len(png)};width={cols};height={rows};"
        f"preserveAspectRatio=1:{encoded}\x07"
    )
    return maybe_tmux(sequence, tmux)
