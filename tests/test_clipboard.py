import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pianotter.clipboard import clipboard_commands, copy_text


class ClipboardTest(unittest.TestCase):
    def test_commands_match_the_session(self):
        def names(env):
            return [command[0] for command in clipboard_commands(env)]

        self.assertEqual(names({"WAYLAND_DISPLAY": "w"}), ["wl-copy", "pbcopy"])
        self.assertEqual(names({"DISPLAY": ":0"}), ["xclip", "xsel", "pbcopy"])
        self.assertEqual(names({}), ["pbcopy"])

    def test_copy_uses_the_first_working_program(self):
        base = ROOT / ".tmp"
        base.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="clip-", dir=base) as directory:
            for name, body in (
                ("wl-copy", "exit 1"),
                ("xclip", f'read -r text; echo "$text" > "{directory}/out"'),
            ):
                script = Path(directory, name)
                script.write_text(f"#!/bin/sh\n{body}\n")
                script.chmod(0o755)
            env = {"PATH": directory, "WAYLAND_DISPLAY": "w", "DISPLAY": ":0"}
            with mock.patch.dict(os.environ, env):
                self.assertTrue(copy_text("http://example.com/?a=%2F"))
            self.assertEqual(
                Path(directory, "out").read_text(), "http://example.com/?a=%2F\n"
            )
            with mock.patch.dict(os.environ, {"PATH": directory}, clear=True):
                self.assertFalse(copy_text("text"))


if __name__ == "__main__":
    unittest.main()
