import http.client
import json
import threading
import unittest
from unittest import mock

from pcremote.auth import Lockout, hash_pin
from pcremote.config import Config
from pcremote.registry import Param, Registry
from pcremote.server import is_private_client, make_server

PIN = "1234"


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        reg = Registry()

        @reg.action("test.echo", "Echo", params=[Param("n", "N", "number", min=1, max=10)])
        def echo(n):
            self.calls.append(n)
            return f"got {n}"

        @reg.action("test.boom", "Boom")
        def boom():
            raise RuntimeError("it broke")

        @reg.image("test.pic", "Pic", params=[Param("which", "Which", "choice", choices=["a", "b"])])
        def pic(which):
            if which == "b":
                raise RuntimeError("no picture")
            return b"\xff\xd8fake", "image/jpeg"

        @reg.status
        def status():
            return [{"label": "Thing", "value": "fine"}]

        cfg = Config(port=0, host="127.0.0.1", pin_hash=hash_pin(PIN, iterations=1000))
        self.server = make_server(cfg, reg, Lockout())
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def request(self, method, path, pin=PIN, body=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        if pin is not None:
            headers["X-PIN"] = pin
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        if data is not None:
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        payload = resp.read()
        conn.close()
        ctype = resp.getheader("Content-Type", "")
        return resp.status, (json.loads(payload) if "json" in ctype else payload.decode())

    def test_index_served_without_pin(self):
        status, body = self.request("GET", "/", pin=None)
        self.assertEqual(status, 200)
        self.assertIn("PC Remote", body)

    def test_page_cannot_be_framed_by_other_sites(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/")
        resp = conn.getresponse()
        resp.read()
        conn.close()
        self.assertEqual(resp.getheader("X-Frame-Options"), "DENY")
        self.assertIn("frame-ancestors 'none'", resp.getheader("Content-Security-Policy", ""))

    def test_home_screen_icon_and_manifest_served(self):
        resp, body = self.raw_get("/apple-touch-icon.png", pin=None)
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.getheader("Content-Type"), "image/png")
        self.assertTrue(body.startswith(b"\x89PNG"))
        resp, body = self.raw_get("/manifest.webmanifest", pin=None)
        self.assertEqual(resp.status, 200)
        self.assertEqual(json.loads(body)["start_url"], "/")

    def test_only_known_static_files_served(self):
        for path in ("/config.json", "/../config.json", "/%2e%2e/config.json", "/server.py", "/static/index.html"):
            with self.subTest(path=path):
                resp, _ = self.raw_get(path, pin=None)
                self.assertEqual(resp.status, 404)

    def test_actions_requires_pin(self):
        status, body = self.request("GET", "/api/actions", pin=None)
        self.assertEqual(status, 401)
        self.assertEqual(body, {"ok": False, "error": "Wrong PIN"})

    def test_actions_with_pin(self):
        status, body = self.request("GET", "/api/actions")
        self.assertEqual(status, 200)
        self.assertEqual([a["id"] for a in body["actions"]], ["test.echo", "test.boom"])

    def test_status_with_pin(self):
        status, body = self.request("GET", "/api/status")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": [{"label": "Thing", "value": "fine"}]})

    def test_run_action_ok(self):
        status, body = self.request("POST", "/api/run/test.echo", body={"params": {"n": "3"}})
        self.assertEqual(status, 200)
        self.assertEqual(body, {"ok": True, "message": "got 3"})
        self.assertEqual(self.calls, [3])

    def test_run_bad_param_400_and_handler_not_called(self):
        for bad in ("abc", 0, 99999):
            with self.subTest(bad=bad):
                status, body = self.request("POST", "/api/run/test.echo", body={"params": {"n": bad}})
                self.assertEqual(status, 400)
                self.assertFalse(body["ok"])
                self.assertIn("N must", body["error"])
        self.assertEqual(self.calls, [])

    def test_run_bad_json_400(self):
        status, body = self.request("POST", "/api/run/test.echo", raw=b"{not json")
        self.assertEqual(status, 400)
        self.assertFalse(body["ok"])

    def test_body_too_large_400(self):
        status, body = self.request("POST", "/api/run/test.echo", raw=b" " * (64 * 1024 + 1))
        self.assertEqual(status, 400)
        self.assertEqual(self.calls, [])

    def test_run_unknown_404(self):
        status, body = self.request("POST", "/api/run/nope", body={"params": {}})
        self.assertEqual(status, 404)
        self.assertFalse(body["ok"])

    def test_unknown_path_404(self):
        status, _ = self.request("GET", "/etc/passwd")
        self.assertEqual(status, 404)

    def test_wrong_pin_locks_after_five(self):
        for _ in range(5):
            status, _ = self.request("GET", "/api/actions", pin="0000")
            self.assertEqual(status, 401)
        status, body = self.request("GET", "/api/actions", pin=PIN)
        self.assertEqual(status, 429)
        self.assertTrue(body["error"].startswith("Too many wrong PINs. Try again in "))

    def test_handler_exception_500(self):
        with self.assertLogs("pcremote", level="ERROR"):
            status, body = self.request("POST", "/api/run/test.boom", body={"params": {}})
        self.assertEqual(status, 500)
        self.assertEqual(body, {"ok": False, "error": "it broke"})

    def test_non_private_client_403(self):
        with mock.patch("pcremote.server.is_private_client", return_value=False):
            for path in ("/", "/api/actions"):
                with self.subTest(path=path):
                    status, _ = self.request("GET", path)
                    self.assertEqual(status, 403)

    def raw_get(self, path, pin=PIN):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", path, headers={"X-PIN": pin} if pin is not None else {})
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        return resp, body

    def test_actions_include_images(self):
        status, body = self.request("GET", "/api/actions")
        self.assertEqual(status, 200)
        self.assertEqual([i["id"] for i in body["images"]], ["test.pic"])
        self.assertEqual(body["images"][0]["refresh"], 1.0)

    def test_image_ok_returns_bytes(self):
        resp, body = self.raw_get("/api/image/test.pic?which=a")
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.getheader("Content-Type"), "image/jpeg")
        self.assertEqual(resp.getheader("Cache-Control"), "no-store")
        self.assertEqual(body, b"\xff\xd8fake")

    def test_image_requires_pin(self):
        status, body = self.request("GET", "/api/image/test.pic?which=a", pin=None)
        self.assertEqual(status, 401)
        self.assertEqual(body["error"], "Wrong PIN")

    def test_image_bad_param_400(self):
        status, body = self.request("GET", "/api/image/test.pic?which=z")
        self.assertEqual(status, 400)
        self.assertIn("Which must be one of", body["error"])

    def test_image_unknown_404(self):
        status, body = self.request("GET", "/api/image/nope")
        self.assertEqual(status, 404)
        self.assertFalse(body["ok"])

    def test_image_handler_error_500(self):
        with self.assertLogs("pcremote", level="ERROR"):
            status, body = self.request("GET", "/api/image/test.pic?which=b")
        self.assertEqual(status, 500)
        self.assertEqual(body, {"ok": False, "error": "no picture"})

    def test_image_wrong_pin_counts_toward_lockout(self):
        for _ in range(5):
            status, _ = self.request("GET", "/api/image/test.pic?which=a", pin="0000")
            self.assertEqual(status, 401)
        status, _ = self.request("GET", "/api/actions")
        self.assertEqual(status, 429)


class PrivateClientTests(unittest.TestCase):
    def test_is_private_client(self):
        for ip in ("127.0.0.1", "192.168.100.8", "192.168.191.151", "10.0.0.5", "::1", "::ffff:192.168.1.5"):
            with self.subTest(ip=ip):
                self.assertTrue(is_private_client(ip))
        for ip in ("26.1.2.3", "8.8.8.8", "::ffff:8.8.8.8", "garbage"):
            with self.subTest(ip=ip):
                self.assertFalse(is_private_client(ip))


if __name__ == "__main__":
    unittest.main()
