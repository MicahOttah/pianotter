"""Modal dialogs used by Pianotter."""

from __future__ import annotations

from rich.table import Table
from rich.text import Text
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

from .clipboard import copy_text
from .models import Station, WizardState
from .backend import Backend
from .widgets import CompactButton as Button


def _station_option_text(
    station: Station, current: bool, selected: bool = False
) -> Table:
    marker = "● " if current else "  "
    icon = "◆ " if station.is_quickmix else ("◇ " if station.use_quickmix else "  ")
    symbols = Text()
    symbols.append(marker, style="#7aa2f7" if current else "#565f73")
    symbols.append(icon, style="#9ece6a" if station.is_quickmix else "#6b7280")
    name = Text(station.name, style="bold #f0f4ff" if current else "#cfd6e6")
    # a column of its own keeps a wrapped name out of the symbols
    row = Table.grid(expand=True)
    row.add_column(width=4, no_wrap=True)
    row.add_column(ratio=1, overflow="fold")
    row.add_row(symbols, name)
    return row


class BaseModal(ModalScreen):
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def action_cancel(self) -> None:
        self.dismiss(None)


class StationPickerModal(BaseModal):
    """Choose a station to start listening (not dismissible)."""

    def __init__(self, stations: list[Station], current: str | None, message: str = "") -> None:
        super().__init__()
        self._stations = stations
        self._current = current
        self._message = message

    def compose(self):
        with Vertical(classes="dialog", id="picker-dialog"):
            yield Static("Choose a station", classes="dialog-title")
            yield Static(
                self._message or "Pick a station for pianobar to start playing.",
                classes="dialog-hint",
            )
            if self._stations:
                option_list = OptionList(
                    *[
                        Option(
                            _station_option_text(s, s.name == self._current),
                            id=str(s.index),
                        )
                        for s in self._stations
                    ],
                    id="picker-list",
                    compact=True,
                    markup=False,
                )
                yield option_list
            else:
                yield Static(
                    "No stations yet. Create your first station to start listening.",
                    classes="dialog-empty",
                )
            with Horizontal(classes="dialog-buttons"):
                yield Button("New station", id="picker-new", variant="primary")
                yield Button("Add by ID", id="picker-shared")

    def on_mount(self) -> None:
        if self._stations:
            self.query_one("#picker-list", OptionList).focus()

    def action_cancel(self) -> None:
        self.app.notify("Choose a station to start playback.", severity="warning")

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_id is not None:
            self.dismiss(int(event.option_id))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "picker-new":
            self.dismiss("new")
        elif event.button.id == "picker-shared":
            self.dismiss("shared")


