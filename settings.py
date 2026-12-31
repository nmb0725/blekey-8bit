# BLEKey-8Bit v3.1 — Atomic settings, reusable preset library, and multi-profile storage
# Author: NMB | License: MIT

import ujson
import os
import gc

SETTINGS_FILE = "settings.json"
USER_MACROS_DIR = "user_macros"
PROFILES_DIR = "profiles"
USER_MACRO_PREFIX = "USER:"
DEFAULT_PROFILE = "Default"
MAX_PRESET_NAME_LEN = 24
FORBIDDEN_PINS = (6, 7, 8, 9, 10, 11)
MAX_BLE_NAME_BYTES = 18


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def is_valid_gpio(pin):
    return _is_int(pin) and 0 <= pin <= 39 and pin not in FORBIDDEN_PINS


def truncate_utf8(text, max_bytes=MAX_BLE_NAME_BYTES):
    s = str(text)
    out = []
    used = 0
    for ch in s:
        b_len = len(ch.encode("utf-8"))
        if used + b_len > max_bytes:
            break
        out.append(ch)
        used += b_len
    return "".join(out)

DEFAULT_SETTINGS = {
    "button_configs": [
        {"pin": 5,  "macro": "F12_AUTO",     "hold_macro": "DISABLED", "custom_events": None},
        {"pin": 18, "macro": "F11_AUTO",     "hold_macro": "DISABLED", "custom_events": None},
        {"pin": 26, "macro": "T_AUTO",       "hold_macro": "DISABLED", "custom_events": None},
        {"pin": 27, "macro": "R_AUTO",       "hold_macro": "DISABLED", "custom_events": None},
        {"pin": 12, "macro": "W_SWITCH",     "hold_macro": "DISABLED", "custom_events": None},
        {"pin": 13, "macro": "LONG_SHIFT_T", "hold_macro": "DISABLED", "custom_events": None},
        {"pin": 23, "macro": "UP",           "hold_macro": "DISABLED", "custom_events": None},
        {"pin": 22, "macro": "LEFT",         "hold_macro": "DISABLED", "custom_events": None},
        {"pin": 32, "macro": "RIGHT",        "hold_macro": "DISABLED", "custom_events": None},
        {"pin": 33, "macro": "DOWN",         "hold_macro": "DISABLED", "custom_events": None}
    ],
    "gnd_pins": [19, 21, 25],
    "trigger_pins": [0, 1],
    "profile_switch_pins": [],
    "active_profile": DEFAULT_PROFILE,
    "long_press_ms": 3000,
    "debounce_ms": 15,
    "tap_hold_ms": 400,
    "idle_sleep_min": 0,
    "ble_name": "ble_keyboard_mouse",
    "web_host": "0.0.0.0",
    "web_port": 80,
    "wifi_ssid": "",
    "wifi_password": "",
    "ap_ssid": "BLEKey-Setup",
    "ap_password": ""
}


def _defaults_copy():
    return ujson.loads(ujson.dumps(DEFAULT_SETTINGS))


def _sync():
    try:
        os.sync()
    except Exception:
        pass


def _atomic_write_file(filepath, data):
    tmp = filepath + ".tmp"
    with open(tmp, "w") as f:
        ujson.dump(data, f)
        f.flush()
        _sync()
    # MicroPython LittleFS supports single-step atomic overwrite via os.rename
    try:
        os.rename(tmp, filepath)
        _sync()
        return
    except OSError:
        pass
    # Fallback for filesystems where os.rename fails when destination exists (e.g. Windows/FAT)
    bak = filepath + ".bak"
    try:
        os.remove(bak)
    except OSError:
        pass
    moved_orig = False
    try:
        os.rename(filepath, bak)
        moved_orig = True
    except OSError:
        pass
    try:
        os.rename(tmp, filepath)
        _sync()
    except Exception:
        if moved_orig:
            try:
                os.rename(bak, filepath)
                _sync()
            except Exception:
                pass
        raise
    if moved_orig:
        try:
            os.remove(bak)
            _sync()
        except OSError:
            pass


def _atomic_write(data):
    _atomic_write_file(SETTINGS_FILE, data)


def _fill_defaults(data):
    for key in DEFAULT_SETTINGS:
        if key not in data:
            data[key] = ujson.loads(ujson.dumps(DEFAULT_SETTINGS[key]))
    return data


