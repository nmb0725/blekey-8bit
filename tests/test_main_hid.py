import asyncio
import os
import tempfile
import unittest
from unittest import mock

from tests import mp_mock

mp_mock.install_mocks()

import macros  # noqa: E402
import settings  # noqa: E402

_ORIG_CWD = os.getcwd()
_TMP = tempfile.TemporaryDirectory()
os.chdir(_TMP.name)
try:
    settings.load_settings()
    import ble_app as fw_main  # noqa: E402
    import config_app  # noqa: E402
    import main as entry_main  # noqa: E402
finally:
    os.chdir(_ORIG_CWD)


class TestMainHID(unittest.TestCase):
    def setUp(self):
        self._orig_cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)
        fw_main.ble_hid.conn_handle = 1
        fw_main.ble_hid.release_all()
        fw_main.ble_hid.secrets = {}
        fw_main.ble_hid._secrets_dirty = False
        fw_main.ble_hid._ble.adv_history.clear()
        fw_main.ble_hid._ble.notifications.clear()
        for i in range(len(fw_main.button_pins)):
            fw_main.auto_enabled[i] = False
            fw_main.active_tasks[i] = None
            fw_main.active_task_tokens[i] = 0
            fw_main.prev_state[i] = 1
            fw_main.raw_state[i] = 1
            fw_main.last_change_ms[i] = 0
            fw_main.tap_hold_tasks[i] = None
            fw_main.tap_hold_tokens[i] = 0
            fw_main.hold_fired[i] = False
            fw_main.suppress_release[i] = False
            fw_main.button_held_key[i] = None
            fw_main.button_held_mouse[i] = 0
        fw_main.profile_combo_latched = False
        fw_main.power_saving = False
        fw_main.config_mode_trigger = False

    def tearDown(self):
        os.chdir(self._orig_cwd)
        self._tmp.cleanup()

    def test_resolve_macro_no_f12_auto_fallback(self):
        self.assertIsNone(fw_main._resolve_macro("CUSTOM", None, {}))
        self.assertIsNone(fw_main._resolve_macro("NO_SUCH_MACRO", None, {}))
        self.assertIsNone(fw_main._resolve_macro("USER:MISSING", None, {}))

    def test_build_config_skips_forbidden_flash_pins(self):
        mp_mock.MockPin.created_pins.clear()
        orig_settings = fw_main.SETTINGS
        try:
            fw_main.SETTINGS = {
                "button_configs": [
                    {"pin": 6, "macro": "UP", "hold_macro": "DISABLED"},
                    {"pin": 5, "macro": "UP", "hold_macro": "DISABLED"},
                ],
                "gnd_pins": [7, 19],
            }
            pins, ms, hms = fw_main._build_config()
            self.assertIsNone(pins[0])
            self.assertIsNone(ms[0])
            self.assertIsNotNone(pins[1])
            self.assertNotIn(6, mp_mock.MockPin.created_pins)
            self.assertNotIn(7, mp_mock.MockPin.created_pins)
            self.assertIn(19, mp_mock.MockPin.created_pins)
        finally:
            fw_main.SETTINGS = orig_settings

    def test_advertising_truncates_utf8_name_within_31_bytes(self):
        fw_main.ble_hid.start_advertising("蓝牙宏键盘超长名字测试abcdefgh")
        _, adv, _ = fw_main.ble_hid._ble.adv_history[-1]
        self.assertLessEqual(len(adv), 31)

    def test_irq_get_secret_checks_sec_type_and_defers_write(self):
        self.assertEqual(fw_main._IRQ_GET_SECRET, 29)
        self.assertEqual(fw_main._IRQ_SET_SECRET, 30)
        shared_key = b"\x00\xfd'\x00\x86\x19\x00"
        with mock.patch("builtins.open", side_effect=AssertionError("file I/O inside IRQ!")):
            self.assertTrue(fw_main.ble_hid._custom_irq(fw_main._IRQ_SET_SECRET, (1, shared_key, b"VAL1")))
            self.assertTrue(fw_main.ble_hid._custom_irq(fw_main._IRQ_SET_SECRET, (2, shared_key, b"VAL2")))
            self.assertEqual(fw_main.ble_hid._custom_irq(fw_main._IRQ_GET_SECRET, (1, 0, shared_key)), b"VAL1")
            self.assertEqual(fw_main.ble_hid._custom_irq(fw_main._IRQ_GET_SECRET, (2, 0, shared_key)), b"VAL2")
            self.assertIsNone(fw_main.ble_hid._custom_irq(fw_main._IRQ_GET_SECRET, (3, 0, shared_key)))
            self.assertEqual(fw_main.ble_hid._custom_irq(fw_main._IRQ_GET_SECRET, (2, 0, None)), b"VAL2")
        self.assertTrue(fw_main.ble_hid._secrets_dirty)
        fw_main.ble_hid.flush_secrets()
        self.assertFalse(fw_main.ble_hid._secrets_dirty)
        self.assertTrue(os.path.exists("ble_hid_key.py"))
        with open("ble_hid_key.py", "r") as f:
            ns = {}
            exec(f.read(), ns)
        self.assertEqual(ns["keys"][(1, shared_key)], b"VAL1")
        self.assertEqual(ns["keys"][(2, shared_key)], b"VAL2")

    def test_6kro_refcount_and_macro_does_not_release_other_button(self):
        async def scenario():
            # Button 0 holds Ctrl+W
            ctrl_w = macros._mk_macro([], key=0x1A, modifiers=0x01)
            fw_main._trigger_macro_press(0, ctrl_w, is_tap=False)
            self.assertEqual(fw_main.ble_hid._mods, 0x01)
            self.assertIn(0x1A, fw_main.ble_hid._keys)

            # Button 1 runs a toggle macro pressing Ctrl+A then global-wipe release(0,0)
            m = macros._mk_macro(
                events=[
                    macros.KeyEvent(delay=10, action="press", modifier=0x01, keycode=0x04),
                    macros.KeyEvent(delay=10, action="release", modifier=0x00, keycode=0x00),
                ],
                auto_interval=50,
                long_press=0,
                cancel=1,
            )
            fw_main._trigger_macro_press(1, m, is_tap=False)
            await asyncio.sleep(0.03)
            # Stop button 1 macro -> button 0's Ctrl+W MUST remain pressed!
            fw_main._trigger_macro_press(1, m, is_tap=False)
            await asyncio.sleep(0.03)
            self.assertEqual(fw_main.ble_hid._mods, 0x01)
            self.assertEqual(fw_main.ble_hid._keys, [0x1A])
            self.assertNotIn(0x04, fw_main.ble_hid._keys)

            # Long-press cancel=0 release MUST NOT wipe button 0
            lp = macros._mk_macro(events=[], auto_interval=0, long_press=1, cancel=0)
            fw_main._trigger_macro_release(1, lp)
            self.assertEqual(fw_main.ble_hid._mods, 0x01)
            self.assertEqual(fw_main.ble_hid._keys, [0x1A])

            fw_main._trigger_macro_release(0, ctrl_w)
            self.assertEqual(fw_main.ble_hid._mods, 0)
            self.assertEqual(fw_main.ble_hid._keys, [])

        asyncio.run(scenario())

    def test_active_task_token_prevents_stale_finally_clearing_new_task(self):
        async def scenario():
            m = macros._mk_macro(
                events=[macros.DelayEvent(delay=200, action="delay")],
                auto_interval=200,
                long_press=1,
                cancel=1,
            )
            fw_main._trigger_macro_press(0, m)
            t1 = fw_main.active_tasks[0]
            fw_main._trigger_macro_press(0, m)
            t2 = fw_main.active_tasks[0]
            self.assertIsNot(t1, t2)
            await asyncio.sleep(0.02)
            self.assertIs(fw_main.active_tasks[0], t2)
            fw_main._stop_all_macros()
            await asyncio.sleep(0.02)

        asyncio.run(scenario())

    def test_tap_hold_token_prevents_stale_timer(self):
        async def scenario():
            orig_pin = fw_main.button_pins[0]
            orig_ms = fw_main.tap_hold_ms
            fake_pin = mp_mock.MockPin(5, mp_mock.MockPin.IN, mp_mock.MockPin.PULL_UP)
            fake_pin._value = 0
            fw_main.button_pins[0] = fake_pin
            fw_main.tap_hold_ms = 30
            try:
                hm = macros._mk_macro([], key=0x04)
                fw_main.tap_hold_tokens[0] += 1
                old_tok = fw_main.tap_hold_tokens[0]
                t_old = asyncio.create_task(fw_main._tap_hold_timer(0, hm, old_tok))
                fw_main.tap_hold_tasks[0] = t_old
                await asyncio.sleep(0.005)
                # Simulate newer press replacing timer
                fw_main.tap_hold_tokens[0] += 1
                new_tok = fw_main.tap_hold_tokens[0]
                t_new = asyncio.create_task(fw_main._tap_hold_timer(0, hm, new_tok))
                fw_main.tap_hold_tasks[0] = t_new
                await asyncio.sleep(0.06)
                self.assertTrue(fw_main.hold_fired[0])
                fw_main._stop_all_macros()
            finally:
                fw_main.button_pins[0] = orig_pin
                fw_main.tap_hold_ms = orig_ms

        asyncio.run(scenario())

    def test_nonblocking_per_key_debounce_and_power_save_wake(self):
        async def scenario():
            orig_pins = list(fw_main.button_pins)
            orig_macros = list(fw_main.button_macros)
            orig_hold = list(fw_main.button_hold_macros)
            orig_trig = list(fw_main.trigger_indices)
            orig_prof = list(fw_main.profile_switch_indices)
            orig_deb = fw_main.debounce_ms
            orig_ticks = fw_main.time.ticks_ms
            clock = [1000]
            fw_main.time.ticks_ms = lambda: clock[0]
            p0 = mp_mock.MockPin(5, mp_mock.MockPin.IN, mp_mock.MockPin.PULL_UP)
            p1 = mp_mock.MockPin(18, mp_mock.MockPin.IN, mp_mock.MockPin.PULL_UP)
            fw_main.button_pins[0] = p0
            fw_main.button_pins[1] = p1
            for k in range(2, len(fw_main.button_pins)):
                fw_main.button_pins[k] = None
            fw_main.button_macros[0] = macros._mk_macro([], key=0x04)
            fw_main.button_macros[1] = macros._mk_macro([], key=0x05)
            fw_main.button_hold_macros[0] = None
            fw_main.button_hold_macros[1] = None
            fw_main.trigger_indices = []
            fw_main.profile_switch_indices = []
            fw_main.debounce_ms = 20
            fw_main.power_saving = True
            try:
                # Raw edge on button 0 wakes power saving, does not trigger yet
                p0._value = 0
                await fw_main._scan_once()
                self.assertFalse(fw_main.power_saving)
                self.assertEqual(fw_main.ble_hid._keys, [])

                # Bounce back to 1 before 20ms -> ignored
                clock[0] = 1010
                p0._value = 1
                await fw_main._scan_once()
                clock[0] = 1030
                await fw_main._scan_once()
                self.assertEqual(fw_main.ble_hid._keys, [])

                # Staggered presses on key 0 (t=1100) and key 1 (t=1110)
                clock[0] = 1100
                p0._value = 0
                await fw_main._scan_once()
                clock[0] = 1110
                p1._value = 0
                await fw_main._scan_once()
                self.assertEqual(fw_main.ble_hid._keys, [])

                # At t=1120 only key 0 commits; key 1 waits its own timer
                clock[0] = 1120
                await fw_main._scan_once()
                self.assertEqual(fw_main.ble_hid._keys, [0x04])

                # At t=1130 key 1 commits independently
                clock[0] = 1130
                await fw_main._scan_once()
                self.assertEqual(fw_main.ble_hid._keys, [0x04, 0x05])
                fw_main._stop_all_macros()
            finally:
                fw_main.button_pins[:] = orig_pins
                fw_main.button_macros[:] = orig_macros
                fw_main.button_hold_macros[:] = orig_hold
                fw_main.trigger_indices = orig_trig
                fw_main.profile_switch_indices = orig_prof
                fw_main.debounce_ms = orig_deb
                fw_main.time.ticks_ms = orig_ticks

        asyncio.run(scenario())

    def test_config_mode_writes_flag_disables_ble_and_resets(self):
        async def scenario():
            order = []
            flag_seen = {}
            orig_flush = fw_main.ble_hid.flush_secrets
            orig_active = fw_main.ble_hid._ble.active
            orig_reset = fw_main.machine.reset

            def rec_flush():
                order.append("flush_secrets")
                return orig_flush()

            def rec_active(val=None):
                if val is False:
                    order.append("ble_off")
                    flag_seen["ble_off"] = os.path.exists(fw_main.CONFIG_MODE_FLAG)
                return orig_active(val)

            def fake_reset():
                order.append("reset")
                flag_seen["reset"] = os.path.exists(fw_main.CONFIG_MODE_FLAG)

            fw_main.ble_hid.flush_secrets = rec_flush
            fw_main.ble_hid._ble.active = rec_active
            fw_main.machine.reset = fake_reset
            try:
                await fw_main.config_mode()
                self.assertEqual(order, ["flush_secrets", "ble_off", "reset"])
                self.assertTrue(flag_seen.get("ble_off"))
                self.assertTrue(flag_seen.get("reset"))
            finally:
                fw_main.ble_hid.flush_secrets = orig_flush
                fw_main.ble_hid._ble.active = orig_active
                fw_main.machine.reset = orig_reset

        asyncio.run(scenario())

    def test_main_dispatch_normal_vs_config_flag(self):
        calls = []
        flag_exists_during_config = []

        def fake_ble():
            calls.append("ble")

        def fake_cfg():
            calls.append("config")
            flag_exists_during_config.append(os.path.exists(entry_main.CONFIG_MODE_FLAG))

        with mock.patch.object(fw_main, "run", side_effect=fake_ble), \
             mock.patch.object(config_app, "run", side_effect=fake_cfg):
            entry_main.run()
            self.assertEqual(calls, ["ble"])

            calls.clear()
            with open(entry_main.CONFIG_MODE_FLAG, "w") as f:
                f.write("1")
            entry_main.run()
            self.assertEqual(calls, ["config"])
            self.assertEqual(flag_exists_during_config, [False])
            self.assertFalse(os.path.exists(entry_main.CONFIG_MODE_FLAG))

    def test_config_app_build_pins_initializes_buttons_and_gnd_skips_forbidden(self):
        mp_mock.MockPin.created_pins.clear()
        pins = config_app._build_config_pins({
            "button_configs": [
                {"pin": 6, "macro": "UP"},
                {"pin": 5, "macro": "UP"},
            ],
            "gnd_pins": [7, 19],
        })
        self.assertIsNone(pins[0])
        self.assertIsNotNone(pins[1])
        self.assertNotIn(6, mp_mock.MockPin.created_pins)
        self.assertNotIn(7, mp_mock.MockPin.created_pins)
        self.assertIn(5, mp_mock.MockPin.created_pins)
        self.assertIn(19, mp_mock.MockPin.created_pins)

    def test_wait_for_exit_trigger_idle_timeout_and_refresh(self):
        async def scenario():
            import web_config
            orig_ticks = config_app.time.ticks_ms
            orig_last = web_config.LAST_HTTP_MS
            orig_sleep = config_app.asyncio.sleep_ms
            clock = [5000]
            config_app.time.ticks_ms = lambda: clock[0]
            web_config.LAST_HTTP_MS = 5000
            steps = [0]

            async def fast_sleep(ms):
                steps[0] += 1
                if steps[0] == 1:
                    # Simulate HTTP activity resetting the idle clock
                    clock[0] = 5080
                    web_config.LAST_HTTP_MS = 5080
                else:
                    clock[0] += 60
                await asyncio.sleep(0)

            config_app.asyncio.sleep_ms = fast_sleep
            try:
                reason = await config_app.wait_for_exit_trigger(
                    [], [], 3000, idle_timeout_ms=100, web_mod=web_config
                )
                self.assertEqual(reason, "timeout")
                self.assertGreaterEqual(steps[0], 3)
            finally:
                config_app.time.ticks_ms = orig_ticks
                web_config.LAST_HTTP_MS = orig_last
                config_app.asyncio.sleep_ms = orig_sleep

        asyncio.run(scenario())

    def test_profile_switch_debounce_and_no_release_false_trigger(self):
        async def scenario():
            orig_pins = list(fw_main.button_pins)
            orig_macros = list(fw_main.button_macros)
            orig_hold = list(fw_main.button_hold_macros)
            orig_trig = list(fw_main.trigger_indices)
            orig_prof = list(fw_main.profile_switch_indices)
            orig_active = fw_main.ACTIVE_PROFILE
            orig_profiles = list(fw_main.PROFILES)
            orig_settings = fw_main.SETTINGS
            orig_deb = fw_main.debounce_ms
            orig_ticks = fw_main.time.ticks_ms
            orig_flash = fw_main._flash_led
            clock = [1000]
            fw_main.time.ticks_ms = lambda: clock[0]

            async def noop_flash(*a, **kw):
                pass

            fw_main._flash_led = noop_flash
            base_cfgs = settings.load_settings()["button_configs"]
            game_cfgs = [dict(c) for c in base_cfgs]
            game_cfgs[0]["macro"] = "UP"
            game_cfgs[0]["hold_macro"] = "DOWN"
            settings.save_profile("GameA", game_cfgs)

            p0 = mp_mock.MockPin(5, mp_mock.MockPin.IN, mp_mock.MockPin.PULL_UP)
            fw_main.button_pins[0] = p0
            for k in range(1, len(fw_main.button_pins)):
                fw_main.button_pins[k] = None
            fw_main.button_macros[0] = None
            fw_main.button_hold_macros[0] = None
            fw_main.trigger_indices = []
            fw_main.profile_switch_indices = [0]
            fw_main.profile_combo_latched = False
            fw_main.ACTIVE_PROFILE = "Default"
            fw_main.PROFILES = settings.list_profiles()
            fw_main.SETTINGS = settings.load_settings()
            fw_main.debounce_ms = 20
            try:
                # 1. Short glitch (< debounce_ms) does not switch profile
                p0._value = 0
                clock[0] = 1000
                await fw_main._scan_once()
                clock[0] = 1010
                p0._value = 1
                await fw_main._scan_once()
                clock[0] = 1040
                await fw_main._scan_once()
                self.assertEqual(fw_main.ACTIVE_PROFILE, "Default")
                self.assertEqual(fw_main.ble_hid._keys, [])

                # 2. Stable press (>= debounce_ms) switches once to GameA
                p0._value = 0
                clock[0] = 1100
                await fw_main._scan_once()
                clock[0] = 1119
                await fw_main._scan_once()
                self.assertEqual(fw_main.ACTIVE_PROFILE, "Default")
                clock[0] = 1120
                await fw_main._scan_once()
                self.assertEqual(fw_main.ACTIVE_PROFILE, "GameA")
                self.assertTrue(fw_main.profile_combo_latched)
                self.assertTrue(fw_main.suppress_release[0])
                self.assertEqual(fw_main.ble_hid._keys, [])
                self.assertIsNone(fw_main.tap_hold_tasks[0])
                fw_main.ble_hid._ble.notifications.clear()

                # 3. Release bounce does not double-switch back to Default
                p0._value = 1
                clock[0] = 1150
                await fw_main._scan_once()
                p0._value = 0
                clock[0] = 1160
                await fw_main._scan_once()
                p0._value = 1
                clock[0] = 1165
                await fw_main._scan_once()
                clock[0] = 1185
                await fw_main._scan_once()
                self.assertEqual(fw_main.ACTIVE_PROFILE, "GameA")
                self.assertFalse(fw_main.profile_combo_latched)
                self.assertFalse(fw_main.suppress_release[0])

                # 4. Stable release must NOT falsely fire GameA's tap macro (UP)
                await asyncio.sleep(0.01)
                self.assertEqual(fw_main.ble_hid._keys, [])
                self.assertEqual(fw_main.ble_hid._ble.notifications, [])
                self.assertEqual(fw_main.transient_tasks, [])

                # 5. Clean re-press switches back to Default
                p0._value = 0
                clock[0] = 1220
                await fw_main._scan_once()
                clock[0] = 1240
                await fw_main._scan_once()
                self.assertEqual(fw_main.ACTIVE_PROFILE, "Default")
                await asyncio.sleep(0.01)
            finally:
                fw_main._stop_all_macros()
                fw_main.button_pins[:] = orig_pins
                fw_main.button_macros[:] = orig_macros
                fw_main.button_hold_macros[:] = orig_hold
                fw_main.trigger_indices = orig_trig
                fw_main.profile_switch_indices = orig_prof
                fw_main.ACTIVE_PROFILE = orig_active
                fw_main.PROFILES = orig_profiles
                fw_main.SETTINGS = orig_settings
                fw_main.debounce_ms = orig_deb
                fw_main.time.ticks_ms = orig_ticks
                fw_main._flash_led = orig_flash

        asyncio.run(scenario())

    def test_profile_switch_combo_staggered_release_and_held_other_key(self):
        async def scenario():
            orig_pins = list(fw_main.button_pins)
            orig_macros = list(fw_main.button_macros)
            orig_hold = list(fw_main.button_hold_macros)
            orig_trig = list(fw_main.trigger_indices)
            orig_prof = list(fw_main.profile_switch_indices)
            orig_active = fw_main.ACTIVE_PROFILE
            orig_profiles = list(fw_main.PROFILES)
            orig_settings = fw_main.SETTINGS
            orig_deb = fw_main.debounce_ms
            orig_ticks = fw_main.time.ticks_ms
            orig_flash = fw_main._flash_led
            clock = [2000]
            fw_main.time.ticks_ms = lambda: clock[0]

            async def noop_flash(*a, **kw):
                pass

            fw_main._flash_led = noop_flash
            base_cfgs = settings.load_settings()["button_configs"]
            game_cfgs = [dict(c) for c in base_cfgs]
            for k in (0, 1, 2):
                game_cfgs[k]["macro"] = "UP"
                game_cfgs[k]["hold_macro"] = "DOWN"
            settings.save_profile("GameA", game_cfgs)

            p0 = mp_mock.MockPin(5, mp_mock.MockPin.IN, mp_mock.MockPin.PULL_UP)
            p1 = mp_mock.MockPin(18, mp_mock.MockPin.IN, mp_mock.MockPin.PULL_UP)
            p2 = mp_mock.MockPin(26, mp_mock.MockPin.IN, mp_mock.MockPin.PULL_UP)
            fw_main.button_pins[0] = p0
            fw_main.button_pins[1] = p1
            fw_main.button_pins[2] = p2
            for k in range(3, len(fw_main.button_pins)):
                fw_main.button_pins[k] = None
            fw_main.button_macros[0] = None
            fw_main.button_macros[1] = None
            fw_main.button_macros[2] = macros._mk_macro([], key=0x52)
            fw_main.button_hold_macros[0] = None
            fw_main.button_hold_macros[1] = None
            fw_main.button_hold_macros[2] = None
            fw_main.trigger_indices = []
            fw_main.profile_switch_indices = [0, 1]
            fw_main.profile_combo_latched = False
            fw_main.ACTIVE_PROFILE = "Default"
            fw_main.PROFILES = settings.list_profiles()
            fw_main.SETTINGS = settings.load_settings()
            fw_main.debounce_ms = 20
            try:
                # Hold key 2 down (UP)
                p2._value = 0
                clock[0] = 2000
                await fw_main._scan_once()
                clock[0] = 2020
                await fw_main._scan_once()
                self.assertEqual(fw_main.ble_hid._keys, [0x52])

                # Staggered combo press: 0 then 1
                p0._value = 0
                clock[0] = 2040
                await fw_main._scan_once()
                p1._value = 0
                clock[0] = 2050
                await fw_main._scan_once()
                clock[0] = 2060
                await fw_main._scan_once()
                self.assertEqual(fw_main.ACTIVE_PROFILE, "Default")
                clock[0] = 2070
                await fw_main._scan_once()
                self.assertEqual(fw_main.ACTIVE_PROFILE, "GameA")
                self.assertEqual(fw_main.ble_hid._keys, [])
                fw_main.ble_hid._ble.notifications.clear()

                # Staggered release of 0, then 1, then 2 -> ZERO tap macros
                p0._value = 1
                clock[0] = 2100
                await fw_main._scan_once()
                clock[0] = 2120
                await fw_main._scan_once()
                p1._value = 1
                clock[0] = 2140
                await fw_main._scan_once()
                clock[0] = 2160
                await fw_main._scan_once()
                p2._value = 1
                clock[0] = 2180
                await fw_main._scan_once()
                clock[0] = 2200
                await fw_main._scan_once()
                await asyncio.sleep(0.01)
                self.assertEqual(fw_main.ble_hid._keys, [])
                self.assertEqual(fw_main.ble_hid._ble.notifications, [])
                self.assertFalse(fw_main.suppress_release[0])
                self.assertFalse(fw_main.suppress_release[1])
                self.assertFalse(fw_main.suppress_release[2])

                # Fresh press+release of key 2 triggers GameA tap macro (UP = 0x52)
                p2._value = 0
                clock[0] = 2240
                await fw_main._scan_once()
                clock[0] = 2260
                await fw_main._scan_once()
                p2._value = 1
                clock[0] = 2280
                await fw_main._scan_once()
                clock[0] = 2300
                await fw_main._scan_once()
                await asyncio.sleep(0)
                self.assertEqual(fw_main.ble_hid._keys, [0x52])
                await asyncio.sleep(0.05)
                self.assertEqual(fw_main.ble_hid._keys, [])
            finally:
                fw_main._stop_all_macros()
                fw_main.button_pins[:] = orig_pins
                fw_main.button_macros[:] = orig_macros
                fw_main.button_hold_macros[:] = orig_hold
                fw_main.trigger_indices = orig_trig
                fw_main.profile_switch_indices = orig_prof
                fw_main.ACTIVE_PROFILE = orig_active
                fw_main.PROFILES = orig_profiles
                fw_main.SETTINGS = orig_settings
                fw_main.debounce_ms = orig_deb
                fw_main.time.ticks_ms = orig_ticks
                fw_main._flash_led = orig_flash

        asyncio.run(scenario())

    def test_trigger_combo_overlap_with_profile_switch_no_accidental_switch(self):
        async def scenario():
            orig_pins = list(fw_main.button_pins)
            orig_macros = list(fw_main.button_macros)
            orig_hold = list(fw_main.button_hold_macros)
            orig_trig = list(fw_main.trigger_indices)
            orig_prof = list(fw_main.profile_switch_indices)
            orig_active = fw_main.ACTIVE_PROFILE
            orig_profiles = list(fw_main.PROFILES)
            orig_settings = fw_main.SETTINGS
            orig_deb = fw_main.debounce_ms
            orig_lp = fw_main.long_press_ms
            orig_ticks = fw_main.time.ticks_ms
            orig_cfg_mode = fw_main.config_mode
            clock = [3000]
            fw_main.time.ticks_ms = lambda: clock[0]
            cfg_called = []

            async def fake_cfg_mode():
                cfg_called.append(True)

            fw_main.config_mode = fake_cfg_mode
            base_cfgs = settings.load_settings()["button_configs"]
            game_cfgs = [dict(c) for c in base_cfgs]
            settings.save_profile("GameA", game_cfgs)

            p0 = mp_mock.MockPin(5, mp_mock.MockPin.IN, mp_mock.MockPin.PULL_UP)
            p1 = mp_mock.MockPin(18, mp_mock.MockPin.IN, mp_mock.MockPin.PULL_UP)
            fw_main.button_pins[0] = p0
            fw_main.button_pins[1] = p1
            for k in range(2, len(fw_main.button_pins)):
                fw_main.button_pins[k] = None
            fw_main.button_macros[0] = macros._mk_macro([], key=0x52)
            fw_main.button_macros[1] = macros._mk_macro([], key=0x51)
            fw_main.button_hold_macros[0] = macros._mk_macro([], key=0x50)
            fw_main.button_hold_macros[1] = macros._mk_macro([], key=0x4F)
            fw_main.trigger_indices = [0, 1]
            fw_main.profile_switch_indices = [0]
            fw_main.profile_combo_latched = False
            fw_main.ACTIVE_PROFILE = "Default"
            fw_main.PROFILES = settings.list_profiles()
            fw_main.SETTINGS = settings.load_settings()
            fw_main.debounce_ms = 20
            fw_main.long_press_ms = 3000
            try:
                # Press [0, 1] together and hold for 500ms
                p0._value = 0
                p1._value = 0
                clock[0] = 3000
                await fw_main._scan_once()
                clock[0] = 3020
                await fw_main._scan_once()
                clock[0] = 3520
                await fw_main._scan_once()
                self.assertEqual(fw_main.ACTIVE_PROFILE, "Default")
                self.assertEqual(cfg_called, [])
                self.assertTrue(fw_main.profile_combo_latched)
                self.assertTrue(fw_main.suppress_release[0])
                self.assertTrue(fw_main.suppress_release[1])

                # Release 1 first, then 0 -> must not switch profile or trigger tap macros
                p1._value = 1
                clock[0] = 3550
                await fw_main._scan_once()
                clock[0] = 3570
                await fw_main._scan_once()
                self.assertEqual(fw_main.ACTIVE_PROFILE, "Default")
                p0._value = 1
                clock[0] = 3600
                await fw_main._scan_once()
                clock[0] = 3620
                await fw_main._scan_once()
                await asyncio.sleep(0.01)
                self.assertEqual(fw_main.ACTIVE_PROFILE, "Default")
                self.assertEqual(cfg_called, [])
                self.assertFalse(fw_main.profile_combo_latched)
                self.assertFalse(fw_main.suppress_release[0])
                self.assertFalse(fw_main.suppress_release[1])
                self.assertEqual(fw_main.ble_hid._keys, [])
                self.assertEqual(fw_main.ble_hid._ble.notifications, [])
            finally:
                fw_main._stop_all_macros()
                fw_main.button_pins[:] = orig_pins
                fw_main.button_macros[:] = orig_macros
                fw_main.button_hold_macros[:] = orig_hold
                fw_main.trigger_indices = orig_trig
                fw_main.profile_switch_indices = orig_prof
                fw_main.ACTIVE_PROFILE = orig_active
                fw_main.PROFILES = orig_profiles
                fw_main.SETTINGS = orig_settings
                fw_main.debounce_ms = orig_deb
                fw_main.long_press_ms = orig_lp
                fw_main.time.ticks_ms = orig_ticks
                fw_main.config_mode = orig_cfg_mode

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
