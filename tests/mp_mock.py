"""Lightweight MicroPython compatibility shims for desktop unittest execution."""

import asyncio
import gc
import json
import os
import random
import sys
import time
import types


class MockPin:
    IN = 0
    OUT = 1
    PULL_UP = 2
    created_pins = []

    def __init__(self, pin, mode=-1, pull=-1, value=None):
        if pin in (6, 7, 8, 9, 10, 11):
            raise AssertionError("FORBIDDEN flash pin %s touched!" % pin)
        self.pin = pin
        self.mode = mode
        self.pull = pull
        self._value = 1 if mode == self.IN else (0 if value is None else value)
        MockPin.created_pins.append(pin)

    def value(self, v=None):
        if v is None:
            return self._value
        self._value = int(bool(v))
        return None


class MockBLE:
    def __init__(self):
        self.irq_handler = None
        self.adv_history = []
        self.notifications = []
        self.active_state = True
        self.configs = {}

    def active(self, val=None):
        if val is None:
            return self.active_state
        self.active_state = bool(val)
        return self.active_state

    def config(self, **kwargs):
        self.configs.update(kwargs)

    def irq(self, handler):
        self.irq_handler = handler

    def gap_advertise(self, interval_us, adv_data=None, connectable=True):
        if adv_data is not None and len(adv_data) > 31:
            raise ValueError("BLE adv_data exceeds 31 bytes: %d" % len(adv_data))
        self.adv_history.append((interval_us, bytes(adv_data) if adv_data is not None else b"", connectable))

    def gatts_notify(self, conn_handle, attr_handle, data):
        self.notifications.append((conn_handle, attr_handle, bytes(data)))


class MockHID:
    def __init__(self, name):
        self.name = name
        self._ble = MockBLE()
        self.conn_handle = None
        self.k_rep = 10
        self.m_rep = 20

    def _irq(self, event, data):
        return None


def install_mocks():
    """Install MicroPython shim modules into sys.modules (idempotent)."""
    sys.modules.setdefault("ujson", json)
    sys.modules.setdefault("urandom", random)

    if not hasattr(time, "ticks_ms"):
        time.ticks_ms = lambda: int(time.monotonic() * 1000)
    if not hasattr(time, "ticks_add"):
        time.ticks_add = lambda a, b: a + b
    if not hasattr(time, "ticks_diff"):
        time.ticks_diff = lambda a, b: a - b
    if not hasattr(gc, "mem_free"):
        gc.mem_free = lambda: 65536
    if not hasattr(os, "sync"):
        os.sync = lambda: None
    if not hasattr(asyncio, "sleep_ms"):
        async def _sleep_ms(ms):
            await asyncio.sleep(ms / 1000.0)
        asyncio.sleep_ms = _sleep_ms

    machine_mod = types.ModuleType("machine")
    machine_mod.Pin = MockPin
    machine_mod.freq = lambda hz=None: 160000000
    machine_mod.reset = lambda: None
    sys.modules["machine"] = machine_mod

    sys.modules.setdefault("bluetooth", types.ModuleType("bluetooth"))

    net_mod = types.ModuleType("network")
    net_mod.STA_IF = 0
    net_mod.AP_IF = 1
    net_mod.AUTH_OPEN = 0
    net_mod.AUTH_WPA2_PSK = 3

    class _MockWLAN:
        def __init__(self, iface):
            self.iface = iface
        def active(self, v=None):
            return False
        def isconnected(self):
            return False
        def ifconfig(self):
            return ("0.0.0.0", "255.255.255.0", "0.0.0.0", "0.0.0.0")
    net_mod.WLAN = _MockWLAN
    sys.modules["network"] = net_mod

    hid_mod = types.ModuleType("ble_hid")
    hid_mod.HID = MockHID
    sys.modules["ble_hid"] = hid_mod
