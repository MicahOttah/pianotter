"""Custom Textual widgets for Pianotter."""

from __future__ import annotations

import random
from functools import lru_cache
from itertools import count
from typing import Callable

from rich.color import Color
from rich.console import Console, ConsoleOptions, RenderResult
from rich.measure import Measurement
from rich.segment import ControlType, Segment
from rich.style import Style
from rich.text import Text
from textual import events
from textual.message import Message
from textual.widget import Widget
from textual.widgets import Button, Static

from .artwork import Artwork, halfblock_cells, placeholder_artwork
from .terminal_image import (
    KITTY_DIACRITICS,
    ImageConfig,
    artwork_to_png,
    default_sequence_writer,
    iterm2_sequence,
    kitty_delete_sequence,
    kitty_placeholder_color,
    kitty_placeholder_rows,
    kitty_placement_sequence,
    kitty_transmit_sequences,
    prepare_sixel_escape,
    protocol_grid,
)

# A no-op Rich control code keeps Rich from stripping our raw terminal
# escape sequences when building segments.
_NULL_CONTROL = [(ControlType.CURSOR_FORWARD, 0)]


@lru_cache(maxsize=8192)
def _pixel_style(
    top: tuple[int, int, int], bottom: tuple[int, int, int]
) -> Style:
    return Style(
        color=Color.from_rgb(*top),
        bgcolor=Color.from_rgb(*bottom),
    )


