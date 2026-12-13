import unittest
from unittest import mock

from pcremote import auth
from pcremote.auth import Lockout, PinChecker, hash_pin, validate_pin, verify_pin


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class PinTests(unittest.TestCase):
    def test_hash_verify_roundtrip(self):
        stored = hash_pin("1234", iterations=1000)
        self.assertTrue(stored.startswith("pbkdf2_sha256$1000$"))
        self.assertTrue(verify_pin("1234", stored))

    def test_default_iterations_is_200000(self):
        self.assertEqual(hash_pin("1234", salt=b"x" * 16).split("$")[1], "200000")

    def test_wrong_pin_fails(self):
        stored = hash_pin("1234", iterations=1000)
        self.assertFalse(verify_pin("1235", stored))
        self.assertFalse(verify_pin("", stored))

    def test_hash_is_salted(self):
        self.assertNotEqual(hash_pin("1234", iterations=1000), hash_pin("1234", iterations=1000))

    def test_malformed_hash_returns_false(self):
        for bad in ("", "nonsense", "pbkdf2_sha256$x$zz$yy", "md5$1$00$00", None):
            with self.subTest(bad=bad):
                self.assertFalse(verify_pin("1234", bad))

    def test_validate_pin_rejects_short(self):
        for bad in ("", "123", "    "):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_pin(bad)
        validate_pin("1234")


class LockoutTests(unittest.TestCase):
    def test_lockout_after_five_failures(self):
        clock = FakeClock()
        lock = Lockout(clock=clock)
        for _ in range(4):
            lock.fail("1.2.3.4")
        self.assertEqual(lock.remaining("1.2.3.4"), 0)
        lock.fail("1.2.3.4")
        self.assertEqual(lock.remaining("1.2.3.4"), 300)
        self.assertEqual(lock.remaining("5.6.7.8"), 0)
        clock.t += 301
        self.assertEqual(lock.remaining("1.2.3.4"), 0)

    def test_failures_start_over_after_lock_expires(self):
        clock = FakeClock()
        lock = Lockout(clock=clock)
        for _ in range(5):
            lock.fail("ip")
        clock.t += 301
        lock.fail("ip")
        self.assertEqual(lock.remaining("ip"), 0)

    def test_success_resets_failures(self):
        lock = Lockout(clock=FakeClock())
        for _ in range(4):
            lock.fail("ip")
        lock.succeed("ip")
        for _ in range(4):
            lock.fail("ip")
        self.assertEqual(lock.remaining("ip"), 0)


class PinCheckerTests(unittest.TestCase):
    def test_pin_checker_caches_correct_pin(self):
        stored = hash_pin("1234", iterations=1000)
        checker = PinChecker(stored)
        with mock.patch.object(auth, "_derive", wraps=auth._derive) as derive:
            self.assertTrue(checker.check("1234"))
            self.assertTrue(checker.check("1234"))
        self.assertEqual(derive.call_count, 1)

    def test_pin_checker_wrong_pin_never_cached(self):
        checker = PinChecker(hash_pin("1234", iterations=1000))
        self.assertTrue(checker.check("1234"))
        with mock.patch.object(auth, "_derive", wraps=auth._derive) as derive:
            self.assertFalse(checker.check("9999"))
            self.assertFalse(checker.check("9999"))
            self.assertFalse(checker.check(""))
        self.assertEqual(derive.call_count, 3)


if __name__ == "__main__":
    unittest.main()
