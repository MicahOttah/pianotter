"""pianobar options that Settings offers as plain text fields.

An empty field means pianobar's default and leaves the option out of the
config file. Options that would have no effect are missing on purpose: Pianotter
replaces the FIFO, key bindings and message formats, resumes the last station
itself and draws its own rating icons.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

PLAYBACK = "Playback"
NETWORK = "Network"
SERVER = "Advanced"


@dataclass(frozen=True)
class ConfigOption:
    key: str
    section: str
    label: str
    placeholder: str
    kind: str = "text"  # text, int or command
    minimum: int = 0
    maximum: int | None = None
    hint: str = ""

    @property
    def widget_id(self) -> str:
        return "opt-" + self.key.replace("_", "-")

    def error(self, value: str) -> str | None:
        """Explain why pianobar could not use ``value``."""
        if not value:
            return None
        if self.kind == "int":
            try:
                number = int(value)
            except ValueError:
                return f"{self.label} must be a whole number."
            if self.maximum is not None and not (
                self.minimum <= number <= self.maximum
            ):
                return (
                    f"{self.label} must be between {self.minimum} "
                    f"and {self.maximum}."
                )
            if number < self.minimum:
                return f"{self.label} must be at least {self.minimum}."
        elif self.kind == "command":
            path = os.path.expanduser(value)
            if not (os.path.isfile(path) and os.access(path, os.X_OK)):
                return f"{self.label} must be an executable file, without arguments."
        return None


CONFIG_OPTIONS = (
    ConfigOption(
        "buffer_seconds", PLAYBACK, "Buffer (seconds)", "5", "int",
        hint="How much of a song is downloaded before it starts playing.",
    ),
    ConfigOption(
        "sample_rate", PLAYBACK, "Sample rate (Hz)", "0", "int",
        hint="0 keeps the song's own rate.",
    ),
    ConfigOption(
        "audio_pipe", PLAYBACK, "Audio pipe", "/path/to/fifo",
        hint="Sends the sound to an existing named pipe instead of the speakers.",
    ),
    ConfigOption(
        "event_command", PLAYBACK, "Event command", "/path/to/script", "command",
        hint="Your own script, run for every pianobar event, e.g. for scrobbling.",
    ),
    ConfigOption(
        "timeout", NETWORK, "Timeout (seconds)", "30", "int", minimum=1
    ),
    ConfigOption("max_retry", NETWORK, "Retries", "5", "int", minimum=1),
    ConfigOption(
        "bind_to", NETWORK, "Bind to", "if!tun0 or host!192.0.2.1",
        hint="Network interface or address for Pandora requests, not for songs.",
    ),
    ConfigOption(
        "ca_bundle", NETWORK, "CA certificates",
        "/etc/ssl/certs/ca-certificates.crt",
    ),
    ConfigOption("rpc_host", SERVER, "Host", "tuner.pandora.com"),
    ConfigOption(
        "rpc_tls_port", SERVER, "TLS port", "443", "int", minimum=1, maximum=65535
    ),
    ConfigOption("partner_user", SERVER, "Partner user", "pianobar's default"),
    ConfigOption(
        "partner_password", SERVER, "Partner password", "pianobar's default"
    ),
    ConfigOption("device", SERVER, "Device", "pianobar's default"),
    ConfigOption("encrypt_password", SERVER, "Encryption key", "pianobar's default"),
    ConfigOption("decrypt_password", SERVER, "Decryption key", "pianobar's default"),
)