class CreateWizardModal(BaseModal):
    """Two-step search dialog for creating a station or adding music."""

    def __init__(self, backend: Backend, kind: str) -> None:
        super().__init__()
        self.backend = backend
        self.kind = kind
        self._wizard: WizardState | None = None

    def compose(self):
        title = "New station" if self.kind == "create" else "Add music to station"
        hint = (
            "Search for an artist or song to seed a new station."
            if self.kind == "create"
            else "Search for an artist or song to add to the current station."
        )
        with Vertical(classes="dialog", id="wizard-dialog"):
            yield Static(title, classes="dialog-title", id="wizard-title")
            yield Static(hint, classes="dialog-hint", id="wizard-hint")
            with Vertical(id="wizard-input-area"):
                yield Input(
                    placeholder="Artist or song name...",
                    id="wizard-query",
                )
                with Horizontal(classes="dialog-buttons"):
                    yield Button("Search", id="wizard-search", variant="primary")
                    yield Button("Cancel", id="wizard-cancel")
            yield Static("", id="wizard-status", classes="dialog-status")
            with Horizontal(id="wizard-type-buttons", classes="dialog-buttons hidden"):
                yield Button("Artist", id="wizard-type-artist", variant="primary")
                yield Button("Track", id="wizard-type-track", variant="primary")
                yield Button("Cancel", id="wizard-type-cancel")
            yield OptionList(id="wizard-options", compact=True, markup=False)
            with Horizontal(id="wizard-done-buttons", classes="dialog-buttons hidden"):
                yield Button("Search again", id="wizard-retry")
                yield Button("Close", id="wizard-close", variant="primary")

    def on_mount(self) -> None:
        self._show_view("input")
        self.query_one("#wizard-query", Input).focus()

    # -- view helpers -----------------------------------------------------

    def _show_view(self, view: str) -> None:
        input_area = self.query_one("#wizard-input-area")
        status = self.query_one("#wizard-status", Static)
        type_buttons = self.query_one("#wizard-type-buttons")
        options = self.query_one("#wizard-options", OptionList)
        done_buttons = self.query_one("#wizard-done-buttons")
        input_area.set_class(view != "input", "hidden")
        status.set_class(
            view not in ("status", "type", "options", "done"), "hidden"
        )
        type_buttons.set_class(view != "type", "hidden")
        options.set_class(view != "options", "hidden")
        done_buttons.set_class(view != "done", "hidden")

    def _set_input_area(self) -> None:
        self._show_view("input")

    # -- wizard state updates --------------------------------------------

    def show_wizard(self, wizard: WizardState) -> None:
        self._wizard = wizard
        status = self.query_one("#wizard-status", Static)
        options = self.query_one("#wizard-options", OptionList)
        if wizard.step in ("searching", "loading"):
            self._show_view("status")
            status.update("Searching…" if wizard.step == "searching" else "Please choose…")
            return
        if wizard.step == "choose_type":
            self._show_view("type")
            status.update("Is this an artist or a track?")
            self.query_one("#wizard-type-artist", Button).focus()
            return
        if wizard.step in ("choose_artist", "choose_song"):
            status_text = "Select an artist:" if wizard.step == "choose_artist" else "Select a track:"
            if not wizard.options:
                self._show_view("done")
                status.update("No matches found. Try a different search.")
                return
            self._show_view("options")
            status.update(status_text)
            options.clear_options()
            for opt in wizard.options:
                options.add_option(Option(opt.label, id=str(opt.index)))
            options.highlighted = 0
            options.focus()
            return
        if wizard.step == "error":
            self._show_view("done")
            status.update(wizard.message or "Something went wrong.")
            self.query_one("#wizard-retry", Button).focus()
            return

    # -- actions ----------------------------------------------------------

    def _submit_query(self) -> None:
        query_input = self.query_one("#wizard-query", Input)
        query = query_input.value.strip()
        if not query:
            self.app.notify("Type an artist or song name first.", severity="warning")
            return
        self._set_input_area()
        status = self.query_one("#wizard-status", Static)
        status.update("Searching…")
        status.set_class(False, "hidden")
        self.backend.begin_search(self.kind, query)
        if self.backend.wizard is None:
            self._set_input_area()
            self.app.notify("Could not start search. Is a station playing?", severity="error")

    def _cancel(self) -> None:
        self.backend.wizard_cancel()
        self.dismiss(None)

    def action_cancel(self) -> None:
        self._cancel()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "wizard-query":
            self._submit_query()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if button_id in ("wizard-search",):
            self._submit_query()
        elif button_id in ("wizard-cancel", "wizard-type-cancel", "wizard-close"):
            self._cancel()
        elif button_id == "wizard-type-artist":
            self.backend.wizard_choose_type("a")
        elif button_id == "wizard-type-track":
            self.backend.wizard_choose_type("t")
        elif button_id == "wizard-retry":
            self.backend.clear_wizard()
            self._wizard = None
            self._set_input_area()
            query_input = self.query_one("#wizard-query", Input)
            query_input.focus()
            query_input.action_select_all()

    def on_option_list_option_selected(
        self, event: OptionList.OptionSelected
    ) -> None:
        if event.option_list.id == "wizard-options" and event.option_id is not None:
            self.backend.wizard_choose_option(int(event.option_id))


