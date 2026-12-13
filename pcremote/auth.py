"""PIN hashing and wrong-PIN lockout."""
from __future__ import annotations

import hashlib
import hmac
import os
import threading
import time

ALGO = "pbkdf2_sha256"
DEFAULT_ITERATIONS = 200_000
MIN_PIN_LENGTH = 4


def validate_pin(pin: str) -> None:
    if not pin or not pin.strip() or len(pin) < MIN_PIN_LENGTH:
        raise ValueError(f"PIN must be at least {MIN_PIN_LENGTH} characters.")


def _derive(pin: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)


def hash_pin(pin: str, salt: bytes | None = None, iterations: int = DEFAULT_ITERATIONS) -> str:
    salt = salt if salt is not None else os.urandom(16)
    return f"{ALGO}${iterations}${salt.hex()}${_derive(pin, salt, iterations).hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    try:
        algo, iterations, salt_hex, hash_hex = stored.split("$")
        if algo != ALGO:
            return False
        expected = bytes.fromhex(hash_hex)
        actual = _derive(pin, bytes.fromhex(salt_hex), int(iterations))
    except (AttributeError, ValueError):
        return False
    return hmac.compare_digest(actual, expected)


class PinChecker:
    """verify_pin, but remembers the correct PIN so repeated requests stay fast.

    Wrong PINs always take the slow path, so guessing is not made easier.
    """

    def __init__(self, stored: str):
        self.stored = stored
        self._known: bytes | None = None

    def check(self, pin: str) -> bool:
        digest = hashlib.sha256(pin.encode("utf-8")).digest()
        known = self._known
        if known is not None and hmac.compare_digest(digest, known):
            return True
        if verify_pin(pin, self.stored):
            self._known = digest
            return True
        return False


class Lockout:
    """Locks an address out after too many wrong PINs."""

    def __init__(self, max_failures: int = 5, lock_seconds: float = 300, clock=time.monotonic):
        self.max_failures = max_failures
        self.lock_seconds = lock_seconds
        self.clock = clock
        self._failures: dict[str, int] = {}
        self._locked_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def remaining(self, ip: str) -> float:
        with self._lock:
            until = self._locked_until.get(ip)
            if until is None:
                return 0
            left = until - self.clock()
            if left <= 0:
                del self._locked_until[ip]
                return 0
            return left

    def fail(self, ip: str) -> None:
        with self._lock:
            count = self._failures.get(ip, 0) + 1
            if count >= self.max_failures:
                self._locked_until[ip] = self.clock() + self.lock_seconds
                count = 0
            self._failures[ip] = count

    def succeed(self, ip: str) -> None:
        with self._lock:
            self._failures.pop(ip, None)
