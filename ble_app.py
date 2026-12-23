# BLEKey-8Bit v3.0 — BLE normal-mode firmware (6KRO HID, profiles, tap/hold, jitter, power-save)
# Author: NMB | License: MIT

from machine import Pin, freq
import machine
import os
import time
import asyncio
import gc
try:
    import urandom as _rng
except ImportError:
    import random as _rng

from settings import (
    load_settings, load_custom_macro, load_profile, list_profiles,
    set_active_profile, USER_MACRO_PREFIX, DEFAULT_PROFILE,
    MAX_BLE_NAME_BYTES, is_valid_gpio, truncate_utf8
)
gc.collect()

CONFIG_MODE_FLAG = ".config_mode"

freq(160000000)
led_pin = Pin(2, Pin.OUT)

SETTINGS = load_settings()
_raw_name = str(SETTINGS.get("ble_name") or "ble_keyboard_mouse").strip()
MY_HID_NAME = truncate_utf8(_raw_name, MAX_BLE_NAME_BYTES) or "ble_keyboard_mouse"

# Initialize BLE before importing macros so NimBLE claims IDF C-heap first
from hid_device import (
    MyHID,
    _IRQ_CENTRAL_CONNECT, _IRQ_CENTRAL_DISCONNECT,
    _IRQ_GET_SECRET, _IRQ_SET_SECRET, _IRQ_ENCRYPTION_UPDATE
)
gc.collect()
ble_hid = MyHID(MY_HID_NAME)
gc.collect()

from macros import (
    KeyEvent, MouseEvent, MouseMoveEvent, WheelEvent, DelayEvent,
    get_macro_registry, parse_custom_macro
)
gc.collect()

MACRO_REGISTRY = get_macro_registry()

PROFILES = list_profiles()
ACTIVE_PROFILE = SETTINGS.get("active_profile", DEFAULT_PROFILE)
if ACTIVE_PROFILE not in PROFILES:
    ACTIVE_PROFILE = DEFAULT_PROFILE


def _resolve_macro(macro_name, custom_data, user_cache):
    if not macro_name or macro_name == "DISABLED":
        return None
    if macro_name == "CUSTOM":
        macro = parse_custom_macro(custom_data)
        if macro is None:
            print("custom macro invalid, disabled")
        return macro
    if isinstance(macro_name, str) and macro_name.startswith(USER_MACRO_PREFIX):
        preset_name = macro_name[len(USER_MACRO_PREFIX):]
        if preset_name not in user_cache:
            preset_data = load_custom_macro(preset_name)
            user_cache[preset_name] = parse_custom_macro(preset_data) if preset_data else None
        macro = user_cache[preset_name]
        if macro is None:
            print("user preset '%s' missing, disabled" % preset_name)
        return macro
    macro = MACRO_REGISTRY.get(macro_name)
    if macro is None:
        print("unknown macro '%s', disabled" % macro_name)
    return macro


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
        p = cfg.get("pin", 5)
        if not is_valid_gpio(p):
            print("button %d pin %s forbidden/invalid, disabled" % (i, p))
            pins.append(None)
            continue
        try:
            pins.append(Pin(p, Pin.IN, Pin.PULL_UP))
        except Exception as e:
            print("button %d pin %s unusable (%s), disabled" % (i, p, e))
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
        if not is_valid_gpio(g):
            print("gnd pin %s forbidden/invalid, skipped" % g)
            continue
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

# Config mode reboots via CONFIG_MODE_FLAG into config_app.py so WiFi/Web never share heap with BLE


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


auto_enabled = [False] * len(button_pins)
active_tasks = [None] * len(button_pins)
active_task_tokens = [0] * len(button_pins)
prev_state = [1] * len(button_pins)
raw_state = [1] * len(button_pins)
last_change_ms = [0] * len(button_pins)
tap_hold_tasks = [None] * len(button_pins)
tap_hold_tokens = [0] * len(button_pins)
hold_fired = [False] * len(button_pins)
button_held_key = [None] * len(button_pins)
button_held_mouse = [0] * len(button_pins)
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
        active_task_tokens[i] += 1
        tap_hold_tokens[i] += 1
        button_held_key[i] = None
        button_held_mouse[i] = 0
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


def _release_held(held):
    keys, mods, mouse = held
    if keys or mods:
        if keys:
            for k in list(keys):
                ble_hid.send_raw(mods, k, False)
                mods = 0
        if mods:
            ble_hid.send_raw(mods, 0, False)
        keys.clear()
        held[1] = 0
    if mouse:
        ble_hid.send_mouse(btn_mask=mouse, pressed=False)
        held[2] = 0


