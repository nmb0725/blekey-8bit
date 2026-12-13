# BLEKey-8Bit v3.0 — Main firmware (6KRO BLE HID, profiles, tap/hold, jitter, power-save)
# Author: NMB | License: MIT

from machine import Pin, freq
import machine
import os
import time
import asyncio
import bluetooth
import struct
import gc
try:
    import urandom as _rng
except ImportError:
    import random as _rng
from ble_hid import HID
from macros import (
    KeyEvent, MouseEvent, MouseMoveEvent, WheelEvent, DelayEvent,
    get_macro_registry, parse_custom_macro
)
from settings import (
    load_settings, load_custom_macro, load_profile, list_profiles,
    set_active_profile, USER_MACRO_PREFIX, DEFAULT_PROFILE
)
from wifi_manager import connect_wifi_async, disconnect_wifi
import web_config
from web_config import start_web_server, stop_web_server

freq(160000000)
led_pin = Pin(2, Pin.OUT)

_IRQ_CENTRAL_CONNECT = 1
_IRQ_CENTRAL_DISCONNECT = 2
_IRQ_GET_SECRET = 21
_IRQ_SET_SECRET = 20
_IRQ_ENCRYPTION_UPDATE = 28

SETTINGS = load_settings()
MACRO_REGISTRY = get_macro_registry()

_raw_name = str(SETTINGS.get("ble_name") or "ble_keyboard_mouse").strip()
MY_HID_NAME = (_raw_name[:20] if _raw_name else "ble_keyboard_mouse")

PROFILES = list_profiles()
ACTIVE_PROFILE = SETTINGS.get("active_profile", DEFAULT_PROFILE)
if ACTIVE_PROFILE not in PROFILES:
    ACTIVE_PROFILE = DEFAULT_PROFILE


def _resolve_macro(macro_name, custom_data, user_cache):
    if not macro_name or macro_name == "DISABLED":
        return None
    if macro_name == "CUSTOM":
        macro = parse_custom_macro(custom_data)
        return macro if macro is not None else MACRO_REGISTRY.get("F12_AUTO", None)
    if isinstance(macro_name, str) and macro_name.startswith(USER_MACRO_PREFIX):
        preset_name = macro_name[len(USER_MACRO_PREFIX):]
        if preset_name not in user_cache:
            preset_data = load_custom_macro(preset_name)
            user_cache[preset_name] = parse_custom_macro(preset_data) if preset_data else None
        macro = user_cache[preset_name]
        if macro is None:
            print("user preset '%s' missing, disabled" % preset_name)
        return macro
    return MACRO_REGISTRY.get(macro_name, MACRO_REGISTRY.get("F12_AUTO"))


def _load_profile_macros(profile_name):
    configs = load_profile(profile_name)
    if not configs:
        configs = SETTINGS.get("button_configs", [])
    macros = []
    hold_macros = []
    user_cache = {}
    for cfg in configs:
        m = _resolve_macro(cfg.get("macro", "DISABLED"), cfg.get("custom_events"), user_cache)
        hm_name = cfg.get("hold_macro", "DISABLED")
        hm = _resolve_macro(hm_name, None, user_cache) if hm_name and hm_name != "CUSTOM" else None
        macros.append(m)
        hold_macros.append(hm)
    del user_cache
    gc.collect()
    return macros, hold_macros


def _build_config():
    configs = SETTINGS.get("button_configs", [])
    pins = []
    for i, cfg in enumerate(configs):
        try:
            pins.append(Pin(cfg.get("pin", 5), Pin.IN, Pin.PULL_UP))
        except Exception as e:
            print("button %d pin %s unusable (%s), disabled" % (i, cfg.get("pin"), e))
            pins.append(None)
    macros, hold_macros = _load_profile_macros(ACTIVE_PROFILE)
    # 若某个引脚不可用，对应宏也置 None
    for i in range(len(pins)):
        if pins[i] is None:
            if i < len(macros):
                macros[i] = None
            if i < len(hold_macros):
                hold_macros[i] = None
    for g in SETTINGS.get("gnd_pins", [19, 21, 25]):
        try:
            Pin(g, Pin.OUT, 0)
        except Exception as e:
            print("gnd pin %s unusable (%s), skipped" % (g, e))
    return pins, macros, hold_macros


