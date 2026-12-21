import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pianotter.bundled import SYSTEM_PIANOBAR, find_pianobar

# any dynamically linked program will do
PROGRAM = Path(shutil.which("cat") or "/bin/cat")


class BundledPianobarTests(unittest.TestCase):
    def setUp(self):
        base = ROOT / ".tmp"
        base.mkdir(exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="bundled-", dir=base))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.cache = self.tmp / "cache"

    def test_used_in_place(self):
        program = self.tmp / "pianobar"
        shutil.copy(PROGRAM, program)
        self.assertEqual(
            find_pianobar(self.cache, program), (str(program), False)
        )
        self.assertFalse(self.cache.exists())

    def test_extracted_from_zip(self):
        archive = self.tmp / "app.pyz"
        with zipfile.ZipFile(archive, "w") as handle:
            handle.write(PROGRAM, "bin/pianobar")
        old = self.cache / "bin" / "pianobar-0000"
        old.parent.mkdir(parents=True)
        old.write_text("previous version")
        member = zipfile.Path(archive, "bin/pianobar")
        command, skipped = find_pianobar(self.cache, member)
        self.assertFalse(skipped)
        self.assertEqual(Path(command).parent, self.cache / "bin")
        self.assertEqual(Path(command).read_bytes(), PROGRAM.read_bytes())
        self.assertEqual(list(old.parent.iterdir()), [Path(command)])
        # reused the next time
        before = Path(command).stat().st_ino
        self.assertEqual(find_pianobar(self.cache, member), (command, False))
        self.assertEqual(Path(command).stat().st_ino, before)

    def test_falls_back_to_installed_pianobar(self):
        self.assertEqual(
            find_pianobar(self.cache, self.tmp / "missing"),
            (SYSTEM_PIANOBAR, False),
        )
        broken = self.tmp / "pianobar"
        broken.write_bytes(b"\x7fELF for a different system")
        broken.chmod(0o755)
        self.assertEqual(
            find_pianobar(self.cache, broken), (SYSTEM_PIANOBAR, True)
        )
        # a library it needs is not installed (any more)
        data = PROGRAM.read_bytes()
        self.assertIn(b"libc.so.6\0", data)
        broken.write_bytes(data.replace(b"libc.so.6\0", b"libc.so.0\0"))
        self.assertEqual(
            find_pianobar(self.cache, broken), (SYSTEM_PIANOBAR, True)
        )


if __name__ == "__main__":
    unittest.main()