def _normalize_button_configs(configs):
    for cfg in configs:
        if isinstance(cfg, dict):
            hm = cfg.get("hold_macro")
            if not hm or hm == "CUSTOM":
                cfg["hold_macro"] = "DISABLED"
            if "custom_events" not in cfg:
                cfg["custom_events"] = None
    return configs


def _load_json_with_recovery(filepath, validator):
    """返回 (data, status)，status 为 ok / recovered / missing / corrupt / error。"""
    corrupt_main = False
    try:
        with open(filepath, "r") as f:
            data = ujson.load(f)
        if validator(data):
            return data, "ok"
        corrupt_main = True
        print("%s invalid structure" % filepath)
    except OSError:
        pass
    except ValueError as e:
        corrupt_main = True
        print("%s corrupt: %s" % (filepath, e))
    except Exception as e:
        print("%s read failed: %s" % (filepath, e))
        return None, "error"
    for cand_path in (filepath + ".tmp", filepath + ".bak"):
        try:
            with open(cand_path, "r") as f:
                cand = ujson.load(f)
            if validator(cand):
                try:
                    _atomic_write_file(filepath, cand)
                except Exception as e:
                    print("recover write %s failed: %s" % (filepath, e))
                print("Recovered %s from %s" % (filepath, cand_path))
                return cand, "recovered"
        except (OSError, ValueError):
            pass
        except Exception as e:
            print("recover read %s failed: %s" % (cand_path, e))
    if corrupt_main:
        bak = filepath + ".bak"
        try:
            os.remove(bak)
        except OSError:
            pass
        try:
            os.rename(filepath, bak)
            _sync()
            print("Corrupt %s backed up to %s" % (filepath, bak))
        except Exception:
            pass
        return None, "corrupt"
    return None, "missing"


def _is_settings_dict(d):
    return isinstance(d, dict) and isinstance(d.get("button_configs"), list) and len(d["button_configs"]) > 0


def load_settings():
    data, status = _load_json_with_recovery(SETTINGS_FILE, _is_settings_dict)
    if status == "error":
        print("settings.json read failed, using defaults this boot")
        return _defaults_copy()
    if data is not None:
        _fill_defaults(data)
        _normalize_button_configs(data["button_configs"])
        return data
    if status == "missing":
        print("settings.json not found, creating defaults")
    defaults = _defaults_copy()
    try:
        _atomic_write(defaults)
        print("Created settings.json with default values")
    except Exception as e:
        print("settings write:", e)
    return defaults


def _validate_button_configs(configs, gnd_pins):
    if not isinstance(configs, list) or not configs:
        raise ValueError("invalid button_configs")
    gnd_set = set(gnd_pins) if isinstance(gnd_pins, list) else set()
    seen = set()
    for i, cfg in enumerate(configs):
        if not isinstance(cfg, dict):
            raise ValueError("invalid button_configs item at index %d" % i)
        pin = cfg.get("pin")
        if not _is_int(pin):
            raise ValueError("button %d pin must be an integer" % i)
        if pin in FORBIDDEN_PINS:
            raise ValueError("GPIO %d is reserved for internal flash (6-11)" % pin)
        if not (0 <= pin <= 39):
            raise ValueError("GPIO %d out of range (0-39)" % pin)
        if pin in gnd_set:
            raise ValueError("GPIO %d conflicts with gnd_pins" % pin)
        if pin in seen:
            raise ValueError("duplicate GPIO %d" % pin)
        seen.add(pin)
        if cfg.get("hold_macro") == "CUSTOM":
            raise ValueError("hold_macro cannot be CUSTOM")


def _validate_index_list(val, num_btns, name, allow_empty=True):
    if not isinstance(val, list):
        raise ValueError("%s must be a list" % name)
    if not allow_empty and not val:
        raise ValueError("%s cannot be empty" % name)
    for idx in val:
        if not _is_int(idx) or idx < 0 or idx >= num_btns:
            raise ValueError("%s index out of range: %s" % (name, idx))


def _load_existing_settings():
    current = _defaults_copy()
    old_configs = None
    try:
        old, status = _load_json_with_recovery(SETTINGS_FILE, _is_settings_dict)
        if old is not None:
            current = _fill_defaults(old)
            _normalize_button_configs(current["button_configs"])
            old_configs = current.get("button_configs", [])
    except Exception:
        gc.collect()
    return current, old_configs


