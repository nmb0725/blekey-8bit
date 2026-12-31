# BLEKey-8Bit v3.1 — Non-blocking USB Serial live config server (pure 7-bit ASCII line framing)
# Author: NMB | License: MIT

import sys
import ujson
import time
import gc
import asyncio
try:
    import uselect as _select
except ImportError:
    import select as _select

import api_router

MAX_BODY_BYTES = 8192
MAX_LINE_BYTES = 320
CHUNK_TIMEOUT_MS = 5000
STDOUT_SLICE = 256


def _strip_eol(line):
    n = len(line)
    while n > 0 and (line[n - 1] == "\n" or line[n - 1] == "\r"):
        n -= 1
    return line[:n]


def _format_res(req_id, status, payload, is_json):
    if is_json:
        body = ujson.dumps(payload)
    else:
        body = ujson.dumps({"error": str(payload)})
    return "\n@@RES %s %d %s\n" % (req_id, status, body)


class SerialConfigServer:
    def __init__(self, ctx, stdin=None, stdout=None, poller=None, on_activity=None):
        self.ctx = ctx
        self._stdin = stdin if stdin is not None else sys.stdin
        self._stdout = stdout if stdout is not None else sys.stdout
        self._on_activity = on_activity
        if poller is not None:
            self._poller = poller
        else:
            self._poller = None
            try:
                p = _select.poll()
                p.register(self._stdin, _select.POLLIN)
                self._poller = p
            except Exception:
                self._poller = None
        self._line_buf = []
        self._line_len = 0
        self._line_overflow = False
        self._pending = None

    def _check_pending_timeout(self):
        if self._pending is not None:
            if time.ticks_diff(time.ticks_ms(), self._pending["t0"]) >= CHUNK_TIMEOUT_MS:
                self._pending = None

    def handle_line(self, line):
        if not line:
            return None
        line = _strip_eol(line)
        if not line.startswith("@@"):
            return None
        if self._on_activity is not None:
            try:
                self._on_activity()
            except Exception:
                pass
        req_id = "0"
        try:
            if line.startswith("@@REQ "):
                parts = line.split(" ", 4)
                if len(parts) < 4:
                    return "\n@@ERR 0 bad_req\n"
                req_id = parts[1]
                method = parts[2]
                path = parts[3]
                body = parts[4] if len(parts) >= 5 else ""
                if len(body) > MAX_BODY_BYTES:
                    return _format_res(req_id, 413, "Payload too large", False)
                status, payload, is_json = api_router.dispatch(method, path, body, self.ctx)
                resp = _format_res(req_id, status, payload, is_json)
                if method != "GET":
                    gc.collect()
                return resp
            if line.startswith("@@BEGIN "):
                parts = line.split(" ", 3)
                if len(parts) < 4:
                    return "\n@@ERR 0 bad_begin\n"
                req_id = parts[1]
                method = parts[2]
                path = parts[3]
                self._pending = {
                    "id": req_id,
                    "m": method,
                    "p": path,
                    "chunks": [],
                    "size": 0,
                    "seq": 0,
                    "t0": time.ticks_ms(),
                }
                return "\n@@ACK %s 0\n" % req_id
            if line.startswith("@@CHUNK "):
                parts = line.split(" ", 3)
                if len(parts) < 3:
                    return "\n@@ERR 0 bad_chunk\n"
                req_id = parts[1]
                if self._pending is None or self._pending["id"] != req_id:
                    return "\n@@ERR %s no_pending\n" % req_id
                try:
                    seq = int(parts[2])
                except ValueError:
                    return "\n@@ERR %s bad_seq\n" % req_id
                slice_text = parts[3] if len(parts) >= 4 else ""
                expected = self._pending["seq"]
                if seq == expected:
                    new_size = self._pending["size"] + len(slice_text)
                    if new_size > MAX_BODY_BYTES:
                        self._pending = None
                        return _format_res(req_id, 413, "Payload too large", False)
                    self._pending["chunks"].append(slice_text)
                    self._pending["size"] = new_size
                    self._pending["seq"] = expected + 1
                    self._pending["t0"] = time.ticks_ms()
                    return "\n@@ACK %s %d\n" % (req_id, expected + 1)
                if seq == expected - 1:
                    return "\n@@ACK %s %d\n" % (req_id, expected)
                return "\n@@ERR %s seq_mismatch\n" % req_id
            if line.startswith("@@END "):
                parts = line.split(" ", 1)
                if len(parts) < 2:
                    return "\n@@ERR 0 bad_end\n"
                req_id = parts[1]
                if self._pending is None or self._pending["id"] != req_id:
                    return "\n@@ERR %s no_pending\n" % req_id
                pend = self._pending
                self._pending = None
                body = "".join(pend["chunks"])
                del pend["chunks"]
                status, payload, is_json = api_router.dispatch(pend["m"], pend["p"], body, self.ctx)
                del body
                resp = _format_res(req_id, status, payload, is_json)
                gc.collect()
                return resp
            return None
        except Exception as e:
            return _format_res(req_id, 500, str(e), False)

    def poll_once(self, max_chars=128):
        self._check_pending_timeout()
        if self._poller is None:
            return False, []
        had_data = False
        replies = []
        count = 0
        while count < max_chars:
            try:
                events = self._poller.poll(0)
            except Exception:
                break
            if not events:
                break
            try:
                ch = self._stdin.read(1)
            except Exception:
                break
            if not ch:
                break
            had_data = True
            count += 1
            if ch == "\n" or ch == "\r":
                if self._line_overflow:
                    self._line_buf = []
                    self._line_len = 0
                    self._line_overflow = False
                    continue
                if self._line_len > 0:
                    line = "".join(self._line_buf)
                    self._line_buf = []
                    self._line_len = 0
                    reply = self.handle_line(line)
                    if reply is not None:
                        replies.append(reply)
                continue
            if self._line_overflow:
                continue
            if self._line_len >= MAX_LINE_BYTES:
                self._line_buf = []
                self._line_len = 0
                self._line_overflow = True
                continue
            self._line_buf.append(ch)
            self._line_len += 1
        return had_data, replies

    async def _write_reply_async(self, text):
        total = len(text)
        pos = 0
        while pos < total:
            end = pos + STDOUT_SLICE
            if end > total:
                end = total
            try:
                self._stdout.write(text[pos:end])
                flush = getattr(self._stdout, "flush", None)
                if flush is not None:
                    flush()
            except Exception:
                return
            pos = end
            if pos < total:
                await asyncio.sleep_ms(0)

    async def serve_forever(self):
        if self._poller is None:
            return
        while True:
            had_data, replies = self.poll_once()
            for reply in replies:
                await self._write_reply_async(reply)
            if had_data or self._pending is not None:
                await asyncio.sleep_ms(2)
            else:
                await asyncio.sleep_ms(15)