async def run_events_async(macro, idx, cancellable=False, held=None, token=None):
    jitter = getattr(macro, "jitter", 0)
    own_held = held is None
    if own_held:
        held = [set(), 0, 0]
    try:
        for event in macro.events:
            if cancellable and macro.cancel == 1:
                if not auto_enabled[idx] or (token is not None and active_task_tokens[idx] != token):
                    break
            if isinstance(event, KeyEvent):
                if event.action == "press":
                    new_mod = (event.modifier & 0xFF) & ~held[1]
                    kc = event.keycode & 0xFF
                    new_key = kc if (kc and kc not in held[0]) else 0
                    if new_mod:
                        held[1] |= new_mod
                    if new_key:
                        held[0].add(new_key)
                    if new_mod or new_key:
                        ble_hid.send_raw(new_mod, new_key, True)
                else:
                    if event.modifier == 0 and event.keycode == 0:
                        rel_mod = held[1]
                        rel_keys = list(held[0])
                        held[0].clear()
                        held[1] = 0
                        if rel_keys:
                            for k in rel_keys:
                                ble_hid.send_raw(rel_mod, k, False)
                                rel_mod = 0
                        if rel_mod:
                            ble_hid.send_raw(rel_mod, 0, False)
                    else:
                        rel_mod = (event.modifier & 0xFF) & held[1]
                        kc = event.keycode & 0xFF
                        rel_key = kc if (kc and kc in held[0]) else 0
                        if rel_mod:
                            held[1] &= ~rel_mod
                        if rel_key:
                            held[0].discard(rel_key)
                        if rel_mod or rel_key:
                            ble_hid.send_raw(rel_mod, rel_key, False)
                await asyncio.sleep_ms(_jittered(max(event.delay, 10), jitter))
            elif isinstance(event, MouseEvent):
                btn_val = 1 if event.button == "left" else 2 if event.button == "right" else 4
                if event.action == "press":
                    new_b = btn_val & ~held[2]
                    if new_b:
                        held[2] |= new_b
                        ble_hid.send_mouse(btn_mask=new_b, pressed=True)
                else:
                    rel_b = btn_val & held[2]
                    if rel_b:
                        held[2] &= ~rel_b
                        ble_hid.send_mouse(btn_mask=rel_b, pressed=False)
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
    finally:
        if own_held:
            _release_held(held)


async def auto_loop_task(idx, macro, token):
    jitter = getattr(macro, "jitter", 0)
    held = [set(), 0, 0]
    try:
        while auto_enabled[idx] and active_task_tokens[idx] == token:
            await run_events_async(macro, idx, cancellable=True, held=held, token=token)
            if macro.auto_interval > 0:
                await asyncio.sleep_ms(_jittered(macro.auto_interval, jitter))
            else:
                break
    finally:
        _release_held(held)
        if active_task_tokens[idx] == token:
            active_tasks[idx] = None


async def _tap_single_key(macro):
    if macro.key is not None:
        ble_hid.send_raw(macro.modifiers, macro.key, True)
        try:
            await asyncio.sleep_ms(30)
        finally:
            ble_hid.send_raw(macro.modifiers, macro.key, False)
    elif macro.button:
        btn_val = 1 if macro.button == "left" else 2 if macro.button == "right" else 4
        ble_hid.send_mouse(btn_mask=btn_val, pressed=True)
        try:
            await asyncio.sleep_ms(40)
        finally:
            ble_hid.send_mouse(btn_mask=btn_val, pressed=False)