def _preserve_custom_events(new_configs, old_configs):
    if not old_configs:
        return
    for i, cfg in enumerate(new_configs):
        if i < len(old_configs):
            if cfg.get("macro") == "CUSTOM" and cfg.get("custom_events") is None:
                if old_configs[i].get("custom_events") is not None:
                    cfg["custom_events"] = old_configs[i]["custom_events"]


def save_settings(data):
    if not isinstance(data, dict):
        raise ValueError("settings payload must be an object")
    current, old_configs = _load_existing_settings()
    if "gnd_pins" in data:
        gnds = data["gnd_pins"]
        if not isinstance(gnds, list):
            raise ValueError("gnd_pins must be a list")
        for g in gnds:
            if not is_valid_gpio(g):
                raise ValueError("invalid gnd pin: %s" % g)
        effective_gnd = gnds
    else:
        effective_gnd = current.get("gnd_pins", [19, 21, 25])
    if "button_configs" in data:
        _validate_button_configs(data["button_configs"], effective_gnd)
    elif "gnd_pins" in data:
        _validate_button_configs(current.get("button_configs", []), effective_gnd)
    num_btns = len(data["button_configs"]) if "button_configs" in data else len(current.get("button_configs", []))
    cleaned_ble_name = None
    if "ble_name" in data:
        raw_name = data["ble_name"]
        if not isinstance(raw_name, str):
            raise ValueError("ble_name must be a string")
        cleaned_ble_name = raw_name.strip()
        byte_len = len(cleaned_ble_name.encode("utf-8"))
        if byte_len < 1 or byte_len > MAX_BLE_NAME_BYTES:
            raise ValueError("ble_name must be 1-%d UTF-8 bytes" % MAX_BLE_NAME_BYTES)
    if "trigger_pins" in data:
        _validate_index_list(data["trigger_pins"], num_btns, "trigger_pins", allow_empty=False)
    elif "button_configs" in data:
        _validate_index_list(current.get("trigger_pins", []), num_btns, "trigger_pins", allow_empty=False)
    if "profile_switch_pins" in data:
        _validate_index_list(data["profile_switch_pins"], num_btns, "profile_switch_pins", allow_empty=True)
    for key, lo, hi in (
        ("long_press_ms", 300, 30000),
        ("debounce_ms", 5, 50),
        ("tap_hold_ms", 150, 3000),
        ("idle_sleep_min", 0, 1440),
        ("web_port", 1, 65535),
    ):
        if key in data:
            v = data[key]
            if not _is_int(v) or v < lo or v > hi:
                raise ValueError("%s must be an integer between %d and %d" % (key, lo, hi))
    if "ap_password" in data:
        pw = data["ap_password"]
        if not isinstance(pw, str) or (len(pw) != 0 and not (8 <= len(pw) <= 63)):
            raise ValueError("ap_password must be empty or 8-63 characters")
    current.update(data)
    if cleaned_ble_name is not None:
        current["ble_name"] = cleaned_ble_name
    if "button_configs" in data:
        _normalize_button_configs(current["button_configs"])
        _preserve_custom_events(current["button_configs"], old_configs)
    try:
        _atomic_write(current)
    except MemoryError:
        gc.collect()
        _atomic_write(current)


def _prepare_button(index, macro_name, custom_events, profile, hold_macro):
    if not isinstance(macro_name, str) or not macro_name:
        raise ValueError("invalid macro name")
    if not _is_int(index):
        raise ValueError("button index must be an integer")
    if hold_macro == "CUSTOM":
        raise ValueError("hold_macro cannot be CUSTOM")
    prof = profile or DEFAULT_PROFILE
    if prof == DEFAULT_PROFILE:
        payload, _ = _load_existing_settings()
        configs = payload.get("button_configs", [])
    else:
        configs = load_profile(prof)
        if configs is None:
            raise ValueError("profile not found")
        payload = configs
    if index < 0 or index >= len(configs):
        raise ValueError("button index out of range")
    cfg = configs[index]
    cfg["macro"] = macro_name
    if hold_macro is not None:
        cfg["hold_macro"] = hold_macro or "DISABLED"
    if macro_name != "CUSTOM":
        cfg["custom_events"] = None
    elif custom_events is not None:
        if not isinstance(custom_events, dict):
            raise ValueError("custom_events must be an object")
        cfg["custom_events"] = custom_events
    return prof, payload


