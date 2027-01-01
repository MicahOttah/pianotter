"""The Pianotter Textual application."""

from __future__ import annotations

import asyncio
import datetime as _dt
import time
from importlib import resources

from rich.markup import escape as rich_escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (
    DataTable,
    Input,
    OptionList,
    Select,
    Static,
    Switch,
    TabbedContent,
    TabPane,
)
from textual.widgets.option_list import Option

from . import APP_NAME, __version__
from .artwork import FETCH_TIMEOUT, Artwork, load_artwork, placeholder_artwork
from .backend import Backend
from .models import (
    RATING_BAN,
    RATING_LOVE,
    RATING_NONE,
    RATING_TIRED,
    ConfigValues,
    WizardState,
)
from .modals import (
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
    _station_option_text,
)
from .lyrics import (
    LYRICS_CREDIT,
    DemoLyricsClient,
    LyricsResult,
    PandoraLyricsClient,
    saved_credentials,
)
from .options import CONFIG_OPTIONS, NETWORK, PLAYBACK, SERVER
from .paths import Paths
from .pconfig import PianobarConfig, update_config_from_values
from .terminal_image import ImageConfig
from .widgets import (
    ActivityLog,
    AlbumArt,
    AudioFormat,
    CompactButton as Button,
    SeekBar,
    WrappedText,
)

CSS_PATH_TEXT = "style.tcss"


def _load_css() -> str:
    try:
        return (
            resources.files("pianotter")
            .joinpath(CSS_PATH_TEXT)
            .read_text(encoding="utf-8")
        )
    except Exception:
        from pathlib import Path

        return (Path(__file__).with_name(CSS_PATH_TEXT)).read_text(
            encoding="utf-8"
        )


def _fmt_time(seconds: int | float) -> str:
    seconds = max(0, int(seconds))
    minutes, secs = divmod(seconds, 60)
    if minutes >= 60:
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _rating_text(rating: int) -> str:
    if rating == RATING_LOVE:
        return "♥ Loved"
    if rating == RATING_BAN:
        return "⊘ Banned"
    if rating == RATING_TIRED:
        return "zZ Tired"
    return ""


STATUS_LABELS = {
    "starting": ("◌", "Starting"),
    "logging_in": ("◌", "Logging in"),
    "loading": ("◌", "Loading stations"),
    "selecting_station": ("◌", "Choose a station"),
    "no_stations": ("◌", "No stations"),
    "playing": ("▶", "Playing"),
    "paused": ("❚❚", "Paused"),
    "buffering": ("◌", "Tuning"),
    "needs_setup": ("✗", "Setup needed"),
    "error": ("✗", "Error"),
    "stopped": ("■", "Stopped"),
}


