"""HTTP server: serves the phone page and the JSON API."""
from __future__ import annotations

import ipaddress
import json
import logging
import math
from urllib.parse import parse_qs, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .auth import Lockout, PinChecker
from .config import Config
from .registry import ParamError, Registry, UnknownAction

log = logging.getLogger("pcremote.server")

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".webmanifest": "application/manifest+json",
}
MAX_BODY = 64 * 1024
MAX_DRAIN = 1024 * 1024


def is_private_client(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_private or addr.is_loopback


class _ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def make_server(cfg: Config, registry: Registry, lockout: Lockout | None = None,
                static_dir: Path = STATIC_DIR) -> ThreadingHTTPServer:
    lockout = lockout or Lockout()
    pin_checker = PinChecker(cfg.pin_hash)
    # Only files that sit directly in static_dir with a known type, matched by exact name.
    static_files = {"/" + p.name: p for p in Path(static_dir).iterdir()
                    if p.is_file() and p.suffix in STATIC_TYPES}
    static_files["/"] = Path(static_dir) / "index.html"

    class Handler(BaseHTTPRequestHandler):
        server_version = "PCRemote"
        sys_version = ""

        def log_message(self, fmt, *args):
            log.info("%s %s", self.client_address[0], fmt % args)

        # --- responses -------------------------------------------------
        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: dict) -> None:
            self._send(status, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8")

        def _error(self, status: int, message: str) -> None:
            self._json(status, {"ok": False, "error": message})

        # --- checks ----------------------------------------------------
        def _client_ok(self) -> bool:
            if is_private_client(self.client_address[0]):
                return True
            log.warning("Refused non-private client %s", self.client_address[0])
            self._error(403, "Only devices on the home network can use this.")
            return False

        def _require_pin(self) -> None:
            ip = self.client_address[0]
            left = lockout.remaining(ip)
            if left > 0:
                raise _ApiError(429, f"Too many wrong PINs. Try again in {math.ceil(left)} s.")
            pin = self.headers.get("X-PIN")
            if pin is None:
                raise _ApiError(401, "Wrong PIN")
            if not pin_checker.check(pin):
                lockout.fail(ip)
                log.warning("Wrong PIN from %s", ip)
                raise _ApiError(401, "Wrong PIN")
            lockout.succeed(ip)

        def _read_json(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise _ApiError(400, "Bad request.") from None
            if length > MAX_BODY:
                if length <= MAX_DRAIN:
                    self.rfile.read(length)
                else:
                    self.close_connection = True
                raise _ApiError(400, "Request too large.")
            raw = self.rfile.read(length) if length else b""
            if not raw.strip():
                return {}
            try:
                data = json.loads(raw)
            except (UnicodeDecodeError, ValueError):
                raise _ApiError(400, "Bad JSON.") from None
            if not isinstance(data, dict):
                raise _ApiError(400, "Bad JSON.")
            return data

        def _call(self, what: str, name: str, fn, params: dict):
            """Run a plugin call and turn its errors into API errors."""
            try:
                return fn(name, params)
            except UnknownAction:
                raise _ApiError(404, f"No such {what}.") from None
            except ParamError as e:
                raise _ApiError(400, str(e)) from None
            except Exception as e:
                log.exception("%s %s failed", what.capitalize(), name)
                raise _ApiError(500, str(e) or e.__class__.__name__) from None

        # --- routes ----------------------------------------------------
        def do_GET(self):
            if not self._client_ok():
                return
            url = urlsplit(self.path)
            path = url.path
            try:
                if path in static_files:
                    file = static_files[path]
                    self._send(200, file.read_bytes(), STATIC_TYPES[file.suffix])
                elif path == "/api/actions":
                    self._require_pin()
                    self._json(200, {"actions": registry.list_actions(), "images": registry.list_images()})
                elif path.startswith("/api/image/"):
                    self._require_pin()
                    params = {k: v[0] for k, v in parse_qs(url.query).items()}
                    data, ctype = self._call("picture", path[len("/api/image/"):], registry.render, params)
                    self._send(200, data, ctype)
                elif path == "/api/status":
                    self._require_pin()
                    self._json(200, {"status": registry.statuses()})
                else:
                    raise _ApiError(404, "Not found.")
            except _ApiError as e:
                self._error(e.status, e.message)

        def do_POST(self):
            if not self._client_ok():
                return
            path = self.path.split("?", 1)[0]
            try:
                if not path.startswith("/api/run/"):
                    raise _ApiError(404, "Not found.")
                self._require_pin()
                data = self._read_json()
                params = data.get("params") or {}
                if not isinstance(params, dict):
                    raise _ApiError(400, "params must be an object.")
                action_id = path[len("/api/run/"):]
                message = self._call("action", action_id, registry.run, params)
                log.info("Ran %s %s from %s", action_id, params, self.client_address[0])
                self._json(200, {"ok": True, "message": str(message or "Done.")})
            except _ApiError as e:
                self._error(e.status, e.message)

    server = ThreadingHTTPServer((cfg.host, cfg.port), Handler)
    server.daemon_threads = True
    return server
