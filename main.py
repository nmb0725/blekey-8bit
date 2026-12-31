# BLEKey-8Bit v3.1 — Lightweight boot mode dispatcher (BLE vs clean-heap Web config)
# Author: NMB | License: MIT

import os
import gc

CONFIG_MODE_FLAG = ".config_mode"


def _consume_config_flag():
    try:
        os.stat(CONFIG_MODE_FLAG)
    except OSError:
        return False
    try:
        os.remove(CONFIG_MODE_FLAG)
    except OSError:
        pass
    try:
        os.sync()
    except Exception:
        pass
    return True


def run():
    is_config = _consume_config_flag()
    gc.collect()
    if is_config:
        import config_app
        config_app.run()
    else:
        import ble_app
        ble_app.run()


if __name__ == "__main__":
    run()
