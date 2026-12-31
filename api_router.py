# BLEKey-8Bit v3.1 — Protocol-agnostic REST API router (shared by HTTP and Web Serial)
# Author: NMB | License: MIT

import ujson
import gc
from macros import get_macro_names, get_macro_registry, custom_macro_to_dict
from settings import (
    load_settings, save_settings, save_button_config, clear_ble_bonding,
    list_custom_macros, load_custom_macro, save_custom_macro, delete_custom_macro,
    list_profiles, load_profile, save_profile, delete_profile, set_active_profile,
    USER_MACRO_PREFIX, DEFAULT_PROFILE
)


def url_decode(s):
    """MicroPython-safe %XX UTF-8 URL path decoder."""
    if not s or "%" not in s:
        return s
    out = bytearray()
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "%" and i + 2 < n:
            hex_part = s[i + 1:i + 3]
            try:
                out.append(int(hex_part, 16))
                i += 3
                continue
            except ValueError:
                pass
        out.extend(ch.encode("utf-8"))
        i += 1
    return out.decode("utf-8", "ignore")


def _split_path_query(raw_path):
    q = raw_path.find("?")
    if q >= 0:
        return raw_path[:q], raw_path[q + 1:]
    return raw_path, ""


def _has_query_flag(query, key, val):
    if not query:
        return False
    target = key + "=" + val
    for part in query.split("&"):
        if part == target:
            return True
    return False


def _merge_cb_result(resp, result):
    if isinstance(result, dict):
        resp.update(result)
    return resp


def _call_cb(ctx, name, *args):
    if not ctx:
        return None
    fn = ctx.get(name)
    if fn is None:
        return None
    return fn(*args)


def _handle_ping(method, ctx):
    if method != "GET":
        return 405, "Method not allowed", False
    live = bool(_call_cb(ctx, "is_live_mode"))
    ble_conn = _call_cb(ctx, "get_ble_connected")
    return 200, {
        "status": "ok",
        "live_mode": live,
        "ble_connected": None if ble_conn is None else bool(ble_conn),
    }, True


def _handle_settings(method, body_text, ctx):
    if method == "GET":
        settings = load_settings()
        macro_names = get_macro_names()
        custom_macros = list_custom_macros()
        profiles = list_profiles()
        net = _call_cb(ctx, "get_net_info")
        if net is None:
            ip, wifi_mode = "0.0.0.0", "OFF"
        else:
            ip, wifi_mode = net
        live = bool(_call_cb(ctx, "is_live_mode"))
        ble_conn = _call_cb(ctx, "get_ble_connected")
        resp = {
            "settings": settings,
            "macros": macro_names,
            "custom_macros": custom_macros,
            "profiles": profiles,
            "active_profile": settings.get("active_profile", DEFAULT_PROFILE),
            "ip": ip,
            "wifi_mode": wifi_mode,
            "live_mode": live,
        }
        if ble_conn is not None:
            resp["ble_connected"] = bool(ble_conn)
        return 200, resp, True
    if method == "POST":
        try:
            data = ujson.loads(body_text)
        except Exception as e:
            return 400, "Invalid JSON: " + str(e), False
        try:
            save_settings(data)
        except MemoryError:
            gc.collect()
            return 503, "Out of memory, please retry", False
        except Exception as e:
            return 400, "Save failed: " + str(e), False
        resp = {"status": "ok"}
        _merge_cb_result(resp, _call_cb(ctx, "on_config_changed", "settings", data))
        return 200, resp, True
    return 405, "Method not allowed", False


def _handle_pins(method, query, ctx):
    if method != "GET":
        return 405, "Method not allowed", False
    if _has_query_flag(query, "mute", "1"):
        _call_cb(ctx, "on_pin_test_mute", 1500)
    pins = _call_cb(ctx, "get_button_pins")
    if pins is None:
        pins = []
    pressed = []
    for p in pins:
        if p is None:
            pressed.append(0)
        else:
            try:
                pressed.append(1 if p.value() == 0 else 0)
            except Exception:
                pressed.append(0)
    resp = {"pressed": pressed}
    ble_conn = _call_cb(ctx, "get_ble_connected")
    if ble_conn is not None:
        resp["ble_connected"] = bool(ble_conn)
    return 200, resp, True


