import unittest

from tests import mp_mock

mp_mock.install_mocks()

import macros  # noqa: E402


class TestMacros(unittest.TestCase):
    def test_no_builtin_macro_contains_global_wipe_release(self):
        for name, m in macros.get_macro_registry().items():
            for ev in m.events:
                if isinstance(ev, macros.KeyEvent) and ev.action == "release":
                    self.assertFalse(
                        ev.modifier == 0 and ev.keycode == 0,
                        "built-in macro %s contains global wipe release(0, 0)" % name,
                    )

    def test_screenshot_combo_balanced_events(self):
        m = macros.get_macro_registry()["SCREENSHOT_COMBO"]
        pressed_mods = 0
        pressed_keys = set()
        for ev in m.events:
            if ev.action == "press":
                pressed_mods |= ev.modifier
                if ev.keycode:
                    pressed_keys.add(ev.keycode)
            else:
                pressed_mods &= ~ev.modifier
                pressed_keys.discard(ev.keycode)
        self.assertEqual(pressed_mods, 0)
        self.assertEqual(pressed_keys, set())

    def test_parse_custom_macro_invalid_returns_none(self):
        self.assertIsNone(macros.parse_custom_macro(None))
        self.assertIsNone(macros.parse_custom_macro("bad"))

    def test_parse_and_roundtrip_custom_macro(self):
        raw = {
            "custom_events": [
                {"type": "key", "delay": 20, "action": "press", "modifier": 1, "keycode": 4},
                {"type": "key", "delay": 0, "action": "release", "modifier": 1, "keycode": 4},
                {"type": "move", "delay": 10, "x": 999, "y": -999},
                {"type": "wheel", "delay": 10, "delta": 200},
                {"type": "delay", "delay": 50},
            ],
            "auto_interval": 100,
            "long_press": 1,
            "cancel": 1,
            "jitter_ms": 999,
        }
        m = macros.parse_custom_macro(raw)
        self.assertEqual(m.events[2].x, 127)
        self.assertEqual(m.events[2].y, -127)
        self.assertEqual(m.events[3].delta, 127)
        self.assertEqual(m.jitter, 500)
        out = macros.custom_macro_to_dict(m)
        self.assertEqual(len(out["custom_events"]), 5)
        self.assertEqual(out["jitter_ms"], 500)


if __name__ == "__main__":
    unittest.main()
