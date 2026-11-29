import ujson
import os
import gc

SETTINGS_FILE = "settings.json"
USER_MACROS_DIR = "user_macros"
USER_MACRO_PREFIX = "USER:"
MAX_PRESET_NAME_LEN = 24

DEFAULT_SETTINGS = {
    "button_configs": [
        {"pin": 5,  "macro": "F12_AUTO", "custom_events": None},
        {"pin": 18, "macro": "F11_AUTO", "custom_events": None},
        {"pin": 26, "macro": "T_AUTO",   "custom_events": None},
        {"pin": 27, "macro": "R_AUTO",   "custom_events": None},
        {"pin": 12, "macro": "W_SWITCH", "custom_events": None},
        {"pin": 13, "macro": "LONG_SHIFT_T", "custom_events": None},
        {"pin": 23, "macro": "UP",       "custom_events": None},
        {"pin": 22, "macro": "LEFT",     "custom_events": None},
        {"pin": 32, "macro": "RIGHT",    "custom_events": None},
        {"pin": 33, "macro": "DOWN",     "custom_events": None}
    ],
    "gnd_pins": [19, 21, 25],
    "trigger_pins": [0, 1],
    "long_press_ms": 3000,
    "web_host": "0.0.0.0",
    "web_port": 80,
    "wifi_ssid": "",
    "wifi_password": ""
}


def _defaults_copy():
    return ujson.loads(ujson.dumps(DEFAULT_SETTINGS))


def _sync():
    # 部分 MicroPython 端口没有 os.sync()：缺失时退化为仅依赖 flush()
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


def load_settings():
    data = None
    corrupt = False
    try:
        with open(SETTINGS_FILE, "r") as f:
            data = ujson.load(f)
    except OSError:
        print("settings.json not found, creating defaults")
    except ValueError as e:
        # 只有 JSON 解析失败才算损坏
        corrupt = True
        print("settings.json corrupt:", e)
    except Exception as e:
        # 内存不足等临时故障：本次用默认值，但绝不改动用户文件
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
        # 读取路径绝不写文件：缺失字段仅在内存中补齐
        for key in DEFAULT_SETTINGS:
            if key not in data:
                data[key] = DEFAULT_SETTINGS[key]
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
                old_configs = old.get("button_configs", [])
    except Exception:
        gc.collect()
    return current, old_configs


def save_settings(data):
    if not isinstance(data, dict):
        raise ValueError("settings payload must be an object")
    if "button_configs" in data and not _valid_configs(data["button_configs"]):
        raise ValueError("invalid button_configs")
    current, old_configs = _load_existing_settings()
    current.update(data)
    if "button_configs" in data and old_configs:
        new_configs = data["button_configs"]
        for i, cfg in enumerate(current["button_configs"]):
            if i < len(new_configs):
                if new_configs[i].get("macro") == "CUSTOM" and new_configs[i].get("custom_events") is None:
                    if i < len(old_configs) and old_configs[i].get("custom_events") is not None:
                        cfg["custom_events"] = old_configs[i]["custom_events"]
    try:
        _atomic_write(current)
    except MemoryError:
        # 堆碎片化时释放内存后重试一次
        gc.collect()
        _atomic_write(current)


def save_button_config(index, macro_name, custom_events=None):
    """仅更新单个按键的宏配置，避免全量上传 settings 触发请求体上限与堆峰值。"""
    if not isinstance(macro_name, str) or not macro_name:
        raise ValueError("invalid macro name")
    current, _ = _load_existing_settings()
    configs = current.get("button_configs", [])
    if not isinstance(index, int) or index < 0 or index >= len(configs):
        raise ValueError("button index out of range")
    cfg = configs[index]
    cfg["macro"] = macro_name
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


# ==================== 独立自定义方案库 (user_macros/<name>.json) ====================

def is_valid_preset_name(name):
    if not isinstance(name, str) or not (1 <= len(name) <= MAX_PRESET_NAME_LEN):
        return False
    for ch in name:
        c = ord(ch)
        ok = (48 <= c <= 57) or (65 <= c <= 90) or (97 <= c <= 122) or ch in ("_", "-")
        if not ok:
            return False
    return True


def _ensure_user_macros_dir():
    try:
        os.mkdir(USER_MACROS_DIR)
    except OSError:
        pass


def _preset_path(name):
    if not is_valid_preset_name(name):
        raise ValueError("invalid preset name (use 1-24 letters, digits, _ or -)")
    return USER_MACROS_DIR + "/" + name + ".json"


def list_custom_macros():
    """返回已保存的自定义方案名列表（按字母排序），几乎不占 RAM。"""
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
    """按需读取单个自定义方案 dict，不存在或损坏返回 None。"""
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
    """原子保存单个自定义方案，支持任意按键绑定或载入。"""
    path = _preset_path(name)
    if not isinstance(data, dict) or not isinstance(data.get("custom_events"), list):
        raise ValueError("invalid custom macro payload")
    payload = {
        "custom_events": data.get("custom_events", []),
        "auto_interval": int(data.get("auto_interval", 0) or 0),
        "long_press": 1 if data.get("long_press") else 0,
        "cancel": 1 if data.get("cancel", 1) else 0,
    }
    _ensure_user_macros_dir()
    try:
        _atomic_write_file(path, payload)
    except MemoryError:
        gc.collect()
        _atomic_write_file(path, payload)


def delete_custom_macro(name):
    """删除自定义方案，并将正在引用它的按键安全置为 DISABLED，返回受影响的按键索引列表。"""
    path = _preset_path(name)
    try:
        os.remove(path)
        _sync()
    except OSError:
        raise ValueError("preset not found")
    target = USER_MACRO_PREFIX + name
    affected = []
    current, _ = _load_existing_settings()
    changed = False
    for i, cfg in enumerate(current.get("button_configs", [])):
        if cfg.get("macro") == target:
            cfg["macro"] = "DISABLED"
            cfg["custom_events"] = None
            affected.append(i)
            changed = True
    if changed:
        try:
            _atomic_write(current)
        except MemoryError:
            gc.collect()
            _atomic_write(current)
    return affected
