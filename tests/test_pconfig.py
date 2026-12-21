import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))

from pianotter.models import ConfigValues
from pianotter.options import CONFIG_OPTIONS
from pianotter.pconfig import (
    MANAGED_ACTIONS,
    MANAGED_FORMATS,
    PianobarConfig,
    generate_managed,
    update_config_from_values,
)


class PianobarConfigTests(unittest.TestCase):
    def test_parse_preserves_comments_and_unknown_lines(self):
        text = (
            "# a comment\n"
            "user = me@example.com\n"
            "\n"
            "weird line without equals\n"
            "audio_quality=medium\n"
            "love_icon =  <3\n"
        )
        cfg = PianobarConfig(text)
        self.assertEqual(cfg.get("user"), "me@example.com")
        self.assertEqual(cfg.get("audio_quality"), "medium")
        # one leading space is stripped like pianobar does
        self.assertEqual(cfg.get("love_icon"), " <3")
        self.assertEqual(cfg.get("missing", "fallback"), "fallback")
        rendered = str(cfg)
        self.assertIn("# a comment", rendered)
        self.assertIn("weird line without equals", rendered)

    def test_last_value_wins_and_set_remove(self):
        cfg = PianobarConfig("user = old\nuser = new\n")
        self.assertEqual(cfg.get("user"), "new")
        cfg.set("user", "newer")
        self.assertEqual(cfg.get("user"), "newer")
        self.assertEqual(cfg.keys().count("user"), 1)
        cfg.remove("user")
        self.assertFalse(cfg.has("user"))
        cfg.set_or_remove("proxy", "")
        self.assertFalse(cfg.has("proxy"))
        cfg.set_or_remove("proxy", "http://x")
        self.assertEqual(cfg.get("proxy"), "http://x")

    def test_save_permissions_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pianobar" / "config"
            cfg = PianobarConfig("user = a@b.c\npassword = secret\n")
            cfg.save(path)
            self.assertTrue(path.exists())
            mode = path.stat().st_mode & 0o777
            self.assertEqual(mode, 0o600)
            loaded = PianobarConfig.load(path)
            self.assertEqual(loaded.get("password"), "secret")

    def test_values_and_credentials(self):
        cfg = PianobarConfig(
            "user = u@example.com\naudio_quality = low\nsort = name_za\n"
            "proxy = http://p:8080\nhistory = 9\nautoselect = 0\n"
            "gain_mul = 0.5\npassword_command = gpg --decrypt pw\n"
        )
        values = cfg.values()
        self.assertEqual(values.user, "u@example.com")
        self.assertFalse(values.password_set)
        self.assertEqual(values.password_command, "gpg --decrypt pw")
        self.assertEqual(values.audio_quality, "low")
        self.assertEqual(values.sort, "name_za")
        self.assertEqual(values.history, 9)
        self.assertFalse(values.autoselect)
        self.assertAlmostEqual(values.gain_mul, 0.5)
        self.assertTrue(cfg.credentials_present())
        self.assertFalse(PianobarConfig("user = x\n").credentials_present())
        self.assertFalse(PianobarConfig("password = y\n").credentials_present())

    def test_invalid_enum_values_fall_back(self):
        cfg = PianobarConfig("audio_quality = extreme\nsort = random\n")
        values = cfg.values()
        self.assertEqual(values.audio_quality, "high")
        self.assertEqual(values.sort, "name_az")

    def test_update_config_from_values(self):
        cfg = PianobarConfig("user = old\npassword = oldpw\nproxy = http://old\n")
        values = ConfigValues(
            user="new@example.com",
            password_command="",
            audio_quality="medium",
            proxy="",
            control_proxy="http://ctrl",
            sort="name_za",
            volume=-3,
            history=7,
            autoselect=False,
            gain_mul=0.8,
        )
        updated = update_config_from_values(
            cfg, values, new_password=None, clear_password=True
        )
        self.assertEqual(updated.get("user"), "new@example.com")
        self.assertFalse(updated.has("password"))
        self.assertFalse(updated.has("proxy"))
        self.assertEqual(updated.get("control_proxy"), "http://ctrl")
        self.assertEqual(updated.get("audio_quality"), "medium")
        self.assertEqual(updated.get("sort"), "name_za")
        self.assertEqual(updated.get("volume"), "-3")
        self.assertEqual(updated.get("history"), "7")
        self.assertEqual(updated.get("autoselect"), "0")
        self.assertEqual(updated.get("gain_mul"), "0.8")
        # new password replaces old
        updated2 = update_config_from_values(
            cfg, values, new_password="brandnew", clear_password=False
        )
        self.assertEqual(updated2.get("password"), "brandnew")

    def test_options(self):
        text = "timeout = 10\nca_bundle = /ca.crt\n# end\n"
        cfg = PianobarConfig(text)
        values = cfg.values()
        self.assertEqual(values.options["timeout"], "10")
        self.assertEqual(values.options["rpc_host"], "")
        updated = update_config_from_values(cfg, values)
        # unchanged options stay where they are, unset ones are not added
        self.assertTrue(str(updated).startswith(text))
        self.assertFalse(updated.has("rpc_host"))
        values.options.update(timeout="", bind_to="if!tun0")
        updated = update_config_from_values(cfg, values)
        self.assertFalse(updated.has("timeout"))
        self.assertEqual(updated.get("bind_to"), "if!tun0")
        managed = generate_managed(updated, "/fifo", "/hook")
        # an option that Pianotter replaces would have no effect
        for option in CONFIG_OPTIONS:
            if option.key != "event_command":
                line = f"{option.key} = 1\n"
                self.assertIn(
                    line, generate_managed(PianobarConfig(line), "/fifo", "/hook")
                )
        self.assertIn("bind_to = if!tun0\n", managed)

    def test_option_errors(self):
        options = {option.key: option for option in CONFIG_OPTIONS}
        for key, good, bad in (
            ("timeout", "1", "0"),
            ("buffer_seconds", "0", "-1"),
            ("sample_rate", "48000", "48k"),
            ("rpc_tls_port", "65535", "65536"),
            ("event_command", "/bin/sh", "/bin/sh -c"),
        ):
            self.assertIsNone(options[key].error(""))
            self.assertIsNone(options[key].error(good))
            self.assertIsNotNone(options[key].error(bad))

    def test_generate_managed_overrides_and_preserves(self):
        cfg = PianobarConfig(
            "# comment\n"
            "user = u@example.com\n"
            "password = pw\n"
            "fifo = /tmp/user-fifo\n"
            "event_command = /evil/hook\n"
            "autostart_station = 123\n"
            "act_songlove = L\n"
            "act_songpausetoggle2 = z\n"
            "format_msg_info = INFO %s\n"
            "audio_quality = low\n"
            "volume = 2\n"
        )
        text = generate_managed(
            cfg, fifo_path="/run/pt/ctl", event_command_path="/run/pt/eventcmd", volume=-4
        )
        managed = PianobarConfig(text)
        self.assertIn("# comment", text)
        self.assertEqual(managed.get("user"), "u@example.com")
        self.assertEqual(managed.get("password"), "pw")
        self.assertEqual(managed.get("audio_quality"), "low")
        self.assertEqual(managed.get("fifo"), "/run/pt/ctl")
        self.assertEqual(managed.get("event_command"), "/run/pt/eventcmd")
        self.assertEqual(managed.get("volume"), "-4")
        self.assertFalse(managed.has("autostart_station"))
        self.assertNotIn("fifo = /tmp/user-fifo", text)
        self.assertNotIn("event_command = /evil/hook", text)
        self.assertNotIn("autostart_station", text)
        for key, value in MANAGED_ACTIONS.items():
            self.assertEqual(managed.get(key), value, key)
        for key, value in MANAGED_FORMATS.items():
            self.assertEqual(managed.get(key), value, key)
        # only one value for each overridden key
        keys = managed.keys()
        self.assertEqual(keys.count("fifo"), 1)
        self.assertEqual(keys.count("act_songlove"), 1)


if __name__ == "__main__":
    unittest.main()
