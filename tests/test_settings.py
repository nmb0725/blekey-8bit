import os
import json
import tempfile
import unittest
from unittest import mock

from tests import mp_mock

mp_mock.install_mocks()

import settings  # noqa: E402


class TestSettings(unittest.TestCase):
    def setUp(self):
        self._orig_cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._orig_cwd)
        self._tmp.cleanup()

    def test_defaults_not_mutated_on_load(self):
        orig_gnd = list(settings.DEFAULT_SETTINGS["gnd_pins"])
        s = settings.load_settings()
        s["gnd_pins"].append(15)
        self.assertEqual(settings.DEFAULT_SETTINGS["gnd_pins"], orig_gnd)
        self.assertTrue(os.path.exists("settings.json"))

    def test_fill_defaults_deep_copy(self):
        with open("settings.json", "w") as f:
            json.dump({"button_configs": [{"pin": 5, "macro": "UP"}]}, f)
        s = settings.load_settings()
        s["trigger_pins"].append(99)
        self.assertEqual(settings.DEFAULT_SETTINGS["trigger_pins"], [0, 1])

    def test_normalize_strips_custom_hold_macro(self):
        with open("settings.json", "w") as f:
            json.dump({
                "button_configs": [
                    {"pin": 5, "macro": "UP", "hold_macro": "CUSTOM"}
                ]
            }, f)
        s = settings.load_settings()
        self.assertEqual(s["button_configs"][0]["hold_macro"], "DISABLED")

    def test_atomic_write_single_step_and_fallback(self):
        settings.save_settings({"ble_name": "test_kb"})
        self.assertEqual(settings.load_settings()["ble_name"], "test_kb")
        self.assertFalse(os.path.exists("settings.json.tmp"))
        self.assertFalse(os.path.exists("settings.json.bak"))

        # Simulate LittleFS-like rename succeeding on first call
        real_rename = os.rename
        calls = []
        def tracking_rename(src, dst):
            calls.append((src, dst))
            return real_rename(src, dst)
        with mock.patch("settings.os.rename", side_effect=tracking_rename):
            settings._atomic_write_file("single.json", {"ok": True})
        self.assertEqual(calls, [("single.json.tmp", "single.json")])

    def test_atomic_write_fallback_restores_on_rename_error(self):
        settings._atomic_write_file("cfg.json", {"v": 1})
        real_rename = os.rename
        def flaky_rename(src, dst):
            if src == "cfg.json.tmp" and dst == "cfg.json":
                raise OSError("simulated rename failure")
            return real_rename(src, dst)
        with mock.patch("settings.os.rename", side_effect=flaky_rename):
            with self.assertRaises(OSError):
                settings._atomic_write_file("cfg.json", {"v": 2})
        with open("cfg.json", "r") as f:
            self.assertEqual(json.load(f), {"v": 1})

    def test_load_recovers_from_tmp_and_bak_before_overwriting(self):
        # Corrupt main file + valid .bak -> must recover from .bak, not overwrite it!
        with open("settings.json", "w") as f:
            f.write("{corrupt")
        bak_data = settings._defaults_copy()
        bak_data["ble_name"] = "from_bak"
        with open("settings.json.bak", "w") as f:
            json.dump(bak_data, f)
        s = settings.load_settings()
        self.assertEqual(s["ble_name"], "from_bak")

        # Corrupt main file + valid .tmp -> prefers .tmp
        with open("settings.json", "w") as f:
            f.write("{corrupt2")
        tmp_data = settings._defaults_copy()
        tmp_data["ble_name"] = "from_tmp"
        with open("settings.json.tmp", "w") as f:
            json.dump(tmp_data, f)
        s2 = settings.load_settings()
        self.assertEqual(s2["ble_name"], "from_tmp")

    def test_validation_blocks_flash_pins_and_bad_values(self):
        settings.load_settings()
        for bad_pin in (6, 7, 8, 9, 10, 11, -1, 40, True):
            with self.assertRaises(ValueError):
                settings.save_settings({"button_configs": [{"pin": bad_pin, "macro": "UP"}]})
        # Conflict with gnd_pins
        with self.assertRaises(ValueError):
            settings.save_settings({"button_configs": [{"pin": 19, "macro": "UP"}], "trigger_pins": [0]})
        # Duplicate pins
        with self.assertRaises(ValueError):
            settings.save_settings({
                "button_configs": [{"pin": 5, "macro": "UP"}, {"pin": 5, "macro": "DOWN"}],
                "trigger_pins": [0],
            })
        # Empty trigger_pins
        with self.assertRaises(ValueError):
            settings.save_settings({"trigger_pins": []})
        # Out of range trigger_pins
        with self.assertRaises(ValueError):
            settings.save_settings({"trigger_pins": [99]})
        # ble_name > 18 UTF-8 bytes
        with self.assertRaises(ValueError):
            settings.save_settings({"ble_name": "a" * 19})
        with self.assertRaises(ValueError):
            settings.save_settings({"ble_name": "蓝牙测试名字超长啦"})  # 27 UTF-8 bytes
        # Exactly 18 UTF-8 bytes succeeds
        settings.save_settings({"ble_name": "蓝牙按键控版"})  # 6 * 3 = 18 bytes
        self.assertEqual(settings.load_settings()["ble_name"], "蓝牙按键控版")
        # Numeric ranges & ap_password
        with self.assertRaises(ValueError):
            settings.save_settings({"debounce_ms": 2})
        with self.assertRaises(ValueError):
            settings.save_settings({"ap_password": "short"})
        with self.assertRaises(ValueError):
            settings.save_settings({"web_port": 70000})
        # hold_macro CUSTOM rejected everywhere
        with self.assertRaises(ValueError):
            settings.save_settings({
                "button_configs": [{"pin": 5, "macro": "UP", "hold_macro": "CUSTOM"}],
                "trigger_pins": [0],
            })
        with self.assertRaises(ValueError):
            settings.save_button_config(0, "UP", hold_macro="CUSTOM")
        with self.assertRaises(ValueError):
            settings.save_button_config(True, "UP")
        with self.assertRaises(ValueError):
            settings.save_profile("GameA", [{"macro": "UP", "hold_macro": "CUSTOM"}])

    def test_truncate_utf8_never_splits_multibyte(self):
        self.assertEqual(settings.truncate_utf8("蓝牙按键控版X", 18), "蓝牙按键控版")
        self.assertEqual(settings.truncate_utf8("蓝牙按键控版", 17), "蓝牙按键控")
        self.assertLessEqual(len(settings.truncate_utf8("🚀" * 10, 18).encode("utf-8")), 18)

    def test_delete_custom_macro_reports_hold_macro_and_cleans_profiles(self):
        settings.load_settings()
        settings.save_custom_macro("P1", {"custom_events": [{"type": "delay", "delay": 20}]})
        settings.save_button_config(2, "UP", hold_macro="USER:P1")
        cfgs = settings.load_profile("Default")
        cfgs[1]["macro"] = "USER:P1"
        settings.save_profile("GameA", cfgs)
        affected = settings.delete_custom_macro("P1")
        self.assertIn(2, affected)
        self.assertEqual(settings.load_settings()["button_configs"][2]["hold_macro"], "DISABLED")
        self.assertEqual(settings.load_profile("GameA")[1]["macro"], "DISABLED")


if __name__ == "__main__":
    unittest.main()