class Pianotter(App):
    TITLE = APP_NAME
    SUB_TITLE = f"v{__version__} · pianobar"
    ENABLE_COMMAND_PALETTE = False
    CSS = _load_css()

    BINDINGS = [
        Binding("q", "quit_app", "Quit", show=False),
        Binding("ctrl+c", "force_quit", "Quit", show=False, priority=True),
        Binding("1", "show_player", "Player", show=False),
        Binding("2", "show_history", "History", show=False),
        Binding("3", "show_settings", "Settings", show=False),
        Binding("space", "toggle_pause", "Pause", show=False),
        Binding("n", "next_song", "Next", show=False),
        Binding("comma,less_than_sign", "seek(-10)", "Back 10 s", show=False),
        Binding("full_stop,greater_than_sign", "seek(10)", "Forward 10 s", show=False),
        Binding("l", "love_song", "Love", show=False),
        Binding("b", "ban_song", "Ban", show=False),
        Binding("t", "tired_song", "Tired", show=False),
        Binding("m", "bookmark_song", "Bookmark", show=False),
        Binding("M", "bookmark_artist", "Bookmark artist", show=False),
        Binding("e", "explain_song", "Explain", show=False),
        Binding("dollar_sign", "song_debug", "Song debug info", show=False),
        Binding("z", "sleep_timer", "Sleep", show=False),
        Binding("minus", "volume_down", "Vol -", show=False),
        Binding("plus", "volume_up", "Vol +", show=False),
        Binding("0", "volume_reset", "Vol reset", show=False),
        Binding("c", "new_station", "New station", show=False),
        Binding("a", "add_music", "Add music", show=False),
        Binding("r", "rename_station", "Rename station", show=False),
        Binding("d", "delete_station", "Delete station", show=False),
        Binding("x", "quickmix", "QuickMix", show=False),
        Binding("v", "create_from_song", "Station from song", show=False),
        Binding("f", "focus_stations", "Focus stations", show=False),
        Binding("h", "show_history", "History", show=False),
        Binding("question_mark", "help", "Help", show=False),
        Binding("ctrl+r", "restart_pianobar", "Restart", show=False),
        Binding("escape", "leave_field", "Leave field", show=False),
    ]

    def __init__(
        self,
        backend: Backend,
        paths: Paths,
        art_loader=None,
        image_config: ImageConfig | None = None,
        image_writer=None,
        lyrics_client=None,
    ) -> None:
        super().__init__()
        self.backend = backend
        self.paths = paths
        self._image_config = image_config or ImageConfig()
        self._image_writer = image_writer
        self._art_loader = art_loader or load_artwork
        self._art_cache: dict[str, Artwork] = {}
        self._art_key = ""
        self._art_task: asyncio.Task | None = None
        if lyrics_client is None:
            if backend.is_demo:
                lyrics_client = DemoLyricsClient()
            else:
                lyrics_client = PandoraLyricsClient(
                    credentials=lambda: saved_credentials(
                        self.paths.pianobar_config
                    )
                )
        self._lyrics_client = lyrics_client
        self._lyrics_enabled = backend.lyrics_enabled
        self._lyrics_saved_credentials = backend.lyrics_saved_credentials
        self._lyrics_cache: dict[tuple[str, bool], LyricsResult] = {}
        self._lyrics_key = ""
        self._lyrics_result: LyricsResult | None = None
        self._lyrics_task: asyncio.Task | None = None
        self._lyrics_loading = False
        self._lyrics_sig: tuple | None = None
        self._stations_sig: tuple | None = None
        self._station_names: list[str] = []
        self._history_sig: tuple | None = None
        self._history_tab_sig: tuple | None = None
        self._queue_sig: tuple | None = None
        self._sleep_deadline: float | None = None
        self._settings_clear_password = False
        self._last_explanation = ""
        self._quitting = False
        self._stopped = False
        self._tick_handle = None

    # ------------------------------------------------------------------
    # Compose
    # ------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static("◆ PIANOTTER", id="topbar-title")
            yield Static("", id="topbar-status")

        with TabbedContent(initial="tab-player", id="tabs"):
            with TabPane("Player", id="tab-player"):
                with Horizontal(id="player-body"):
                    with Vertical(id="player-left"):
                        with Vertical(id="now-playing"):
                            with Horizontal(id="np-top"):
                                with Vertical(id="np-art-wrap"):
                                    yield AlbumArt(
                                        id="album-art",
                                        image_config=self._image_config,
                                        sequence_writer=self._image_writer,
                                    )
                                with Vertical(id="np-meta"):
                                    yield WrappedText("Nothing playing", id="np-title")
                                    yield Static("", id="np-artist")
                                    yield WrappedText(id="np-album")
                                    yield Static("", id="np-station")
                                    yield Static("", id="np-rating")
                                    yield Static("", id="np-time")
                                    yield SeekBar(id="np-progress")
                                    yield AudioFormat(id="np-format")
                            with Horizontal(id="np-controls"):
                                yield Button("Pause", id="btn-pause")
                                yield Button("Next", id="btn-next")
                                yield Button("Vol -", id="btn-vol-down")
                                yield Button("Vol +", id="btn-vol-up")
                                yield Button("Sleep", id="btn-sleep")
                            with Horizontal(id="np-controls2"):
                                yield Button("Love", id="btn-love")
                                yield Button("Ban", id="btn-ban")
                                yield Button("Tired", id="btn-tired")
                                yield Button("Bookmark", id="btn-bookmark")
                                yield Button("Explain", id="btn-explain")
                        with Vertical(id="queue-panel", classes="panel"):
                            with Horizontal(classes="panel-head"):
                                yield Static(
                                    "UP NEXT",
                                    classes="panel-title",
                                    id="queue-title",
                                )
                                yield Static("", id="queue-count", classes="panel-meta")
                                yield Static("", id="lyrics-meta", classes="panel-meta hidden")
                            yield Static("", id="queue-list", classes="panel-body")
                            with VerticalScroll(id="lyrics-scroll", classes="hidden"):
                                yield Static("", id="lyrics-text", classes="lyrics-text")
                    with Vertical(id="player-right"):
                        with Vertical(id="station-panel", classes="panel"):
                            with Horizontal(classes="panel-head"):
                                yield Static("STATIONS", classes="panel-title")
                                yield Static(
                                    "", id="station-count", classes="panel-meta"
                                )
                            yield OptionList(
                                id="station-list", compact=True, markup=False
                            )
                            with Horizontal(classes="button-row"):
                                yield Button("New", id="btn-new-station")
                                yield Button("Rename", id="btn-rename-station")
                                yield Button("Delete", id="btn-delete-station")
                            with Horizontal(classes="button-row"):
                                yield Button("Add music", id="btn-add-music")
                                yield Button("QuickMix", id="btn-quickmix")
                        with Vertical(id="activity-panel", classes="panel"):
                            with Horizontal(classes="panel-head"):
                                yield Static("ACTIVITY", classes="panel-title")
                            yield ActivityLog(id="activity-log")

            with TabPane("History", id="tab-history"):
                with Vertical(id="history-pane"):
                    with Horizontal(classes="pane-head"):
                        yield Static("Play history", classes="pane-title")
                        yield Static("", id="history-count", classes="pane-meta")
                        yield Button(
                            "Clear", id="btn-clear-history", variant="error"
                        )
                    yield DataTable(
                        id="history-table",
                        cursor_type="row",
                        zebra_stripes=True,
                    )
                    yield Static(
                        "No songs played yet. Start a station and your history will appear here.",
                        id="history-empty",
                    )

            with TabPane("Settings", id="tab-settings"):
                with Horizontal(classes="form-buttons", id="settings-actions"):
                    yield Button("Save", id="btn-save")
                    yield Button(
                        "Save & restart",
                        id="btn-save-restart",
                        variant="primary",
                    )
                    yield Button("Reload", id="btn-reload")
                    yield Button("Restart pianobar", id="btn-restart")
                with TabbedContent(id="settings-tabs"):
                    with TabPane("Account", id="settings-account"):
                        with VerticalScroll(classes="settings-scroll"):
                            with Horizontal(classes="form-row"):
                                yield Static("Email", classes="form-label")
                                yield Input(
                                    placeholder="you@example.com",
                                    id="set-user",
                                    classes="form-input",
                                )
                            with Horizontal(classes="form-row"):
                                yield Static("Password", classes="form-label")
                                yield Input(
                                    password=True,
                                    placeholder="No password saved",
                                    id="set-password",
                                    classes="form-input",
                                )
                            yield Static(
                                "", id="set-password-status", classes="form-status"
                            )
                            with Horizontal(classes="form-row"):
                                yield Static(
                                    "Password command", classes="form-label"
                                )
                                yield Input(
                                    placeholder="e.g. gpg --decrypt ~/.config/pianobar/password.gpg",
                                    id="set-password-command",
                                    classes="form-input",
                                )
                            yield Static(
                                "password_command is an alternative to storing a plaintext password; "
                                "pianobar prefers password when both are set.",
                                classes="form-hint",
                            )
                            with Horizontal(classes="form-row"):
                                yield Static("", classes="form-label")
                                yield Button(
                                    "Clear saved password",
                                    id="btn-clear-password",
                                )
                    with TabPane("Playback", id="settings-playback"):
                        with VerticalScroll(classes="settings-scroll"):
                            with Horizontal(classes="form-row"):
                                yield Static("Audio quality", classes="form-label")
                                yield Select(
                                    [
                                        ("High (192 kbps)", "high"),
                                        ("Medium (128 kbps)", "medium"),
                                        ("Low (64 kbps)", "low"),
                                    ],
                                    allow_blank=False,
                                    value="high",
                                    id="set-quality",
                                    classes="form-select",
                                    compact=True,
                                )
                            with Horizontal(classes="form-row"):
                                yield Static("Volume (dB)", classes="form-label")
                                yield Input(
                                    placeholder="0",
                                    id="set-volume",
                                    classes="form-input",
                                )
                            with Horizontal(classes="form-row"):
                                yield Static("History size", classes="form-label")
                                yield Input(
                                    placeholder="5",
                                    id="set-history",
                                    classes="form-input",
                                )
                            with Horizontal(classes="form-row"):
                                yield Static("Gain multiplier", classes="form-label")
                                yield Input(
                                    placeholder="1.0",
                                    id="set-gain",
                                    classes="form-input",
                                )
                            with Horizontal(classes="form-row"):
                                yield Static("Auto-select station", classes="form-label")
                                yield Switch(
                                    value=True,
                                    id="set-autoselect",
                                    classes="form-switch",
                                )
                            yield Static(
                                "Auto-select picks a station automatically when filtering leaves one match.",
                                classes="form-hint",
                            )
                            yield from self._option_rows(PLAYBACK)
                            with Horizontal(classes="form-row"):
                                yield Static("Station sort order", classes="form-label")
                                yield Select(
                                    [
                                        ("Name (A-Z)", "name_az"),
                                        ("Name (Z-A)", "name_za"),
                                        ("QuickMix last, A-Z", "quickmix_01_name_az"),
                                        ("QuickMix last, Z-A", "quickmix_01_name_za"),
                                        ("QuickMix first, A-Z", "quickmix_10_name_az"),
                                        ("QuickMix first, Z-A", "quickmix_10_name_za"),
                                    ],
                                    allow_blank=False,
                                    value="name_az",
                                    id="set-sort",
                                    classes="form-select",
                                    compact=True,
                                )
                    with TabPane("Lyrics", id="settings-lyrics"):
                        with VerticalScroll(classes="settings-scroll"):
                            with Horizontal(classes="form-row"):
                                yield Static("Show lyrics", classes="form-label")
                                yield Switch(
                                    value=self._lyrics_enabled,
                                    id="set-lyrics",
                                    classes="form-switch",
                                )
                            yield Static(
                                "Show lyrics for the current song in place of Up Next when "
                                "Pandora has them. Off by default and saved immediately.",
                                classes="form-hint",
                            )
                            with Horizontal(classes="form-row"):
                                yield Static(
                                    "Use saved account", classes="form-label"
                                )
                                yield Switch(
                                    value=self._lyrics_saved_credentials,
                                    id="set-lyrics-account",
                                    classes="form-switch",
                                )
                            yield Static(
                                "Sign in to the lyrics service with the email and password "
                                "(or password_command) saved for pianobar. When off, an "
                                "anonymous session is used. Falls back to anonymous if the "
                                "account login fails. Saved immediately.",
                                classes="form-hint",
                            )
                            yield Static(
                                "Lyrics come from Pandora's lyrics service and are provided "
                                "by LyricFind when available.",
                                classes="form-hint",
                            )
                    with TabPane("Network", id="settings-network"):
                        with VerticalScroll(classes="settings-scroll"):
                            with Horizontal(classes="form-row"):
                                yield Static("HTTP proxy", classes="form-label")
                                yield Input(
                                    placeholder="http://host:port",
                                    id="set-proxy",
                                    classes="form-input",
                                )
                            with Horizontal(classes="form-row"):
                                yield Static("Control proxy", classes="form-label")
                                yield Input(
                                    placeholder="http://user:pass@host:port (for Pandora RPC)",
                                    id="set-control-proxy",
                                    classes="form-input",
                                )
                            yield from self._option_rows(NETWORK)
                    with TabPane("Advanced", id="settings-advanced"):
                        with VerticalScroll(classes="settings-scroll"):
                            yield Static(
                                "Leave these empty unless pianobar can no longer log in.",
                                classes="form-hint",
                            )
                            yield from self._option_rows(SERVER)
                            yield Static("Configuration file", classes="section-title")
                            yield Static(str(self.paths.pianobar_config), id="settings-path", classes="form-hint")
                            yield Static(
                                "Pianotter launches pianobar with a private copy of this config so its "
                                "FIFO, event hook, key bindings and message formats stay wired to the TUI. "
                                "Your file is only changed when you save here.",
                                classes="settings-note",
                            )

        yield Static("", id="statusbar")

    @staticmethod
    def _option_rows(section: str) -> ComposeResult:
        for option in CONFIG_OPTIONS:
            if option.section != section:
                continue
            with Horizontal(classes="form-row"):
                yield Static(option.label, classes="form-label")
                yield Input(
                    placeholder=option.placeholder,
                    id=option.widget_id,
                    classes="form-input",
                )
            if option.hint:
                yield Static(option.hint, classes="form-hint")

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def on_mount(self) -> None:
        self.backend.log(
            "info", f"Image renderer: {self._image_config.protocol}"
        )
        self._wire_backend()
        self._load_settings_form()
        self._refresh_all()
        self._apply_responsive_classes()
        for level, text in self.backend.logs:
            self._q("#activity-log", ActivityLog).add_entry(level, text)
        self._tick_handle = self.set_interval(1.0, self._on_tick)
        await self.backend.start()
        self._refresh_all()
        if self.backend.status == "needs_setup":
            self._show_settings(focus_user=True)
        elif self.backend.status == "no_stations":
            self._open_station_picker()
        self.call_after_refresh(self._maybe_update_art)

    def _wire_backend(self) -> None:
        backend = self.backend
        backend.on_state = self._on_backend_state
        backend.on_time = self._on_backend_time
        backend.on_log = self._on_backend_log
        backend.on_event = self._on_backend_event
        backend.on_wizard = self._on_backend_wizard
        backend.on_history = self._on_backend_history

    async def on_unmount(self) -> None:
        if self._art_task is not None:
            self._art_task.cancel()
        if self._lyrics_task is not None:
            self._lyrics_task.cancel()
        if not self._stopped:
            self._stopped = True
            try:
                await self.backend.stop()
            except Exception:
                pass

    def on_resize(self, event) -> None:  # noqa: ANN001
        size = getattr(event, "size", None)
        if size is not None:
            self._apply_responsive_classes(size.width, size.height)
        else:
            self._apply_responsive_classes()

    def _apply_responsive_classes(
        self, width: int | None = None, height: int | None = None
    ) -> None:
        try:
            screen = self.screen
        except Exception:
            return
        if width is None or height is None:
            width, height = self.size.width, self.size.height
        screen.set_class(height < 28, "compact")
        screen.set_class(width < 96, "narrow")
        screen.set_class(self._lyrics_enabled, "lyrics-mode")

    # ------------------------------------------------------------------
    # Modal helper
    # ------------------------------------------------------------------

    def _modal_open(self) -> bool:
        return isinstance(self.screen, ModalScreen)

    def _q(self, selector, expect_type=None):
        """Query a widget on the base screen even while a modal is open.

        App.query_one searches the *current* screen, which is the modal while
        one is displayed; background state updates must still reach the main
        screen widgets.
        """
        stack = getattr(self, "screen_stack", None)
        if stack:
            base = stack[0]
            try:
                if expect_type is None:
                    return base.query_one(selector)
                return base.query_one(selector, expect_type)
            except Exception:
                pass
        if expect_type is None:
            return self.query_one(selector)
        return self.query_one(selector, expect_type)

    # ------------------------------------------------------------------
    # Backend callbacks
    # ------------------------------------------------------------------

    def _on_backend_state(self) -> None:
        self._refresh_all()

    def _on_backend_time(self) -> None:
        self._refresh_progress()
        self._refresh_time()

    def _on_backend_log(self, level: str, text: str) -> None:
        try:
            self._q("#activity-log", ActivityLog).add_entry(level, text)
        except Exception:
            pass

    def _on_backend_history(self) -> None:
        self._history_sig = None
        self._refresh_history()

    def _on_backend_event(self, name: str, fields: dict[str, str]) -> None:
        if name == "need_station":
            self._open_station_picker()
        elif name == "no_stations":
            self._open_station_picker()
        elif name == "station_ready":
            if isinstance(self.screen, StationPickerModal):
                self.screen.dismiss(None)
            self._refresh_all()
        elif name == "songstart":
            self._maybe_update_art()
            self._maybe_update_lyrics()
        elif name == "song_debug":
            if not self._modal_open():
                self.push_screen(SongDebugModal(fields.get("text", "")))
        elif name == "explain":
            self._last_explanation = fields.get("text", "")
            if isinstance(self.screen, ExplainModal):
                self.screen.set_text(self._last_explanation or "No explanation provided.")
        elif name == "error":
            if self.backend.current_station is None and self.backend.status in (
                "selecting_station",
                "buffering",
            ):
                self.call_after_refresh(self._maybe_prompt_station)
        elif name == "login_failed":
            self.notify(
                "Pandora login failed. Check your credentials in Settings (3).",
                title=APP_NAME,
                severity="error",
            )
        elif name == "process_exit":
            if not self._quitting:
                self.notify(
                    "pianobar exited. Press ctrl+r to restart.",
                    title=APP_NAME,
                    severity="warning",
                )
            self._refresh_all()

    def _on_backend_wizard(self, wizard: WizardState | None) -> None:
        if wizard is None:
            return
        if wizard.step == "done":
            message = wizard.message or "Done."
            self.notify(message, title=APP_NAME)
            if isinstance(self.screen, CreateWizardModal):
                self.screen.dismiss(None)
            self.backend.clear_wizard()
            self.call_after_refresh(self._maybe_prompt_station)
            return
        if isinstance(self.screen, CreateWizardModal):
            self.screen.show_wizard(wizard)
        elif not self._modal_open():
            modal = CreateWizardModal(self.backend, wizard.kind)
            self.push_screen(modal, self._on_wizard_dismissed)
            self.call_after_refresh(modal.show_wizard, wizard)

    def _on_wizard_dismissed(self, result) -> None:
        if self.backend.wizard is not None and self.backend.wizard.step in (
            "done",
            "error",
        ):
            self.backend.clear_wizard()
        if self.backend.wizard is None:
            self.call_after_refresh(self._maybe_prompt_station)

    # ------------------------------------------------------------------
    # Refresh helpers
    # ------------------------------------------------------------------

    def _refresh_all(self) -> None:
        try:
            self._refresh_topbar()
            self._refresh_now_playing()
            self._refresh_controls()
            self._refresh_stations()
            self._refresh_queue()
            self._refresh_history()
            self._refresh_statusbar()
            self._maybe_update_art()
            self._maybe_update_lyrics()
            self._refresh_aux_panel()
        except Exception:
            # Widgets may not be mounted yet during early callbacks.
            pass

    def _status_markup(self) -> str:
        backend = self.backend
        status = backend.status
        if status == "playing" and backend.paused:
            status = "paused"
        symbol, label = STATUS_LABELS.get(status, ("·", status.title()))
        color = {
            "playing": "#9ece6a",
            "paused": "#e0af68",
            "error": "#f7768e",
            "needs_setup": "#f7768e",
            "buffering": "#e0af68",
            "selecting_station": "#e0af68",
            "no_stations": "#e0af68",
            "stopped": "#8b93a7",
        }.get(status, "#7aa2f7")
        parts = [f"[{color}]{symbol} {label}[/]"]
        if backend.is_demo:
            parts.append("[#bb9af7]DEMO[/]")
        if backend.current_station:
            parts.append(
                f"[dim]station[/] {rich_escape(backend.current_station)}"
            )
        parts.append(f"[dim]vol[/] {backend.volume:+d} dB")
        if self._sleep_deadline is not None:
            remaining = max(0, int(self._sleep_deadline - time.monotonic()))
            parts.append(f"[#e0af68]sleep {_fmt_time(remaining)}[/]")
        parts.append(
            f"[dim]{_dt.datetime.now().astimezone().strftime('%H:%M')}[/]"
        )
        return " [dim]·[/] ".join(parts)

    def _refresh_topbar(self) -> None:
        self._q("#topbar-status", Static).update(self._status_markup())

    def _refresh_statusbar(self) -> None:
        try:
            active = self._q("#tabs", TabbedContent).active
        except Exception:
            active = "tab-player"
        key_style = "bold #7aa2f7"
        dim = "#8b93a7"
        if active == "tab-history":
            hints = (
                f"[{key_style}]1[/] Player  [{key_style}]3[/] Settings  "
                f"[{key_style}]ctrl+r[/] Restart  [{key_style}]?[/] Help  "
                f"[{key_style}]q[/] Quit"
            )
        elif active == "tab-settings":
            hints = (
                f"[{key_style}]Tab[/] Edit fields  [{key_style}]Esc[/] Leave field  "
                f"[{key_style}]Enter[/] Submit  [{key_style}]1[/] Player  "
                f"[{key_style}]2[/] History  [{key_style}]?[/] Help  "
                f"[{key_style}]q[/] Quit"
            )
        else:
            hints = (
                f"[{key_style}]space[/] Pause  [{key_style}]n[/] Next  "
                f"[{key_style}],/.[/] Seek  "
                f"[{key_style}]l[/] Love  [{key_style}]b[/] Ban  "
                f"[{key_style}]t[/] Tired  [{key_style}]m[/] Bookmark  "
                f"[{key_style}]e[/] Explain  [{key_style}]z[/] Sleep  "
                f"[{key_style}]c[/] Station  [{key_style}]1/2/3[/] Panes  "
                f"[{key_style}]Tab[/] Focus  [{key_style}]?[/] Help  "
                f"[{key_style}]q[/] Quit"
            )
        self._q("#statusbar", Static).update(f"[{dim}]{hints}[/]")

    def _refresh_now_playing(self) -> None:
        backend = self.backend
        song = backend.song
        title = self._q("#np-title", WrappedText)
        artist = self._q("#np-artist", Static)
        album = self._q("#np-album", WrappedText)
        station = self._q("#np-station", Static)
        rating = self._q("#np-rating", Static)
        if song is None or not song.has_metadata:
            if backend.status == "needs_setup":
                title.update("Finish setup in the Settings tab (press 3)")
            elif backend.status == "no_stations":
                title.update("No stations yet")
            elif backend.status == "selecting_station":
                title.update("Choose a station to start listening")
            elif backend.status == "error":
                title.update("Pianobar stopped with an error")
            else:
                title.update("Nothing playing")
            artist.update("")
            album.update("")
            station.update("")
            rating.update("")
            self._refresh_progress()
            self._refresh_time()
            self._q("#album-art", AlbumArt).show_placeholder("Pianotter")
            self._art_key = ""
            self._cancel_art_task()
            return

        title.update(song.title or "Unknown title")
        artist.update(
            f"[bold #7aa2f7]{rich_escape(song.artist or 'Unknown artist')}[/]"
        )
        album.update(song.album or "")
        station_parts = []
        if backend.current_station:
            station_parts.append(
                f"[dim]station[/] {rich_escape(backend.current_station)}"
            )
        if song.song_station and song.song_station != backend.current_station:
            station_parts.append(
                f"[dim]from[/] {rich_escape(song.song_station)}"
            )
        if backend.status == "paused" or backend.paused:
            station_parts.append("[#e0af68]❚❚ paused[/]")
        station.update(" [dim]·[/] ".join(station_parts))
        rating_text = _rating_text(song.rating)
        if song.rating == RATING_LOVE:
            rating.update(f"[#f7768e]♥ {rich_escape(rating_text[2:])}[/]")
        elif song.rating == RATING_BAN:
            rating.update(f"[#f7768e]⊘ {rich_escape(rating_text[2:])}[/]")
        elif song.rating == RATING_TIRED:
            rating.update(f"[#e0af68]zZ {rich_escape(rating_text[3:])}[/]")
        else:
            rating.update("")
        self._refresh_progress()
        self._refresh_time()

    def _effective_elapsed(self) -> int:
        return max(0, int(self.backend.elapsed))

    def _refresh_progress(self) -> None:
        backend = self.backend
        try:
            bar = self._q("#np-progress", SeekBar)
        except Exception:
            return
        if backend.song is None or backend.duration <= 0:
            bar.update(0, 0, None)
            return
        bar.update(
            min(self._effective_elapsed(), backend.duration),
            backend.duration,
            backend.buffered,
        )

    def _refresh_time(self) -> None:
        backend = self.backend
        try:
            widget = self._q("#np-time", Static)
            self._q("#np-format", AudioFormat).update(
                backend.audio_format if backend.song else ""
            )
        except Exception:
            return
        if backend.song is None or backend.duration <= 0:
            widget.update("")
            return
        elapsed = min(self._effective_elapsed(), backend.duration)
        text = f"[#c9d1e0]{_fmt_time(elapsed)}[/] [dim]/ {_fmt_time(backend.duration)}[/]"
        if backend.buffering:
            text += " [dim]·[/] [#e0af68]Buffering…[/]"
        widget.update(text)

    def _refresh_controls(self) -> None:
        backend = self.backend
        song = backend.song
        try:
            pause_btn = self._q("#btn-pause", Button)
            pause_btn.label = "Resume" if backend.paused else "Pause"
            has_song = bool(song is not None and song.has_metadata)
            has_station = bool(backend.current_station)
            for button_id in (
                "#btn-pause",
                "#btn-next",
                "#btn-love",
                "#btn-ban",
                "#btn-tired",
                "#btn-bookmark",
                "#btn-explain",
                "#btn-rename-station",
                "#btn-delete-station",
                "#btn-quickmix",
                "#btn-add-music",
            ):
                self._q(button_id, Button).disabled = False
            for button_id in (
                "#btn-pause",
                "#btn-next",
                "#btn-love",
                "#btn-ban",
                "#btn-tired",
                "#btn-bookmark",
                "#btn-explain",
            ):
                self._q(button_id, Button).disabled = not has_song
            for button_id in (
                "#btn-rename-station",
                "#btn-delete-station",
                "#btn-quickmix",
                "#btn-add-music",
            ):
                self._q(button_id, Button).disabled = not has_station
            rating = song.rating if song else RATING_NONE
            self._q("#btn-love", Button).set_class(
                rating == RATING_LOVE, "active"
            )
            self._q("#btn-ban", Button).set_class(
                rating == RATING_BAN, "active"
            )
            self._q("#btn-tired", Button).set_class(
                rating == RATING_TIRED, "active"
            )
        except Exception:
            pass

    def _refresh_stations(self) -> None:
        backend = self.backend
        try:
            option_list = self._q("#station-list", OptionList)
            count_label = self._q("#station-count", Static)
        except Exception:
            return
        current = backend.current_station
        sig = (
            tuple(
                (
                    station.index,
                    station.name,
                    station.is_quickmix,
                    station.use_quickmix,
                    station.is_shared,
                )
                for station in backend.stations
            ),
            current,
        )
        if sig == self._stations_sig:
            return
        previous_highlight_name = None
        if (
            option_list.highlighted is not None
            and 0 <= option_list.highlighted < len(self._station_names)
        ):
            previous_highlight_name = self._station_names[option_list.highlighted]
        self._stations_sig = sig
        self._station_names = [station.name for station in backend.stations]
        option_list.clear_options()
        for station in backend.stations:
            option_list.add_option(
                Option(
                    _station_option_text(
                        station, station.name == current, station.use_quickmix
                    ),
                    id=str(station.index),
                )
            )
        if not backend.stations:
            count_label.update("[#e0af68]none[/]")
            return
        count_label.update(f"{len(backend.stations)} stations")
        highlight_index = None
        if previous_highlight_name in self._station_names:
            highlight_index = self._station_names.index(previous_highlight_name)
        elif current in self._station_names:
            highlight_index = self._station_names.index(current)
        if highlight_index is None:
            highlight_index = 0
        option_list.highlighted = highlight_index

    def _refresh_queue(self) -> None:
        backend = self.backend
        try:
            label = self._q("#queue-list", Static)
            count = self._q("#queue-count", Static)
        except Exception:
            return
        queue = backend.queue
        sig = tuple((song.artist, song.title, song.duration) for song in queue)
        if sig == self._queue_sig:
            return
        self._queue_sig = sig
        if not queue:
            label.update("[#6b7280]Nothing queued.[/]")
            count.update("")
            return
        lines = []
        for index, song in enumerate(queue[:8], start=1):
            duration = (
                f"  [dim]{_fmt_time(song.duration)}[/]" if song.duration else ""
            )
            lines.append(
                f"[#6b7280]{index}.[/] {rich_escape(song.artist)} - "
                f"{rich_escape(song.title)}{duration}"
            )
        if len(queue) > 8:
            lines.append(f"[dim]+{len(queue) - 8} more[/]")
        label.update("\n".join(lines))
        count.update(f"{len(queue)} upcoming")

    def _refresh_history(self) -> None:
        backend = self.backend
        try:
            table = self._q("#history-table", DataTable)
            empty = self._q("#history-empty", Static)
            count_label = self._q("#history-count", Static)
        except Exception:
            return
        sig = tuple(
            (entry.timestamp, entry.title, entry.artist, entry.rating)
            for entry in backend.history
        )
        if sig == self._history_sig:
            return
        self._history_sig = sig
        table.clear(columns=True)
        table.add_columns("When", "Title", "Artist", "Station", "Rating")
        count_label.update(
            f"{len(backend.history)} play{'s' if len(backend.history) != 1 else ''}"
        )
        if not backend.history:
            table.set_class(True, "hidden")
            empty.set_class(False, "hidden")
            return
        table.set_class(False, "hidden")
        empty.set_class(True, "hidden")
        today = _dt.date.today()
        for entry in backend.history:
            when = entry.timestamp
            try:
                parsed = _dt.datetime.fromisoformat(entry.timestamp)
                if parsed.date() == today:
                    when = parsed.strftime("%H:%M")
                else:
                    when = parsed.strftime("%b %d %H:%M")
            except ValueError:
                when = entry.timestamp[:16]
            rating = _rating_text(entry.rating)
            station = entry.station
            if entry.song_station and entry.song_station != entry.station:
                station = f"{entry.station} / {entry.song_station}"
            table.add_row(
                when,
                entry.title,
                entry.artist,
                station,
                rating,
            )

    # ------------------------------------------------------------------
    # Artwork
    # ------------------------------------------------------------------

    def _cancel_art_task(self) -> None:
        if self._art_task is not None and not self._art_task.done():
            self._art_task.cancel()
        self._art_task = None

    def _maybe_update_art(self) -> None:
        try:
            art_widget = self._q("#album-art", AlbumArt)
        except Exception:
            return
        song = self.backend.song
        if song is None or not song.has_metadata:
            if self._art_key:
                self._art_key = ""
                self._cancel_art_task()
                art_widget.show_placeholder("Pianotter")
            return
        key = f"{song.artist}\x1f{song.album}\x1f{song.title}"
        if key == self._art_key:
            return
        self._art_key = key
        self._cancel_art_task()
        cached = self._art_cache.get(key)
        if cached is not None:
            art_widget.show_artwork(cached)
            return
        art_widget.show_placeholder(song.label, loading=True)
        try:
            self._art_task = asyncio.create_task(self._load_art(key, song.copy()))
        except RuntimeError:
            self._art_task = None

    async def _load_art(self, key: str, song) -> None:
        art: Artwork | None = None
        if self.backend.is_demo:
            art = await asyncio.to_thread(placeholder_artwork, song.label, 192)
            self._art_cache[key] = art
        else:
            try:
                art = await asyncio.to_thread(
                    self._art_loader, song, self.paths.art_cache, FETCH_TIMEOUT
                )
            except Exception:
                art = None
            if art is not None:
                self._art_cache[key] = art
            else:
                art = await asyncio.to_thread(
                    placeholder_artwork, song.label, 192
                )
        if self._art_key != key:
            return
        try:
            self._q("#album-art", AlbumArt).show_artwork(art)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Lyrics
    # ------------------------------------------------------------------

    def _cancel_lyrics_task(self) -> None:
        if self._lyrics_task is not None and not self._lyrics_task.done():
            self._lyrics_task.cancel()
        self._lyrics_task = None

    @staticmethod
    def _lyrics_key_for(song) -> str:
        if song.pandora_id:
            return "id:" + song.pandora_id
        return "meta:" + "\x1f".join(
            (song.artist.casefold(), song.title.casefold(), song.album.casefold())
        )

    def _maybe_update_lyrics(self) -> None:
        if not self._lyrics_enabled:
            self._cancel_lyrics_task()
            self._lyrics_key = ""
            self._lyrics_result = None
            self._lyrics_loading = False
            self._lyrics_sig = None
            return
        song = self.backend.song
        if song is None or not song.has_metadata:
            self._cancel_lyrics_task()
            self._lyrics_key = ""
            self._lyrics_result = None
            self._lyrics_loading = False
            self._lyrics_sig = None
            return
        key = self._lyrics_key_for(song)
        if key == self._lyrics_key:
            return
        self._lyrics_key = key
        self._cancel_lyrics_task()
        use_account = self._lyrics_saved_credentials
        cached = self._lyrics_cache.get((key, use_account))
        if cached is not None:
            self._lyrics_result = cached
            self._lyrics_loading = False
            self._lyrics_sig = None
            return
        self._lyrics_result = None
        self._lyrics_loading = True
        self._lyrics_sig = None
        try:
            self._lyrics_task = asyncio.create_task(
                self._load_lyrics(key, song.copy(), use_account)
            )
        except RuntimeError:
            self._lyrics_task = None
            self._lyrics_loading = False

    async def _load_lyrics(self, key: str, song, use_account: bool) -> None:
        try:
            result = await asyncio.to_thread(
                self._lyrics_client.fetch,
                song,
                use_saved_credentials=use_account,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            result = LyricsResult("error", error="Could not load lyrics.")
        if (
            self._lyrics_key != key
            or self._lyrics_saved_credentials != use_account
            or not self._lyrics_enabled
        ):
            return
        self._lyrics_loading = False
        if result.status in ("ok", "none"):
            self._lyrics_cache[(key, use_account)] = result
        self._lyrics_result = result
        self._lyrics_sig = None
        try:
            self._refresh_aux_panel()
        except Exception:
            pass

    def _refresh_aux_panel(self) -> None:
        try:
            title = self._q("#queue-title", Static)
            queue_count = self._q("#queue-count", Static)
            queue_list = self._q("#queue-list", Static)
            lyrics_meta = self._q("#lyrics-meta", Static)
            lyrics_scroll = self._q("#lyrics-scroll", VerticalScroll)
        except Exception:
            return
        if not self._lyrics_enabled:
            title.update("UP NEXT")
            queue_count.set_class(False, "hidden")
            queue_list.set_class(False, "hidden")
            lyrics_meta.set_class(True, "hidden")
            lyrics_scroll.set_class(True, "hidden")
            self._lyrics_sig = None
            return
        title.update("LYRICS")
        queue_count.set_class(True, "hidden")
        queue_list.set_class(True, "hidden")
        lyrics_meta.set_class(False, "hidden")
        lyrics_scroll.set_class(False, "hidden")
        self._refresh_lyrics()

    def _refresh_lyrics(self) -> None:
        if not self._lyrics_enabled:
            return
        try:
            text_widget = self._q("#lyrics-text", Static)
            meta = self._q("#lyrics-meta", Static)
            scroll = self._q("#lyrics-scroll", VerticalScroll)
        except Exception:
            return
        song = self.backend.song
        if song is None or not song.has_metadata:
            sig = ("empty",)
            content = "[#6b7280]Lyrics appear here when a song is playing.[/]"
            meta_text = ""
        elif self._lyrics_loading:
            sig = ("loading", self._lyrics_key)
            content = "[#e0af68]Loading lyrics…[/]"
            meta_text = ""
        elif self._lyrics_result is None:
            sig = ("waiting", self._lyrics_key)
            content = "[#6b7280]Lyrics are not available yet.[/]"
            meta_text = ""
        else:
            result = self._lyrics_result
            sig = (
                "result",
                self._lyrics_key,
                result.status,
                result.text,
                result.credits,
                result.error,
            )
            if result.status == "ok":
                footer = [rich_escape(LYRICS_CREDIT)]
                if result.credits:
                    footer.insert(0, rich_escape(result.credits))
                content = (
                    rich_escape(result.text)
                    + "\n\n[dim]"
                    + " · ".join(footer)
                    + "[/]"
                )
                meta_text = "LyricFind"
            elif result.status == "none":
                content = "[#6b7280]No lyrics available for this song.[/]"
                meta_text = ""
            else:
                content = (
                    "[#e0af68]Could not load lyrics. Check the connection.[/]"
                )
                meta_text = ""
        if sig == self._lyrics_sig:
            return
        self._lyrics_sig = sig
        text_widget.update(content)
        meta.update(meta_text)
        try:
            scroll.scroll_home(animate=False)
        except Exception:
            pass

    def _set_lyrics_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._lyrics_enabled:
            return
        self._lyrics_enabled = enabled
        self.backend.set_lyrics_enabled(enabled)
        self._lyrics_sig = None
        self._apply_responsive_classes()
        self._maybe_update_lyrics()
        self._refresh_aux_panel()

    def _set_lyrics_saved_credentials(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._lyrics_saved_credentials:
            return
        self._lyrics_saved_credentials = enabled
        self.backend.set_lyrics_saved_credentials(enabled)
        self._lyrics_cache.clear()
        self._cancel_lyrics_task()
        self._lyrics_key = ""
        self._lyrics_result = None
        self._lyrics_loading = False
        self._lyrics_sig = None
        self._maybe_update_lyrics()
        self._refresh_aux_panel()

    # ------------------------------------------------------------------
    # Settings form
    # ------------------------------------------------------------------

    def _load_settings_form(self) -> None:
        config = PianobarConfig.load(self.paths.pianobar_config)
        values = config.values()
        self._settings_clear_password = False
        self._q("#set-user", Input).value = values.user
        password_input = self._q("#set-password", Input)
        password_input.value = ""
        password_input.placeholder = (
            "Saved password: leave blank to keep"
            if values.password_set
            else "No password saved"
        )
        status = self._q("#set-password-status", Static)
        status.update(
            "[#9ece6a]Stored password: yes[/]"
            if values.password_set
            else "[#6b7280]No password stored in config[/]"
        )
        self._q("#set-password-command", Input).value = (
            values.password_command
        )
        self._q("#set-quality", Select).value = values.audio_quality
        self._q("#set-volume", Input).value = str(values.volume)
        self._q("#set-history", Input).value = str(values.history)
        self._q("#set-gain", Input).value = str(values.gain_mul)
        self._q("#set-autoselect", Switch).value = values.autoselect
        self._q("#set-lyrics", Switch).value = self._lyrics_enabled
        self._q("#set-lyrics-account", Switch).value = (
            self._lyrics_saved_credentials
        )
        self._q("#set-proxy", Input).value = values.proxy
        self._q("#set-control-proxy", Input).value = (
            values.control_proxy
        )
        self._q("#set-sort", Select).value = values.sort
        for option in CONFIG_OPTIONS:
            field = self._q(f"#{option.widget_id}", Input)
            field.value = values.options[option.key]
        self._q("#settings-path", Static).update(
            rich_escape(str(self.paths.pianobar_config))
        )

    def _clear_saved_password(self) -> None:
        self._settings_clear_password = True
        self._q("#set-password", Input).value = ""
        self._q("#set-password-status", Static).update(
            "[#e0af68]Stored password will be removed when you save.[/]"
        )

    async def _save_settings(self, restart: bool) -> None:
        config = PianobarConfig.load(self.paths.pianobar_config)
        original = config.values()
        try:
            volume = int(self._q("#set-volume", Input).value.strip() or "0")
            history = int(self._q("#set-history", Input).value.strip() or "5")
            gain = float(self._q("#set-gain", Input).value.strip() or "1.0")
        except ValueError:
            self.notify(
                "Volume, history size and gain must be numbers.",
                severity="error",
            )
            self._show_settings_field(self._q("#set-volume", Input))
            return
        if history < 0:
            self.notify("History size cannot be negative.", severity="error")
            self._show_settings_field(self._q("#set-history", Input))
            return
        options = {}
        for option in CONFIG_OPTIONS:
            field = self._q(f"#{option.widget_id}", Input)
            options[option.key] = field.value.strip()
            error = option.error(options[option.key])
            if error:
                self.notify(error, severity="error")
                self._show_settings_field(field)
                return
        new_password = self._q("#set-password", Input).value
        values = ConfigValues(
            user=self._q("#set-user", Input).value.strip(),
            password_set=original.password_set,
            password_command=self._q("#set-password-command", Input).value.strip(),
            audio_quality=self._q("#set-quality", Select).value,
            proxy=self._q("#set-proxy", Input).value.strip(),
            control_proxy=self._q("#set-control-proxy", Input).value.strip(),
            sort=self._q("#set-sort", Select).value,
            volume=volume,
            history=history,
            autoselect=self._q("#set-autoselect", Switch).value,
            gain_mul=gain,
            options=options,
        )
        try:
            updated = update_config_from_values(
                config,
                values,
                new_password=new_password or None,
                clear_password=self._settings_clear_password,
            )
            updated.save(self.paths.pianobar_config)
        except OSError as exc:
            self.notify(f"Could not save settings: {exc}", severity="error")
            return
        self.backend.set_volume(volume)
        self._load_settings_form()
        if restart:
            self._cancel_art_task()
            self._art_key = ""
            await self.backend.restart()
            self._refresh_all()
            if self.backend.status == "needs_setup":
                self._show_settings(focus_user=True)
                self.notify(
                    "Settings saved, but Pandora still needs an email and password.",
                    severity="warning",
                )
            elif self.backend.status == "error":
                self.notify(
                    "Settings saved, but pianobar failed to start. See Activity.",
                    severity="error",
                )
            else:
                self.notify("Settings saved; pianobar restarted.", title=APP_NAME)
        else:
            self.notify(
                "Settings saved. Use 'Restart pianobar' to apply them.",
                title=APP_NAME,
            )

    # ------------------------------------------------------------------
    # Station picker and wizard plumbing
    # ------------------------------------------------------------------

    def _open_station_picker(self) -> None:
        if isinstance(self.screen, StationPickerModal):
            return
        if self._modal_open():
            return
        modal = StationPickerModal(
            list(self.backend.stations),
            self.backend.current_station,
        )
        self.push_screen(modal, self._on_station_picker_result)

    def _maybe_prompt_station(self) -> None:
        if (
            self.backend.current_station is None
            and self.backend.status
            in ("selecting_station", "no_stations", "buffering")
            and not self._modal_open()
        ):
            self._open_station_picker()

    def _on_station_picker_result(self, result) -> None:
        if result == "new":
            self.call_after_refresh(self.action_new_station)
        elif result == "shared":
            self.call_after_refresh(self.action_add_shared)
        elif isinstance(result, int):
            self.backend.select_station(result)

    def _prompt_add_shared(self) -> None:
        self.push_screen(
            TextPromptModal(
                "Add shared station",
                "Station ID (the long number from the share link, without 'sh'):",
                placeholder="e.g. 1234567890",
                confirm_label="Add",
            ),
            self._on_shared_result,
        )

    def _on_shared_result(self, result) -> None:
        if result:
            self.backend.add_shared_station(str(result))
        self.call_after_refresh(self._maybe_prompt_station)

    def action_add_shared(self) -> None:
        if self._modal_open():
            return
        self._prompt_add_shared()

    def _show_settings(self, focus_user: bool = False) -> None:
        try:
            self._q("#tabs", TabbedContent).active = "tab-settings"
        except Exception:
            return
        self._refresh_statusbar()
        if focus_user:
            try:
                self._show_settings_field(self._q("#set-user", Input))
            except Exception:
                pass

    def _show_settings_field(self, field: Input) -> None:
        """Open the sub-tab that contains ``field`` and focus it."""
        for node in field.ancestors:
            if isinstance(node, TabPane):
                self._q("#settings-tabs", TabbedContent).active = node.id or ""
                break
        field.focus()

    # ------------------------------------------------------------------
    # Periodic tick (clock + sleep timer)
    # ------------------------------------------------------------------

    def _on_tick(self) -> None:
        if self._sleep_deadline is not None:
            remaining = self._sleep_deadline - time.monotonic()
            if remaining <= 0:
                self._sleep_deadline = None
                if not self.backend.paused and self.backend.song is not None:
                    try:
                        self.backend.pause()
                    except Exception:
                        pass
                self.notify(
                    "Sleep timer finished: playback paused.", title=APP_NAME
                )
        try:
            self._refresh_topbar()
            self._refresh_statusbar()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Global actions
    # ------------------------------------------------------------------

    def action_leave_field(self) -> None:
        if self._modal_open():
            return
        if isinstance(self.focused, (Input, Select, Switch)):
            self.set_focus(None)
            self._refresh_statusbar()

    def action_show_player(self) -> None:
        if self._modal_open():
            return
        self._q("#tabs", TabbedContent).active = "tab-player"
        self._refresh_statusbar()

    def action_show_history(self) -> None:
        if self._modal_open():
            return
        self._q("#tabs", TabbedContent).active = "tab-history"
        self._refresh_history()
        self._refresh_statusbar()

    def action_show_settings(self) -> None:
        if self._modal_open():
            return
        self._show_settings()

    def action_focus_stations(self) -> None:
        if self._modal_open():
            return
        if self.backend.stations:
            self._q("#station-list", OptionList).focus()

    def _need_song(self) -> bool:
        if self.backend.song is None or not self.backend.song.has_metadata:
            self.notify("No song is playing right now.", severity="warning")
            return False
        return True

    def _need_station(self) -> bool:
        if not self.backend.current_station:
            self.notify("No station selected.", severity="warning")
            return False
        return True

    def _need_running(self) -> bool:
        if self.backend.status in ("needs_setup", "error", "stopped", "starting"):
            if self.backend.status == "needs_setup":
                self.notify(
                    "Add your Pandora email and password in Settings (3) first.",
                    severity="warning",
                )
            else:
                self.notify(
                    "Pianobar is not running. Press ctrl+r to restart.",
                    severity="warning",
                )
            return False
        return True

    def action_toggle_pause(self) -> None:
        if self._modal_open() or not self._need_song():
            return
        self.backend.toggle_pause()

    def action_seek(self, offset: int) -> None:
        if self._modal_open() or not self._need_song():
            return
        self._seek_to(self.backend.elapsed + offset)

    def on_seek_bar_seek(self, event: SeekBar.Seek) -> None:
        self._seek_to(event.position)

    def _seek_to(self, position: int) -> None:
        if not self.backend.can_seek:
            self.notify(
                "This version of pianobar does not support seeking.",
                severity="warning",
            )
            return
        self.backend.seek(position)

    def action_next_song(self) -> None:
        if self._modal_open() or not self._need_station():
            return
        self.backend.next()

    def action_love_song(self) -> None:
        if self._modal_open() or not self._need_song():
            return
        self.backend.love()

    def action_ban_song(self) -> None:
        if self._modal_open() or not self._need_song():
            return
        self.backend.ban()

    def action_tired_song(self) -> None:
        if self._modal_open() or not self._need_song():
            return
        self.backend.tired()

    def action_bookmark_song(self) -> None:
        if self._modal_open() or not self._need_song():
            return
        self.backend.bookmark(False)

    def action_bookmark_artist(self) -> None:
        if self._modal_open() or not self._need_song():
            return
        self.backend.bookmark(True)

    def action_song_debug(self) -> None:
        if self._modal_open() or not self._need_song():
            return
        self.backend.song_debug()

    def action_explain_song(self) -> None:
        if self._modal_open() or not self._need_song():
            return
        if self.backend.is_demo:
            self._last_explanation = ""
            self.backend.explain()
            text = self._last_explanation or "No explanation provided."
            self.push_screen(ExplainModal(text))
        else:
            self._last_explanation = ""
            modal = ExplainModal("Fetching explanation…")
            self.push_screen(modal)
            self.backend.explain()

    def action_volume_up(self) -> None:
        if self._modal_open():
            return
        self.backend.volume_up()

    def action_volume_down(self) -> None:
        if self._modal_open():
            return
        self.backend.volume_down()

    def action_volume_reset(self) -> None:
        if self._modal_open():
            return
        self.backend.volume_reset()

    def action_sleep_timer(self) -> None:
        if self._modal_open():
            return
        remaining = None
        if self._sleep_deadline is not None:
            remaining = max(0.0, self._sleep_deadline - time.monotonic())
        self.push_screen(
            SleepTimerModal(remaining), self._on_sleep_timer_result
        )

    def _on_sleep_timer_result(self, result) -> None:
        if result is None:
            return
        minutes = int(result)
        if minutes == 0:
            self._sleep_deadline = None
            self.notify("Sleep timer cancelled.", title=APP_NAME)
        else:
            self._sleep_deadline = time.monotonic() + minutes * 60
            self.notify(
                f"Sleep timer set: playback will pause in {minutes} minute(s).",
                title=APP_NAME,
            )
        self._refresh_topbar()

    def action_new_station(self) -> None:
        if self._modal_open() or not self._need_running():
            return
        self.push_screen(
            CreateWizardModal(self.backend, "create"),
            self._on_wizard_dismissed,
        )

    def action_add_music(self) -> None:
        if self._modal_open() or not self._need_running() or not self._need_station():
            return
        self.push_screen(
            CreateWizardModal(self.backend, "add"),
            self._on_wizard_dismissed,
        )

    def action_rename_station(self) -> None:
        if self._modal_open() or not self._need_station():
            return
        current = self.backend.current_station or ""
        self.push_screen(
            TextPromptModal(
                "Rename station",
                "Enter the new name for the current station:",
                initial=current,
                confirm_label="Rename",
            ),
            lambda result: self.backend.rename_station(str(result))
            if result
            else None,
        )

    def action_delete_station(self) -> None:
        if self._modal_open() or not self._need_station():
            return
        current = self.backend.current_station or ""
        self.push_screen(
            ConfirmModal(
                "Delete station",
                f'Delete "{current}"? This removes it from your Pandora account.',
                confirm_label="Delete",
                danger=True,
            ),
            lambda result: self.backend.delete_station() if result else None,
        )

    def action_quickmix(self) -> None:
        if self._modal_open() or not self._need_station():
            return
        station = self.backend.current_station_obj
        if station is None or not station.is_quickmix:
            self.notify(
                "Select your QuickMix station first to choose its stations.",
                severity="warning",
            )
            return
        self.push_screen(
            QuickMixModal(list(self.backend.stations)),
            self._on_quickmix_result,
        )

    def _on_quickmix_result(self, result) -> None:
        if result is None:
            return
        toggles = [int(index) for index in result]
        if not toggles:
            self.notify("No QuickMix changes.", title=APP_NAME)
            return
        self.backend.quickmix_apply(toggles)

    def action_create_from_song(self) -> None:
        if self._modal_open() or not self._need_running() or not self._need_song():
            return
        self.push_screen(
            ChoiceModal(
                "Create station",
                "Create a new station from the current song or artist?",
                [("Artist station", "artist"), ("Song station", "song")],
            ),
            lambda result: self.backend.create_from_current(result == "artist")
            if result
            else None,
        )

    def action_help(self) -> None:
        if self._modal_open():
            return
        self.push_screen(
            HelpModal(image_protocol=self._image_config.protocol)
        )

    async def action_restart_pianobar(self) -> None:
        if self._modal_open():
            return
        self.notify("Restarting pianobar…", title=APP_NAME)
        self._cancel_art_task()
        self._art_key = ""
        self._art_cache.clear()
        await self.backend.restart()
        self._refresh_all()
        if self.backend.status == "needs_setup":
            self._show_settings(focus_user=True)
        elif self.backend.status == "no_stations":
            self._open_station_picker()

    def action_quit_app(self) -> None:
        if self._modal_open():
            return
        asyncio.create_task(self._do_quit())

    def action_force_quit(self) -> None:
        asyncio.create_task(self._do_quit())

    async def _do_quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        if self._tick_handle is not None:
            self._tick_handle.stop()
        if self._art_task is not None:
            self._art_task.cancel()
        if self._lyrics_task is not None:
            self._lyrics_task.cancel()
        try:
            self._q("#album-art", AlbumArt).cleanup()
        except Exception:
            pass
        if not self._stopped:
            self._stopped = True
            try:
                await self.backend.stop()
            except Exception:
                pass
        self.exit()

    # ------------------------------------------------------------------
    # Widget events
    # ------------------------------------------------------------------

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if self._modal_open():
            return
        button_id = event.button.id or ""
        if button_id == "btn-pause":
            self.action_toggle_pause()
        elif button_id == "btn-next":
            self.action_next_song()
        elif button_id == "btn-love":
            self.action_love_song()
        elif button_id == "btn-ban":
            self.action_ban_song()
        elif button_id == "btn-tired":
            self.action_tired_song()
        elif button_id == "btn-bookmark":
            self.action_bookmark_song()
        elif button_id == "btn-explain":
            self.action_explain_song()
        elif button_id == "btn-sleep":
            self.action_sleep_timer()
        elif button_id == "btn-vol-down":
            self.action_volume_down()
        elif button_id == "btn-vol-up":
            self.action_volume_up()
        elif button_id == "btn-new-station":
            self.action_new_station()
        elif button_id == "btn-add-music":
            self.action_add_music()
        elif button_id == "btn-rename-station":
            self.action_rename_station()
        elif button_id == "btn-delete-station":
            self.action_delete_station()
        elif button_id == "btn-quickmix":
            self.action_quickmix()
        elif button_id == "btn-clear-password":
            self._clear_saved_password()
        elif button_id == "btn-save":
            asyncio.create_task(self._save_settings(restart=False))
        elif button_id == "btn-save-restart":
            asyncio.create_task(self._save_settings(restart=True))
        elif button_id == "btn-reload":
            self._load_settings_form()
            self.notify("Settings reloaded from file.", title=APP_NAME)
        elif button_id == "btn-restart":
            asyncio.create_task(self.action_restart_pianobar())
        elif button_id == "btn-clear-history":
            self.push_screen(
                ConfirmModal(
                    "Clear history",
                    "Remove all played songs from your local history?",
                    confirm_label="Clear",
                    danger=True,
                ),
                lambda result: self.backend.clear_history() if result else None,
            )

    def on_switch_changed(self, event: Switch.Changed) -> None:
        if event.switch.id == "set-lyrics":
            self._set_lyrics_enabled(bool(event.value))
        elif event.switch.id == "set-lyrics-account":
            self._set_lyrics_saved_credentials(bool(event.value))

    def on_option_list_option_selected(
        self, event: OptionList.OptionSelected
    ) -> None:
        if self._modal_open():
            return
        if event.option_list.id != "station-list":
            return
        if event.option_id is None:
            return
        try:
            index = int(event.option_id)
        except ValueError:
            return
        if not (0 <= index < len(self.backend.stations)):
            return
        station = self.backend.stations[index]
        if (
            station.name == self.backend.current_station
            and self.backend.status in ("playing", "paused")
        ):
            self.notify(f"Already on {station.name}.", title=APP_NAME)
            return
        self.backend.select_station(index)

    def on_tabbed_content_tab_activated(
        self, event: TabbedContent.TabActivated
    ) -> None:
        self._refresh_statusbar()
        if event.tab and event.tab.id == "--content-tab-tab-history":
            self._refresh_history()
