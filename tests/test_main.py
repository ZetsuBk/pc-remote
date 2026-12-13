import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from pcremote import __main__ as entry
from pcremote.auth import verify_pin
from pcremote.config import Config, load_config, save_config


class MainTests(unittest.TestCase):
    def test_serve_without_pin_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            err = io.StringIO()
            with redirect_stderr(err), mock.patch.object(entry, "setup_logging"):
                code = entry.main([], config_path=Path(d) / "config.json")
        self.assertEqual(code, 2)
        self.assertIn("No PIN set. Run install.ps1 or: python -m pcremote set-pin", err.getvalue())

    def test_set_pin_saves_hash(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.json"
            save_config(Config(port=9001), path)
            with mock.patch.object(entry, "ask_pin", return_value="4321"):
                code = entry.main(["set-pin"], config_path=path)
            cfg = load_config(path)
        self.assertEqual(code, 0)
        self.assertEqual(cfg.port, 9001)
        self.assertTrue(verify_pin("4321", cfg.pin_hash))

    def test_ask_pin_uses_window_when_stdin_is_nul(self):
        # On Windows the NUL device reports isatty() == True, but there is no console to type in.
        with open(os.devnull) as nul, \
                mock.patch.object(entry.sys, "stdin", nul), \
                mock.patch.object(entry, "_ask_pin_console", return_value="console") as console, \
                mock.patch.object(entry, "_ask_pin_window", return_value="window") as window:
            self.assertEqual(entry.ask_pin(), "window")
        console.assert_not_called()
        window.assert_called_once()

    def test_unknown_command_exits_2(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(entry.main(["bogus"], config_path=Path("unused.json")), 2)


if __name__ == "__main__":
    unittest.main()
