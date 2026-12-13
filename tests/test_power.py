import unittest
from datetime import datetime
from pathlib import Path

from pcremote.registry import Registry
from plugins import power

ROOT = Path(__file__).resolve().parent.parent
CANCEL = ["shutdown", "/a"]


class Result:
    def __init__(self, returncode):
        self.returncode = returncode


class FakeRunner:
    def __init__(self):
        self.calls = []
        self.codes = {}

    def __call__(self, args, **kwargs):
        self.calls.append(list(args))
        return Result(self.codes.get(tuple(args), 0))


class PowerTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 13, 22, 0)
        self.runner = FakeRunner()
        self.reg = Registry()
        power.register(self.reg, runner=self.runner, clock=lambda: self.now)

    def status(self):
        return self.reg.statuses()[0]["value"]

    def test_actions_registered(self):
        ids = [a["id"] for a in self.reg.list_actions()]
        self.assertEqual(ids, ["power.shutdown", "power.restart", "power.shutdown_in",
                               "power.shutdown_at", "power.cancel"])
        by_id = {a["id"]: a for a in self.reg.list_actions()}
        self.assertTrue(by_id["power.shutdown"]["danger"])
        self.assertIn("Unsaved work will be lost", by_id["power.shutdown"]["confirm"])
        self.assertEqual(by_id["power.shutdown_in"]["params"][0]["unit"], "min")
        self.assertEqual(self.status(), "None")
        self.assertEqual(by_id["power.shutdown"]["icon"], "power")
        self.assertEqual(by_id["power.restart"]["icon"], "restart")
        self.assertEqual(by_id["power.shutdown_at"]["icon"], "clock")
        self.assertFalse(by_id["power.cancel"]["listed"])
        self.assertEqual(by_id["power.shutdown_in"]["params"][0]["presets"], [15, 30, 60, 120])

    def test_status_banner_offers_cancel_only_when_scheduled(self):
        self.assertFalse(self.reg.statuses()[0]["active"])
        self.assertNotIn("action", self.reg.statuses()[0])
        self.reg.run("power.shutdown_in", {"minutes": 30})
        item = self.reg.statuses()[0]
        self.assertEqual(item["label"], "Shutdown scheduled")
        self.assertTrue(item["active"])
        self.assertEqual(item["action"], {"id": "power.cancel", "label": "Cancel"})

    def test_shutdown_now_command(self):
        self.reg.run("power.shutdown", {})
        self.assertEqual(self.runner.calls, [CANCEL, ["shutdown", "/s", "/t", "3"]])

    def test_restart_command(self):
        self.reg.run("power.restart", {})
        self.assertEqual(self.runner.calls, [CANCEL, ["shutdown", "/r", "/t", "3"]])

    def test_shutdown_in_30_minutes(self):
        msg = self.reg.run("power.shutdown_in", {"minutes": 30})
        self.assertEqual(self.runner.calls, [CANCEL, ["shutdown", "/s", "/t", "1800"]])
        self.assertIn("22:30", msg)
        self.assertEqual(self.status(), "at 22:30 (in 30 min)")

    def test_shutdown_at_later_today(self):
        self.reg.run("power.shutdown_at", {"time": "23:15"})
        self.assertEqual(self.runner.calls[-1], ["shutdown", "/s", "/t", "4500"])
        self.assertEqual(self.status(), "at 23:15 (in 1 h 15 min)")

    def test_shutdown_at_past_time_is_tomorrow(self):
        self.reg.run("power.shutdown_at", {"time": "21:00"})
        self.assertEqual(self.runner.calls[-1], ["shutdown", "/s", "/t", "82800"])
        self.assertEqual(self.status(), "at 21:00 tomorrow (in 23 h)")

    def test_shutdown_at_current_minute_is_tomorrow(self):
        self.reg.run("power.shutdown_at", {"time": "22:00"})
        self.assertEqual(self.runner.calls[-1], ["shutdown", "/s", "/t", "86400"])

    def test_reschedule_cancels_previous_and_updates_status(self):
        self.reg.run("power.shutdown_in", {"minutes": 60})
        self.reg.run("power.shutdown_in", {"minutes": 15})
        self.assertEqual(self.runner.calls, [CANCEL, ["shutdown", "/s", "/t", "3600"],
                                             CANCEL, ["shutdown", "/s", "/t", "900"]])
        self.assertEqual(self.status(), "at 22:15 (in 15 min)")

    def test_cancel_clears_status(self):
        self.reg.run("power.shutdown_in", {"minutes": 30})
        msg = self.reg.run("power.cancel", {})
        self.assertEqual(msg, "Scheduled shutdown cancelled.")
        self.assertEqual(self.runner.calls[-1], CANCEL)
        self.assertEqual(self.status(), "None")

    def test_cancel_with_nothing_pending(self):
        self.runner.codes[tuple(CANCEL)] = 1116
        self.assertEqual(self.reg.run("power.cancel", {}), "No shutdown was scheduled.")

    def test_pending_time_in_past_reads_none(self):
        self.reg.run("power.shutdown_in", {"minutes": 15})
        self.now = datetime(2026, 12, 13, 22, 16)
        self.assertEqual(self.status(), "None")

    def test_failed_command_raises_and_keeps_status(self):
        self.runner.codes[("shutdown", "/s", "/t", "1800")] = 5
        with self.assertRaises(RuntimeError):
            self.reg.run("power.shutdown_in", {"minutes": 30})
        self.assertEqual(self.status(), "None")

    def test_template_is_not_loaded(self):
        self.assertEqual(Registry().load_plugins(ROOT / "plugins"), ["power", "screen"])


if __name__ == "__main__":
    unittest.main()