try:
    button_pins, button_macros, button_hold_macros = _build_config()
except Exception as e:
    print("Config build failed (%s), falling back to defaults" % e)
    import settings as _settings
    SETTINGS = _settings._defaults_copy()
    ACTIVE_PROFILE = DEFAULT_PROFILE
    button_pins, button_macros, button_hold_macros = _build_config()

# 暴露已初始化引脚给 web_config，供 /api/pins 物理按键实时测试使用
web_config.BUTTON_PINS = button_pins


def _valid_indices(raw):
    if not isinstance(raw, list):
        return []
    return [i for i in raw if isinstance(i, int) and 0 <= i < len(button_pins) and button_pins[i] is not None]


trigger_indices = _valid_indices(SETTINGS.get("trigger_pins", [0, 1]))
profile_switch_indices = _valid_indices(SETTINGS.get("profile_switch_pins", []))
long_press_ms = max(300, min(30000, int(SETTINGS.get("long_press_ms", 3000) or 3000)))
debounce_ms = max(5, min(50, int(SETTINGS.get("debounce_ms", 15) or 15)))
tap_hold_ms = max(150, min(3000, int(SETTINGS.get("tap_hold_ms", 400) or 400)))
idle_sleep_min = max(0, min(1440, int(SETTINGS.get("idle_sleep_min", 0) or 0)))


def _jittered(ms, jitter):
    if jitter and jitter > 0:
        span = jitter * 2 + 1
        delta = (_rng.getrandbits(11) % span) - jitter
        ms = ms + delta
    return ms if ms >= 10 else 10


class MyHID(HID):
    def __init__(self, name):
        self.secrets = {}
        self._keys = []
        self._mods = 0
        self._mouse_btns = 0
        self.load_secrets()
        super().__init__(name)
        try:
            self._ble.config(bond=True, le_sec=True, io=0)
        except:
            pass
        self._ble.irq(self._custom_irq)
        self.start_advertising(name)

    def load_secrets(self):
        try:
            import ble_hid_key
            self.secrets = ble_hid_key.keys
        except Exception as e:
            print("load secrets:", e)

    def start_advertising(self, name):
        payload = bytearray(b'\x02\x01\x06')
        payload += b'\x03\x19\xc1\x03'
        payload += b'\x03\x03\x12\x18'
        name_bytes = name.encode()
        payload += struct.pack('B', len(name_bytes) + 1) + b'\x09' + name_bytes
        self._ble.gap_advertise(100, adv_data=payload, connectable=True)

    def _custom_irq(self, event, data):
        if event == _IRQ_GET_SECRET:
            raw_key_info = bytes(data[-1])
            for k, v in self.secrets.items():
                if k[1] == raw_key_info or raw_key_info in k[1]:
                    return v
            return None
        elif event == _IRQ_SET_SECRET:
            self.secrets[(data[0], bytes(data[1]))] = bytes(data[2])
            try:
                with open("ble_hid_key.py", "w") as f:
                    f.write("keys = " + repr(self.secrets))
            except Exception as e:
                print("save secrets:", e)
            return True
        elif event == _IRQ_CENTRAL_CONNECT:
            self.conn_handle = data[0]
        elif event == _IRQ_ENCRYPTION_UPDATE:
            if data[1]:
                self.conn_handle = data[0]
        elif event == _IRQ_CENTRAL_DISCONNECT:
            self.conn_handle = None
            self._keys = []
            self._mods = 0
            self._mouse_btns = 0
            self.start_advertising(MY_HID_NAME)
        return self._irq(event, data)

    def is_connected(self):
        return self.conn_handle is not None

    def _notify_keys(self):
        if not self.is_connected():
            return
        buf = bytearray(8)
        buf[0] = self._mods & 0xFF
        for idx, k in enumerate(self._keys[:6]):
            buf[2 + idx] = k & 0xFF
        try:
            self._ble.gatts_notify(self.conn_handle, self.k_rep, buf)
        except:
            pass

    def send_raw(self, mod, key, pressed=True):
        """支持 6-Key Rollover：多键同时按住与独立释放，同时兼容 (0,0,False) 全键盘释放。"""
        if pressed:
            if mod:
                self._mods |= (mod & 0xFF)
            if key:
                if key not in self._keys:
                    if len(self._keys) >= 6:
                        self._keys.pop(0)
                    self._keys.append(key)
        else:
            if mod == 0 and key == 0:
                self._mods = 0
                del self._keys[:]
            else:
                if mod:
                    self._mods &= ~(mod & 0xFF)
                if key and key in self._keys:
                    self._keys.remove(key)
        self._notify_keys()

    def send_mouse(self, buttons=None, x=0, y=0, wheel=0, btn_mask=0, pressed=None):
        if btn_mask and pressed is not None:
            if pressed:
                self._mouse_btns |= btn_mask
            else:
                self._mouse_btns &= ~btn_mask
        elif buttons is not None:
            self._mouse_btns = buttons
        if self.is_connected():
            x = max(min(x, 127), -127)
            y = max(min(y, 127), -127)
            wheel = max(min(wheel, 127), -127)
            buf = struct.pack('bbbb', self._mouse_btns, x, y, wheel)
            try:
                self._ble.gatts_notify(self.conn_handle, self.m_rep, buf)
            except:
                pass

    def release_all(self):
        self._mods = 0
        del self._keys[:]
        self._mouse_btns = 0
        if self.is_connected():
            try:
                self._ble.gatts_notify(self.conn_handle, self.k_rep, b'\x00\x00\x00\x00\x00\x00\x00\x00')
                self.send_mouse(buttons=0, x=0, y=0, wheel=0)
            except:
                pass


