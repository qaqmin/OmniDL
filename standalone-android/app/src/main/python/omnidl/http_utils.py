# OmniDL - Local Android Media Downloader
# Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
# Licensed under GNU AGPL v3.0
"""Shared HTTP download helpers with retry and Range resume support."""

import json
import os
import re
import time


def _dl_log(msg):
    try:
        print(f"[dl] {msg}", flush=True)
    except Exception:
        pass


def safe_json(obj):
    try:
        return json.dumps(obj, ensure_ascii=False)
    except Exception:
        return json.dumps({"success": False, "error": "JSON serialization failed"})


def requests_download_retry(url, filepath, headers, tries=3, progress_cb=None, resume=True, log_fn=None):
    """requests 流式下载，带重试 + Range 断点续传。

    resume=True 时：本地已有半截文件则带 Range 头续传（服务端须支持 Accept-Ranges，
    响应 206 续写 / 200 全量重写），避免大文件（4K 视频/HLS 整段）失败从头下。
    设备 SSL EOF 属瞬态网络抖动；续传后仍有校验：206 响应的 Content-Range 总量
    与已有文件大小对不上则弃用续传重下。"""
    import requests as req
    log = log_fn or _dl_log
    last_err = None
    for attempt in range(1, tries + 1):
        try:
            req_headers = dict(headers or {})
            existing = 0
            if resume and os.path.exists(filepath):
                existing = os.path.getsize(filepath)
                if existing > 0:
                    req_headers["Range"] = f"bytes={existing}-"
            resp = req.get(url, headers=req_headers, stream=True, timeout=30)
            resp.raise_for_status()
            if existing > 0:
                if resp.status_code == 206:
                    # 校验续传起点：Content-Range "bytes start-end/total"
                    cr = resp.headers.get("Content-Range", "")
                    m = re.search(r"bytes\s+(\d+)-(\d+)/(\d+)", cr)
                    if m and int(m.group(1)) != existing:
                        log(f"resume mismatch: server start={m.group(1)} local={existing}, restart")
                        existing = 0
                        resp.close()
                        # 弃用续传：本 attempt 内直接重取（不带 Range），不消耗重试次数
                        try:
                            resp = req.get(url, headers=headers, stream=True, timeout=30)
                            resp.raise_for_status()
                        except Exception:
                            raise
                elif resp.status_code == 200:
                    # 服务端不支持 Range，全量重写
                    log("resume unsupported (200), restart from 0")
                    existing = 0
            total = int(resp.headers.get("content-length", 0)) + existing
            done = existing
            with open(filepath, "ab" if existing else "wb") as f:
                for chunk in resp.iter_content(1 << 16):
                    f.write(chunk)
                    done += len(chunk)
                    if progress_cb and total:
                        try:
                            progress_cb(done, total)
                        except Exception:
                            pass
            return True
        except Exception as e:
            last_err = e
            log(f"download attempt {attempt}/{tries} failed: {type(e).__name__}: {str(e)[:120]}")
            # 保留半截文件供续传；仅 4xx 明确拒绝（403/404/410 等永久错误）时清掉
            try:
                if os.path.exists(filepath):
                    status = getattr(getattr(e, "response", None), "status_code", 0)
                    if status and status < 500:
                        os.remove(filepath)
            except Exception:
                pass
            if attempt < tries:
                time.sleep(2 * attempt)
    log(f"download gave up after {tries} tries: {type(last_err).__name__}: {str(last_err)[:160]}")
    return False
