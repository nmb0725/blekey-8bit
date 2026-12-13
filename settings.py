# BLEKey-8Bit v3.0 — Atomic settings, reusable preset library, and multi-profile storage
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
    try:
        os.remove(filepath)
    except OSError:
        pass
    os.rename(tmp, filepath)
    _sync()


def _atomic_write(data):
    _atomic_write_file(SETTINGS_FILE, data)


def _normalize_button_configs(configs):
    for cfg in configs:
        if isinstance(cfg, dict):
            if "hold_macro" not in cfg or not cfg["hold_macro"]:
                cfg["hold_macro"] = "DISABLED"
            if "custom_events" not in cfg:
                cfg["custom_events"] = None
    return configs


def load_settings():
    data = None
    corrupt = False
    try:
        with open(SETTINGS_FILE, "r") as f:
            data = ujson.load(f)
    except OSError:
        print("settings.json not found, creating defaults")
    except ValueError as e:
        corrupt = True
        print("settings.json corrupt:", e)
    except Exception as e:
        print("settings.json read failed, using defaults this boot:", e)
        return _defaults_copy()
    if corrupt:
        try:
            os.remove("settings.json.bak")
        except OSError:
            pass
        try:
            os.rename(SETTINGS_FILE, "settings.json.bak")
            print("Corrupt settings backed up to settings.json.bak")
        except Exception:
            pass
    if isinstance(data, dict) and "button_configs" in data:
        for key in DEFAULT_SETTINGS:
            if key not in data:
                data[key] = DEFAULT_SETTINGS[key]
        _normalize_button_configs(data["button_configs"])
        return data
    defaults = _defaults_copy()
    try:
        _atomic_write(defaults)
        print("Created settings.json with default values")
    except Exception as e:
        print("settings write:", e)
    return defaults


def _valid_configs(configs):
    if not isinstance(configs, list) or not configs:
        return False
    for cfg in configs:
        if not isinstance(cfg, dict):
            return False
        if not isinstance(cfg.get("pin"), int):
            return False
    return True


def _load_existing_settings():
    current = _defaults_copy()
    old_configs = None
    try:
        with open(SETTINGS_FILE, "r") as f:
            old = ujson.load(f)
            if isinstance(old, dict) and "button_configs" in old:
                current = old
                for key in DEFAULT_SETTINGS:
                    if key not in current:
                        current[key] = DEFAULT_SETTINGS[key]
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
    if "button_configs" in data and not _valid_configs(data["button_configs"]):
        raise ValueError("invalid button_configs")
    current, old_configs = _load_existing_settings()
    current.update(data)
    if "button_configs" in data:
        _normalize_button_configs(current["button_configs"])
        _preserve_custom_events(current["button_configs"], old_configs)
    try:
        _atomic_write(current)
    except MemoryError:
        gc.collect()
        _atomic_write(current)


def save_button_config(index, macro_name, custom_events=None, profile=None, hold_macro=None):
    """仅更新单个按键的宏配置，支持指定 Profile 图层。"""
    if not isinstance(macro_name, str) or not macro_name:
        raise ValueError("invalid macro name")
    prof = profile or DEFAULT_PROFILE
    if prof == DEFAULT_PROFILE:
        current, _ = _load_existing_settings()
        configs = current.get("button_configs", [])
        if not isinstance(index, int) or index < 0 or index >= len(configs):
            raise ValueError("button index out of range")
        cfg = configs[index]
        cfg["macro"] = macro_name
        if hold_macro is not None:
            cfg["hold_macro"] = hold_macro or "DISABLED"
        if macro_name == "CUSTOM":
            if custom_events is not None:
                if not isinstance(custom_events, dict):
                    raise ValueError("custom_events must be an object")
                cfg["custom_events"] = custom_events
        else:
            cfg["custom_events"] = None
        try:
            _atomic_write(current)
        except MemoryError:
            gc.collect()
            _atomic_write(current)
    else:
        configs = load_profile(prof)
        if configs is None:
            raise ValueError("profile not found")
        if not isinstance(index, int) or index < 0 or index >= len(configs):
            raise ValueError("button index out of range")
        cfg = configs[index]
        cfg["macro"] = macro_name
        if hold_macro is not None:
            cfg["hold_macro"] = hold_macro or "DISABLED"
        if macro_name == "CUSTOM":
            if custom_events is not None:
                if not isinstance(custom_events, dict):
                    raise ValueError("custom_events must be an object")
                cfg["custom_events"] = custom_events
        else:
            cfg["custom_events"] = None
        save_profile(prof, configs)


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
    try:
        with open(path, "r") as f:
            data = ujson.load(f)
        if isinstance(data, dict) and isinstance(data.get("custom_events"), list):
            return data
    except Exception as e:
        print("load custom macro %s failed: %s" % (name, e))
    return None


def save_custom_macro(name, data):
    path = _preset_path(name)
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
        with open(path, "r") as f:
            raw = ujson.load(f)
    except Exception:
        return None
    if not isinstance(raw, list):
        return None
    merged = []
    for i, bcfg in enumerate(base):
        item = raw[i] if i < len(raw) and isinstance(raw[i], dict) else {}
        merged.append({
            "pin": bcfg.get("pin", 5),
            "macro": item.get("macro", "DISABLED"),
            "hold_macro": item.get("hold_macro", "DISABLED") or "DISABLED",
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
        cleaned.append({
            "macro": cfg.get("macro", "DISABLED"),
            "hold_macro": cfg.get("hold_macro", "DISABLED") or "DISABLED",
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