def _write_button(prof, payload):
    if prof != DEFAULT_PROFILE:
        save_profile(prof, payload)
        return
    try:
        _atomic_write(payload)
    except MemoryError:
        gc.collect()
        _atomic_write(payload)


def save_button_config(index, macro_name, custom_events=None, profile=None, hold_macro=None):
    """仅更新单个按键的宏配置，支持指定 Profile 图层。"""
    _write_button(*_prepare_button(index, macro_name, custom_events, profile, hold_macro))


def clear_ble_bonding():
    """清除蓝牙配对密钥文件，便于重新配对新主机。"""
    try:
        os.remove("ble_hid_key.py")
        _sync()
        return True
    except OSError:
        return False


# ==================== 名称校验与目录工具 ====================

def is_valid_preset_name(name):
    if not isinstance(name, str) or not (1 <= len(name) <= MAX_PRESET_NAME_LEN):
        return False
    for ch in name:
        c = ord(ch)
        ok = (48 <= c <= 57) or (65 <= c <= 90) or (97 <= c <= 122) or ch in ("_", "-")
        if not ok:
            return False
    return True


def _ensure_dir(dirname):
    try:
        os.mkdir(dirname)
    except OSError:
        pass


# ==================== 独立自定义方案库 (user_macros/<name>.json) ====================

def _preset_path(name):
    if not is_valid_preset_name(name):
        raise ValueError("invalid preset name (use 1-24 letters, digits, _ or -)")
    return USER_MACROS_DIR + "/" + name + ".json"


def list_custom_macros():
    names = []
    try:
        for fn in os.listdir(USER_MACROS_DIR):
            if fn.endswith(".json"):
                n = fn[:-5]
                if is_valid_preset_name(n):
                    names.append(n)
    except OSError:
        return []
    names.sort()
    return names


def load_custom_macro(name):
    try:
        path = _preset_path(name)
    except ValueError:
        return None
    data, status = _load_json_with_recovery(
        path,
        lambda d: isinstance(d, dict) and isinstance(d.get("custom_events"), list)
    )
    return data if data is not None else None


def save_custom_macro(name, data):
    _write_preset(_preset_path(name), data)


def _write_preset(path, data):
    if not isinstance(data, dict) or not isinstance(data.get("custom_events"), list):
        raise ValueError("invalid custom macro payload")
    payload = {
        "custom_events": data.get("custom_events", []),
        "auto_interval": int(data.get("auto_interval", 0) or 0),
        "long_press": 1 if data.get("long_press") else 0,
        "cancel": 1 if data.get("cancel", 1) else 0,
        "jitter_ms": max(0, min(500, int(data.get("jitter_ms", 0) or 0))),
    }
    _ensure_dir(USER_MACROS_DIR)
    try:
        _atomic_write_file(path, payload)
    except MemoryError:
        gc.collect()
        _atomic_write_file(path, payload)


def save_bound_macro(name, data):
    path = _preset_path(name)
    index = data["bind_button"]
    if isinstance(index, str):
        index = int(index)
    profile = data.get("bind_profile")
    if profile is not None and not isinstance(profile, str):
        raise ValueError("invalid profile name")
    binding = _prepare_button(index, USER_MACRO_PREFIX + name, None, profile, None)
    # Stage outside the normal .tmp recovery path. Keep the old file on flash
    # until the button write succeeds, without loading a second macro into RAM.
    staged = path + ".pending"
    backup = path + ".bak"
    moved = installed = False
    try:
        _write_preset(staged, data)
        try:
            os.rename(path, backup)
            moved = True
        except OSError as exc:
            if not exc.args or exc.args[0] != 2:  # ENOENT: new preset
                raise
        os.rename(staged, path)
        installed = True
        _sync()
        _write_button(*binding)
    except Exception:
        if installed:
            os.remove(path)
        if moved:
            os.rename(backup, path)
        _sync()
        raise
    finally:
        if not installed:
            for leftover in (staged, staged + ".tmp"):
                try:
                    os.remove(leftover)
                except OSError:
                    pass
    if moved:
        try:
            os.remove(backup)
            _sync()
        except OSError:
            pass


