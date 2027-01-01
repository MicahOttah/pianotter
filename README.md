# Pianotter

A terminal UI (TUI) wrapper for [pianobar](https://6xq.net/pianobar/), the
console Pandora client. It looks and feels like a modern TUI application:
now playing screen with album art, station browser, playback and rating
controls, a persistent history view, a settings pane for your Pandora
account and pianobar configuration, and a sleep timer.

![Pianotter in demo mode, showing the player with an otter playing the saxophone as the album cover](screenshot.png)

[See it playing a real station](screenshot2.png)

The UI is built with [Textual](https://textual.textualize.io/). All Python
dependencies are pure Python and bundled, so the checkout runs as-is and the
build script produces a single self-contained executable zipapp.

Album art can be displayed as real terminal graphics using the Kitty graphics
protocol, Sixel, or iTerm2 inline images (auto-detected, with a portable
truecolor half-block fallback).

## Quick start

```sh
# Try the UI immediately without a Pandora account or pianobar running:
./pianotter.py --demo

# Normal mode:
./pianotter.py

# Or build and run a single-file executable:
python3 tools/build.py --skip-vendor
./dist/pianotter.pyz --demo
./dist/pianotter.pyz
```

On first start in normal mode Pianotter opens the Settings pane and asks for
your Pandora email and password (or a `password_command` such as
`gpg --decrypt ~/.config/pianobar/password.gpg`). After saving, pianobar
starts, logs in, and you choose a station.

Requirements: Python 3.10 or newer, a POSIX system, and a terminal with 24-bit color for the album art.
A pianobar with seek support is included (see Seeking); if it does not run on
your system, `pianobar` has to be installed.
The code avoids hardcoded paths and includes Windows build/install scripts,
but it was developed and tested on Linux. Running a native Windows pianobar
port would additionally need an `event_command` wrapper that Windows can
execute (for example a `.cmd` file), because the generated hook is a Python
script with a shebang.

Other options:

```sh
./pianotter.py --pianobar /path/to/pianobar   # alternate pianobar binary
./pianotter.py --image-protocol kitty         # force kitty, sixel, iterm2 or halfblock
./pianotter.py --image-protocol auto          # default (or $PIANOTTER_IMAGE_PROTOCOL)
./pianotter.py --version
```

## Features

- **Player pane**
  - Album art rendered as real terminal graphics (Kitty, Sixel, iTerm2) or
    with Unicode half blocks and 24-bit color as a portable fallback.
  - Title, artist, album, station (and the real station when playing QuickMix).
  - Progress bar and elapsed/total time parsed from pianobar's own clock.
  - Pause/resume, next, love, ban, tired/shelf, bookmark song/artist, explain,
    volume controls, sleep timer.
  - "Up next" queue from pianobar's playlist, or a scrollable lyrics panel
    when lyrics are enabled in Settings and available for the current song.
  - Activity log showing pianobar messages and errors.
- **Stations sidebar**
  - Live station list, station switching with keyboard or mouse, current
    station marker, QuickMix markers.
  - Create a station with a search wizard that walks pianobar's own artist or
    track prompts.
  - Add music to the current station, rename and delete the current station,
    edit QuickMix selections, create a station from the current song or
    artist, add a shared station by ID.
- **Audio format** of the current song below the progress bar: channels, codec,
  bitrate and sample rate. This is what the decoder finds in the stream, not
  what Pandora calls it. Stereo is shown in green, mono in red. Needs the included pianobar.
- **History pane**
  - Persistent play history (time, title, artist, station, rating) stored as
    JSON under the user state directory.
  - Clear history with confirmation.
- **Settings pane**
  - Edit `~/.config/pianobar/config`: email, password or password command,
    audio quality, volume, history size, gain multiplier, auto-select, HTTP
    proxy, control proxy, station sort order, buffering, sample rate, audio
    pipe, event command, timeout, retries, network binding, CA certificates and
    the Pandora server's connection details.
  - Sub-tabs for Account, Playback (with stations), Lyrics, Network and
    Advanced; Save applies to the pianobar fields in all of them.
  - An empty field means pianobar's default. Not offered, because Pianotter
    replaces them: `fifo`, `autostart_station`, key bindings (`act_*`), message
    formats (`format_*`) and rating icons (`*_icon`).
  - Save, Save & restart, Reload, Restart pianobar.
  - Password is never displayed; leaving the field blank keeps the stored
    value. A "Clear saved password" button removes it on save.
- **Sleep timer** pauses playback after 15, 30, 45, 60 or 90 minutes and shows
  a countdown in the top bar.
- **Demo mode** (`--demo`) simulates stations, songs, progress, ratings and
  searches entirely in-process, useful for trying the UI or developing it.

### Album art sources

1. Pandora's `coverArt` URL from the `songstart` event (tries the URL as
   given, then HTTPS if it was HTTP).
2. If that fails or is empty, an otter playing an instrument is drawn. The
   song decides on the background colours and the instrument (curved or
   straight saxophone, flute, oboe, clarinet, bassoon, trumpet, French horn,
   tuba, drums, maracas, guitar, violin or double bass).

No other service is asked for covers.

Downloaded bytes are cached under `~/.cache/pianotter/art`. Pillow is used to
decode images if importable; otherwise ImageMagick (`magick`/`convert`) or
`ffmpeg` is invoked as a fallback. Without any decoder the placeholder art
remains in place. `--demo` always uses the otter so it works offline.

### Terminal image protocols

Before Textual starts, Pianotter probes the terminal (TGP query, primary device
attributes for Sixel, and cell pixel size) and combines that with environment
hints to pick a renderer:

| Protocol | Terminals (examples) | How it is drawn |
| --- | --- | --- |
| `kitty` | Kitty, Ghostty and other TGP-capable terminals | Kitty graphics protocol with Unicode placeholders; the image id is encoded in the placeholder cell colour and images are deleted/replaced on song change, resize and quit |
| `sixel` | foot, WezTerm, Konsole, mlterm, contour, xterm with sixel enabled | Built-in Sixel encoder (DCS palette + RLE bands); Pillow quantization is used when available, otherwise a pure-Python 6x6x6 colour cube with Bayer dithering |
| `iterm2` | iTerm2 | OSC 1337 inline image protocol with `width`/`height` given in cells |
| `halfblock` | Any truecolor terminal, including tmux | Upper-half-block Unicode cells, 2 vertical pixels per cell |

Environment hints cover terminals that are known from their variables even
if the probe cannot run: Konsole (`KONSOLE_VERSION`), Kitty, Ghostty, WezTerm,
foot, mlterm, contour and iTerm2. Konsole and WezTerm always use Sixel in
auto mode: they answer the Kitty query but lack the Unicode placeholders
Pianotter needs to position the image. Auto-detection falls back to `halfblock`
when not attached to a terminal, on `TERM=dumb`, when no known protocol is
reported, or inside tmux without passthrough enabled. Inside tmux, graphics sequences are wrapped in tmux's DCS
passthrough envelope; enable it with `set -g allow-passthrough on` (and use
`--image-protocol` explicitly if auto-detection cannot see the outer
terminal). `--image-protocol` or `$PIANOTTER_IMAGE_PROTOCOL` overrides the
choice. The Help dialog (`?`) shows the active renderer.

Kitty placeholders require exact 24-bit cell colours, so selecting `kitty`
clears `NO_COLOR` and sets `COLORTERM=truecolor` before Textual starts. The
Sixel and iTerm2 renderers keep the terminal's colour preferences for the UI
itself and supply image colours directly.

### Lyrics

Settings > Lyrics has two switches, both **off by default** and saved
immediately in Pianotter's own state file (`lyrics_enabled` and
`lyrics_saved_credentials`; they are not written to pianobar's config):

- **Show lyrics** replaces the Up next panel with a scrollable lyrics panel
  for the current song. The album art area becomes slightly smaller so the
  panel has more rows (about 8 lyric lines at 110x30). Long lyrics scroll with
  the mouse wheel, or focus the panel with `Tab` and use the arrow or
  Page Up/Down keys. When the switch is off, Up next appears as before.
- **Use saved account** signs in to Pandora's lyrics service with the email
  and password (or `password_command`) saved for pianobar, instead of an
  anonymous listener session. If the account login fails, it falls back to
  an anonymous session. No password or auth token is logged or displayed, and
  the lyrics session token is kept in memory only.

Lyrics come from Pandora's own lyrics service
(`/api/v4/catalog/getFullLyricsV2`), the endpoint Pandora's web player calls;
lyrics are licensed and provided by LyricFind. The included
pianobar reports the track's `pandoraId` in its event payload, which is used
for an exact lookup. With another pianobar binary that lacks that field,
Pianotter falls back to Pandora search by artist and title.

Lyrics are **plain text only**: Pandora returns `trackPandoraId`,
`lyricText` and `credits`, with no line or word timestamps, so they cannot be
synchronised or highlighted against playback. Verse breaks are preserved from
the blank lines. Availability varies by song and region; when no lyrics are
available the panel says so. The panel shows the credits and the LyricFind
attribution. Demo mode (`--demo`) uses short bundled sample lyrics for some
demo songs so the panel can be tried offline.

## Keys

| Key | Action |
| --- | --- |
| `1` / `2` / `3` | Show Player / History / Settings pane |
| `space` | Pause / resume |
| `n` | Next song |
| `,` / `.` | Back / forward 10 seconds (needs seek support, see below) |
| `l` | Love current song |
| `b` | Ban current song |
| `t` | Tired (shelf for one month) |
| `m` / `M` | Bookmark song / artist |
| `e` | Explain why this song is playing |
| `z` | Sleep timer |
| `minus` / `plus` / `0` | Volume down / up / reset |
| `c` | Create station (search wizard) |
| `a` | Add music to current station |
| `r` | Rename current station |
| `d` | Delete current station (confirmation required) |
| `x` | QuickMix station selection (when on a QuickMix station) |
| `v` | Create station from current song or artist |
| `f` | Focus the station list (`Enter` switches station) |
| `h` | History pane |
| `Tab` | Move focus between widgets / form fields |
| `Esc` | Close a dialog, or leave a settings field |
| `?` | Help dialog |
| `ctrl+r` | Restart pianobar |
| `q` / `Ctrl+C` | Quit (stops pianobar) |

In Settings, fields capture printable keys as text. Press `Esc` to leave a
field before using `1`/`2`/`3` or other single-letter shortcuts.

## How it drives pianobar

Pianotter launches pianobar as a child process with a private
`XDG_CONFIG_HOME` pointing at its runtime directory. The managed config is
generated from your real `~/.config/pianobar/config` on every launch:

- Credentials and regular settings are copied unchanged.
- `fifo` and `event_command` are replaced with paths inside the runtime
  directory. Your own `event_command` still runs for every event, but its
  output is discarded.
- `autostart_station` is removed so the TUI can always present the station
  picker or resume your last station.
- Key bindings (`act_*`) are pinned to pianobar's defaults so FIFO commands
  mean the same thing regardless of your own bindings.
- Message formats are replaced with simple `!I!`, `!E!`, `!Q!`, `!L!`,
  `!T!`, `!N!` markers so the stdout reader can reliably recognise
  prompts, lists, errors, explanations and clock updates.

Your own config file is only modified when you press Save in Settings.

Commands are written to pianobar's FIFO (`next`, `love`, station selection,
search wizard prompt answers, and so on). Events arrive through a generated
`event_command` script that forwards pianobar's `key=value` payload over a
Unix domain socket (or a loopback TCP socket with a random token on Windows
or when the runtime path is too long) to the TUI. Prompt state for station
search, rename, delete and QuickMix flows is read from pianobar's stdout
markers. Station picker flags (`q`, `Q`, `S`) come from pianobar's own
station list output, which also tells the TUI which station is QuickMix.

