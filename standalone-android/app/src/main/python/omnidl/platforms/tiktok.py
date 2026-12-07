# OmniDL - Local Android Media Downloader
# Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
# Licensed under GNU AGPL v3.0
"""TikTok download pipeline via rehydration JSON and session cookies."""

import json
import os
import re
from urllib.parse import urlparse

from omnidl.http_utils import safe_json as _safe_json
from omnidl.runtime import get_requests_proxies

_TIKTOK_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36"


def _tiktok_log(msg):
    print(f"[tiktok] {msg}")


def _tiktok_shortlink_resolve(url):
    """vt.tiktok.com 短链逐跳 302（最多 5 跳），返回最终页面 URL；失败原样返回"""
    import requests as req
    cur = url
    proxies = get_requests_proxies()
    try:
        for _ in range(5):
            r = req.get(cur, headers={"User-Agent": _TIKTOK_UA},
                        allow_redirects=False, stream=True, timeout=15,
                        proxies=proxies)
            loc = r.headers.get("Location")
            r.close()
            if not loc or r.status_code not in (301, 302, 303, 307, 308):
                break
            cur = loc if loc.startswith("http") else f"https://{urlparse(cur).netloc}{loc}"
    except Exception as e:
        _tiktok_log(f"shortlink resolve failed: {type(e).__name__}: {str(e)[:120]}")
    return cur


def _tiktok_find_video(data):
    """从 __UNIVERSAL_DATA_FOR_REHYDRATION__ JSON 递归找含 playAddr 的视频节点"""
    if isinstance(data, dict):
        if "playAddr" in data:
            return data
        for v in data.values():
            r = _tiktok_find_video(v)
            if r:
                return r
    elif isinstance(data, list):
        for v in data:
            r = _tiktok_find_video(v)
            if r:
                return r
    return None


def _tiktok_download(url, dl_dir, progress_callback=None, base_opts=None):
    """
    TikTok 专管线（纯 Python 自研，PC + 模拟器双验证）：
    短链 302 展开长链 → session GET 详情页拿 cookies（tt_chain_token 在
    Set-Cookie 里）→ __UNIVERSAL_DATA_FOR_REHYDRATION__ JSON 提取 playAddr
    → 同 session 直下完整 MP4（h264+aac 已拼音轨）。
    关键：① playAddr 裸 requests 403，必须带详情页 session 的 cookies；
    ② 无自定义代理时通过 get_requests_proxies() 显式直连，避免模拟器 _fix_proxy
    代理干扰；有自定义 HTTP/SOCKS5 代理时透传给 requests。失败降级 yt-dlp。
    """
    _tiktok_log(f"enter: url={url[:80]}")
    try:
        import requests as req

        page_url = _tiktok_shortlink_resolve(url)
        if "/video/" in page_url:
            _tiktok_log(f"resolved: {page_url[:80]}")
            page_url = page_url.split("?")[0]
        else:
            return None

        ua = _TIKTOK_UA
        proxies = get_requests_proxies()
        s = req.Session()
        s.headers["User-Agent"] = ua
        r = s.get(page_url, timeout=25, proxies=proxies)
        r.raise_for_status()
        m = re.search(
            r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>',
            r.text, re.S)
        if not m:
            _tiktok_log("no rehydration JSON")
            return None
        v = _tiktok_find_video(json.loads(m.group(1)))
        if not v:
            _tiktok_log("no playAddr in JSON")
            return None
        play = v.get("playAddr")
        if not play:
            _tiktok_log("empty playAddr")
            return None
        _tiktok_log(f"playAddr: {play[:80]}")

        desc = str(v.get("desc") or "").strip()
        vid = re.search(r"/video/(\d+)", page_url)
        title = f"tiktok_{vid.group(1)}" if vid else "tiktok_video"
        if desc:
            safe = re.sub(r'[\\/:*?"<>|\r\n]+', "_", desc).strip(" ._")[:80]
            if safe:
                title = safe

        out = os.path.join(dl_dir, f"UD_{title}.mp4")
        total = 0
        with s.get(play, stream=True, timeout=30, proxies=proxies,
                   headers={"Referer": "https://www.tiktok.com/"}) as resp:
            resp.raise_for_status()
            ct = resp.headers.get("Content-Type", "")
            if "text/html" in ct:
                _tiktok_log(f"got html not video: {ct}")
                return None
            with open(out, "wb") as f:
                for chunk in resp.iter_content(1 << 20):
                    if chunk:
                        f.write(chunk)
                        total += len(chunk)
                        if total > 500 * 1024 * 1024:
                            break
        if total < 1024:
            _tiktok_log(f"too small: {total}B")
            os.remove(out)
            return None
        with open(out, "rb") as f:
            head = f.read(12)
        if b"ftyp" not in head:
            _tiktok_log(f"not mp4: {head!r}")
            os.remove(out)
            return None
        _tiktok_log(f"done: {out} {total}B")
        return _safe_json({
            "success": True,
            "filename": os.path.basename(out),
            "path": out,
            "size_mb": round(total / 1048576, 2),
            "needs_remux": False,
        })
    except Exception as e:
        _tiktok_log(f"download failed: {type(e).__name__}: {str(e)[:200]}")
        return None


__all__ = [k for k in list(globals()) if k.startswith("_tiktok_") or k.startswith("_TIKTOK_")]
