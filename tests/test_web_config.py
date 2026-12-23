import asyncio
import json
import os
import tempfile
import unittest

from tests import mp_mock

mp_mock.install_mocks()

import settings  # noqa: E402
import web_config  # noqa: E402


class _DummyConn:
    def __init__(self):
        self.sent = bytearray()

    def send(self, data):
        self.sent.extend(data)
        return len(data)

    def get_response(self):
        raw = bytes(self.sent)
        head, body = raw.split(b"\r\n\r\n", 1)
        status_line = head.split(b"\r\n", 1)[0].decode("utf-8")
        code = int(status_line.split(" ")[1])
        return code, body.decode("utf-8", "ignore")

    def get_raw_response(self):
        raw = bytes(self.sent)
        head, body = raw.split(b"\r\n\r\n", 1)
        lines = head.decode("utf-8", "ignore").split("\r\n")
        code = int(lines[0].split(" ")[1])
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        return code, headers, body


class TestWebConfig(unittest.TestCase):
    def setUp(self):
        self._orig_cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)
        settings.load_settings()

    def tearDown(self):
        os.chdir(self._orig_cwd)
        self._tmp.cleanup()

    def test_url_decode(self):
        self.assertEqual(web_config._url_decode("USER%3ASKILL_1"), "USER:SKILL_1")
        self.assertEqual(web_config._url_decode("plain_name"), "plain_name")
        self.assertEqual(web_config._url_decode("%E8%93%9D%E7%89%99"), "蓝牙")
        self.assertEqual(web_config._url_decode("bad%ZZ"), "bad%ZZ")

    def test_api_macro_url_encoded_user_preset(self):
        settings.save_custom_macro("SKILL_1", {
            "custom_events": [{"type": "delay", "delay": 30}],
            "auto_interval": 0,
            "long_press": 0,
            "cancel": 1,
            "jitter_ms": 0,
        })
        conn = _DummyConn()
        asyncio.run(web_config._handle_request(conn, "GET", "/api/macro/USER%3ASKILL_1", ""))
        code, body = conn.get_response()
        self.assertEqual(code, 200)
        data = json.loads(body)
        self.assertEqual(len(data["custom_events"]), 1)

    def test_api_custom_macros_reports_cross_profile_and_hold_usage(self):
        settings.save_custom_macro("COMBO", {
            "custom_events": [{"type": "delay", "delay": 20}],
        })
        settings.save_button_config(0, "UP", hold_macro="USER:COMBO")
        cfgs = settings.load_profile("Default")
        cfgs[3]["macro"] = "USER:COMBO"
        cfgs[4]["hold_macro"] = "USER:COMBO"
        settings.save_profile("GameA", cfgs)

        conn = _DummyConn()
        asyncio.run(web_config._handle_request(conn, "GET", "/api/custom_macros", ""))
        code, body = conn.get_response()
        self.assertEqual(code, 200)
        presets = json.loads(body)["presets"]
        self.assertEqual(len(presets), 1)
        used = presets[0]["used_by"]
        self.assertIn({"profile": "Default", "button": 1, "slot": "hold"}, used)
        self.assertIn({"profile": "GameA", "button": 4, "slot": "tap"}, used)
        self.assertIn({"profile": "GameA", "button": 5, "slot": "hold"}, used)

    def test_try_parse_accept_encoding_gzip(self):
        req_gz = b"GET / HTTP/1.1\r\nHost: x\r\nAccept-Encoding: deflate, gzip, br\r\n\r\n"
        self.assertEqual(web_config._try_parse(req_gz), ("GET", "/", b"", True))

        req_plain = b"GET / HTTP/1.1\r\nHost: x\r\nAccept-Encoding: identity\r\n\r\n"
        self.assertEqual(web_config._try_parse(req_plain), ("GET", "/", b"", False))

        req_post = b"POST /api/settings HTTP/1.1\r\nContent-Length: 2\r\nAccept-Encoding: gzip\r\n\r\n{}"
        self.assertEqual(web_config._try_parse(req_post), ("POST", "/api/settings", b"{}", True))

    def test_send_file_prefers_gz_and_falls_back_to_html(self):
        import gzip
        html_bytes = b"<html><body>hello world</body></html>"
        gz_bytes = gzip.compress(html_bytes, compresslevel=9, mtime=0)
        with open("page.html", "wb") as f:
            f.write(html_bytes)
        with open("page.html.gz", "wb") as f:
            f.write(gz_bytes)

        c_gz = _DummyConn()
        asyncio.run(web_config._send_file(c_gz, "page.html", accept_gzip=True))
        code, headers, body = c_gz.get_raw_response()
        self.assertEqual(code, 200)
        self.assertEqual(headers.get("content-encoding"), "gzip")
        self.assertEqual(headers.get("vary"), "Accept-Encoding")
        self.assertEqual(body, gz_bytes)

        c_plain = _DummyConn()
        asyncio.run(web_config._send_file(c_plain, "page.html", accept_gzip=False))
        code, headers, body = c_plain.get_raw_response()
        self.assertEqual(code, 200)
        self.assertNotIn("content-encoding", headers)
        self.assertEqual(body, html_bytes)

        os.remove("page.html.gz")
        c_fb = _DummyConn()
        asyncio.run(web_config._send_file(c_fb, "page.html", accept_gzip=True))
        code, headers, body = c_fb.get_raw_response()
        self.assertEqual(code, 200)
        self.assertNotIn("content-encoding", headers)
        self.assertEqual(body, html_bytes)

    def test_handle_request_updates_last_http_ms(self):
        web_config.LAST_HTTP_MS = 0
        conn = _DummyConn()
        asyncio.run(web_config._handle_request(conn, "GET", "/api/macros", ""))
        self.assertGreater(web_config.LAST_HTTP_MS, 0)


if __name__ == "__main__":
    unittest.main()
