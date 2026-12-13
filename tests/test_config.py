import json
import tempfile
import unittest
from pathlib import Path

from pcremote.config import Config, load_config, save_config


class ConfigTests(unittest.TestCase):
    def test_config_roundtrip_and_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.json"
            cfg = load_config(path)
            self.assertEqual(cfg, Config(port=8765, host="0.0.0.0", pin_hash="", plugins_dir="plugins"))
            cfg.pin_hash = "abc"
            cfg.port = 9000
            save_config(cfg, path)
            self.assertEqual(load_config(path), cfg)

    def test_config_ignores_unknown_keys(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.json"
            path.write_text(json.dumps({"port": 1234, "surprise": True}))
            cfg = load_config(path)
            self.assertEqual(cfg.port, 1234)
            self.assertEqual(cfg.pin_hash, "")


if __name__ == "__main__":
    unittest.main()
