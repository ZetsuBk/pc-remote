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

    def test_action_icon_and_listed_flags(self):
        self.reg.action("a", "A")(self._echo)
        self.reg.action("b", "B", icon="power", listed=False)(self._echo)
        a, b = self.reg.list_actions()
        self.assertEqual((a["icon"], a["listed"]), (None, True))
        self.assertEqual((b["icon"], b["listed"]), ("power", False))
        self.assertEqual(self.reg.run("b", {}), "done")  # unlisted actions still run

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


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.reg = Registry()

    def test_image_listed_separately(self):
        self.reg.action("a.one", "One")(lambda: "x")

        @self.reg.image("cam.view", "Camera", group="Cams", refresh=2.5,
                        params=[Param("which", "Which", "choice", choices=["a", "b"])])
        def view(which):
            return b"img", "image/png"

        self.assertEqual([a["id"] for a in self.reg.list_actions()], ["a.one"])
        images = self.reg.list_images()
        self.assertEqual(len(images), 1)
        self.assertEqual(images[0]["id"], "cam.view")
        self.assertEqual(images[0]["label"], "Camera")
        self.assertEqual(images[0]["group"], "Cams")
        self.assertEqual(images[0]["refresh"], 2.5)
        self.assertIsNone(images[0]["icon"])
        self.assertEqual(images[0]["params"][0]["choices"], ["a", "b"])

    def test_render_coerces_params(self):
        seen = []

        @self.reg.image("v", "V", params=[Param("n", "N", "number", min=1, max=5)])
        def view(n):
            seen.append(n)
            return b"\x89PNG", "image/png"

        self.assertEqual(self.reg.render("v", {"n": "3"}), (b"\x89PNG", "image/png"))
        self.assertEqual(seen, [3])
        with self.assertRaises(ParamError):
            self.reg.render("v", {"n": "9"})

    def test_render_unknown_raises(self):
        self.reg.action("a", "A")(lambda: "x")
        for name in ("nope", "a"):  # an action is not an image
            with self.subTest(name=name):
                with self.assertRaises(UnknownAction):
                    self.reg.render(name, {})

    def test_render_bad_result_raises_type_error(self):
        self.reg.image("str", "S")(lambda: "not bytes")
        self.reg.image("type", "T")(lambda: (b"x", "text/html"))
        for name in ("str", "type"):
            with self.subTest(name=name):
                with self.assertRaises(TypeError):
                    self.reg.render(name, {})

    def test_image_id_clashes_with_action(self):
        self.reg.action("same", "A")(lambda: "x")
        with self.assertRaises(ValueError):
            self.reg.image("same", "I")
        self.reg.image("img", "I")(lambda: (b"", "image/png"))
        with self.assertRaises(ValueError):
            self.reg.action("img", "A")


if __name__ == "__main__":
    unittest.main()
