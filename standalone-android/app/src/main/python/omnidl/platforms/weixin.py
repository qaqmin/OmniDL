# OmniDL - Local Android Media Downloader
# Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
# Licensed under GNU AGPL v3.0
"""WeChat article images & live-photo download pipeline."""

import hashlib
import html
import json
import os
import re
import time


from omnidl.http_utils import requests_download_retry as _requests_download_retry
from omnidl.runtime import get_requests_proxies


def _safe_json(obj):
    try:
        return json.dumps(obj, ensure_ascii=False)
    except Exception:
        return json.dumps({"success": False, "error": "JSON serialization failed"})


# ========== 微信图文/实况专管线（纯 Python） ==========
# mp.weixin.qq.com/s/{key} 图片消息页(share_image_content)的媒体数据在 HTML 内嵌
# JS 变量 picture_page_info_list 里(非标准 JSON: 值是 'xxx' * 1 形态,属性换行缩进)。
# 每张图 3 套 URL: cdn_url(mmbiz 压缩展示图) / watermark_info.cdn_url(水印版,忽略)
# / original_info.cdn_url(stodownload 无水印原图直链, show_original=true)。
# 实况图(Live Photo)额外有 live_photo.format_info[] 数组: format_id 0=原画 mp4
# (bcvideo.qpic.cn/..._live_*.f0.mp4), 10002/10003/10004=压缩档 — 取原画配对下载。
# 坑: URL 值含 \x26amp; 双重转义需解两次(unescape×2 后再 \x26amp;→&); dis_t 时效
# ~26 分钟,直接 GET 即可(实测 200, 无需 cookie/referer)。

_WX_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


def _wx_log(msg):
    print(f"[weixin] {msg}")


def _wx_unescape(u):
    """解 URL 转义: HTML 实体 ×2 + JS \x26amp; 字面量"""
    import html as _html
    u = _html.unescape(_html.unescape(u))
    return u.replace("\\x26amp;", "&").replace("\\x26;", "&").replace("\\x26", "&")


def _wx_extract_slice(text, start_kw, end_keys):
    """从 text 里 start_kw 起切到任一 end_keys 出现处（近似的数据段边界）"""
    s = text.find(start_kw)
    if s < 0:
        return None
    ends = [text.find(k, s + len(start_kw)) for k in end_keys]
    ends = [e for e in ends if e > 0]
    e = min(ends) if ends else s + 60000
    return text[s:e]


def _wx_unquote_js(val):
    """'xxx' * 1 / 'xxx' 形态的 JS 值 → Python str"""
    m = re.match(r"'([^']*)'", val.strip())
    return m.group(1) if m else ""


def _wx_parse_picture_list(html_text):
    """从图片消息页 HTML 抽 picture_page_info_list → [
       {cdn, width, height, original_url, original_size, live_mp4, live_size, live_duration}]"""
    html_text = html.unescape(html_text)
    # 数组段: 找 picture_page_info_list: [ ... ] 的匹配大括号
    m = re.search(r'picture_page_info_list\s*:\s*\[', html_text)
    if not m:
        return None, None, None
    i = m.end() - 1
    depth = 0
    for j in range(i, len(html_text)):
        c = html_text[j]
        if c == '[':
            depth += 1
        elif c == ']':
            depth -= 1
            if depth == 0:
                break
    else:
        return None, None, None
    seg = html_text[i:j + 1]

    # 按顶层大括号拆项
    items = []
    depth = 0
    cur = None
    for c in seg:
        if c == '{':
            depth += 1
            if depth == 1:
                cur = []
                continue
        if cur is not None:
            cur.append(c)
        if c == '}':
            depth -= 1
            if depth == 0 and cur is not None:
                items.append(''.join(cur))
                cur = None

    title = None
    mt = re.search(r"title\s*:\s*'([^']*)'", html_text)
    if mt:
        title = mt.group(1)

    pics = []
    for item in items:
        pic = {
            "cdn": "",
            "width": 0,
            "height": 0,
            "original_url": "",
            "original_size": 0,
            "live_mp4": "",
            "live_size": 0,
            "live_duration": 0,
        }
        mu = re.search(r"cdn_url\s*:\s*'([^']*)'", item)
        if mu:
            pic["cdn"] = _wx_unescape(mu.group(1))
        mw = re.search(r"width\s*:\s*'(\d+)'", item)
        mh = re.search(r"height\s*:\s*'(\d+)'", item)
        if mw:
            pic["width"] = int(mw.group(1))
        if mh:
            pic["height"] = int(mh.group(1))
        # original_info 块(含 stodownload 直链 + file_size)
        mo = re.search(r"original_info\s*:\s*\{(.*?)\}\s*,\s*\}", item, re.S)
        if not mo:
            mo = re.search(r"original_info\s*:\s*\{(.*?)\}", item, re.S)
        if mo:
            ob = mo.group(1)
            if "stodownload" in ob:
                ou = re.search(r"cdn_url\s*:\s*'([^']*)'", ob)
                fs = re.search(r"file_size\s*:\s*'(\d+)'", ob)
                if ou:
                    pic["original_url"] = _wx_unescape(ou.group(1))
                if fs:
                    pic["original_size"] = int(fs.group(1))
        # live_photo.format_info[] (实况视频档位)
        ml = re.search(r"live_photo\s*:\s*\{(.*?)\}\s*,\s*\}", item, re.S)
        if ml and "bcvideo" in ml.group(1):
            lb = ml.group(1)
            best = None
            for fu in re.finditer(
                    r"url\s*:\s*'(https://bcvideo[^']+)'\s*,\s*file_size\s*:\s*'(\d+)'\s*,\s*duration\s*:\s*'(\d+)'",
                    lb):
                # format_id 0 = 原画(最大/最清晰), 按 file_size 数值最大挑
                if best is None or int(fu.group(2)) > best[1]:
                    best = (fu.group(1), int(fu.group(2)), int(fu.group(3)))
            if best:
                pic["live_mp4"] = _wx_unescape(best[0])
                pic["live_size"] = int(best[1])
                pic["live_duration"] = int(best[2])
        pics.append(pic)

    return pics, title, None