def _handle_test_mute(method, body_text, ctx):
    if method != "POST":
        return 405, "Method not allowed", False
    ms = 0
    if body_text:
        try:
            data = ujson.loads(body_text)
        except Exception as e:
            return 400, "Invalid JSON: " + str(e), False
        if not isinstance(data, dict):
            return 400, "Payload must be an object", False
        try:
            ms = int(data.get("ms", 0) or 0)
        except (ValueError, TypeError):
            return 400, "Invalid ms value", False
    if ms < 0:
        ms = 0
    elif ms > 5000:
        ms = 5000
    _call_cb(ctx, "on_pin_test_mute", ms)
    return 200, {"status": "ok"}, True


def _handle_profiles(method):
    if method != "GET":
        return 405, "Method not allowed", False
    s = load_settings()
    return 200, {
        "profiles": list_profiles(),
        "active": s.get("active_profile", DEFAULT_PROFILE),
    }, True


def _handle_profile_item(method, name, body_text, ctx):
    if method == "GET":
        cfgs = load_profile(name)
        if cfgs is None:
            return 404, "Profile not found", False
        return 200, {"name": name, "button_configs": cfgs}, True
    if method == "POST":
        try:
            data = ujson.loads(body_text)
        except Exception as e:
            return 400, "Invalid JSON: " + str(e), False
        cfgs = data.get("button_configs") if isinstance(data, dict) else data
        try:
            save_profile(name, cfgs)
        except MemoryError:
            gc.collect()
            return 503, "Out of memory, please retry", False
        except Exception as e:
            return 400, "Save profile failed: " + str(e), False
        resp = {"status": "ok", "name": name}
        _merge_cb_result(resp, _call_cb(ctx, "on_config_changed", "profile", name))
        return 200, resp, True
    if method == "DELETE":
        try:
            delete_profile(name)
        except Exception as e:
            return 400, str(e), False
        resp = {"status": "ok"}
        _merge_cb_result(resp, _call_cb(ctx, "on_config_changed", "profile", name))
        return 200, resp, True
    return 405, "Method not allowed", False


def _handle_profile_active(method, body_text, ctx):
    if method != "POST":
        return 405, "Method not allowed", False
    try:
        data = ujson.loads(body_text)
        name = data.get("name", DEFAULT_PROFILE)
        set_active_profile(name)
    except Exception as e:
        return 400, str(e), False
    resp = {"status": "ok", "active": name}
    _merge_cb_result(resp, _call_cb(ctx, "on_config_changed", "profile_active", name))
    return 200, resp, True


def _handle_ble_clear(method, ctx):
    if method != "POST":
        return 405, "Method not allowed", False
    cleared = clear_ble_bonding()
    resp = {"status": "ok", "cleared": cleared}
    _merge_cb_result(resp, _call_cb(ctx, "on_clear_bond"))
    return 200, resp, True


def _handle_button(method, idx_str, body_text, ctx):
    if method != "POST":
        return 405, "Method not allowed", False
    try:
        idx = int(idx_str)
    except ValueError:
        return 400, "Invalid button index", False
    try:
        data = ujson.loads(body_text)
    except Exception as e:
        return 400, "Invalid JSON: " + str(e), False
    if not isinstance(data, dict):
        return 400, "Payload must be an object", False
    macro_name = data.get("macro", "CUSTOM")
    custom_events = data.get("custom_events")
    profile = data.get("profile")
    hold_macro = data.get("hold_macro")
    try:
        save_button_config(idx, macro_name, custom_events, profile=profile, hold_macro=hold_macro)
    except MemoryError:
        gc.collect()
        return 503, "Out of memory, please retry", False
    except Exception as e:
        return 400, "Save button failed: " + str(e), False
    resp = {"status": "ok"}
    _merge_cb_result(resp, _call_cb(ctx, "on_config_changed", "button", idx))
    return 200, resp, True


