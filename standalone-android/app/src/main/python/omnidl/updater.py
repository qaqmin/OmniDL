# OmniDL - Local Android Media Downloader
# Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
# Licensed under GNU AGPL v3.0
"""In-app yt-dlp hot-updater with PyPI SHA-256 verification and atomic swap."""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import zipfile


PYPI_URL = "https://pypi.org/pypi/yt-dlp/json"


def get_override_dir():
    return os.environ.get("OMNIDL_YTDLP_DIR", "").strip()


def activate_override(override_dir=None):
    d = override_dir or get_override_dir()
    if d and os.path.isfile(os.path.join(d, "yt_dlp", "__init__.py")):
        if d in sys.path:
            sys.path.remove(d)
        sys.path.insert(0, d)
        return True
    return False


def get_ytdlp_info(override_dir=None):
    d = override_dir or get_override_dir()
    activate_override(d)
    try:
        import yt_dlp
        ver = getattr(getattr(yt_dlp, "version", None), "__version__", "unknown")
        src_file = os.path.abspath(getattr(yt_dlp, "__file__", "") or "")
        is_override = bool(d and src_file.startswith(os.path.abspath(d)))
        return json.dumps({
            "success": True,
            "version": ver,
            "source": "updated" if is_override else "bundled",
        }, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"success": False, "version": "unknown", "source": "none", "error": str(e)[:120]}, ensure_ascii=False)


def _evict_ytdlp_modules():
    for name in list(sys.modules.keys()):
        if name == "yt_dlp" or name.startswith("yt_dlp."):
            sys.modules.pop(name, None)


def install_wheel_file(wheel_path, override_dir, expected_sha256=None):
    """Verify optional SHA-256 and atomically install yt_dlp/ from a pure-Python wheel."""
    if expected_sha256:
        h = hashlib.sha256()
        with open(wheel_path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        got = h.hexdigest().lower()
        if got != expected_sha256.lower():
            raise ValueError(f"SHA-256 mismatch: expected {expected_sha256[:12]}, got {got[:12]}")

    parent = os.path.dirname(os.path.abspath(override_dir))
    os.makedirs(parent, exist_ok=True)
    staging = override_dir + "_staging"
    backup = override_dir + "_old"
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging, exist_ok=True)

    with zipfile.ZipFile(wheel_path, "r") as zf:
        members = [m for m in zf.namelist() if m.startswith("yt_dlp/") and ".." not in m]
        if not members:
            raise ValueError("Wheel does not contain yt_dlp/ package")
        zf.extractall(staging, members)

    if not os.path.isfile(os.path.join(staging, "yt_dlp", "__init__.py")):
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("Extracted yt_dlp/__init__.py missing")

    shutil.rmtree(backup, ignore_errors=True)
    if os.path.exists(override_dir):
        os.rename(override_dir, backup)
    try:
        os.rename(staging, override_dir)
    except Exception:
        if os.path.exists(backup) and not os.path.exists(override_dir):
            os.rename(backup, override_dir)
        raise
    finally:
        shutil.rmtree(backup, ignore_errors=True)
        shutil.rmtree(staging, ignore_errors=True)

    _evict_ytdlp_modules()
    activate_override(override_dir)


def update_ytdlp(override_dir=None):
    """Fetch latest yt-dlp pure-Python wheel from PyPI, verify SHA-256, and hot-swap."""
    d = override_dir or get_override_dir()
    if not d:
        return json.dumps({"success": False, "error": "OMNIDL_YTDLP_DIR is not configured"}, ensure_ascii=False)

    cur_info = json.loads(get_ytdlp_info(d))
    cur_ver = cur_info.get("version", "unknown")

    try:
        import requests
        r = requests.get(PYPI_URL, timeout=15, headers={"User-Agent": "OmniDL-App (https://github.com/qaqmin/OmniDL)"})
        r.raise_for_status()
        data = r.json()
        latest_ver = str(data.get("info", {}).get("version", "")).strip()
        if not latest_ver:
            return json.dumps({"success": False, "error": "Invalid PyPI response"}, ensure_ascii=False)
        if latest_ver == cur_ver:
            return json.dumps({
                "success": True,
                "updated": False,
                "version": cur_ver,
                "message": f"yt-dlp is already up to date ({cur_ver})",
            }, ensure_ascii=False)

        wheel_url = None
        wheel_sha = None
        for item in data.get("urls", []):
            fn = str(item.get("filename", ""))
            if fn.endswith("-py3-none-any.whl"):
                wheel_url = item.get("url")
                wheel_sha = (item.get("digests") or {}).get("sha256")
                break
        if not wheel_url:
            return json.dumps({"success": False, "error": "No pure-Python wheel found on PyPI"}, ensure_ascii=False)

        with tempfile.NamedTemporaryFile(suffix=".whl", delete=False) as tf:
            tmp_whl = tf.name
        try:
            with requests.get(wheel_url, stream=True, timeout=60, headers={"User-Agent": "OmniDL-App"}) as wr:
                wr.raise_for_status()
                with open(tmp_whl, "wb") as out:
                    for chunk in wr.iter_content(65536):
                        if chunk:
                            out.write(chunk)
            install_wheel_file(tmp_whl, d, expected_sha256=wheel_sha)
        finally:
            if os.path.exists(tmp_whl):
                os.remove(tmp_whl)

        new_info = json.loads(get_ytdlp_info(d))
        return json.dumps({
            "success": True,
            "updated": True,
            "old_version": cur_ver,
            "version": new_info.get("version", latest_ver),
            "message": f"Updated yt-dlp: {cur_ver} -> {new_info.get('version', latest_ver)}",
        }, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"success": False, "error": f"Update failed: {str(e)[:180]}"}, ensure_ascii=False)


def reset_ytdlp(override_dir=None):
    d = override_dir or get_override_dir()
    if d and os.path.exists(d):
        shutil.rmtree(d, ignore_errors=True)
    if d and d in sys.path:
        sys.path.remove(d)
    _evict_ytdlp_modules()
    return get_ytdlp_info(d)
