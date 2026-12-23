# BLEKey-8Bit v3.0 — Isolated clean-heap Web config mode (never imports BLE)
# Author: NMB | License: MIT

from machine import Pin, freq
import machine
import os
import time
import asyncio
import gc
from settings import load_settings, is_valid_gpio

CONFIG_IDLE_TIMEOUT_MS = 10 * 60 * 1000


def _build_config_pins(cfg_dict):
    configs = cfg_dict.get("button_configs", [])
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
    # Drive GND reference pins low so /api/pins and exit trigger combos read accurately
    for g in cfg_dict.get("gnd_pins", [19, 21, 25]):
        if not is_valid_gpio(g):
            print("gnd pin %s forbidden/invalid, skipped" % g)
            continue
        try:
            Pin(g, Pin.OUT, 0)
        except Exception as e:
            print("gnd pin %s unusable (%s), skipped" % (g, e))
    return pins


def _valid_indices(raw, button_pins):
    if not isinstance(raw, list):
        return []
    return [i for i in raw if isinstance(i, int) and 0 <= i < len(button_pins) and button_pins[i] is not None]


async def _blink_led(led_pin, interval_ms):
    while True:
        led_pin.value(not led_pin.value())
        await asyncio.sleep_ms(interval_ms)


async def wait_for_exit_trigger(button_pins, trigger_indices, long_press_ms,
                                idle_timeout_ms=CONFIG_IDLE_TIMEOUT_MS, web_mod=None):
    if web_mod is None:
        import web_config as web_mod
    if not trigger_indices:
        while True:
            if idle_timeout_ms > 0 and web_mod.LAST_HTTP_MS:
                if time.ticks_diff(time.ticks_ms(), web_mod.LAST_HTTP_MS) >= idle_timeout_ms:
                    print("Config mode idle timeout, rebooting...")
                    return "timeout"
            await asyncio.sleep_ms(500)
    while any(0 <= idx < len(button_pins) and button_pins[idx] is not None and button_pins[idx].value() == 0
              for idx in trigger_indices):
        if idle_timeout_ms > 0 and web_mod.LAST_HTTP_MS:
            if time.ticks_diff(time.ticks_ms(), web_mod.LAST_HTTP_MS) >= idle_timeout_ms:
                print("Config mode idle timeout, rebooting...")
                return "timeout"
        await asyncio.sleep_ms(50)
    press_start = [0] * len(trigger_indices)
    while True:
        if idle_timeout_ms > 0 and web_mod.LAST_HTTP_MS:
            if time.ticks_diff(time.ticks_ms(), web_mod.LAST_HTTP_MS) >= idle_timeout_ms:
                print("Config mode idle timeout, rebooting...")
                return "timeout"
        for i, idx in enumerate(trigger_indices):
            if 0 <= idx < len(button_pins) and button_pins[idx] is not None:
                if button_pins[idx].value() == 0:
                    if press_start[i] == 0:
                        press_start[i] = time.ticks_ms()
                else:
                    press_start[i] = 0
        if all(t > 0 for t in press_start):
            elapsed = time.ticks_diff(time.ticks_ms(), min(press_start))
            if elapsed >= long_press_ms:
                return "trigger"
        await asyncio.sleep_ms(50)


async def config_main():
    freq(160000000)
    led_pin = Pin(2, Pin.OUT)
    led_pin.value(0)

    try:
        cfg = load_settings()
        button_pins = _build_config_pins(cfg)
    except Exception as e:
        print("Config pins init failed (%s), falling back to defaults" % e)
        import settings as _settings
        cfg = _settings._defaults_copy()
        button_pins = _build_config_pins(cfg)

    trigger_indices = _valid_indices(cfg.get("trigger_pins", [0, 1]), button_pins)
    long_press_ms = max(300, min(30000, int(cfg.get("long_press_ms", 3000) or 3000)))
    gc.collect()

    import wifi_manager
    print("Config mode: connecting to WiFi (with AP fallback)...")
    blink_task = asyncio.create_task(_blink_led(led_pin, 200))
    try:
        success, ip, wifi_mode = await wifi_manager.connect_wifi_async(timeout=10, fallback_ap=True)
    except Exception as e:
        print("WiFi connect error:", e)
        success, ip, wifi_mode = False, None, "OFF"
    finally:
        blink_task.cancel()
        led_pin.value(0)

    if not success:
        print("WiFi & AP failed, rebooting...")
        await asyncio.sleep_ms(300)
        try:
            os.sync()
        except Exception:
            pass
        machine.reset()
        return

    print("Network ready (%s). Config mode: http://%s" % (wifi_mode, ip))
    gc.collect()
    web_mod = None
    server_task = None
    err_blink = None
    try:
        import web_config as web_mod
        web_mod.BUTTON_PINS = button_pins
        web_mod.LAST_HTTP_MS = time.ticks_ms()
        server_task = web_mod.start_web_server()
        await asyncio.sleep_ms(1200)
        if web_mod.SERVER_OK:
            led_pin.value(1)
        else:
            print("Web server not listening - check web_host/web_port in settings.json")
            led_pin.value(0)
            err_blink = asyncio.create_task(_blink_led(led_pin, 80))
        reason = await wait_for_exit_trigger(button_pins, trigger_indices, long_press_ms, web_mod=web_mod)
        print("Exit (%s), rebooting to BLE mode..." % reason)
    except Exception as e:
        print("Config mode error:", e)
    finally:
        if web_mod is not None:
            web_mod.stop_web_server()
        if server_task:
            server_task.cancel()
        if err_blink:
            err_blink.cancel()
        try:
            wifi_manager.disconnect_wifi()
        except Exception:
            pass
        await asyncio.sleep_ms(300)
        try:
            os.sync()
        except Exception:
            pass
        machine.reset()


def run():
    try:
        asyncio.run(config_main())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    run()
