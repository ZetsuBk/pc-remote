import io
import sys
import unittest

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None

from pcremote.registry import ParamError, Registry

if Image is not None:
    from plugins import screen

MAIN = (0, 0, 1920, 1080, True)
LEFT = (-1080, -836, 0, 1084, False)  # the user's portrait monitor


@unittest.skipIf(Image is None, "Pillow not installed")
class NameMonitorTests(unittest.TestCase):
    def test_name_monitors_user_layout(self):
        self.assertEqual(screen.name_monitors([LEFT, MAIN]), ["Left", "Main"])

    def test_name_monitors_right_above_and_repeats(self):
        mons = [MAIN, (1920, 0, 3840, 1080, False), (0, -1080, 1920, 0, False),
                (0, 1080, 1920, 2160, False), (3840, 0, 5760, 1080, False)]
        self.assertEqual(screen.name_monitors(mons), ["Main", "Right", "Above", "Below", "Right 2"])


@unittest.skipIf(Image is None, "Pillow not installed")
class ScreenPluginTests(unittest.TestCase):
    def setUp(self):
        self.monitors = [LEFT, MAIN]
        self.grabs = []
        self.events = []
        self.saver_states = []  # values screensaver_running() returns, in order; then False
        self.grab_size = None
        self.reg = Registry()
        screen.register(self.reg, grab=self.grab, monitors=lambda: list(self.monitors),
                        screensaver_running=lambda: self.saver_states.pop(0) if self.saver_states else False,
                        wake=lambda: self.events.append("wake"), sleep=lambda s: self.events.append(f"sleep {s}"))

    def grab(self, bbox, all_screens):
        self.events.append("grab")
        self.grabs.append((bbox, all_screens))
        left, top, right, bottom = bbox
        return Image.new("RGB", self.grab_size or (right - left, bottom - top), (30, 60, 90))

    def render(self, name):
        data, ctype = self.reg.render("screen.view", {"screen": name})
        self.assertEqual(ctype, "image/jpeg")
        return Image.open(io.BytesIO(data)), data

    def test_choices_from_monitors(self):
        image = self.reg.list_images()[0]
        self.assertEqual(image["id"], "screen.view")
        self.assertEqual(image["label"], "Screen")
        self.assertEqual(image["group"], "Screen")
        self.assertEqual(image["params"][0]["name"], "screen")
        self.assertEqual(image["params"][0]["choices"], ["Main", "Left"])  # Main first
        self.assertEqual(image["params"][0]["default"], "Main")

    def test_render_main_grabs_its_rect_and_returns_jpeg(self):
        img, data = self.render("Main")
        self.assertTrue(data.startswith(b"\xff\xd8"))
        self.assertEqual(self.grabs, [((0, 0, 1920, 1080), True)])
        self.assertEqual(img.size, (1920, 1080))

    def test_render_left_portrait(self):
        img, _ = self.render("Left")
        self.assertEqual(self.grabs, [((-1080, -836, 0, 1084), True)])
        self.assertEqual(img.size, (1080, 1920))

    def test_render_downscales_4k(self):
        self.grab_size = (3840, 2160)
        img, _ = self.render("Main")
        self.assertEqual(img.size, (1920, 1080))

    def test_wakes_screensaver_and_waits_until_it_is_gone(self):
        self.saver_states = [True, True, True, False]
        self.render("Main")
        self.assertEqual(self.events, ["wake", "sleep 0.1", "sleep 0.1", "sleep 0.1", "grab"])

    def test_screensaver_that_wont_close(self):
        def broken(bbox, all_screens):
            raise OSError("screen grab failed")
        reg = Registry()
        sleeps = []
        screen.register(reg, grab=broken, monitors=lambda: [MAIN], screensaver_running=lambda: True,
                        wake=lambda: None, sleep=sleeps.append)
        with self.assertRaises(RuntimeError) as cm:
            reg.render("screen.view", {"screen": "Main"})
        self.assertEqual(str(cm.exception), "Can't see the screen. The screensaver didn't close.")
        self.assertEqual(len(sleeps), 30)  # gave it 3 seconds

    def test_no_wake_when_not_running(self):
        self.render("Main")
        self.assertEqual(self.events, ["grab"])

    def test_grab_failure_says_locked(self):
        def broken(bbox, all_screens):
            raise OSError("screen grab failed")
        reg = Registry()
        screen.register(reg, grab=broken, monitors=lambda: [MAIN], screensaver_running=lambda: False,
                        wake=lambda: None, sleep=lambda s: None)
        with self.assertRaises(RuntimeError) as cm:
            reg.render("screen.view", {"screen": "Main"})
        self.assertEqual(str(cm.exception), "Can't see the screen. The PC may be locked.")

    def test_unplugged_monitor_param_error(self):
        self.monitors = [MAIN]
        with self.assertRaises(ParamError) as cm:
            self.reg.render("screen.view", {"screen": "Left"})
        self.assertEqual(str(cm.exception), "That screen isn't connected.")


@unittest.skipIf(Image is None or sys.platform != "win32", "Windows with Pillow only")
class RealMonitorTests(unittest.TestCase):
    def test_wake_returns_number_of_screensaver_windows_closed(self):
        # With no screensaver running there is nothing to close, and nothing else is touched.
        if screen.screensaver_running():
            self.skipTest("a screensaver is running")
        self.assertEqual(screen.wake(), 0)

    def test_list_monitors_finds_primary(self):
        mons = screen.list_monitors()
        self.assertGreaterEqual(len(mons), 1)
        self.assertEqual(sum(1 for m in mons if m[4]), 1)
        for left, top, right, bottom, _ in mons:
            self.assertGreater(right, left)
            self.assertGreater(bottom, top)


if __name__ == "__main__":
    unittest.main()