def _handle_custom_macros(method):
    if method != "GET":
        return 405, "Method not allowed", False
    usage_map = {}
    for prof in list_profiles():
        cfgs = load_profile(prof)
        if not cfgs:
            continue
        for idx, cfg in enumerate(cfgs):
            m = cfg.get("macro", "")
            if isinstance(m, str) and m.startswith(USER_MACRO_PREFIX):
                pn = m[len(USER_MACRO_PREFIX):]
                usage_map.setdefault(pn, []).append({
                    "profile": prof, "button": idx + 1, "slot": "tap"
                })
            hm = cfg.get("hold_macro", "")
            if isinstance(hm, str) and hm.startswith(USER_MACRO_PREFIX):
                pn = hm[len(USER_MACRO_PREFIX):]
                usage_map.setdefault(pn, []).append({
                    "profile": prof, "button": idx + 1, "slot": "hold"
                })
        del cfgs
    gc.collect()
    names = list_custom_macros()
    presets = []
    for name in names:
        d = load_custom_macro(name)
        if d is not None:
            presets.append({
                "name": name,
                "count": len(d.get("custom_events", [])),
                "auto_interval": d.get("auto_interval", 0),
                "long_press": d.get("long_press", 0),
                "cancel": d.get("cancel", 1),
                "jitter_ms": d.get("jitter_ms", 0),
                "used_by": usage_map.get(name, []),
            })
        del d
    gc.collect()
    return 200, {"presets": presets}, True


def _handle_custom_macro_item(method, name, body_text, ctx):
    if method == "GET":
        data = load_custom_macro(name)
        if data is None:
            return 404, "Preset not found", False
        return 200, data, True
    if method == "POST":
        try:
            data = ujson.loads(body_text)
        except Exception as e:
            return 400, "Invalid JSON: " + str(e), False
        if not isinstance(data, dict):
            return 400, "Payload must be an object", False
        try:
            save_custom_macro(name, data)
            bind_btn = data.get("bind_button")
            if bind_btn is not None:
                save_button_config(
                    int(bind_btn), USER_MACRO_PREFIX + name, None,
                    profile=data.get("bind_profile")
                )
        except MemoryError:
            gc.collect()
            return 503, "Out of memory, please retry", False
        except Exception as e:
            return 400, "Save preset failed: " + str(e), False
        resp = {"status": "ok", "name": name}
        _merge_cb_result(resp, _call_cb(ctx, "on_config_changed", "custom_macro", name))
        return 200, resp, True
    if method == "DELETE":
        try:
            affected = delete_custom_macro(name)
        except Exception as e:
            return 404, str(e), False
        resp = {"status": "ok", "affected": affected}
        _merge_cb_result(resp, _call_cb(ctx, "on_config_changed", "custom_macro", name))
        return 200, resp, True
    return 405, "Method not allowed", False


def _handle_macros():
    return 200, {"macros": get_macro_names(), "custom_macros": list_custom_macros()}, True


def _handle_macro_item(name):
    if name.startswith(USER_MACRO_PREFIX):
        data = load_custom_macro(name[len(USER_MACRO_PREFIX):])
        if data is not None:
            return 200, data, True
        return 404, "Preset not found", False
    registry = get_macro_registry()
    if name in registry:
        return 200, custom_macro_to_dict(registry[name]), True
    return 404, "Macro not found", False


def dispatch(method, raw_path, body_text="", ctx=None):
    """Dispatch an API request and return (status_code, payload, is_json)."""
    path, query = _split_path_query(raw_path or "")
    if path == "/api/ping":
        return _handle_ping(method, ctx)
    if path == "/api/settings":
        return _handle_settings(method, body_text, ctx)
    if path == "/api/pins":
        return _handle_pins(method, query, ctx)
    if path == "/api/test_mute":
        return _handle_test_mute(method, body_text, ctx)
    if path == "/api/profiles":
        return _handle_profiles(method)
    if path == "/api/profile_active":
        return _handle_profile_active(method, body_text, ctx)
    if path.startswith("/api/profile/"):
        return _handle_profile_item(method, url_decode(path[len("/api/profile/"):]), body_text, ctx)
    if path == "/api/ble/clear_bond":
        return _handle_ble_clear(method, ctx)
    if path.startswith("/api/button/"):
        return _handle_button(method, path[len("/api/button/"):], body_text, ctx)
    if path == "/api/custom_macros":
        return _handle_custom_macros(method)
    if path.startswith("/api/custom_macro/"):
        return _handle_custom_macro_item(method, url_decode(path[len("/api/custom_macro/"):]), body_text, ctx)
    if path == "/api/macros":
        return _handle_macros()
    if path.startswith("/api/macro/") and method == "GET":
        return _handle_macro_item(url_decode(path[len("/api/macro/"):]))
    if path == "/api/reboot" and method == "POST":
        _call_cb(ctx, "on_reboot")
        return 200, {"status": "rebooting"}, True
    return 404, "Not Found", False