ble_hid = MyHID(MY_HID_NAME)

auto_enabled = [False] * len(button_pins)
active_tasks = [None] * len(button_pins)
prev_state = [1] * len(button_pins)
tap_hold_tasks = [None] * len(button_pins)
hold_fired = [False] * len(button_pins)
transient_tasks = []

config_mode_trigger = False
trigger_press_start = [0] * max(len(trigger_indices), 1)
profile_combo_latched = False
last_activity_ms = time.ticks_ms()
power_saving = False
led_busy = False


def _mark_activity():
    global last_activity_ms, power_saving
    last_activity_ms = time.ticks_ms()
    if power_saving:
        power_saving = False
        try:
            freq(160000000)
        except Exception:
            pass
        print("Woke from idle power-save mode")


def _remove_transient(box):
    for i in range(len(transient_tasks)):
        if transient_tasks[i] is box:
            transient_tasks.pop(i)
            return


async def _transient_runner(coro, box):
    try:
        await coro
    finally:
        _remove_transient(box)


def _spawn_transient(coro):
    box = [None]
    transient_tasks.append(box)
    box[0] = asyncio.create_task(_transient_runner(coro, box))


def _cancel_transient():
    for box in transient_tasks:
        try:
            if box[0]:
                box[0].cancel()
        except:
            pass
    del transient_tasks[:]


def _stop_all_macros():
    for i in range(len(button_pins)):
        auto_enabled[i] = False
        hold_fired[i] = False
        if active_tasks[i]:
            try:
                active_tasks[i].cancel()
            except:
                pass
            active_tasks[i] = None
        if tap_hold_tasks[i]:
            try:
                tap_hold_tasks[i].cancel()
            except:
                pass
            tap_hold_tasks[i] = None
    _cancel_transient()
    ble_hid.release_all()


async def _flash_led(count, on_ms=140, off_ms=140):
    global led_busy
    led_busy = True
    try:
        led_pin.value(0)
        await asyncio.sleep_ms(120)
        for _ in range(count):
            led_pin.value(1)
            await asyncio.sleep_ms(on_ms)
            led_pin.value(0)
            await asyncio.sleep_ms(off_ms)
    finally:
        led_busy = False