def delete_custom_macro(name):
    path = _preset_path(name)
    try:
        os.remove(path)
        _sync()
    except OSError:
        raise ValueError("preset not found")
    target = USER_MACRO_PREFIX + name
    affected = []
    # 清理 Default 中的引用
    current, _ = _load_existing_settings()
    changed = False
    for i, cfg in enumerate(current.get("button_configs", [])):
        if cfg.get("macro") == target:
            cfg["macro"] = "DISABLED"
            cfg["custom_events"] = None
            affected.append(i)
            changed = True
        if cfg.get("hold_macro") == target:
            cfg["hold_macro"] = "DISABLED"
            if i not in affected:
                affected.append(i)
            changed = True
    if changed:
        try:
            _atomic_write(current)
        except MemoryError:
            gc.collect()
            _atomic_write(current)
    # 同步清理其他 Profile 中的引用
    for prof in list_profiles():
        if prof == DEFAULT_PROFILE:
            continue
        p_cfgs = load_profile(prof)
        if not p_cfgs:
            continue
        p_changed = False
        for cfg in p_cfgs:
            if cfg.get("macro") == target:
                cfg["macro"] = "DISABLED"
                cfg["custom_events"] = None
                p_changed = True
            if cfg.get("hold_macro") == target:
                cfg["hold_macro"] = "DISABLED"
                p_changed = True
        if p_changed:
            save_profile(prof, p_cfgs)
    return affected


# ==================== 多套按键图层 Profiles (profiles/<name>.json) ====================

def _profile_path(name):
    if name == DEFAULT_PROFILE or not is_valid_preset_name(name):
        raise ValueError("invalid profile name")
    return PROFILES_DIR + "/" + name + ".json"


def list_profiles():
    names = []
    try:
        for fn in os.listdir(PROFILES_DIR):
            if fn.endswith(".json"):
                n = fn[:-5]
                if n != DEFAULT_PROFILE and is_valid_preset_name(n):
                    names.append(n)
    except OSError:
        pass
    names.sort()
    return [DEFAULT_PROFILE] + names


def load_profile(name):
    """返回指定图层的 button_configs 列表（pin 始终与主设置保持一致）。"""
    base = load_settings().get("button_configs", [])
    if not name or name == DEFAULT_PROFILE:
        return base
    try:
        path = _profile_path(name)
    except ValueError:
        return None
    raw, _ = _load_json_with_recovery(path, lambda d: isinstance(d, list))
    if raw is None:
        return None
    merged = []
    for i, bcfg in enumerate(base):
        item = raw[i] if i < len(raw) and isinstance(raw[i], dict) else {}
        hm = item.get("hold_macro", "DISABLED") or "DISABLED"
        if hm == "CUSTOM":
            hm = "DISABLED"
        merged.append({
            "pin": bcfg.get("pin", 5),
            "macro": item.get("macro", "DISABLED"),
            "hold_macro": hm,
            "custom_events": item.get("custom_events")
        })
    return merged


def save_profile(name, button_configs):
    if not isinstance(button_configs, list) or not button_configs:
        raise ValueError("invalid profile button_configs")
    if name == DEFAULT_PROFILE:
        save_settings({"button_configs": button_configs})
        return
    path = _profile_path(name)
    old_cfgs = load_profile(name)
    cleaned = []
    for i, cfg in enumerate(button_configs):
        if not isinstance(cfg, dict):
            raise ValueError("invalid button item")
        hm = cfg.get("hold_macro", "DISABLED") or "DISABLED"
        if hm == "CUSTOM":
            raise ValueError("hold_macro cannot be CUSTOM")
        cleaned.append({
            "macro": cfg.get("macro", "DISABLED"),
            "hold_macro": hm,
            "custom_events": cfg.get("custom_events")
        })
    _preserve_custom_events(cleaned, old_cfgs)
    _ensure_dir(PROFILES_DIR)
    try:
        _atomic_write_file(path, cleaned)
    except MemoryError:
        gc.collect()
        _atomic_write_file(path, cleaned)


def delete_profile(name):
    if name == DEFAULT_PROFILE:
        raise ValueError("cannot delete Default profile")
    path = _profile_path(name)
    try:
        os.remove(path)
        _sync()
    except OSError:
        raise ValueError("profile not found")
    current, _ = _load_existing_settings()
    if current.get("active_profile") == name:
        current["active_profile"] = DEFAULT_PROFILE
        _atomic_write(current)


def set_active_profile(name):
    if name != DEFAULT_PROFILE and name not in list_profiles():
        raise ValueError("profile not found")
    save_settings({"active_profile": name})
