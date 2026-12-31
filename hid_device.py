# BLEKey-8Bit v3.1 — Ref-counted 6KRO BLE HID device and deferred atomic bonding storage
# Author: NMB | License: MIT

import os
import struct
from ble_hid import HID
from settings import MAX_BLE_NAME_BYTES, truncate_utf8

_IRQ_CENTRAL_CONNECT = 1
_IRQ_CENTRAL_DISCONNECT = 2
_IRQ_ENCRYPTION_UPDATE = 28
_IRQ_GET_SECRET = 29
_IRQ_SET_SECRET = 30


class MyHID(HID):
    def __init__(self, name):
        self._adv_name = truncate_utf8(str(name or "ble_keyboard_mouse").strip(), MAX_BLE_NAME_BYTES) or "ble_keyboard_mouse"
        self.secrets = {}
        self._keys = []
        self._key_refs = {}
        self._mods = 0
        self._mod_refs = [0] * 8
        self._mouse_btns = 0
        self._mouse_refs = [0, 0, 0]
        self._secrets_dirty = False
        self.load_secrets()
        super().__init__(self._adv_name)
        try:
            self._ble.config(bond=True, le_sec=True, io=0)
        except:
            pass
        self._ble.irq(self._custom_irq)
        self.start_advertising(self._adv_name)

    def load_secrets(self):
        try:
            import ble_hid_key
            self.secrets = ble_hid_key.keys
        except Exception as e:
            print("load secrets:", e)

    def flush_secrets(self):
        if not self._secrets_dirty:
            return
        self._secrets_dirty = False
        text = "keys = " + repr(dict(self.secrets))
        tmp = "ble_hid_key.py.tmp"
        target = "ble_hid_key.py"
        bak = "ble_hid_key.py.bak"
        try:
            with open(tmp, "w") as f:
                f.write(text)
                f.flush()
                try:
                    os.sync()
                except Exception:
                    pass
            try:
                os.rename(tmp, target)
            except OSError:
                try:
                    os.remove(bak)
                except OSError:
                    pass
                moved_orig = False
                try:
                    os.rename(target, bak)
                    moved_orig = True
                except OSError:
                    pass
                try:
                    os.rename(tmp, target)
                except Exception:
                    if moved_orig:
                        try:
                            os.rename(bak, target)
                        except Exception:
                            pass
                    raise
                if moved_orig:
                    try:
                        os.remove(bak)
                    except OSError:
                        pass
            try:
                os.sync()
            except Exception:
                pass
        except Exception as e:
            self._secrets_dirty = True
            print("save secrets:", e)

    def start_advertising(self, name):
        safe_name = truncate_utf8(str(name or "ble_keyboard_mouse").strip(), MAX_BLE_NAME_BYTES) or "ble_keyboard_mouse"
        payload = bytearray(b'\x02\x01\x06')
        payload += b'\x03\x19\xc1\x03'
        payload += b'\x03\x03\x12\x18'
        name_bytes = safe_name.encode("utf-8")
        payload += struct.pack('B', len(name_bytes) + 1) + b'\x09' + name_bytes
        self._ble.gap_advertise(100, adv_data=payload, connectable=True)

    def _custom_irq(self, event, data):
        if event == _IRQ_GET_SECRET:
            sec_type, index, key = data
            if key is None:
                idx = 0
                for k, v in self.secrets.items():
                    if k[0] == sec_type:
                        if idx == index:
                            return v
                        idx += 1
                return None
            return self.secrets.get((sec_type, bytes(key)))
        elif event == _IRQ_SET_SECRET:
            sec_type, key, value = data
            k = (sec_type, bytes(key))
            if value is None:
                self.secrets.pop(k, None)
            else:
                self.secrets[k] = bytes(value)
            self._secrets_dirty = True
            return True
        elif event == _IRQ_CENTRAL_CONNECT:
            self.conn_handle = data[0]
        elif event == _IRQ_ENCRYPTION_UPDATE:
            if data[1]:
                self.conn_handle = data[0]
        elif event == _IRQ_CENTRAL_DISCONNECT:
            self.conn_handle = None
            del self._keys[:]
            self._key_refs.clear()
            self._mods = 0
            self._mod_refs = [0] * 8
            self._mouse_btns = 0
            self._mouse_refs = [0, 0, 0]
            self.start_advertising(self._adv_name)
        return self._irq(event, data)

    def is_connected(self):
        return self.conn_handle is not None

    def _notify_keys(self):
        if not self.is_connected():
            return
        buf = bytearray(8)
        buf[0] = self._mods & 0xFF
        for idx, k in enumerate(self._keys[:6]):
            buf[2 + idx] = k & 0xFF
        try:
            self._ble.gatts_notify(self.conn_handle, self.k_rep, buf)
        except:
            pass

    def _recompute_mods(self):
        m = 0
        for b in range(8):
            if self._mod_refs[b] > 0:
                m |= (1 << b)
        self._mods = m

    def _recompute_mouse(self):
        m = 0
        for b in range(3):
            if self._mouse_refs[b] > 0:
                m |= (1 << b)
        self._mouse_btns = m

    def send_raw(self, mod, key, pressed=True):
        """支持引用计数 6-Key Rollover：多键并发按住与独立释放，互不误弹。"""
        mod = mod & 0xFF
        key = key & 0xFF
        if pressed:
            if mod:
                for b in range(8):
                    if mod & (1 << b):
                        self._mod_refs[b] += 1
                self._recompute_mods()
            if key:
                if key in self._key_refs:
                    self._key_refs[key] += 1
                else:
                    if len(self._keys) >= 6:
                        old_k = self._keys.pop(0)
                        self._key_refs.pop(old_k, None)
                    self._keys.append(key)
                    self._key_refs[key] = 1
        else:
            if mod == 0 and key == 0:
                self._mods = 0
                self._mod_refs = [0] * 8
                del self._keys[:]
                self._key_refs.clear()
            else:
                if mod:
                    for b in range(8):
                        if mod & (1 << b) and self._mod_refs[b] > 0:
                            self._mod_refs[b] -= 1
                    self._recompute_mods()
                if key and key in self._key_refs:
                    self._key_refs[key] -= 1
                    if self._key_refs[key] <= 0:
                        del self._key_refs[key]
                        if key in self._keys:
                            self._keys.remove(key)
        self._notify_keys()

    def send_mouse(self, buttons=None, x=0, y=0, wheel=0, btn_mask=0, pressed=None):
        if btn_mask and pressed is not None:
            for b in range(3):
                if btn_mask & (1 << b):
                    if pressed:
                        self._mouse_refs[b] += 1
                    elif self._mouse_refs[b] > 0:
                        self._mouse_refs[b] -= 1
            self._recompute_mouse()
        elif buttons is not None:
            self._mouse_btns = buttons & 0x07
            for b in range(3):
                self._mouse_refs[b] = 1 if (self._mouse_btns & (1 << b)) else 0
        if self.is_connected():
            x = max(min(x, 127), -127)
            y = max(min(y, 127), -127)
            wheel = max(min(wheel, 127), -127)
            buf = struct.pack('bbbb', self._mouse_btns, x, y, wheel)
            try:
                self._ble.gatts_notify(self.conn_handle, self.m_rep, buf)
            except:
                pass

    def release_all(self):
        self._mods = 0
        self._mod_refs = [0] * 8
        del self._keys[:]
        self._key_refs.clear()
        self._mouse_btns = 0
        self._mouse_refs = [0, 0, 0]
        if self.is_connected():
            try:
                self._ble.gatts_notify(self.conn_handle, self.k_rep, b'\x00\x00\x00\x00\x00\x00\x00\x00')
                self.send_mouse(buttons=0, x=0, y=0, wheel=0)
            except:
                pass