def _switch_next_profile():
    global ACTIVE_PROFILE, button_macros, button_hold_macros, PROFILES
    PROFILES = list_profiles()
    if len(PROFILES) <= 1:
        return
    _stop_all_macros()
    try:
        cur_idx = PROFILES.index(ACTIVE_PROFILE)
    except ValueError:
        cur_idx = 0
    nxt_idx = (cur_idx + 1) % len(PROFILES)
    ACTIVE_PROFILE = PROFILES[nxt_idx]
    button_macros, button_hold_macros = _load_profile_macros(ACTIVE_PROFILE)
    for i in range(len(button_pins)):
        if button_pins[i] is None:
            if i < len(button_macros):
                button_macros[i] = None
            if i < len(button_hold_macros):
                button_hold_macros[i] = None
    try:
        set_active_profile(ACTIVE_PROFILE)
    except Exception as e:
        print("save active profile:", e)
    print("Switched to profile [%d/%d]: %s" % (nxt_idx + 1, len(PROFILES), ACTIVE_PROFILE))
    _spawn_transient(_flash_led(nxt_idx + 1))


async def run_events_async(macro, idx, cancellable=False):
    jitter = getattr(macro, "jitter", 0)
    for event in macro.events:
        if cancellable and macro.cancel == 1 and not auto_enabled[idx]:
            break
        if isinstance(event, KeyEvent):
            ble_hid.send_raw(event.modifier, event.keycode, (event.action == "press"))
            await asyncio.sleep_ms(_jittered(max(event.delay, 10), jitter))
        elif isinstance(event, MouseEvent):
            btn_val = 1 if event.button == "left" else 2 if event.button == "right" else 4
            ble_hid.send_mouse(btn_mask=btn_val, pressed=(event.action == "press"))
            await asyncio.sleep_ms(_jittered(max(event.delay, 10), jitter))
        elif isinstance(event, MouseMoveEvent):
            ble_hid.send_mouse(x=event.x, y=event.y)
            await asyncio.sleep_ms(_jittered(max(event.delay, 10), jitter))
        elif isinstance(event, WheelEvent):
            ble_hid.send_mouse(wheel=event.delta)
            await asyncio.sleep_ms(_jittered(max(event.delay, 10), jitter))
        elif isinstance(event, DelayEvent):
            d = event.delay
            if d > 0:
                await asyncio.sleep_ms(_jittered(d, jitter))


async def auto_loop_task(idx, macro):
    jitter = getattr(macro, "jitter", 0)
    try:
        while auto_enabled[idx]:
            await run_events_async(macro, idx, cancellable=True)
            if macro.auto_interval > 0:
                await asyncio.sleep_ms(_jittered(macro.auto_interval, jitter))
            else:
                break
    finally:
        # 仅在没有其他键处于单键按下状态时全释放，或安全释放当前宏相关事件
        ble_hid.release_all()
        active_tasks[idx] = None


async def _tap_single_key(macro):
    if macro.key is not None:
        ble_hid.send_raw(macro.modifiers, macro.key, True)
        await asyncio.sleep_ms(30)
        ble_hid.send_raw(macro.modifiers, macro.key, False)
    elif macro.button:
        btn_val = 1 if macro.button == "left" else 2 if macro.button == "right" else 4
        ble_hid.send_mouse(btn_mask=btn_val, pressed=True)
        await asyncio.sleep_ms(40)
        ble_hid.send_mouse(btn_mask=btn_val, pressed=False)


def _trigger_macro_press(i, macro, is_tap=False):
    if macro is None:
        return
    if macro.long_press == 1:
        auto_enabled[i] = True
        if active_tasks[i]:
            active_tasks[i].cancel()
        active_tasks[i] = asyncio.create_task(auto_loop_task(i, macro))
    elif macro.auto_interval > 0:
        auto_enabled[i] = not auto_enabled[i]
        if auto_enabled[i]:
            if active_tasks[i]:
                active_tasks[i].cancel()
            active_tasks[i] = asyncio.create_task(auto_loop_task(i, macro))
        else:
            if active_tasks[i]:
                active_tasks[i].cancel()
    elif macro.key is not None or macro.button:
        if is_tap:
            _spawn_transient(_tap_single_key(macro))
        elif macro.key is not None:
            ble_hid.send_raw(macro.modifiers, macro.key, True)
        else:
            btn_val = 1 if macro.button == "left" else 2 if macro.button == "right" else 4
            ble_hid.send_mouse(btn_mask=btn_val, pressed=True)
    else:
        _spawn_transient(run_events_async(macro, i, cancellable=False))


