import asyncio
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from tests import mp_mock

mp_mock.install_mocks()

import api_router  # noqa: E402
import macros  # noqa: E402
import serial_config  # noqa: E402
import settings  # noqa: E402

_ORIG_CWD = os.getcwd()
_TMP = tempfile.TemporaryDirectory()
os.chdir(_TMP.name)
try:
    settings.load_settings()
    import ble_app  # noqa: E402
finally:
    os.chdir(_ORIG_CWD)


class _FakePoller:
    def __init__(self, buf):
        self._buf = buf

    def poll(self, timeout=0):
        return [(self._buf, 1)] if self._buf.has_more() else []


class _FakeStdin:
    def __init__(self, text):
        self._text = text
        self._pos = 0

    def has_more(self):
        return self._pos < len(self._text)

    def read(self, n=1):
        if self._pos >= len(self._text):
            return ""
        out = self._text[self._pos:self._pos + n]
        self._pos += len(out)
        return out


class TestSerialLive(unittest.TestCase):
    def setUp(self):
        self._orig_cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)
        settings.load_settings()
        ble_app.ble_hid.conn_handle = 1
        ble_app.ble_hid.release_all()
        ble_app.ble_hid.secrets = {}
        ble_app.ble_hid._secrets_dirty = False
        ble_app.ble_hid._ble.adv_history.clear()
        ble_app.test_mute_until_ms = 0
        ble_app.MY_HID_NAME = "ble_keyboard_mouse"
        ble_app.ble_hid._adv_name = "ble_keyboard_mouse"
        ble_app.reload_config("all")

    def tearDown(self):
        ble_app.test_mute_until_ms = 0
        ble_app._stop_all_macros()
        os.chdir(self._orig_cwd)
        self._tmp.cleanup()

    def _parse_reply(self, raw):
        line = raw.strip()
        if line.startswith("@@RES "):
            parts = line.split(" ", 3)
            return ("RES", parts[1], int(parts[2]), json.loads(parts[3]))
        if line.startswith("@@ACK "):
            parts = line.split(" ", 2)
            return ("ACK", parts[1], int(parts[2]))
        if line.startswith("@@ERR "):
            parts = line.split(" ", 2)
            return ("ERR", parts[1], parts[2])
        raise AssertionError("Unexpected serial reply: %r" % raw)

    def test_bound_preset_validation_and_profiles(self):
        changed = []
        ctx = {"on_config_changed": lambda *args: changed.append(args)}
        path = "/api/custom_macro/demo"
        data = {"custom_events": [], "bind_button": 1}
        for bad in ({"bind_button": 99}, {"bind_button": True}, {"bind_button": 1.5},
                    {"bind_profile": "Missing"}, {"bind_profile": []}, {"custom_events": {}}):
            body = json.dumps(dict(data, **bad))
            self.assertEqual(api_router.dispatch("POST", path, body, ctx)[0], 400)
            self.assertEqual(settings.list_custom_macros(), [])
        self.assertEqual(changed, [])
        settings.save_profile("Game", settings.load_profile("Default"))
        data.update(bind_profile="Game", bind_button="1")
        self.assertEqual(api_router.dispatch("POST", path, json.dumps(data), ctx)[0], 200)
        self.assertEqual(settings.load_profile("Game")[1]["macro"], "USER:demo")
        self.assertNotEqual(settings.load_profile("Default")[1]["macro"], "USER:demo")
        data.update(bind_profile="Default", bind_button=0, jitter_ms=7)
        self.assertEqual(api_router.dispatch("POST", path, json.dumps(data), ctx)[0], 200)
        self.assertEqual(settings.load_profile("Default")[0]["macro"], "USER:demo")
        self.assertEqual(settings.load_custom_macro("demo")["jitter_ms"], 7)
        self.assertEqual(changed, [("custom_macro", "demo")] * 2)

    def test_bound_preset_rolls_back_failed_binding(self):
        changed = mock.Mock()
        ctx = {"on_config_changed": changed}
        settings.save_profile("Game", settings.load_profile("Default"))
        settings.save_custom_macro("old", {"custom_events": [], "jitter_ms": 13})
        old = settings.load_custom_macro("old")
        for name in ("new", "old"):
            for prof, target, error, status in (
                ("Default", "_atomic_write", MemoryError(), 503),
                ("Game", "save_profile", OSError("flash full"), 400),
            ):
                before = settings.load_profile(prof)
                data = {"custom_events": [], "bind_button": 0, "bind_profile": prof}
                with mock.patch.object(settings, target, side_effect=error) as write:
                    code, _, _ = api_router.dispatch("POST", "/api/custom_macro/" + name, json.dumps(data), ctx)
                self.assertEqual(code, status)
                self.assertEqual(write.call_count, 2 if status == 503 else 1)
                self.assertEqual(settings.load_profile(prof), before)
                self.assertIsNone(settings.load_custom_macro("new"))
                self.assertEqual(settings.load_custom_macro("old"), old)
                self.assertEqual(os.listdir(settings.USER_MACROS_DIR), ["old.json"])
        changed.assert_not_called()

    def test_bound_preset_restores_after_install_failure(self):
        settings.save_custom_macro("old", {"custom_events": [], "jitter_ms": 13})
        path = settings._preset_path("old")
        rename = os.rename

        def fail_install(src, dst):
            if src == path + ".pending":
                raise OSError("install failed")
            rename(src, dst)

        with mock.patch.object(os, "rename", side_effect=fail_install):
            with self.assertRaises(OSError):
                settings.save_bound_macro("old", {"custom_events": [], "bind_button": 0})
        self.assertEqual(os.listdir(settings.USER_MACROS_DIR), ["old.json"])
        self.assertEqual(settings.load_custom_macro("old")["jitter_ms"], 13)
        self.assertNotEqual(settings.load_profile("Default")[0]["macro"], "USER:old")

    def test_api_router_core_routes_and_callbacks(self):
        events = []
        mute_calls = []
        reboot_calls = []
        ctx = {
            "get_button_pins": lambda: [mp_mock.MockPin(5, mp_mock.MockPin.IN)],
            "get_net_info": lambda: ("USB-Serial", "SERIAL"),
            "get_ble_connected": lambda: True,
            "is_live_mode": lambda: True,
            "on_config_changed": lambda scope, detail: (events.append((scope, detail)), {"applied": True})[1],
            "on_clear_bond": lambda: {"need_reboot": True},
            "on_pin_test_mute": lambda ms: mute_calls.append(ms),
            "on_reboot": lambda: reboot_calls.append(True),
        }

        code, body, is_json = api_router.dispatch("GET", "/api/ping", "", ctx)
        self.assertEqual(code, 200)
        self.assertTrue(is_json)
        self.assertEqual(body, {"status": "ok", "live_mode": True, "ble_connected": True})

        code, body, _ = api_router.dispatch("POST", "/api/ping", "", ctx)
        self.assertEqual(code, 405)

        code, body, _ = api_router.dispatch("GET", "/api/settings", "", ctx)
        self.assertEqual(code, 200)
        self.assertTrue(body["live_mode"])
        self.assertTrue(body["ble_connected"])
        self.assertEqual(body["wifi_mode"], "SERIAL")

        code, body, _ = api_router.dispatch("GET", "/api/pins?mute=1", "", ctx)
        self.assertEqual(code, 200)
        self.assertEqual(mute_calls, [1500])
        self.assertEqual(body["pressed"], [0])
        self.assertTrue(body["ble_connected"])

        code, body, _ = api_router.dispatch("POST", "/api/test_mute", '{"ms":0}', ctx)
        self.assertEqual(code, 200)
        self.assertEqual(mute_calls[-1], 0)

        code, body, _ = api_router.dispatch("POST", "/api/test_mute", '{"ms":99999}', ctx)
        self.assertEqual(code, 200)
        self.assertEqual(mute_calls[-1], 5000)

        code, body, _ = api_router.dispatch("POST", "/api/test_mute", "bad-json", ctx)
        self.assertEqual(code, 400)

        code, body, _ = api_router.dispatch("POST", "/api/button/0", '{"macro":"UP"}', ctx)
        self.assertEqual(code, 200)
        self.assertTrue(body["applied"])
        self.assertEqual(events[-1], ("button", 0))

        code, body, _ = api_router.dispatch("POST", "/api/custom_macro/TEST1", '{"custom_events":[{"type":"delay","delay":10}]}', ctx)
        self.assertEqual(code, 200)
        self.assertTrue(body["applied"])
        self.assertEqual(events[-1], ("custom_macro", "TEST1"))

        code, body, _ = api_router.dispatch("POST", "/api/profile/GameA", '{"button_configs":[{"pin":5,"macro":"UP"}]}', ctx)
        self.assertEqual(code, 200)
        self.assertEqual(events[-1], ("profile", "GameA"))

        code, body, _ = api_router.dispatch("POST", "/api/profile_active", '{"name":"GameA"}', ctx)
        self.assertEqual(code, 200)
        self.assertEqual(events[-1], ("profile_active", "GameA"))

        code, body, _ = api_router.dispatch("POST", "/api/ble/clear_bond", "", ctx)
        self.assertEqual(code, 200)
        self.assertTrue(body["need_reboot"])

        code, body, _ = api_router.dispatch("POST", "/api/reboot", "", ctx)
        self.assertEqual(code, 200)
        self.assertEqual(reboot_calls, [True])

        code, _, is_json = api_router.dispatch("GET", "/api/nope", "", ctx)
        self.assertEqual(code, 404)
        self.assertFalse(is_json)

    def test_serial_protocol_req_chunk_retry_limits_and_poll(self):
        srv = serial_config.SerialConfigServer(ble_app._build_serial_ctx())

        # Non-protocol debug line ignored
        self.assertIsNone(srv.handle_line("BLE System Started"))

        # Single-line @@REQ
        kind, rid, code, data = self._parse_reply(srv.handle_line("@@REQ 1 GET /api/ping"))
        self.assertEqual((kind, rid, code), ("RES", "1", 200))
        self.assertTrue(data["live_mode"])

        # Chunked UTF-8 (\uXXXX) round-trip + duplicate chunk retry idempotency
        payload = json.dumps({"ble_name": "蓝牙宏键盘", "debounce_ms": 22}, ensure_ascii=True)
        self.assertGreater(len(payload), 20)
        self.assertEqual(
            self._parse_reply(srv.handle_line("@@BEGIN 2 POST /api/settings")),
            ("ACK", "2", 0),
        )
        mid = len(payload) // 2
        c0 = payload[:mid]
        c1 = payload[mid:]
        self.assertEqual(
            self._parse_reply(srv.handle_line("@@CHUNK 2 0 " + c0)),
            ("ACK", "2", 1),
        )
        # Duplicate chunk 0 should re-ACK expected seq 1
        self.assertEqual(
            self._parse_reply(srv.handle_line("@@CHUNK 2 0 " + c0)),
            ("ACK", "2", 1),
        )
        # Out-of-order chunk 2 should emit ERR
        self.assertEqual(
            self._parse_reply(srv.handle_line("@@CHUNK 2 2 " + c1)),
            ("ERR", "2", "seq_mismatch"),
        )
        self.assertEqual(
            self._parse_reply(srv.handle_line("@@CHUNK 2 1 " + c1)),
            ("ACK", "2", 2),
        )
        kind, rid, code, data = self._parse_reply(srv.handle_line("@@END 2"))
        self.assertEqual((kind, rid, code), ("RES", "2", 200))
        self.assertTrue(data["applied"])
        self.assertTrue(data["need_reconnect"])
        self.assertEqual(settings.load_settings()["ble_name"], "蓝牙宏键盘")
        self.assertEqual(ble_app.debounce_ms, 22)

        # Oversized chunked payload rejected with 413
        self.assertEqual(
            self._parse_reply(srv.handle_line("@@BEGIN 3 POST /api/settings")),
            ("ACK", "3", 0),
        )
        big_slice = "a" * 200
        rejected = None
        for seq in range(50):
            res = self._parse_reply(srv.handle_line("@@CHUNK 3 %d %s" % (seq, big_slice)))
            if res[0] == "RES":
                rejected = res
                break
        self.assertIsNotNone(rejected)
        self.assertEqual(rejected[2], 413)

        # poll_once with mock stdin/poller + oversized line discarded
        noise = "x" * (serial_config.MAX_LINE_BYTES + 20) + "\r\n"
        stream = noise + "debug log\n@@REQ 9 GET /api/ping\r\n"
        stdin = _FakeStdin(stream)
        stdout = io.StringIO()
        srv2 = serial_config.SerialConfigServer(
            ble_app._build_serial_ctx(), stdin=stdin, stdout=stdout, poller=_FakePoller(stdin)
        )
        replies = []
        while stdin.has_more():
            _, rs = srv2.poll_once(max_chars=64)
            replies.extend(rs)
        self.assertEqual(len(replies), 1)
        self.assertEqual(self._parse_reply(replies[0])[1], "9")

    def test_tap_runs_hold_repeat_once(self):
        async def scenario():
            i = 2
            registry = macros.get_macro_registry()
            ble_app.button_macros[i] = registry["LEFT_CLICK_SPAM"]
            ble_app.button_hold_macros[i] = registry["UP"]
            reports = ble_app.ble_hid._ble.notifications
            reports.clear()
            for value in (0, 1):
                ble_app.button_pins[i].value(value)
                await ble_app._scan_once()
                await asyncio.sleep(ble_app.debounce_ms / 1000 + 0.01)
                await ble_app._scan_once()
            await asyncio.sleep(0.25)
            self.assertFalse(ble_app.auto_enabled[i])
            self.assertIsNone(ble_app.active_tasks[i])
            self.assertEqual([buf[0] for _, rep, buf in reports if rep == ble_app.ble_hid.m_rep], [1, 0])

        asyncio.run(scenario())

    def test_tap_preserves_toggle_and_releases_one_shot_modifiers(self):
        async def scenario():
            macro = macros._mk_macro(
                [macros.KeyEvent(delay=10, action="press", modifier=1, keycode=4)],
                long_press=1, auto_interval=50, cancel=0,
            )
            ble_app._trigger_macro_press(2, macro, is_tap=True)
            await asyncio.sleep(0)
            self.assertEqual(ble_app.ble_hid._mods, 1)
            await asyncio.sleep(0.04)
            self.assertEqual(ble_app.ble_hid._mods, 0)
            self.assertEqual(ble_app.ble_hid._keys, [])
            toggle = macros.get_macro_registry()["W_SWITCH"]
            for enabled in (True, False):
                ble_app._trigger_macro_press(2, toggle, is_tap=True)
                await asyncio.sleep(0)
                self.assertEqual(ble_app.auto_enabled[2], enabled)

        asyncio.run(scenario())

    def test_resize_during_pending_tasks(self):
        async def scenario():
            cfg = settings.load_settings()["button_configs"]
            macro = macros.get_macro_registry()["LEFT_CLICK_SPAM"]
            for restore in (False, True):
                i = len(cfg) - 1
                ble_app._trigger_macro_press(i, macro)
                timer = asyncio.create_task(ble_app._tap_hold_timer(i, macro, ble_app.tap_hold_tokens[i]))
                ble_app.tap_hold_tasks[i] = timer
                old = [ble_app.active_tasks[i], timer]
                await asyncio.sleep(0)
                settings.save_settings({"button_configs": cfg[:-1]})
                ble_app.reload_config()
                if restore:
                    settings.save_settings({"button_configs": cfg})
                    ble_app.reload_config()
                    ble_app._trigger_macro_press(i, macro)
                    new = ble_app.active_tasks[i]
                results = await asyncio.gather(*old, return_exceptions=True)
                for result in results:
                    self.assertTrue(result is None or isinstance(result, asyncio.CancelledError), result)
                if restore:
                    self.assertIs(ble_app.active_tasks[i], new)
                    ble_app._stop_all_macros()
                    await asyncio.gather(new, return_exceptions=True)
                else:
                    settings.save_settings({"button_configs": cfg})
                    ble_app.reload_config()

        asyncio.run(scenario())

    def test_default_profile_pin_reload(self):
        cfg = settings.load_settings()["button_configs"]
        cfg[0]["pin"] = 4
        for _ in range(2):
            before = ble_app.button_pins[0]
            code, body, _ = api_router.dispatch(
                "POST", "/api/profile/Default", json.dumps(cfg), ble_app._build_serial_ctx()
            )
            self.assertEqual(code, 200)
            self.assertTrue(body["applied"])
            self.assertEqual(ble_app.button_pins[0].pin, 4)
            if before.pin == 4:
                self.assertIs(ble_app.button_pins[0], before)

    def test_ble_app_live_hot_reload_and_test_mute(self):
        ctx = ble_app._build_serial_ctx()

        # Simulate active held key before hot-reload
        ctrl_w = macros._mk_macro([], key=0x1A, modifiers=0x01)
        ble_app._trigger_macro_press(0, ctrl_w, is_tap=False)
        self.assertEqual(ble_app.ble_hid._keys, [0x1A])

        # Hot-reload button 0 macro without dropping BLE connection
        code, body, _ = api_router.dispatch("POST", "/api/button/0", '{"macro":"UP"}', ctx)
        self.assertEqual(code, 200)
        self.assertTrue(body["applied"])
        self.assertEqual(ble_app.ble_hid.conn_handle, 1)
        self.assertEqual(ble_app.ble_hid._keys, [])
        self.assertEqual(ble_app.button_macros[0].key, 0x52)

        # Create and hot-switch profile
        cfgs = settings.load_profile("Default")
        cfgs[0]["macro"] = "DOWN"
        api_router.dispatch("POST", "/api/profile/GameA", json.dumps({"button_configs": cfgs}), ctx)
        code, body, _ = api_router.dispatch("POST", "/api/profile_active", '{"name":"GameA"}', ctx)
        self.assertEqual(code, 200)
        self.assertEqual(ble_app.ACTIVE_PROFILE, "GameA")
        self.assertEqual(ble_app.button_macros[0].key, 0x51)

        # Pin / GND rebuild & state array resize + removed GND pin released to Pin.IN
        orig_len = len(ble_app.button_pins)
        new_cfg = {
            "button_configs": [
                {"pin": 5, "macro": "UP", "hold_macro": "DISABLED", "custom_events": None},
                {"pin": 18, "macro": "DOWN", "hold_macro": "DISABLED", "custom_events": None},
            ],
            "gnd_pins": [19],
            "trigger_pins": [0, 1],
            "profile_switch_pins": [],
        }
        code, body, _ = api_router.dispatch("POST", "/api/settings", json.dumps(new_cfg), ctx)
        self.assertEqual(code, 200)
        self.assertNotEqual(orig_len, len(ble_app.button_pins))
        self.assertEqual(len(ble_app.button_pins), 2)
        self.assertEqual(len(ble_app.prev_state), 2)
        self.assertEqual(len(ble_app.last_change_ms), 2)
        self.assertEqual(len(ble_app.suppress_release), 2)
        self.assertEqual(ble_app._active_gnd_pins, [19])

        # Flash pins 6-11 rejected
        bad_cfg = {"button_configs": [{"pin": 6, "macro": "UP"}], "trigger_pins": [0]}
        code, _, _ = api_router.dispatch("POST", "/api/settings", json.dumps(bad_cfg), ctx)
        self.assertEqual(code, 400)

        # BLE name change while disconnected re-advertises immediately
        ble_app.ble_hid.conn_handle = None
        ble_app.ble_hid._ble.adv_history.clear()
        code, body, _ = api_router.dispatch("POST", "/api/settings", '{"ble_name":"LiveKey"}', ctx)
        self.assertEqual(code, 200)
        self.assertFalse(body["need_reconnect"])
        self.assertGreaterEqual(len(ble_app.ble_hid._ble.adv_history), 1)
        self.assertIn(b"LiveKey", ble_app.ble_hid._ble.adv_history[-1][1])

        # Clear bonding clears in-memory secrets and flags reboot
        ble_app.ble_hid.secrets[(1, b"k")] = b"v"
        code, body, _ = api_router.dispatch("POST", "/api/ble/clear_bond", "", ctx)
        self.assertEqual(code, 200)
        self.assertTrue(body["need_reboot"])
        self.assertEqual(ble_app.ble_hid.secrets, {})

        # Test mute suppresses HID output and restores cleanly without stale edges
        async def mute_scenario():
            ble_app.ble_hid.conn_handle = 1
            ble_app.button_pins[0]._value = 1
            ble_app.prev_state[0] = 1
            ble_app.raw_state[0] = 1
            ble_app.trigger_indices = []
            ble_app.debounce_ms = 5
            orig_ticks = ble_app.time.ticks_ms
            clock = [1000]
            ble_app.time.ticks_ms = lambda: clock[0]
            try:
                ble_app.set_test_mute(1000)
                ble_app.button_pins[0]._value = 0
                clock[0] = 1050
                await ble_app._scan_once()
                self.assertEqual(ble_app.ble_hid._keys, [])
                # Unmute while button is still held -> must NOT fire stale edge
                ble_app.set_test_mute(0)
                clock[0] = 1080
                await ble_app._scan_once()
                self.assertEqual(ble_app.ble_hid._keys, [])
                # Release then re-press works normally
                ble_app.button_pins[0]._value = 1
                clock[0] = 1100
                await ble_app._scan_once()
                clock[0] = 1110
                await ble_app._scan_once()
                ble_app.button_pins[0]._value = 0
                clock[0] = 1120
                await ble_app._scan_once()
                clock[0] = 1130
                await ble_app._scan_once()
                self.assertEqual(ble_app.ACTIVE_PROFILE, "GameA")
                self.assertEqual(ble_app.ble_hid._keys, [0x51])
            finally:
                ble_app.time.ticks_ms = orig_ticks

        asyncio.run(mute_scenario())

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_serial_terminal_reply_and_ack_retry(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "web_config.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertEqual(html.count("serialTooLarge:"), 2)
        js = html[html.index("function toAsciiJson"):html.index("function serialFetch(")]
        js += r"""
const assert = require('node:assert/strict');
const serialConnected = true, serialWaiters = {}, tr = k => k;
let serialReqSeq = 1, writes = [], mode = 'reject', dropped = false;
const setTimeout = (fn, ms) => global.setTimeout(fn, ms === 4000 ? 10 : ms);
const serialWriter = {write(buf) {
  const line = new TextDecoder().decode(buf).trim();
  writes.push(line);
  const [cmd,id,seq] = line.split(' ');
  if(cmd === '@@BEGIN') return _handleSerialLine('@@ACK '+id+' 0');
  if(cmd === '@@CHUNK') {
    if(mode === 'reject') return _handleSerialLine('@@RES '+id+' 413 {"error":"device limit"}');
    if(mode === 'err') return _handleSerialLine('@@ERR '+id+' no_pending');
    if(!dropped) { dropped = true; return; }
    return _handleSerialLine('@@ACK '+id+' '+(+seq+1));
  }
  _handleSerialLine('@@RES '+id+' 200 {"ok":true}');
}};
const post = body => _serialExec('/api/settings',{method:'POST',body});
(async () => {
  await assert.rejects(post('蓝'.repeat(1366)), /Payload too large|serialTooLarge/);
  assert.equal(writes.length,0);
  await assert.rejects(post('x'.repeat(100)), /device limit/);
  assert.equal(writes.length,2);
  mode = 'err';
  await assert.rejects(post('x'.repeat(100)), /no_pending/);
  assert.equal(writes.length,4);
  mode = 'retry';
  writes = [];
  assert.deepEqual(await post('x'.repeat(8192)), {ok:true});
  assert.equal(writes[1],writes[2]);
  assert.equal(writes.length,89);
  assert.deepEqual(await post('{}'), {ok:true});
  assert.deepEqual(Object.keys(serialWaiters),[]);
})().catch(e => {console.error(e);process.exitCode=1;});
"""
        proc = subprocess.run(["node", "-"], input=js, encoding="utf-8", capture_output=True, timeout=5)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_serial_connection_cleanup(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "web_config.html"), encoding="utf-8") as f:
            html = f.read()
        js = r"""
const assert = require('node:assert/strict');
let port, unplug, opens=0, closes=0, readers=0, writers=0, fail, eof;
const window={isSecureContext:true}, navigator={serial:{
  requestPort:async()=>port, addEventListener:(name,fn)=>{unplug=fn;}
}};
const tr=k=>k, noop=()=>{}, toast=noop, syncSerialUi=noop, applyLang=noop,
      setBusy=noop, closeEditorModal=noop, loadAll=noop, updateStatusPill=noop;
function stopPinTest(){clearInterval(pinTestTimer);pinTestTimer=null;}
const tick=()=>new Promise(r=>setImmediate(r));
const watchdog=setTimeout(()=>{throw Error('serial cleanup stalled');},2000);
"""
        js += html[html.index("var transportMode="):html.index("var dirty=")]
        js += html[html.index("function toAsciiJson"):html.index("function apiFetch(")]
        js += r"""
function makePort(mode){
  return {
    open:async()=>{opens++;}, close:async()=>{closes++;},
    writable:{getWriter(){
      if(mode==='locked')throw Error('locked');
      writers++;
      return {releaseLock(){writers--;},write(buf){
        const line=new TextDecoder().decode(buf);
        if(mode!=='silent'&&line.includes('/api/ping'))
          _handleSerialLine('@@RES '+line.split(' ')[1]+' 200 {"status":"ok","live_mode":true}');
      }};
    }},
    readable:{getReader(){
      readers++;
      return {
        read(){return new Promise((res,rej)=>{fail=rej;eof=()=>res({done:true});});},
        cancel(){eof();return Promise.resolve();},releaseLock(){readers--;}
      };
    }}
  };
}
function clean(){
  assert.equal(opens,closes);
  assert.equal(readers+writers,0);
  assert.equal(serialConnected||serialConnecting,false);
  assert.equal(serialStatusTimer,null);
  assert.equal(serialRebootTimer,null);
  assert.equal(serialRebooting,false);
  assert.equal(pinTestTimer,null);
  assert.equal(serialPort,null);
  assert.deepEqual(Object.keys(serialWaiters),[]);
}
(async()=>{
  port=makePort('locked');
  await connectSerial();
  clean();
  port=makePort('ok');
  await connectSerial();
  assert.ok(serialStatusTimer);
  pinTestTimer=setInterval(noop,500);
  serialRebooting=true;
  serialRebootTimer=setTimeout(()=>{throw Error('stale reboot');},1000);
  const pending=assert.rejects(serialFetch('/api/settings'),/serialDisconnected/);
  await tick();
  fail(Error('read failed'));
  await pending;
  await tick();
  clean();
  port=makePort('silent');
  const stale=connectSerial();
  await tick();
  const closing=disconnectSerial(true);
  unplug({target:port});
  assert.equal(disconnectSerial(false),closing);
  await closing;
  clean();
  port=makePort('ok');
  await connectSerial();
  await stale;
  assert.equal(serialConnected,true);
  eof();
  await tick();
  clean();
  clearTimeout(watchdog);
})().catch(e=>{console.error(e);process.exit(1);});
"""
        proc = subprocess.run(["node", "-"], input=js, encoding="utf-8", capture_output=True, timeout=5)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_frontend_js_syntax_and_to_ascii_json(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for name in ("web_config.html", "macro_editor.html"):
            with open(os.path.join(root, name), "r", encoding="utf-8") as f:
                html = f.read()
            scripts = re.findall(r"<script[^>]*>([\s\S]*?)</script>", html)
            self.assertGreaterEqual(len(scripts), 2)
            for idx, src in enumerate(scripts):
                tf = tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False)
                try:
                    tf.write(src)
                    tf.close()
                    proc = subprocess.run([node, "--check", tf.name], capture_output=True, text=True)
                    self.assertEqual(proc.returncode, 0, "%s script[%d]: %s" % (name, idx, proc.stderr))
                finally:
                    try:
                        os.remove(tf.name)
                    except OSError:
                        pass

        # Test subpath/HTTPS serial-mode guards & toAsciiJson helper extracted from web_config.html
        with open(os.path.join(root, "web_config.html"), "r", encoding="utf-8") as f:
            wc_html = f.read()
        self.assertIn("location.replace(p+'/'+location.search+location.hash)", wc_html)
        self.assertIn("var isHttpsProto=(typeof location!=='undefined'&&location.protocol==='https:');", wc_html)
        self.assertIn("if(isFileProto||isHttpsProto||qm==='serial')", wc_html)
        m = re.search(r"function toAsciiJson\(s\)\{[\s\S]*?\n\}", wc_html)
        self.assertIsNotNone(m)
        check_js = m.group(0) + "\nconst out = toAsciiJson(JSON.stringify({ble_name:'蓝牙Key_😀'}));\nconsole.log(out);"
        proc = subprocess.run([node, "-e", check_js], capture_output=True, text=True, check=True)
        out = proc.stdout.strip()
        self.assertTrue(all(ord(ch) < 128 for ch in out), out)
        self.assertEqual(json.loads(out)["ble_name"], "蓝牙Key_😀")


if __name__ == "__main__":
    unittest.main()
