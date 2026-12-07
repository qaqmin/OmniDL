# OmniDL - Local Android Media Downloader
# Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
# Licensed under GNU AGPL v3.0
"""Runtime SSL certificate & Android emulator proxy bootstrap."""

import os
import threading


def fix_ssl():
    try:
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
        os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()
    except Exception:
        pass


def is_android_emulator():
    if os.environ.get("OMNIDL_ENABLE_EMU_PROXY") == "1":
        return True
    try:
        from android.os import Build
        fp = str(Build.FINGERPRINT or "").lower()
        model = str(Build.MODEL or "").lower()
        hw = str(Build.HARDWARE or "").lower()
        brand = str(Build.BRAND or "").lower()
        device = str(Build.DEVICE or "").lower()
        return (
            fp.startswith("generic")
            or fp.startswith("unknown")
            or "emulator" in model
            or "android sdk built for" in model
            or "goldfish" in hw
            or "ranchu" in hw
            or (brand.startswith("generic") and device.startswith("generic"))
        )
    except Exception:
        return False


def fix_proxy():
    try:
        import socket
        s = socket.create_connection(("10.0.2.2", 6789), timeout=2)
        s.close()
        import requests as _req
        import urllib3
        urllib3.disable_warnings()
        _req.get(
            "https://www.google.com/",
            proxies={"http": "http://10.0.2.2:6789", "https": "http://10.0.2.2:6789"},
            timeout=8,
            verify=False,
        )
        os.environ["http_proxy"] = "http://10.0.2.2:6789"
        os.environ["https_proxy"] = "http://10.0.2.2:6789"
        print("[proxy] emulator -> PC 10.0.2.2:6789 enabled", flush=True)
    except Exception:
        pass


def init_runtime():
    fix_ssl()
    try:
        from omnidl.updater import activate_override
        activate_override()
    except Exception:
        pass
    if is_android_emulator():
        t = threading.Thread(target=fix_proxy, daemon=True)
        t.start()
        t.join(3.0)


_CUSTOM_PROXY = ""


def get_custom_proxy():
    """Return the active user-configured custom proxy URL, or '' if unset."""
    return _CUSTOM_PROXY


def get_requests_proxies(bypass_env_when_unset=True):
    """Return a requests-compatible proxies dict honoring custom proxy."""
    p = _CUSTOM_PROXY
    if p:
        return {"http": p, "https": p}
    if bypass_env_when_unset:
        return {"http": None, "https": None}
    return None


def set_custom_proxy(proxy_url):
    """Apply or clear a user-configured HTTP/SOCKS5 proxy at runtime."""
    global _CUSTOM_PROXY
    p = (proxy_url or "").strip()
    if p:
        if "://" not in p:
            p = "http://" + p
        _CUSTOM_PROXY = p
        os.environ["http_proxy"] = p
        os.environ["https_proxy"] = p
        os.environ["HTTP_PROXY"] = p
        os.environ["HTTPS_PROXY"] = p
        os.environ["ALL_PROXY"] = p
        return p
    _CUSTOM_PROXY = ""
    for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        os.environ.pop(k, None)
    return ""