def _trigger_macro_release(i, macro):
    if macro is None:
        return
    if macro.long_press == 1:
        auto_enabled[i] = False
        if macro.cancel == 1 and active_tasks[i]:
            active_tasks[i].cancel()
            active_tasks[i] = None
        elif active_tasks[i] is None:
            ble_hid.release_all()
    elif macro.key is not None:
        ble_hid.send_raw(macro.modifiers, macro.key, False)
    elif macro.button:
        btn_val = 1 if macro.button == "left" else 2 if macro.button == "right" else 4
        ble_hid.send_mouse(btn_mask=btn_val, pressed=False)


async def _tap_hold_timer(i, hold_macro):
    try:
        await asyncio.sleep_ms(tap_hold_ms)
        if button_pins[i] is not None and button_pins[i].value() == 0:
            hold_fired[i] = True
            _trigger_macro_press(i, hold_macro, is_tap=False)
    except asyncio.CancelledError:
        pass
    finally:
        tap_hold_tasks[i] = None


async def wait_for_exit_trigger():
    if not trigger_indices:
        while True:
            await asyncio.sleep_ms(500)
    while any(button_pins[idx].value() == 0 for idx in trigger_indices if 0 <= idx < len(button_pins)):
        await asyncio.sleep_ms(50)
    press_start = [0] * len(trigger_indices)
    while True:
        for i, idx in enumerate(trigger_indices):
            if 0 <= idx < len(button_pins):
                if button_pins[idx].value() == 0:
                    if press_start[i] == 0:
                        press_start[i] = time.ticks_ms()
                else:
                    press_start[i] = 0
        if all(t > 0 for t in press_start):
            elapsed = time.ticks_diff(time.ticks_ms(), min(press_start))
            if elapsed >= long_press_ms:
                return
        await asyncio.sleep_ms(50)


async def _blink_led(interval_ms):
    while True:
        led_pin.value(not led_pin.value())
        await asyncio.sleep_ms(interval_ms)


async def config_mode():
    global config_mode_trigger
    print("Entering config mode...")
    _mark_activity()
    config_mode_trigger = True
    ble_hid.release_all()
    print("Connecting to WiFi (with AP fallback)...")
    led_pin.value(0)
    blink_task = asyncio.create_task(_blink_led(200))
    try:
        success, ip, wifi_mode = await connect_wifi_async(timeout=10, fallback_ap=True)
    except Exception as e:
        print("WiFi connect error:", e)
        success, ip, wifi_mode = False, None, "OFF"
    blink_task.cancel()
    led_pin.value(0)
    if not success:
        print("WiFi & AP failed, returning to normal mode")
        config_mode_trigger = False
        return
    print("Network ready (%s). Config mode: http://%s" % (wifi_mode, ip))
    ble_disabled = False
    try:
        ble_hid._ble.active(False)
        ble_hid.conn_handle = None
        ble_disabled = True
        print("BLE disabled for config mode")
    except Exception as e:
        print("BLE disable failed:", e)
    server_task = None
    err_blink = None
    try:
        server_task = start_web_server()
        await asyncio.sleep_ms(1200)
        if web_config.SERVER_OK:
            led_pin.value(1)
        else:
            print("Web server not listening - check web_host/web_port in settings.json")
            led_pin.value(0)
            err_blink = asyncio.create_task(_blink_led(80))
        await wait_for_exit_trigger()
        print("Exit trigger detected, saving and rebooting...")
    except Exception as e:
        print("Config mode error:", e)
    finally:
        stop_web_server()
        if server_task:
            server_task.cancel()
        if err_blink:
            err_blink.cancel()
        if ble_disabled:
            await asyncio.sleep_ms(300)
            try:
                os.sync()
            except:
                pass
            machine.reset()
        else:
            try:
                disconnect_wifi()
            except:
                pass
            config_mode_trigger = False


async def button_scanner():
    global config_mode_trigger
    while True:
        try:
            if config_mode_trigger:
                await asyncio.sleep_ms(100)
                continue
            await _scan_once()
        except Exception as e:
            print("scanner error:", e)
            config_mode_trigger = False
        await asyncio.sleep_ms(40 if power_saving else 5)


