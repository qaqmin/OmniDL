# OmniDL - Local Android Media Downloader
# Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
# Licensed under GNU AGPL v3.0
"""X (Twitter) download pipeline via fxtwitter open API."""

import json
import os
import re

from omnidl.http_utils import requests_download_retry as _requests_download_retry
from omnidl.runtime import get_requests_proxies


def _safe_json(obj):
    try:
        return json.dumps(obj, ensure_ascii=False)
    except Exception:
        return json.dumps({"success": False, "error": "JSON serialization failed"})

# ========== X (Twitter) 专管线（纯 Python，fxtwitter 开放 API 变体链） ==========
# x.com/{user}/status/{id} → api.fxtwitter.com/{user}/status/{id}（免登录开放 API，
# 年龄限制帖也能拿全变体，官方 logged-out 页面只给 BlurredMediaTombstone）→
# 视频帖：formats 里挑 bitrate 最高的 h264 mp4 直链（video.twimg.com 裸 GET 200，
# 无 cookie/referer 要求）→ requests 直下完整 MP4（h264+aac 已拼好，needs_remux=False）；
# 图片帖：photos 直链批量下载。guest token GraphQL 对年龄限制帖返回 tombstone（实测），
# fxtwitter 是唯一免登录全量源。失败降级 yt-dlp。

_XTW_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


def _xtw_log(msg):
    try:
        print(f"[xtw] {msg}", flush=True)
    except Exception:
        pass


def _xtw_extract(url):
    """x.com/twitter.com 帖子 URL → (user, tweet_id)；非帖子形态返回 None"""
    m = re.search(r'(?:x|twitter)\.com/([A-Za-z0-9_]{4,20})/status(?:es)?/(\d{10,})', url)
    return (m.group(1), m.group(2)) if m else None


def _xtw_fetch_tweet(user, tid):
    """fxtwitter API 拉帖子 JSON（带重试），返回 dict 或 None"""
    import requests as req
    import time
    api = f"https://api.fxtwitter.com/{user}/status/{tid}"
    for i in range(3):
        try:
            r = req.get(api, headers={"User-Agent": _XTW_UA, "Accept": "application/json"},
                        timeout=20, proxies=get_requests_proxies())
            if r.status_code == 200:
                d = r.json()
                tweet = d.get("tweet") or {}
                if tweet:
                    return tweet
                _xtw_log(f"fetch {i+1}: api ok but no tweet ({d.get('message')})")
            else:
                _xtw_log(f"fetch {i+1}: HTTP {r.status_code}")
        except Exception as e:
            _xtw_log(f"fetch {i+1} failed: {type(e).__name__}: {str(e)[:100]}")
        time.sleep(1.5)
    return None


def _xtw_pick_best_video(tweet):
    """视频帖 → bitrate 最高的 h264 mp4 直链（bytevc1=h265 勿选，MediaMuxer 不支持）"""
    media = tweet.get("media") or {}
    best_url, best_br = "", -1
    for v in (media.get("videos") or []):
        for f in (v.get("formats") or []):
            if not isinstance(f, dict):
                continue
            if f.get("container") != "mp4":
                continue
            codec = str(f.get("codec") or "")
            if codec and not codec.startswith("h264"):
                continue
            br = int(f.get("bitrate") or 0)
            if br > best_br:
                best_br, best_url = br, f.get("url") or ""
    if not best_url:
        # 兜底：videos[].url（fxtwitter 顶层默认直链）
        for v in (media.get("videos") or []):
            u = v.get("url") or ""
            if u and ".mp4" in u:
                best_url = u
                break
    return best_url or None


