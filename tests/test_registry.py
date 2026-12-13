import tempfile
import textwrap
import unittest
from pathlib import Path

from pcremote.registry import Param, ParamError, Registry, UnknownAction


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.reg = Registry()
        self.calls = []

    def _echo(self, **kwargs):
        self.calls.append(kwargs)
        return "done"

    def test_action_listed_in_order(self):
        self.reg.action("a.one", "One", group="G1")(self._echo)
        self.reg.action("a.two", "Two", group="G2", confirm="Sure?", danger=True,
                        params=[Param("n", "N", "number", default=5, min=1, max=10, presets=[1, 5])])(self._echo)
        actions = self.reg.list_actions()
        self.assertEqual([a["id"] for a in actions], ["a.one", "a.two"])
        two = actions[1]
        self.assertEqual(two["label"], "Two")
        self.assertEqual(two["group"], "G2")
        self.assertEqual(two["confirm"], "Sure?")
        self.assertTrue(two["danger"])
        self.assertEqual(two["params"][0]["name"], "n")
        self.assertEqual(two["params"][0]["presets"], [1, 5])
        self.assertFalse(actions[0]["danger"])
        self.assertIsNone(actions[0]["confirm"])

    def test_run_coerces_number_and_calls_handler(self):
        self.reg.action("a", "A", params=[Param("minutes", "Minutes", "number", min=1, max=1440)])(self._echo)
        self.assertEqual(self.reg.run("a", {"minutes": "30"}), "done")
        self.assertEqual(self.calls, [{"minutes": 30}])
        self.assertIsInstance(self.calls[0]["minutes"], int)

    def test_number_out_of_range_raises_param_error(self):
        self.reg.action("a", "A", params=[Param("minutes", "Minutes", "number", min=1, max=1440)])(self._echo)
        for bad in (0, 99999, "abc", None, True):
            with self.subTest(bad=bad):
                with self.assertRaises(ParamError):
                    self.reg.run("a", {"minutes": bad})
        self.assertEqual(self.calls, [])

    def test_time_param_validates(self):
        self.reg.action("a", "A", params=[Param("time", "Time", "time")])(self._echo)
        self.reg.run("a", {"time": "07:05"})
        self.assertEqual(self.calls, [{"time": "07:05"}])
        for bad in ("25:00", "7pm", "12:60", "", 1230):
            with self.subTest(bad=bad):
                with self.assertRaises(ParamError):
                    self.reg.run("a", {"time": bad})

    def test_choice_param_rejects_unknown(self):
        self.reg.action("a", "A", params=[Param("mode", "Mode", "choice", choices=["x", "y"])])(self._echo)
        self.reg.run("a", {"mode": "y"})
        with self.assertRaises(ParamError):
            self.reg.run("a", {"mode": "z"})

    def test_text_param_length_limit(self):
        self.reg.action("a", "A", params=[Param("msg", "Message", "text")])(self._echo)
        self.reg.run("a", {"msg": "hi"})
        with self.assertRaises(ParamError):
            self.reg.run("a", {"msg": "x" * 201})

    def test_missing_param_uses_default_else_error(self):
        self.reg.action("a", "A", params=[Param("n", "N", "number", default=30, min=1, max=60)])(self._echo)
        self.reg.action("b", "B", params=[Param("n", "N", "number", min=1, max=60)])(self._echo)
        self.reg.run("a", {})
        self.assertEqual(self.calls, [{"n": 30}])
        with self.assertRaises(ParamError):
            self.reg.run("b", {})

    def test_unknown_action_raises(self):
        with self.assertRaises(UnknownAction):
            self.reg.run("nope", {})
        self.assertTrue(issubclass(UnknownAction, KeyError))
        self.assertTrue(issubclass(ParamError, ValueError))

    def test_duplicate_id_raises_value_error(self):
        self.reg.action("a", "A")(self._echo)
        with self.assertRaises(ValueError):
            self.reg.action("a", "A again")(self._echo)

    def test_status_provider_error_is_skipped(self):
        @self.reg.status
        def broken():
            raise RuntimeError("boom")

        @self.reg.status
        def good():
            return [{"label": "Thing", "value": "ok"}]

        with self.assertLogs("pcremote", level="ERROR"):
            self.assertEqual(self.reg.statuses(), [{"label": "Thing", "value": "ok"}])

    def test_load_plugins_skips_underscore_and_survives_broken(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "good.py").write_text(textwrap.dedent("""
                def register(remote):
                    @remote.action("good.hello", "Hello")
                    def hello():
                        return "hi"
            """))
            (p / "_hidden.py").write_text("def register(remote):\n    remote.action('hidden', 'H')(lambda: 'x')\n")
            (p / "syntax_bad.py").write_text("def register(remote)\n    pass\n")
            (p / "raises.py").write_text("def register(remote):\n    raise RuntimeError('nope')\n")
            with self.assertLogs("pcremote", level="ERROR"):
                loaded = self.reg.load_plugins(p)
        self.assertEqual(loaded, ["good"])
        self.assertEqual([a["id"] for a in self.reg.list_actions()], ["good.hello"])
        self.assertEqual(self.reg.run("good.hello", {}), "hi")


if __name__ == "__main__":
    unittest.main()