def _trigger_macro_press(i, macro, is_tap=False):
    if macro is None:
        return
    if macro.long_press == 1:
        auto_enabled[i] = True
        active_task_tokens[i] += 1
        token = active_task_tokens[i]
        if active_tasks[i]:
            active_tasks[i].cancel()
        active_tasks[i] = asyncio.create_task(auto_loop_task(i, macro, token))
    elif macro.auto_interval > 0:
        auto_enabled[i] = not auto_enabled[i]
        active_task_tokens[i] += 1
        token = active_task_tokens[i]
        if auto_enabled[i]:
            if active_tasks[i]:
                active_tasks[i].cancel()
            active_tasks[i] = asyncio.create_task(auto_loop_task(i, macro, token))
        else:
            if active_tasks[i]:
                active_tasks[i].cancel()
                active_tasks[i] = None
    elif macro.key is not None or macro.button:
        if is_tap:
            _spawn_transient(_tap_single_key(macro))
        elif macro.key is not None:
            if button_held_key[i] is None:
                button_held_key[i] = (macro.modifiers, macro.key)
                ble_hid.send_raw(macro.modifiers, macro.key, True)
        else:
            btn_val = 1 if macro.button == "left" else 2 if macro.button == "right" else 4
            if not (button_held_mouse[i] & btn_val):
                button_held_mouse[i] |= btn_val
                ble_hid.send_mouse(btn_mask=btn_val, pressed=True)
    else:
        _spawn_transient(run_events_async(macro, i, cancellable=False))


def _trigger_macro_release(i, macro):
    if macro is None:
        return
    if macro.long_press == 1:
        auto_enabled[i] = False
        if macro.cancel == 1 and active_tasks[i]:
            active_task_tokens[i] += 1
            active_tasks[i].cancel()
            active_tasks[i] = None
    elif macro.key is not None:
        held_k = button_held_key[i]
        if held_k is not None:
            button_held_key[i] = None
            ble_hid.send_raw(held_k[0], held_k[1], False)
    elif macro.button:
        btn_val = 1 if macro.button == "left" else 2 if macro.button == "right" else 4
        if button_held_mouse[i] & btn_val:
            button_held_mouse[i] &= ~btn_val
            ble_hid.send_mouse(btn_mask=btn_val, pressed=False)


async def _tap_hold_timer(i, hold_macro, token):
    try:
        await asyncio.sleep_ms(tap_hold_ms)
        if tap_hold_tokens[i] == token and button_pins[i] is not None and button_pins[i].value() == 0:
            hold_fired[i] = True
            _trigger_macro_press(i, hold_macro, is_tap=False)
    except asyncio.CancelledError:
        pass
    finally:
        if tap_hold_tokens[i] == token:
            tap_hold_tasks[i] = None


async def config_mode():
    global config_mode_trigger
    print("Entering config mode (rebooting into clean heap)...")
    _mark_activity()
    config_mode_trigger = True
    ble_hid.release_all()
    ble_hid.flush_secrets()
    try:
        with open(CONFIG_MODE_FLAG, "w") as f:
            f.write("1")
            f.flush()
        try:
            os.sync()
        except Exception:
            pass
    except Exception as e:
        print("Failed to write config mode flag:", e)
        config_mode_trigger = False
        return
    try:
        ble_hid._ble.active(False)
        ble_hid.conn_handle = None
        print("BLE disabled for config mode")
    except Exception as e:
        print("BLE disable failed:", e)
    led_pin.value(0)
    await asyncio.sleep_ms(150)
    machine.reset()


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

    now = time.ticks_ms()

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
                raw_state[idx] = 0
                last_change_ms[idx] = now
            return
        elif profile_combo_latched:
            profile_combo_latched = False

    # 3. 逐键非阻塞去抖扫描与短/长按双功能处理
    for i, pin in enumerate(button_pins):
        if pin is None:
            continue
        if trigger_held and i in trigger_indices:
            v = pin.value()
            prev_state[i] = v
            raw_state[i] = v
            last_change_ms[i] = now
            continue
        val = pin.value()
        if val != raw_state[i]:
            raw_state[i] = val
            last_change_ms[i] = now
            if power_saving:
                _mark_activity()
            continue
        if val != prev_state[i]:
            if time.ticks_diff(now, last_change_ms[i]) < debounce_ms:
                continue
            prev_state[i] = val
            _mark_activity()
            macro = button_macros[i] if i < len(button_macros) else None
            hold_macro = button_hold_macros[i] if i < len(button_hold_macros) else None
            if val == 0:
                if hold_macro is not None:
                    hold_fired[i] = False
                    tap_hold_tokens[i] += 1
                    token = tap_hold_tokens[i]
                    if tap_hold_tasks[i]:
                        tap_hold_tasks[i].cancel()
                    tap_hold_tasks[i] = asyncio.create_task(_tap_hold_timer(i, hold_macro, token))
                else:
                    _trigger_macro_press(i, macro, is_tap=False)
            else:
                if hold_macro is not None:
                    tap_hold_tokens[i] += 1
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
        ble_hid.flush_secrets()
        gc.collect()
        await asyncio.sleep_ms(500)


def run():
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    run()