def _xtw_download(url, dl_dir, progress_callback=None):
    """X (Twitter) 主入口：fxtwitter 变体链 → 直链下载。
    视频帖返回 needs_remux=False 的完整 MP4；图片帖批量下载（files 数组）。
    失败返回 None 降级 yt-dlp。"""
    _xtw_log(f"enter: url={url[:80]}")
    try:
        import requests as req
        from urllib.parse import urlparse

        ids = _xtw_extract(url)
        if not ids:
            _xtw_log("abort: not a tweet url")
            return None
        user, tid = ids

        tweet = _xtw_fetch_tweet(user, tid)
        if not tweet:
            return None
        media = tweet.get("media") or {}
        all_media = media.get("all") or []
        is_video = any((m or {}).get("type") == "video" or "video" in ((m or {}).get("format") or "")
                       for m in all_media)

        def _cb(done, total):
            if progress_callback and total:
                try:
                    progress_callback(min(int(done * 99 / total), 99), f"{done/1048576:.1f}MB")
                except Exception:
                    pass

        author = ((tweet.get("author") or {}).get("screen_name")) or user

        if is_video:
            video_url = _xtw_pick_best_video(tweet)
            if not video_url:
                _xtw_log("abort: no h264 mp4 variant")
                return None
            _xtw_log(f"video: {video_url[:90]}")
            title = f"xtw_{author}_{tid}"
            desc = str(tweet.get("text") or "").strip()
            if desc:
                safe = re.sub(r'[\r\n]+', ' ', desc).strip(" ._")[:60]
                if safe:
                    title = safe
            safe_title = re.sub(r'[\\/*?:"<>|\s]+', "_", title)[:60] or f"xtw_{tid}"
            out_file = os.path.join(dl_dir, f"UD_{safe_title}.mp4")
            if not _requests_download_retry(video_url, out_file,
                                            {"User-Agent": _XTW_UA,
                                             "Referer": "https://x.com/"},
                                            progress_cb=_cb):
                return None
            if progress_callback:
                try:
                    progress_callback(100, "处理中...")
                except Exception:
                    pass
            size = os.path.getsize(out_file)
            if size < 100 * 1024:
                _xtw_log(f"file too small ({size}B), suspected risk response")
                try:
                    os.remove(out_file)
                except Exception:
                    pass
                return None
            # 验证 MP4 魔数
            with open(out_file, "rb") as f:
                head = f.read(12)
            if b"ftyp" not in head:
                _xtw_log(f"not mp4: {head!r}")
                os.remove(out_file)
                return None
            _xtw_log(f"ok: {size/1048576:.1f}MB direct mp4 (muxed)")
            return _safe_json({
                "success": True,
                "needs_remux": False,  # twimg 服务端已拼好音轨
                "filename": f"{safe_title}.mp4",
                "path": out_file,
                "size_mb": round(size / (1024 * 1024), 2),
                "note": "X (Twitter) fxtwitter 直链 (h264 mp4)",
            })

        # 图片帖：photos 批量下载（走现有 files 数组协议）
        photos = [m.get("url") for m in all_media
                  if (m or {}).get("type") == "photo" and m.get("url")]
        if not photos:
            _xtw_log("abort: no media (text-only tweet)")
            return None
        _xtw_log(f"photos: {len(photos)}")
        downloaded = []
        for i, purl in enumerate(photos):
            if purl.startswith("//"):
                purl = "https:" + purl
            ext = "jpg"
            if ".png" in purl.lower():
                ext = "png"
            elif ".webp" in purl.lower():
                ext = "webp"
            fp = os.path.join(dl_dir, f"UD_xtw_{author}_{tid}_{i+1}.{ext}")
            try:
                resp = req.get(purl, headers={"User-Agent": _XTW_UA},
                               stream=True, timeout=30, proxies=get_requests_proxies())
                resp.raise_for_status()
                with open(fp, "wb") as f:
                    for chunk in resp.iter_content(1 << 16):
                        f.write(chunk)
                downloaded.append(fp)
            except Exception as e:
                _xtw_log(f"photo {i+1} failed: {type(e).__name__}: {str(e)[:80]}")
            if progress_callback:
                try:
                    progress_callback(min(int((i + 1) * 99 / len(photos)), 99),
                                      f"{i+1}/{len(photos)} 图")
                except Exception:
                    pass
        if not downloaded:
            return None
        total_size = sum(os.path.getsize(p) for p in downloaded)
        return _safe_json({
            "success": True,
            "filename": f"xtw_{author}_{tid} ({len(downloaded)}张图)",
            "path": downloaded[0],
            "files": downloaded,
            "size_mb": round(total_size / (1024 * 1024), 2),
            "note": "X (Twitter) fxtwitter 图片直链",
        })
    except Exception as e:
        _xtw_log(f"abort: unexpected {type(e).__name__}: {str(e)[:200]}")
        return None


_TIKTOK_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36"


def _tiktok_log(msg):
    print(f"[tiktok] {msg}")


def _tiktok_shortlink_resolve(url):
    """vt.tiktok.com 短链逐跳 302（最多 5 跳），返回最终页面 URL；失败原样返回"""
    import requests as req
    cur = url
    try:
        for _ in range(5):
            r = req.get(cur, headers={"User-Agent": _TIKTOK_UA},
                        allow_redirects=False, stream=True, timeout=15,
                        proxies=get_requests_proxies())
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



__all__ = [k for k in list(globals()) if k.startswith("_xtw_") or k.startswith("_XTW_") or k.startswith("_twitter_")]