def _wx_is_image_article(url):
    return "mp.weixin.qq.com" in url


def _wx_download(url, dl_dir, progress_callback=None):
    """微信图文图片消息: picture_page_info_list 解析 → 原图直下 + 实况 mp4 配对。
    返回 _safe_json 或 None(非图片消息/解析失败, 交给调用方降级)"""
    import requests as _req

    def _cb(done, total):
        if progress_callback and total:
            try:
                progress_callback(min(int(done * 99 / total), 99),
                                  f"{done}/{total} 项")
            except Exception:
                pass

    try:
        resp = _req.get(url, headers={"User-Agent": _WX_UA}, timeout=20, proxies=get_requests_proxies())
        resp.raise_for_status()
        pics, title, _ = _wx_parse_picture_list(resp.text)
        if not pics:
            _wx_log("no picture_page_info_list (可能非图片消息)")
            return None
        _wx_log(f"parsed {len(pics)} pics, title={title!r}")

        # 下载清单: 每张图 原图(优先)否则cdn图; 有实况再加 mp4
        jobs = []
        for i, p in enumerate(pics):
            if p["original_url"]:
                jobs.append((p["original_url"], f"orig_{i+1}.jpg", p["original_size"]))
            elif p["cdn"]:
                jobs.append((p["cdn"], f"img_{i+1}.jpg", 0))
            if p["live_mp4"]:
                jobs.append((p["live_mp4"], f"live_{i+1}.mp4", p["live_size"]))
        if not jobs:
            _wx_log("no downloadable media")
            return None

        safe_title = re.sub(r'[\\/*?:"<>|\s]+', "_", (title or "weixin"))[:40] or "weixin"
        files = []
        done = 0
        for u, name, _sz in jobs:
            ext = "mp4" if name.endswith(".mp4") else "jpg"
            out_file = os.path.join(dl_dir, f"UD_wx_{safe_title}_{name}")
            ok = _requests_download_retry(u, out_file,
                                          {"User-Agent": _WX_UA,
                                           # bcvideo 实况 mp4 强制校验 Referer (实测无 Referer 403)
                                           "Referer": "https://mp.weixin.qq.com/"},
                                          progress_cb=_cb)
            if ok:
                # 魔数校验
                with open(out_file, "rb") as f:
                    head = f.read(12)
                if ext == "mp4" and b"ftyp" not in head:
                    _wx_log(f"{name}: not mp4 {head!r}")
                    os.remove(out_file)
                elif ext == "jpg" and not head.startswith(b"\xff\xd8"):
                    _wx_log(f"{name}: not jpeg {head!r}")
                    os.remove(out_file)
                else:
                    files.append(out_file)
            else:
                _wx_log(f"{name}: download failed")
            done += 1
            _cb(done, len(jobs))

        if not files:
            return None
        total_size = sum(os.path.getsize(p) for p in files)
        if progress_callback:
            try:
                progress_callback(100, "完成")
            except Exception:
                pass
        _wx_log(f"ok: {len(files)} files, {total_size/1048576:.1f}MB")
        return _safe_json({
            "success": True,
            "filename": f"wx_{safe_title} ({len(files)}文件)",
            "path": files[0],
            "files": files,
            "size_mb": round(total_size / (1024 * 1024), 2),
            "note": "微信图文 original_info 无水印原图 + live_photo 实况 mp4",
        })
    except Exception as e:
        _wx_log(f"abort: {type(e).__name__}: {str(e)[:200]}")
        return None


def _wx_analyze(url):
    """识别阶段: 确认 weixin 图文形态即放行（与 TikTok/X 同款），真实解析留给下载阶段"""
    if not _wx_is_image_article(url):
        return None
    return _safe_json({
        "success": True,
        "title": "微信图文图片",
        "duration": 0,
        "uploader": "",
        "thumbnail": "",
        "formats_count": 1,
        "ext": "jpg",
    })



__all__ = [k for k in list(globals()) if k.startswith("_wx_") or k.startswith("_WX_")]