class ProtocolImage:
    """Rich renderable reserving cells and emitting a graphics sequence.

    Used for Sixel and iTerm2 inline images: Textual lays out the blank
    placeholder cells, then the cursor is moved into the reserved region to
    emit the image protocol sequence and restored afterwards.

    ``repaint`` is ``(cols, rows, style)`` for Sixel.  Sixel data comes in
    6-pixel bands that can spill into the row below the image, and Konsole
    also claims one column too many and fills it with its own background.
    Those cells are painted over with blanks in the given style.  They must
    be written as spaces: erase sequences make Konsole drop the image.
    """

    def __init__(
        self,
        width: int,
        height: int,
        pad_left: int,
        pad_top: int,
        sequence: str,
        repaint: tuple[int, int, Style] | None = None,
    ) -> None:
        self.width = max(1, width)
        self.height = max(1, height)
        self.pad_left = max(0, pad_left)
        self.pad_top = max(0, pad_top)
        self.sequence = sequence
        self.repaint = repaint

    def _blank(self, row: int, col: int, count: int, style: Style) -> str:
        """Paint ``count`` cells, starting from the saved cursor position."""
        up = (self.height - 1) - row
        left = self.width - col
        return (
            "\x1b8"
            + (f"\x1b[{up}A" if up > 0 else "")
            + (f"\x1b[{left}D" if left > 0 else "")
            + style.render(" " * count)
        )

    def _repaint_sequence(self) -> str:
        if self.repaint is None:
            return ""
        cols, rows, style = self.repaint
        right = self.pad_left + cols
        below = self.pad_top + rows
        parts: list[str] = []
        if right < self.width:
            parts.extend(
                self._blank(row, right, 1, style)
                for row in range(self.pad_top, min(below, self.height))
            )
        if below < self.height:
            count = min(cols + 1, self.width - self.pad_left)
            parts.append(self._blank(below, self.pad_left, count, style))
        return "".join(parts)

    def __rich_console__(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        row = " " * self.width
        # Emit height-1 full lines, then keep the final row and the graphics
        # escape sequences on the last strip line so Textual's height crop
        # keeps them.
        for _ in range(self.height - 1):
            yield Segment(row + "\n")
        yield Segment(row)
        yield Segment("\x1b7", control=_NULL_CONTROL)
        move_up = (self.height - 1) - self.pad_top
        if move_up > 0:
            yield Segment(f"\x1b[{move_up}A", control=_NULL_CONTROL)
        move_left = self.width - self.pad_left
        if move_left > 0:
            yield Segment(f"\x1b[{move_left}D", control=_NULL_CONTROL)
        yield Segment(self.sequence, control=_NULL_CONTROL)
        repaint = self._repaint_sequence()
        if repaint:
            yield Segment(repaint, control=_NULL_CONTROL)
        yield Segment("\x1b8", control=_NULL_CONTROL)


class _ProtocolStyled:
    """Apply a base style while preserving Rich's control-segment flag.

    Textual's own style wrapper recreates segments without the ``control``
    field, which makes Rich treat raw terminal escape sequences as printable
    text (and crop them).  This wrapper keeps control segments marked.
    """

    def __init__(self, renderable: ProtocolImage, style: Style) -> None:
        self.renderable = renderable
        self.style = style

    def __rich_console__(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        base_style = console.get_style(self.style)
        for text, style, control in console.render(self.renderable, options):
            if control:
                yield Segment(
                    text,
                    style if style is not None else base_style,
                    control,
                )
            else:
                combined = (
                    base_style + style if style is not None else base_style
                )
                yield Segment(text, combined, None)

    def __rich_measure__(
        self, console: Console, options: ConsoleOptions
    ) -> Measurement:
        return Measurement.get(console, options, self.renderable)


class AlbumArt(Widget):
    """Renders album art, using a terminal graphics protocol or half blocks."""

    DEFAULT_CSS = """
    AlbumArt {
        width: 1fr;
        height: 1fr;
        background: transparent;
    }
    """

    _kitty_id_counter = count(random.randint(1, 0xFFFFF0))

    def __init__(
        self,
        *,
        image_config: ImageConfig | None = None,
        sequence_writer: Callable[[str], None] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self._image_config = image_config or ImageConfig()
        self._writer = sequence_writer or default_sequence_writer()
        self._art: Artwork | None = None
        self._seed = "Pianotter"
        self._loading = False
        self._kitty_id: int | None = None
        self._kitty_key: tuple | None = None
        self._png_key: tuple | None = None
        self._png_bytes: bytes | None = None
        self._escape_key: tuple | None = None
        self._escape_sequence: str | None = None

    @property
    def image_config(self) -> ImageConfig:
        return self._image_config

    @property
    def loading(self) -> bool:
        return self._loading

    @property
    def kitty_image_id(self) -> int | None:
        return self._kitty_id

    def _next_kitty_id(self) -> int:
        image_id = next(AlbumArt._kitty_id_counter) & 0xFFFFFF
        return image_id or 1

    def _png_for(self, art: Artwork) -> bytes:
        key = (id(art), art.width, art.height, len(art.data))
        if self._png_key == key and self._png_bytes is not None:
            return self._png_bytes
        data = artwork_to_png(art)
        self._png_key = key
        self._png_bytes = data
        return data

    def _cleanup_kitty(self) -> None:
        if self._kitty_id is not None:
            try:
                self._writer(
                    kitty_delete_sequence(
                        self._kitty_id, tmux=self._image_config.tmux
                    )
                )
            except Exception:
                pass
        self._kitty_id = None
        self._kitty_key = None

    def _invalidate(self) -> None:
        self._cleanup_kitty()
        self._png_key = None
        self._png_bytes = None
        self._escape_key = None
        self._escape_sequence = None

    def cleanup(self) -> None:
        self._cleanup_kitty()

    def show_placeholder(self, seed: str, loading: bool = False) -> None:
        seed = seed or "Pianotter"
        if self._art is None and self._seed == seed and self._loading == loading:
            return
        self._invalidate()
        self._seed = seed
        self._art = None
        self._loading = loading
        self.refresh()

    def show_artwork(self, art: Artwork | None) -> None:
        if self._art is art and not self._loading:
            return
        self._invalidate()
        self._loading = False
        self._art = art
        self.refresh()

    def on_resize(self, event) -> None:  # noqa: ANN001
        self.refresh()

    def on_unmount(self) -> None:
        self._cleanup_kitty()

    def post_render(self, renderable, base_style):
        # Textual's default post_render wraps the renderable in a style proxy
        # that drops Rich's ``control`` flag.  Keep ProtocolImage unwrapped so
        # its graphics escape sequences are passed through intact.
        if isinstance(renderable, ProtocolImage):
            return _ProtocolStyled(renderable, base_style)
        return super().post_render(renderable, base_style)

    def _artwork_or_placeholder(self) -> Artwork:
        if self._art is not None:
            return self._art
        size = 128 if self._image_config.protocol == "halfblock" else 160
        return placeholder_artwork(self._seed, size)

    def _render_halfblock(self, art: Artwork, width: int, height: int) -> Text:
        # Keep the image square in pixel space: one cell is 1 pixel wide and
        # 2 pixels tall (upper half block with foreground + background).
        pixel_size = min(width, height * 2)
        if pixel_size < 2:
            return Text("")
        cols = pixel_size
        rows = (pixel_size + 1) // 2
        cells = halfblock_cells(art, cols, rows)
        pad = max(0, (width - cols) // 2)
        text = Text(no_wrap=True)
        pad_str = " " * pad
        for row_index, row in enumerate(cells):
            if pad:
                text.append(pad_str)
            for top, bottom in row:
                text.append("▀", style=_pixel_style(top, bottom))
            if row_index < len(cells) - 1:
                text.append("\n")
        return text

    def _render_kitty(self, art: Artwork, width: int, height: int) -> Text:
        cfg = self._image_config
        (
            cols_cells,
            rows_cells,
            pad_left,
            pad_top,
            _pixel_w,
            _pixel_h,
        ) = protocol_grid(width, height, cfg.cell_width, cfg.cell_height)
        if cols_cells > len(KITTY_DIACRITICS) or rows_cells > len(KITTY_DIACRITICS):
            return self._render_halfblock(art, width, height)
        key = (id(art), cols_cells, rows_cells)
        if self._kitty_key != key or self._kitty_id is None:
            self._cleanup_kitty()
            image_id = self._next_kitty_id()
            png = self._png_for(art)
            for sequence in kitty_transmit_sequences(
                png, image_id, tmux=cfg.tmux
            ):
                self._writer(sequence)
            self._writer(
                kitty_placement_sequence(
                    image_id, cols_cells, rows_cells, tmux=cfg.tmux
                )
            )
            self._kitty_id = image_id
            self._kitty_key = key
        assert self._kitty_id is not None
        rows = kitty_placeholder_rows(
            cols_cells, rows_cells, self._kitty_id
        )
        color = kitty_placeholder_color(self._kitty_id)
        style = Style(color=Color.from_rgb(*color))
        text = Text(no_wrap=True)
        for _ in range(pad_top):
            text.append("\n")
        pad = " " * pad_left
        for index, row in enumerate(rows):
            if pad:
                text.append(pad)
            text.append(row, style=style)
            if index < len(rows) - 1:
                text.append("\n")
        return text

    def _render_escape_protocol(
        self, art: Artwork, width: int, height: int
    ) -> ProtocolImage:
        cfg = self._image_config
        # Keep a spare column and row for the cells a Sixel image can spill
        # into, so that they never belong to a neighbouring widget.
        spare = 1 if cfg.protocol == "sixel" else 0
        (
            cols_cells,
            rows_cells,
            pad_left,
            pad_top,
            pixel_w,
            pixel_h,
        ) = protocol_grid(
            width - spare, height - spare, cfg.cell_width, cfg.cell_height
        )
        key = (id(art), cols_cells, rows_cells, cfg.protocol)
        if key == self._escape_key and self._escape_sequence is not None:
            sequence = self._escape_sequence
        else:
            if cfg.protocol == "sixel":
                sequence = prepare_sixel_escape(
                    art, pixel_w, pixel_h, cfg
                )
            else:
                png = self._png_for(art)
                sequence = iterm2_sequence(
                    png, cols_cells, rows_cells, tmux=cfg.tmux
                )
            self._escape_key = key
            self._escape_sequence = sequence
        repaint = None
        if spare:
            background = Style(bgcolor=self.background_colors[1].rich_color)
            repaint = (cols_cells, rows_cells, background)
        return ProtocolImage(
            width, height, pad_left, pad_top, sequence, repaint
        )

    def render(self):
        width = self.size.width
        height = self.size.height
        if width <= 0 or height <= 0:
            return Text("")
        art = self._artwork_or_placeholder()
        protocol = self._image_config.protocol
        if protocol == "kitty":
            return self._render_kitty(art, width, height)
        if protocol in ("sixel", "iterm2"):
            return self._render_escape_protocol(art, width, height)
        return self._render_halfblock(art, width, height)


class SeekBar(Widget):
    """Progress bar with download status; click to change the position."""

    DEFAULT_CSS = """
    SeekBar {
        height: 1;
        width: 1fr;
    }
    """

    PLAYED = Style(color="#7aa2f7")
    BUFFERED = Style(color="#4a5578")
    EMPTY = Style(color="#232a3b")

    class Seek(Message):
        """Posted when the user selects a position (in seconds)."""

        def __init__(self, position: int) -> None:
            super().__init__()
            self.position = position

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.played = 0
        self.duration = 0
        self.buffered: int | None = None

    def update(self, played: int, duration: int, buffered: int | None) -> None:
        values = (played, duration, buffered)
        if values != (self.played, self.duration, self.buffered):
            self.played, self.duration, self.buffered = values
            self.refresh()

    def _cells(self, seconds: int | None) -> int:
        if not seconds or self.duration <= 0:
            return 0
        share = min(1.0, max(0.0, seconds / self.duration))
        return int(share * self.size.width)

    def render(self) -> Text:
        width = self.size.width
        played = self._cells(self.played)
        buffered = max(played, self._cells(self.buffered))
        text = Text(no_wrap=True, end="")
        text.append("━" * played, style=self.PLAYED)
        text.append("━" * (buffered - played), style=self.BUFFERED)
        text.append("━" * (width - buffered), style=self.EMPTY)
        return text

    def on_click(self, event: events.Click) -> None:
        if self.duration <= 0 or self.size.width <= 0:
            return
        event.stop()
        self.post_message(
            self.Seek(int(event.x * self.duration / self.size.width))
        )


class WrappedText(Widget):
    """Text that ends with an ellipsis if it needs more rows than max-height."""

    def __init__(self, text: str = "", **kwargs) -> None:
        super().__init__(**kwargs)
        self.text = text

    def update(self, text: str) -> None:
        if text != self.text:
            self.text = text
            self.refresh(layout=True)

    def _rows(self, width: int) -> list[Text]:
        limit = self.styles.max_height
        rest = " ".join(self.text.split())
        rows: list[Text] = []
        while rest and width > 0:
            if limit is not None and len(rows) + 1 >= limit.value:
                last = Text(rest)
                last.truncate(width, overflow="ellipsis")
                rows.append(last)
                break
            row = Text(rest).wrap(self.app.console, width)[0]
            row.rstrip()
            rows.append(row)
            rest = rest[len(row) :].lstrip()
        return rows or [Text("")]

    def get_content_height(self, container, viewport, width: int) -> int:
        return len(self._rows(width))

    def render(self) -> Text:
        return Text("\n", no_wrap=True).join(self._rows(self.size.width))


class AudioFormat(Widget):
    """Spreads ``AAC, 64 kbps, 44.1 kHz, mono`` evenly over its width."""

    STYLES = {"mono": "bold #ff3b3b", "stereo": "#9ece6a"}
    OTHER = "#8b93a7"

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.format = ""

    def update(self, audio_format: str) -> None:
        if audio_format != self.format:
            self.format = audio_format
            self.refresh()

    def render(self) -> Text:
        if not self.format:
            return Text("")
        *parts, channels = self.format.split(", ")
        # mono is what matters, so it comes first and stands out
        name = channels.upper() if channels == "mono" else channels.capitalize()
        items = [Text(name, style=self.STYLES.get(channels, self.OTHER))]
        items += [Text(part, style=self.OTHER) for part in parts]
        width = self.size.width
        used = sum(item.cell_len for item in items)
        gaps = len(items) - 1
        if gaps and used + 2 * gaps > width:
            # two columns of the same width
            rows = [items[index : index + 2] for index in range(0, len(items), 2)]
            for row in rows:
                row[0].pad_right(max(1, width // 2 - row[0].cell_len))
            lines = [Text().join(row) for row in rows]
            return Text("\n", no_wrap=True).join(lines)
        line = Text(no_wrap=True)
        free = width - used
        for index, item in enumerate(items):
            if index:
                # spread what cannot be divided evenly
                line.append(" " * (free * index // gaps - free * (index - 1) // gaps))
            line.append_text(item)
        return line


LEVEL_STYLES = {
    "info": ("·", "#8b93a7"),
    "cmd": ("›", "#7aa2f7"),
    "error": ("✗", "#f7768e"),
    "warn": ("!", "#e0af68"),
    "stderr": ("!", "#bb9af7"),
    "raw": ("·", "#565f73"),
}


class ActivityLog(Widget):
    """Small scrolling view of recent pianobar / app messages."""

    DEFAULT_CSS = """
    ActivityLog {
        height: 1fr;
        width: 1fr;
        background: transparent;
        overflow: hidden;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.entries: list[tuple[str, str]] = []

    def add_entry(self, level: str, text: str) -> None:
        self.entries.append((level, text))
        if len(self.entries) > 200:
            del self.entries[: len(self.entries) - 200]
        self.refresh()

    def on_resize(self, event) -> None:  # noqa: ANN001
        self.refresh()

    def _wrap(self, level: str, text: str) -> list[Text]:
        symbol, color = LEVEL_STYLES.get(level, ("·", "#8b93a7"))
        style = Style(color=Color.parse(color))
        width = max(8, self.size.width) - 2
        rows = Text(text.expandtabs(4), style=style).wrap(self.app.console, width)
        return [
            Text(f"{symbol} " if index == 0 else "  ", style=style).append_text(row)
            for index, row in enumerate(rows)
        ]

    def render(self) -> Text:
        height = max(1, self.size.height)
        rows: list[Text] = []
        for level, text in reversed(self.entries):
            rows[:0] = self._wrap(level, text)
            if len(rows) >= height:
                break
        return Text("\n", no_wrap=True).join(rows[-height:])


class CompactButton(Button):
    """A borderless one-line Button.

    ``line-pad: 0`` cannot be written in the stylesheet (the CSS parser
    rejects zero for integer properties), so it is applied to the widget
    style directly.
    """

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("compact", True)
        super().__init__(*args, **kwargs)
        self.styles.line_pad = 0


class StaticText(Static):
    """Static with wrapping disabled for single-line bars."""

    DEFAULT_CSS = """
    StaticText {
        width: 1fr;
        height: 1;
    }
    """
