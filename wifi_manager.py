# BLEKey-8Bit v3.0 — Async WiFi STA connection with AP hotspot fallback
# Author: NMB | License: MIT

import network
import time
import asyncio
from settings import load_settings


def _disable_powersave(wlan):
    """关闭 WiFi 省电（modem sleep），防止连续发送 HTML 时 ETIMEDOUT。"""
    try:
        pm_none = getattr(wlan, "PM_NONE", 0)
        wlan.config(pm=pm_none)
        print("WiFi powersave disabled")
    except Exception as e:
        print("wifi pm config unsupported:", e)


def start_ap(ssid=None, password=None):
    """启动 AP 热点用于兜底配网（默认 192.168.4.1）。"""
    settings = load_settings()
    ap_ssid = (ssid or settings.get("ap_ssid") or "BLEKey-Setup")[:31]
    ap_pw = password if password is not None else (settings.get("ap_password") or "")
    try:
        sta = network.WLAN(network.STA_IF)
        sta.active(False)
    except Exception:
        pass
    ap = network.WLAN(network.AP_IF)
    ap.active(True)
    try:
        if len(ap_pw) >= 8:
            ap.config(essid=ap_ssid, password=ap_pw, authmode=3)
        else:
            ap.config(essid=ap_ssid, authmode=0)
    except Exception as e:
        print("AP config warn:", e)
    _disable_powersave(ap)
    ip = ap.ifconfig()[0]
    print("AP hotspot started: SSID=%s IP=%s" % (ap_ssid, ip))
    return True, ip


def stop_ap():
    try:
        ap = network.WLAN(network.AP_IF)
        if ap.active():
            ap.active(False)
    except Exception:
        pass


def connect_wifi(timeout=10):
    settings = load_settings()
    ssid = settings.get("wifi_ssid", "")
    password = settings.get("wifi_password", "")
    if not ssid:
        print("WiFi SSID not configured, skipping WiFi connection")
        return False, None
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if wlan.isconnected():
        return True, wlan.ifconfig()[0]
    wlan.connect(ssid, password)
    start = time.time()
    while not wlan.isconnected():
        if time.time() - start > timeout:
            wlan.active(False)
            return False, None
        time.sleep(1)
    return True, wlan.ifconfig()[0]


def disconnect_wifi():
    try:
        wlan = network.WLAN(network.STA_IF)
        if wlan.isconnected():
            wlan.disconnect()
        wlan.active(False)
    except Exception:
        pass
    stop_ap()


def get_active_network():
    """返回当前活跃网络的 (ip, mode)，mode 为 'STA'、'AP' 或 'OFF'。"""
    try:
        sta = network.WLAN(network.STA_IF)
        if sta.active() and sta.isconnected():
            return sta.ifconfig()[0], "STA"
    except Exception:
        pass
    try:
        ap = network.WLAN(network.AP_IF)
        if ap.active():
            return ap.ifconfig()[0], "AP"
    except Exception:
        pass
    return "0.0.0.0", "OFF"


async def connect_wifi_async(timeout=10, fallback_ap=True):
    """异步连接 WiFi；STA 未配置或失败时自动启动 AP 热点兜底。返回 (ok, ip, mode)。"""
    settings = load_settings()
    ssid = (settings.get("wifi_ssid") or "").strip()
    password = settings.get("wifi_password") or ""
    if ssid:
        stop_ap()
        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        _disable_powersave(wlan)
        if wlan.isconnected():
            return True, wlan.ifconfig()[0], "STA"
        wlan.connect(ssid, password)
        start = time.ticks_ms()
        while not wlan.isconnected():
            if time.ticks_diff(time.ticks_ms(), start) > timeout * 1000:
                wlan.active(False)
                break
            await asyncio.sleep_ms(100)
        if wlan.isconnected():
            _disable_powersave(wlan)
            return True, wlan.ifconfig()[0], "STA"
        print("WiFi STA failed, falling back to AP hotspot...")
    else:
        print("WiFi SSID not configured, starting AP hotspot...")
    if fallback_ap:
        try:
            ok, ip = start_ap()
            if ok:
                return True, ip, "AP"
        except Exception as e:
            print("AP fallback failed:", e)
    return False, None, "OFF"