### Seeking

The original pianobar cannot seek, so Pianotter comes with a modified one in
`pianotter/bin`. It has an `act_songseek` command and reports the download
status through `%b` in `format_time`, and the audio format through `%f`.

- Click the progress bar or press `,` / `.` to change the position.
- The part of the bar that has been downloaded is shaded. Selecting a later
  position shows "Buffering…" until the download gets there.

The included program runs on x86-64 Linux systems with glibc 2.29 or newer. It
contains the required parts of FFmpeg, but needs libao, libcurl, libgcrypt and
json-c. Installing your distribution's `pianobar` package is an easy way to get
all of them. If the program cannot run, Pianotter says so in the activity log
and uses the installed pianobar, which works as usual but without seeking.
`--pianobar` or `$PIANOTTER_PIANOBAR` override the choice.

Its source is the `seek` branch of
[MicahOttah/pianobar](https://github.com/MicahOttah/pianobar/tree/seek), a fork
of [PromyLOPh/pianobar](https://github.com/PromyLOPh/pianobar). It is compiled
in a container by `contrib/portable/build.sh`. To include a new version, pass the directory containing the
result to the build script, for example with the source in `pianobar/`:

```sh
git clone -b seek https://github.com/MicahOttah/pianobar.git
pianobar/contrib/portable/build.sh .tmp/pianobar-build/portable
python3 tools/build.py --skip-vendor --pianobar .tmp/pianobar-build/portable/dist
```

Runtime and state locations follow XDG conventions:

| What | Location |
| --- | --- |
| Your pianobar config (edited by Settings) | `$XDG_CONFIG_HOME/pianobar/config` (default `~/.config/...`) |
| History and last station/volume | `$XDG_STATE_HOME/pianotter/` (default `~/.local/state/pianotter/`) |
| Art cache | `$XDG_CACHE_HOME/pianotter/art/` (default `~/.cache/pianotter/art/`) |
| Runtime FIFO, socket, managed config | `$XDG_RUNTIME_DIR/pianotter/` (fallback: cache dir) |
| Demo mode state | under the state/cache directories in `demo/` |

## Installing

The checkout is directly runnable with `./pianotter.py`. To build the clean
vendor directory and the single-file executable:

```sh
python3 tools/build.py            # or tools/build.sh / tools/build.ps1
python3 tools/build.py --skip-vendor   # rebuild zipapp only
```

`tools/build.py` installs the pinned packages from `requirements.txt` into
`vendor/` and packs `pianotter/` plus `vendor/` into `dist/pianotter.pyz` with
a `#!/usr/bin/env python3` shebang.

Install the zipapp on POSIX:

```sh
tools/install.sh ~/.local/bin/pianotter
```

Build an RPM package for Fedora and similar distributions (requires `rpmbuild`):

```sh
tools/build_rpm.sh
sudo dnf install ./dist/pianotter-0.1.5-1.x86_64.rpm
```

On Windows, `tools/install.ps1` copies `pianotter.pyz` and writes a
`pianotter.cmd` wrapper next to it. `pianotter.cmd` in the checkout runs the
launcher with Python from the repository root.

## Development

Run the test suite with the standard library test runner:

```sh
python3 -m unittest discover -s tests -v
```

The suite has 100 tests covering config parsing and generation, the stdout
parser, event payload parsing, album art fetching/decoding/rendering (with
injected fetchers and decoders), terminal image protocol detection and
encoders (Kitty placeholders/sequences, Sixel round-trip decoding, iTerm2
sequences, tmux wrapping), lyrics response parsing, anonymous and saved-account
session handling (with an in-memory Pandora API), password and password_command
reading, history/state storage, a full asynchronous backend interaction test
against `tests/fake_pianobar.py` (a protocol stand-in for pianobar), and
Textual UI tests using both the demo backend and the fake pianobar backend
(including the Settings flow from missing credentials to playback and the
lyrics toggles/panel).

Layout:

```
pianotter.py              checkout launcher (adds vendor/ to sys.path)
pianotter/
  __main__.py            CLI entry point
  app.py                 Textual App, panes, action handlers
  modals.py              dialog screens (station picker, wizard, help, ...)
  widgets.py             AlbumArt renderer, SeekBar, ActivityLog, button
  style.tcss             stylesheet (loaded via importlib.resources)
  backend.py             PianobarBackend (process/FIFO/socket/stdout) and DemoBackend
  output.py              streaming parser for pianobar stdout markers
  bundled.py             finds the included or installed pianobar
  bin/                   included pianobar (generated) and its license
  events.py              key=value event payload parsing
  lyrics.py              Pandora lyrics lookup and demo lyrics
  pconfig.py             pianobar config reader/writer and managed config
  options.py             pianobar options offered as text fields in Settings
  artwork.py             album art fetch, decode, resize, half-block cells
  otter.py               the backup album cover
  clipboard.py           copying text with wl-copy, xclip, xsel or pbcopy
  terminal_image.py      protocol detection, Kitty/Sixel/iTerm2 encoders
  storage.py             history and state persistence
  models.py              dataclasses and rating constants
  paths.py               XDG path resolution
tests/                   unittest suite and fake_pianobar.py
tools/                   build.py, build.sh/ps1, build_rpm.sh, install.sh/ps1
packaging/               RPM spec file
vendor/                  bundled pure-Python dependencies (generated)
dist/pianotter.pyz       self-contained executable (generated)
requirements.txt         pinned dependency versions
```

## Verification notes and limitations

- The protocol behavior was verified against `tests/fake_pianobar.py` with
  the same managed config, FIFO, event_command shim, stdout markers and
  prompt flows as pianobar 2024.12.21 (the installed binary's source was
  consulted for the exact protocol). Live login, playback, album art and
  seeking with the modified pianobar were checked manually.
- Terminal graphics support was verified by unit tests (including a Sixel
  decoder that round-trips encoded images, Kitty placeholder/diacritic/colour
  encoding, and Rich/Textual segment preservation) and by running the real app
  in a pseudo-terminal and inspecting the emitted bytes for Sixel (`\x1bPq`
  sequences), iTerm2 (OSC 1337) and Kitty (`\x1b_G` transmit/place/delete,
  Unicode placeholders with exact image-id foreground colour). Sixel output
  was also checked visually in Konsole 26.08; Kitty and iTerm2 themselves
  were not. The half-block renderer was
  verified in tmux at 80x24 and 110x34.
- Lyrics were verified live against Pandora's public web API with an
  anonymous session: `v4/catalog/getFullLyricsV2` returned `lyricText`,
  `credits` and `trackPandoraId` for several tracks, and the search fallback
  found and loaded a track by artist and title. The response contains no
  timestamps or timing fields. The account login path was unit-tested with a
  fake API and checked live only with deliberately invalid credentials
  (which fell back to anonymous); a real-account login and lyrics fetch were
  not exercised here. The added `pandoraId` event field in the included
  pianobar was compiled and the 23 player tests passed; the field was not
  observed against a live Pandora playlist in this environment.
- Not included by request or scope: scrobbling/Last.fm, station genre
  browser, seed/feedback management (`=` in pianobar), Pandora account
  settings (`!` in pianobar), and rating songs from the history pane.
  The history pane is intentionally view-only and persistent.

## Built with

Pianotter is a front end for other people's work:

- [pianobar](https://github.com/PromyLOPh/pianobar) by Lars-Dominik Braun and
  contributors plays the music and talks to Pandora
- [FFmpeg](https://ffmpeg.org/) decodes the audio
- [Textual](https://github.com/Textualize/textual) and
  [Rich](https://github.com/Textualize/rich) draw the interface
- The packages those two need, included unmodified in `vendor/`:
  [Pygments](https://pygments.org),
  [markdown-it-py](https://github.com/executablebooks/markdown-it-py),
  [mdit-py-plugins](https://github.com/executablebooks/mdit-py-plugins),
  [mdurl](https://github.com/executablebooks/mdurl),
  [linkify-it-py](https://github.com/tsutsu3/linkify-it-py),
  [platformdirs](https://github.com/tox-dev/platformdirs) and
  [typing_extensions](https://github.com/python/typing_extensions)

## License

Pianotter is licensed under the GNU General Public License, version 3, see
[LICENSE](LICENSE). The included components have their own licenses: pianobar
(MIT) and FFmpeg (LGPL 2.1 or later) in `pianotter/bin`, and the Python packages
in `vendor/` (MIT, BSD and PSF).