class TextPromptModal(BaseModal):
    def __init__(
        self,
        title: str,
        label: str,
        initial: str = "",
        placeholder: str = "",
        confirm_label: str = "Save",
    ) -> None:
        super().__init__()
        self._title = title
        self._label = label
        self._initial = initial
        self._placeholder = placeholder
        self._confirm_label = confirm_label

    def compose(self):
        with Vertical(classes="dialog", id="prompt-dialog"):
            yield Static(self._title, classes="dialog-title")
            yield Static(self._label, classes="dialog-hint")
            yield Input(
                value=self._initial,
                placeholder=self._placeholder,
                id="prompt-input",
            )
            with Horizontal(classes="dialog-buttons"):
                yield Button("Cancel", id="prompt-cancel")
                yield Button(self._confirm_label, id="prompt-ok", variant="primary")

    def on_mount(self) -> None:
        query_input = self.query_one("#prompt-input", Input)
        query_input.focus()

    def _submit(self) -> None:
        value = self.query_one("#prompt-input", Input).value.strip()
        if not value:
            self.app.notify("This field cannot be empty.", severity="warning")
            return
        self.dismiss(value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "prompt-ok":
            self._submit()
        elif event.button.id == "prompt-cancel":
            self.dismiss(None)


class ConfirmModal(BaseModal):
    def __init__(
        self,
        title: str,
        message: str,
        confirm_label: str = "Confirm",
        cancel_label: str = "Cancel",
        danger: bool = False,
    ) -> None:
        super().__init__()
        self._title = title
        self._message = message
        self._confirm_label = confirm_label
        self._cancel_label = cancel_label
        self._danger = danger

    def compose(self):
        with Vertical(classes="dialog", id="confirm-dialog"):
            yield Static(self._title, classes="dialog-title")
            yield Static(self._message, classes="dialog-hint", id="confirm-message")
            with Horizontal(classes="dialog-buttons"):
                yield Button(self._cancel_label, id="confirm-cancel")
                yield Button(
                    self._confirm_label,
                    id="confirm-ok",
                    variant="error" if self._danger else "primary",
                )

    def on_mount(self) -> None:
        self.query_one("#confirm-cancel", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "confirm-ok":
            self.dismiss(True)
        elif event.button.id == "confirm-cancel":
            self.dismiss(False)


class ChoiceModal(BaseModal):
    def __init__(
        self, title: str, message: str, choices: list[tuple[str, str]]
    ) -> None:
        super().__init__()
        self._title = title
        self._message = message
        self._choices = choices

    def compose(self):
        with Vertical(classes="dialog", id="choice-dialog"):
            yield Static(self._title, classes="dialog-title")
            yield Static(self._message, classes="dialog-hint")
            with Horizontal(classes="dialog-buttons"):
                for index, (label, _value) in enumerate(self._choices):
                    yield Button(
                        label,
                        id=f"choice-{index}",
                        variant="primary" if index == 0 else "default",
                    )
                yield Button("Cancel", id="choice-cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id.startswith("choice-"):
            try:
                index = int(button_id.split("-", 1)[1])
            except ValueError:
                return
            if 0 <= index < len(self._choices):
                self.dismiss(self._choices[index][1])
        elif button_id == "choice-cancel":
            self.dismiss(None)


class QuickMixModal(BaseModal):
    def __init__(self, stations: list[Station]) -> None:
        super().__init__()
        self._stations = [
            [station.name, station.index, station.use_quickmix, station.use_quickmix]
            for station in stations
            if not station.is_quickmix
        ]
        self._highlight = 0

    def compose(self):
        with Vertical(classes="dialog", id="quickmix-dialog"):
            yield Static("QuickMix stations", classes="dialog-title")
            yield Static(
                "Choose which stations are included in QuickMix, then Apply.",
                classes="dialog-hint",
            )
            if self._stations:
                yield OptionList(id="quickmix-list", compact=True, markup=False)
            else:
                yield Static("No stations available.", classes="dialog-empty")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Cancel", id="quickmix-cancel")
                yield Button("Apply", id="quickmix-apply", variant="primary")

    def on_mount(self) -> None:
        if self._stations:
            self._rebuild()
            self.query_one("#quickmix-list", OptionList).focus()

    def _rebuild(self) -> None:
        option_list = self.query_one("#quickmix-list", OptionList)
        option_list.clear_options()
        for name, _index, _initial, current in self._stations:
            mark = "[x]" if current else "[ ]"
            option_list.add_option(Option(mark + " " + name))
        option_list.highlighted = self._highlight

    def on_option_list_option_selected(
        self, event: OptionList.OptionSelected
    ) -> None:
        if event.option_list.id != "quickmix-list":
            return
        index = event.option_index
        if index is None or not (0 <= index < len(self._stations)):
            return
        self._highlight = index
        self._stations[index][3] = not self._stations[index][3]
        self._rebuild()
        self.query_one("#quickmix-list", OptionList).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "quickmix-apply":
            toggles = [
                index
                for _name, index, initial, current in self._stations
                if initial != current
            ]
            self.dismiss(toggles)
        elif event.button.id == "quickmix-cancel":
            self.dismiss(None)


class SleepTimerModal(BaseModal):
    def __init__(self, remaining_seconds: float | None) -> None:
        super().__init__()
        self._remaining = remaining_seconds

    def compose(self):
        with Vertical(classes="dialog", id="sleep-dialog"):
            yield Static("Sleep timer", classes="dialog-title")
            if self._remaining is not None:
                minutes = max(1, int(round(self._remaining / 60)))
                hint = f"Timer active: about {minutes} minute(s) left. Pause playback after:"
            else:
                hint = "Pause playback automatically after:"
            yield Static(hint, classes="dialog-hint")
            yield OptionList(
                *[
                    Option("15 minutes", id="15"),
                    Option("30 minutes", id="30"),
                    Option("45 minutes", id="45"),
                    Option("60 minutes", id="60"),
                    Option("90 minutes", id="90"),
                ]
                + ([Option("Cancel timer", id="0")] if self._remaining is not None else []),
                id="sleep-list",
                compact=True,
                markup=False,
            )
            with Horizontal(classes="dialog-buttons"):
                yield Button("Close", id="sleep-cancel")

    def on_mount(self) -> None:
        self.query_one("#sleep-list", OptionList).focus()

    def on_option_list_option_selected(
        self, event: OptionList.OptionSelected
    ) -> None:
        if event.option_id is not None:
            self.dismiss(int(event.option_id))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "sleep-cancel":
            self.dismiss(None)


class ExplainModal(BaseModal):
    def __init__(self, text: str = "Fetching explanation…") -> None:
        super().__init__()
        self._text = text

    def compose(self):
        with Vertical(classes="dialog", id="explain-dialog"):
            yield Static("Why this song?", classes="dialog-title")
            with VerticalScroll(classes="dialog-scroll", id="explain-scroll"):
                yield Static(self._text, id="explain-text", classes="dialog-body")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Close", id="explain-close", variant="primary")

    def on_mount(self) -> None:
        try:
            self.query_one("#explain-scroll").focus()
        except Exception:
            pass

    def set_text(self, text: str) -> None:
        self._text = text
        try:
            self.query_one("#explain-text", Static).update(text)
        except Exception:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "explain-close":
            self.dismiss(None)


class SongDebugModal(BaseModal):
    """pianobar's debug lines (``name<tab>value``), which can be copied."""

    def __init__(self, info: str) -> None:
        super().__init__()
        self._info = info
        self._lines = info.splitlines()

    def compose(self):
        with Vertical(classes="dialog", id="debug-dialog"):
            yield Static("Song debug info", classes="dialog-title")
            yield OptionList(
                *(Text(line.expandtabs(14)) for line in self._lines),
                id="debug-list",
                compact=True,
                markup=False,
            )
            with Horizontal(classes="dialog-buttons"):
                yield Button("Copy", id="debug-copy")
                yield Button("Copy all", id="debug-copy-all")
                yield Button("Close", id="debug-close", variant="primary")

    def on_mount(self) -> None:
        lines = self.query_one("#debug-list", OptionList)
        for index, line in enumerate(self._lines):
            if line.startswith("audioUrl:"):
                lines.highlighted = index
        lines.focus()

    def _copy(self, name: str, text: str) -> None:
        if copy_text(text):
            self.notify(f"Copied {name}.")
        else:
            # not every terminal supports this, and none reports back
            self.app.copy_to_clipboard(text)
            self.notify(f"Asked the terminal to copy {name}.")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "debug-close":
            self.dismiss(None)
        elif event.button.id == "debug-copy-all":
            self._copy("all lines", self._info)
        elif event.button.id == "debug-copy":
            index = self.query_one("#debug-list", OptionList).highlighted
            if index is not None:
                name, _, value = self._lines[index].partition(":\t")
                self._copy(name, value)


HELP_TEXT = """[bold #7aa2f7]Pianotter keys[/]

[bold]Playback[/]
  [bold #7aa2f7]space[/]   Pause / resume
  [bold #7aa2f7]n[/]       Skip to next song
  [bold #7aa2f7], / .[/]   Back / forward 10 seconds, or click the progress bar
          [dim](needs the included pianobar)[/dim]
  [bold #7aa2f7]l[/]       Love current song
  [bold #7aa2f7]b[/]       Ban current song
  [bold #7aa2f7]t[/]       Tired (shelf song for a month)
  [bold #7aa2f7]m[/]       Bookmark song    [dim]Shift+M bookmarks the artist[/dim]
  [bold #7aa2f7]e[/]       Explain why this song is playing
  [bold #7aa2f7]z[/]       Sleep timer
  [bold #7aa2f7]minus / plus[/]  Volume down / up   [bold #7aa2f7]0[/] resets volume

[bold]Stations[/]
  [bold #7aa2f7]c[/]       Create a new station (search artist or song)
  [bold #7aa2f7]a[/]       Add music to the current station
  [bold #7aa2f7]r[/]       Rename current station
  [bold #7aa2f7]d[/]       Delete current station
  [bold #7aa2f7]x[/]       QuickMix station selection (on a QuickMix station)
  [bold #7aa2f7]v[/]       Create station from current song or artist
  [bold #7aa2f7]Tab[/]     Move focus to the station list; Enter switches station

[bold]Panes[/]
  [bold #7aa2f7]1[/]       Player     [bold #7aa2f7]2[/]  History     [bold #7aa2f7]3[/]  Settings
  [bold #7aa2f7]f[/]       Focus the station list
  [bold #7aa2f7]Esc[/]     Close a dialog or leave a settings field
  [bold #7aa2f7]ctrl+r[/]  Restart pianobar
  [bold #7aa2f7]?[/]       This help
  [bold #7aa2f7]q[/]       Quit (stops pianobar)

[dim]In --demo mode everything is simulated locally. In normal mode Pianotter
starts pianobar with a private config and talks to it through its control
FIFO and event_command hook; your own pianobar config is only edited from
the Settings pane.[/]
"""


class HelpModal(BaseModal):
    def __init__(self, image_protocol: str = "halfblock") -> None:
        super().__init__()
        self._image_protocol = image_protocol

    def compose(self):
        body = (
            HELP_TEXT
            + "\n[dim]Image renderer: "
            + self._image_protocol
            + " (change with --image-protocol)[/]\n"
        )
        with Vertical(classes="dialog", id="help-dialog"):
            yield Static("Help", classes="dialog-title")
            with VerticalScroll(classes="dialog-scroll", id="help-scroll"):
                yield Static(body, id="help-text", classes="dialog-body")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Close", id="help-close", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#help-scroll").focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "help-close":
            self.dismiss(None)