async def _scan_once():
    global trigger_press_start, config_mode_trigger, profile_combo_latched
    if config_mode_trigger:
        return

    # 1. 检测配置模式长按触发组合键
    trigger_held = bool(trigger_indices)
    for idx in trigger_indices:
        if 0 <= idx < len(button_pins) and button_pins[idx] is not None:
            if button_pins[idx].value() != 0:
                trigger_held = False
                break
        else:
            trigger_held = False
            break

    if trigger_held:
        _mark_activity()
        if trigger_press_start[0] == 0:
            now = time.ticks_ms()
            trigger_press_start = [now] * max(len(trigger_indices), 1)
        elapsed = time.ticks_diff(time.ticks_ms(), trigger_press_start[0])
        if elapsed >= long_press_ms:
            _stop_all_macros()
            trigger_press_start = [0] * max(len(trigger_indices), 1)
            await config_mode()
            return
    else:
        trigger_press_start = [0] * max(len(trigger_indices), 1)

    # 2. 检测图层切换组合键
    if profile_switch_indices:
        prof_held = all(button_pins[idx].value() == 0 for idx in profile_switch_indices)
        if prof_held:
            _mark_activity()
            if not profile_combo_latched:
                profile_combo_latched = True
                _switch_next_profile()
            for idx in profile_switch_indices:
                prev_state[idx] = 0
            return
        elif profile_combo_latched:
            profile_combo_latched = False

    # 3. 逐键扫描与短/长按双功能处理
    for i, pin in enumerate(button_pins):
        if pin is None:
            continue
        if trigger_held and i in trigger_indices:
            prev_state[i] = pin.value()
            continue
        val = pin.value()
        if val != prev_state[i]:
            await asyncio.sleep_ms(debounce_ms)
            if pin.value() == val:
                prev_state[i] = val
                _mark_activity()
                macro = button_macros[i] if i < len(button_macros) else None
                hold_macro = button_hold_macros[i] if i < len(button_hold_macros) else None
                if val == 0:
                    if hold_macro is not None:
                        hold_fired[i] = False
                        if tap_hold_tasks[i]:
                            tap_hold_tasks[i].cancel()
                        tap_hold_tasks[i] = asyncio.create_task(_tap_hold_timer(i, hold_macro))
                    else:
                        _trigger_macro_press(i, macro, is_tap=False)
                else:
                    if hold_macro is not None:
                        if tap_hold_tasks[i]:
                            tap_hold_tasks[i].cancel()
                            tap_hold_tasks[i] = None
                        if hold_fired[i]:
                            hold_fired[i] = False
                            _trigger_macro_release(i, hold_macro)
                        else:
                            _trigger_macro_press(i, macro, is_tap=True)
                    else:
                        _trigger_macro_release(i, macro)


async def main():
    global power_saving
    print("BLE System Started: %s (profile=%s)" % (MY_HID_NAME, ACTIVE_PROFILE))
    asyncio.create_task(button_scanner())

    heartbeat_count = 0
    while True:
        if config_mode_trigger:
            await asyncio.sleep_ms(500)
            continue
        # 检查空闲降频省电
        if idle_sleep_min > 0 and not power_saving:
            has_running = any(active_tasks) or bool(transient_tasks)
            if not has_running:
                idle_ms = time.ticks_diff(time.ticks_ms(), last_activity_ms)
                if idle_ms >= idle_sleep_min * 60000:
                    power_saving = True
                    try:
                        freq(80000000)
                    except Exception:
                        pass
                    led_pin.value(0)
                    print("Entered idle power-save mode (80MHz)")
        if not led_busy:
            if power_saving:
                led_pin.value(0)
            elif ble_hid.is_connected():
                heartbeat_count += 1
                if heartbeat_count >= 10:
                    led_pin.value(0)
                    await asyncio.sleep_ms(50)
                    led_pin.value(1)
                    heartbeat_count = 0
                else:
                    led_pin.value(1)
            else:
                led_pin.value(not led_pin.value())
                heartbeat_count = 0
        gc.collect()
        await asyncio.sleep_ms(500)


try:
    asyncio.run(main())
except KeyboardInterrupt:
    pass
