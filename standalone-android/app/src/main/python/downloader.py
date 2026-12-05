# OmniDL - Local Android Media Downloader
# Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
# Licensed under GNU AGPL v3.0
__author__ = "qaqmin"
__repo__ = "https://github.com/qaqmin/OmniDL"

"""
万能下载器 - Android 端 Python 下载引擎
通过 Chaquopy 在 Android 上直接运行 yt-dlp
"""

import sys
import json
import os
import re
import html
import hashlib
import tempfile
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# ========== SSL 修复 ==========

def _fix_ssl():
    try:
        import certifi
        os.environ['SSL_CERT_FILE'] = certifi.where()
        os.environ['REQUESTS_CA_BUNDLE'] = certifi.where()
    except Exception:
        pass
_fix_ssl()


# ========== 模拟器侧代理探测（missav 直连拿错证书，PC 代理可达） ==========
# 模拟器 NAT 网络直连部分站点（missav CDN）被下发错证书；PC 走 Fake-IP 代理正常。
# 模拟器到 PC = 10.0.2.2。探测 10.0.2.2:6789（Clash 混合端口）可达则
# 设置环境变量让 requests 全局走 PC 代理（Chaquopy 侧 requests 读环境变量）。

def _fix_proxy():
    try:
        import socket
        s = socket.create_connection(("10.0.2.2", 6789), timeout=2)
        s.close()
        # TCP 可连不代表代理可用（PC 上 Clash 若监听 0.0.0.0:6789，10.0.2.2 会被
        # 路由到本机端口，requests 经它全挂）。必须实际经代理请求验证再启用。
        import requests as _req
        import urllib3
        urllib3.disable_warnings()
        _req.get("https://www.google.com/", proxies={
            "http": "http://10.0.2.2:6789", "https": "http://10.0.2.2:6789"},
            timeout=8, verify=False)
        os.environ['http_proxy'] = 'http://10.0.2.2:6789'
        os.environ['https_proxy'] = 'http://10.0.2.2:6789'
        print("[proxy] emulator -> PC 10.0.2.2:6789 enabled", flush=True)
    except Exception:
        pass  # PC/真机环境无此网关或代理不可用，直连
# 守护线程执行模块级代理探测（Tester 第4轮：模拟器网络异常时探测阻塞可拖死
# Chaquopy 模块导入 → 识别按钮无响应；daemon 线程跑探测不阻塞导入主链路）。
# P2④: daemon 竞态——首次识别可能早于探测完成而未走代理。探测线程 join(3)：
# 首次 import downloader 的调用（Kotlin 守护线程内）有界等待 3s，探测完成后再执行；
# 探测本身 timeout=2+8 有界，3s join 只等 TCP 探测段，不会拖死识别链路。
def _is_android_emulator():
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

import threading as _threading
if _is_android_emulator():
    _t = _threading.Thread(target=_fix_proxy, daemon=True)
    _t.start()
    _t.join(3.0)  # 有界等待探测（P2④：首次识别前代理已就绪/已定性不可用）

# ========== Cookies (通过 Kotlin 桥接，主线程安全) ==========

def _get_cookies(domain):
    """安全获取 cookies——通过 Kotlin 桥接在主线程执行"""
    try:
        from com.min0777.universaldownloader import MyApp
        return MyApp.getCookiesSafe(domain)
    except Exception:
        return ""


def _douyin_ytdlp_opts(opts):
    """抖音 yt-dlp 降级路径注入 WebView cookie（DouyinIE 要求 fresh cookies）"""
    ck = _get_cookies("douyin.com") or ""
    if ck:
        opts["http_headers"] = dict(opts.get("http_headers") or {}, Cookie=ck)
    return opts


def _bili_cookie_value(name):
    """从 WebView cookie 存储取指定 B站 cookie 值"""
    c = _get_cookies("bilibili.com")
    if not c:
        return ""
    for item in c.split(';'):
        item = item.strip()
        if item.startswith(name + "="):
            return item.partition('=')[2].strip()
    return ""


def _bili_extract_ids(url):
    """BV/av 号 → (aid, cid, title)。走 B站公开 view API，多 P 取第一 P。"""
    try:
        import requests as req
        bv = re.search(r'BV[a-zA-Z0-9]+', url)
        if bv:
            api = f"https://api.bilibili.com/x/web-interface/view?bvid={bv.group(0)}"
        else:
            av = re.search(r'av(\d+)', url, re.IGNORECASE)
            if not av:
                return None
            api = f"https://api.bilibili.com/x/web-interface/view?aid={av.group(1)}"
        resp = req.get(api, headers={
            "User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36",
            "Referer": "https://www.bilibili.com/",
        }, timeout=15)
        data = resp.json()
        if data.get("code") != 0:
            return None
        d = data.get("data") or {}
        aid = d.get("aid")
        pages = d.get("pages") or []
        cid = pages[0].get("cid") if pages else None
        title = str(d.get("title") or "bilibili")[:60]
        if aid and cid:
            return int(aid), int(cid), title
    except Exception:
        pass
    return None


def _bili_log(msg):
    """降级可观测性：print 进 stdout，Chaquopy 会桥接到 logcat（tag: python.stdout）"""
    try:
        print(f"[bili4k] {msg}", flush=True)
    except Exception:
        pass


def _requests_download_retry(url, filepath, headers, tries=3, progress_cb=None, resume=True):
    """requests 流式下载，带重试 + Range 断点续传。

    resume=True 时：本地已有半截文件则带 Range 头续传（服务端须支持 Accept-Ranges，
    响应 206 续写 / 200 全量重写），避免大文件（4K 视频/HLS 整段）失败从头下。
    设备 SSL EOF 属瞬态网络抖动；续传后仍有校验：206 响应的 Content-Range 总量
    与已有文件大小对不上则弃用续传重下。"""
    import requests as req
    import time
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
                        _bili_log(f"resume mismatch: server start={m.group(1)} local={existing}, restart")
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
                    _bili_log(f"resume unsupported (200), restart from 0")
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
            _bili_log(f"download attempt {attempt}/{tries} failed: {type(e).__name__}: {str(e)[:120]}")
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
    _bili_log(f"download gave up after {tries} tries: {type(last_err).__name__}: {str(last_err)[:160]}")
    return False


def _bili_4k(url, dl_dir, progress_callback=None):
    """
    B站 web playurl 4K 路径（bilibili + 目标 qn>=120 + yt-dlp 无高画质流时触发）:
    web playurl API（SESSDATA cookie + qn=120 + fourk=1 + fnval=16）拿 DASH 双流直链
    → requests 带 Referer 下载（含重试） → needs_remux 交现有 FFmpegKit 管线。
    SESSDATA 即 web 端合法凭证（4K 需 VIP 账号）；无登录态/拿不到 4K 流一律返回 None，
    调用方降级回 yt-dlp 旧路径。所有降级分支均打日志（logcat 可见）。
    """
    _bili_log(f"enter: url={url[:80]}")
    try:
        import requests as req

        ids = _bili_extract_ids(url)
        if not ids:
            _bili_log("abort: extract aid/cid failed (view API)")
            return None
        aid, cid, title = ids

        sessdata = _bili_cookie_value("SESSDATA")
        if not sessdata:
            _bili_log("abort: no SESSDATA (not logged in)")
            return None  # 无登录态，web playurl 4K 必失败，尽早降级
        buvid = _bili_cookie_value("buvid3")

        api = "https://api.bilibili.com/x/player/playurl"
        params = {"avid": aid, "cid": cid, "qn": 120, "fnval": 16, "fourk": 1}
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Referer": "https://www.bilibili.com/",
            "Origin": "https://www.bilibili.com",
        }
        cookies = {"SESSDATA": sessdata}
        if buvid:
            cookies["buvid3"] = buvid
        resp = req.get(api, params=params, headers=headers, cookies=cookies, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") != 0:
            _bili_log(f"abort: playurl api code={data.get('code')} msg={str(data.get('message'))[:80]}")
            return None
        d = data.get("data") or {}
        dash = d.get("dash") or {}
        videos = dash.get("video") or []
        audios = dash.get("audio") or []
        # 仅接受 qn=120 的视频流（API 在无 4K 权限/片源时会静默降档到 1080，
        # 此时 dash.video 里没有 id==120，直接降级交 yt-dlp，绝不把低清流标成 4K）
        v4k = [v for v in videos if int(v.get("id") or 0) == 120]
        if not v4k:
            ids_avail = sorted({int(v.get("id") or 0) for v in videos})
            _bili_log(f"abort: no qn=120 stream, available={ids_avail}")
            return None

        def _bw(v):
            try:
                return int(v.get("bandwidth") or 0)
            except Exception:
                return 0

        v = max(v4k, key=_bw)
        v_url = v.get("baseUrl") or v.get("base_url") or ""
        if audios:
            a = max(audios, key=_bw)
            a_url = a.get("baseUrl") or a.get("base_url") or ""
        else:
            a_url = ""
        if not v_url or not a_url:
            _bili_log(f"abort: empty stream url (v={bool(v_url)} a={bool(a_url)})")
            return None

        safe_title = re.sub(r'[\\/*?:"<>|]', '', title) or f"bili_{aid}"
        dl_headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Referer": "https://www.bilibili.com/",
            "Origin": "https://www.bilibili.com",
        }

        v_file = os.path.join(dl_dir, f"UD_{safe_title}_video.m4s")
        a_file = os.path.join(dl_dir, f"UD_{safe_title}_audio.m4s")

        def _report(done, total, base_pct, span_pct):
            if progress_callback and total:
                pct = base_pct + int(done * span_pct / total)
                try:
                    progress_callback(min(pct, 99), f"{done/1048576:.1f}MB")
                except Exception:
                    pass

        _bili_log("downloading video stream (4K)...")
        if not _requests_download_retry(v_url, v_file, dl_headers, tries=3,
                                        progress_cb=lambda dn, tt: _report(dn, tt, 0, 70)):
            return None  # 视频流重试耗尽 → 降级
        _bili_log("downloading audio stream...")
        if not _requests_download_retry(a_url, a_file, dl_headers, tries=3,
                                        progress_cb=lambda dn, tt: _report(dn, tt, 70, 29)):
            return None  # 音频流重试耗尽 → 降级
        if progress_callback:
            try:
                progress_callback(100, "处理中...")
            except Exception:
                pass

        v_size = os.path.getsize(v_file)
        a_size = os.path.getsize(a_file)
        if v_size < 100 * 1024:
            _bili_log(f"abort: video stream too small ({v_size}B), suspected risk-control")
            return None  # 流过小，疑似风控/无效响应
        total = v_size + a_size
        _bili_log(f"ok: v={v_size/1048576:.1f}MB a={a_size/1048576:.1f}MB")
        return _safe_json({
            "success": True, "needs_remux": True,
            "filename": safe_title,
            "path": v_file, "files": [v_file, a_file],
            "size_mb": round(total / (1024 * 1024), 2),
            "note": f"B站 4K 流(web playurl qn=120)",
        })
    except Exception as e:
        _bili_log(f"abort: unexpected {type(e).__name__}: {str(e)[:200]}")
        return None  # 任何异常 → 降级回 yt-dlp 旧路径


# ========== 91porna 专管线（纯 Python，双层 packer + HLS/AES-128） ==========
# 详情页(video_key=N) → 尾部 inline script 为 Dean Edwards packer 混淆
# → 解包取 /index/detail_play?...&u=<加密串>&t=<now/2100> → 返回第二层 packer
# → 解包取 m3u8 直链(yd-hls.*.cn, 带 auth_key) → AES-128 加密 ts 分片(key/IV 在 m3u8 内)
# → 解密 concat → ffmpeg/FFmpegKit remux MP4。无需登录/无需额外请求头。

_PORNA_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36"
_B62 = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _porna_log(msg):
    try:
        print(f"[porna] {msg}", flush=True)
    except Exception:
        pass


def _porna_unpack(source):
    """Dean Edwards packer 解包：eval(function(p,a,c,k,e,d){...})('PAYLOAD',radix,count,'KEYS'.split('|'),0,{}))
    纯 Python 实现，返回解包后的 JS；非 packer 输入原样返回。
    注意：payload/keys 需按「end 标记往前定位」解析——naive 的 .*? 会跨多个 packer 错位。"""
    end = source.rfind(".split('|'),0,{}))")
    if end < 0:
        return None
    seg = source[max(0, end - 15000):end]
    mm = list(re.finditer(r"',(\d+),(\d+),'", seg))
    if not mm:
        return None
    radix = int(mm[-1].group(1))
    keys = seg[mm[-1].end():]
    payload = seg[:mm[-1].start()]
    ps = payload.rfind("}('")
    if ps < 0:
        return None
    payload = payload[ps + 3:]
    def _e(c):
        return ('' if c < radix else _e(c // radix)) + (
            _B62[c % radix] if c % radix < 36 else chr(c % radix + 29))
    k = keys.split('|')
    d = {_e(i): (k[i] or _e(i)) for i in range(len(k))}
    return re.sub(r'\b\w+\b', lambda m: d.get(m.group(0), m.group(0)), payload)


def _porna_get(url, referer=None, tries=3):
    """GET 带重试（站点 SSL EOF 属瞬态抖动），返回 text 或 None"""
    import requests as req
    import time
    headers = {"User-Agent": _PORNA_UA, "Accept-Language": "zh-CN,zh;q=0.9"}
    if referer:
        headers["Referer"] = referer
    for i in range(tries):
        try:
            r = req.get(url, headers=headers, timeout=20, verify=False)
            if r.status_code == 200:
                return r.text
            _porna_log(f"get {i+1}/{tries}: HTTP {r.status_code}")
        except Exception as e:
            _porna_log(f"get {i+1}/{tries} failed: {type(e).__name__}: {str(e)[:100]}")
        time.sleep(1.5)
    return None


def _porna_detail_page(url):
    """详情页 403 时先访问首页预热再重试（首页 200 后同 session 详情页即通）"""
    import requests as req
    headers = {"User-Agent": _PORNA_UA, "Referer": "https://91porna.com/"}
    r = req.get(url, headers=headers, timeout=20, verify=False)
    if r.status_code == 200:
        return r.text
    # 预热：首页 + 详情页同 session 重试
    s = req.Session()
    s.verify = False
    s.headers.update({"User-Agent": _PORNA_UA, "Referer": "https://91porna.com/"})
    s.get("https://91porna.com/", timeout=20)
    r2 = s.get(url, timeout=20)
    return r2.text if r2.status_code == 200 else None


def _porna_extract_play_js(detail_html, detail_url):
    """从详情页解第一层 packer，拿 detail_play 接口 URL"""
    # video_key 详情页尾部 inline script 含 document.write("<script src=\"/index/detail_play?...\")
    # 加密 u 参数在第一层 packer payload 内
    import time
    from urllib.parse import quote
    unpacked = None
    for m in re.finditer(r'eval\(function\(p,a,c,k,e,d\)', detail_html):
        # 取该 eval 起点之后 6000 字符作为 packer 候选
        seg = detail_html[m.start():m.start() + 15000]
        u = _porna_unpack(seg)
        if u and 'detail_play' in u:
            unpacked = u
            break
    if not unpacked:
        _porna_log("abort: packer1 no detail_play")
        return None
    # 解包后 u 参数形如 u="+J("17")+"，加密串是 keys 中的字面量 token。
    # 直接从原始 packer keys 里找 64 位 hex 串（加密 u）更稳。
    mu = re.search(r'"([0-9a-f]{64,200})"', unpacked)
    if not mu:
        # 兜底：原始 HTML 中 detail_play packer 附近的 hex 长串
        mu = re.search(r'encodeURIComponent\("([0-9a-f]{64,200})"\)', unpacked)
    if not mu:
        _porna_log("abort: no encrypted u param")
        return None
    u_param = mu.group(1)
    t_param = str(int(time.time() / 1000 / 2100))
    base = detail_url.split("?")[0]
    origin = "/".join(detail_url.split("/")[:3])
    play_url = (f"{origin}/index/detail_play?img=%2F&ads=&u={quote(u_param)}"
                f"&h=&t={t_param}")
    return play_url


def _porna_extract_m3u8(play_html):
    """从 detail_play 响应解第二层 packer，拿 m3u8 直链"""
    if "_dx_hevc_url" in play_html:
        # hevc_url 变量在 packer 之外，先直取
        hevc = re.search(r'_dx_hevc_url="([^"]*)"', play_html)
        hevc_url = hevc.group(1) if hevc else ""
        if hevc_url:
            _porna_log(f"hevc available: {hevc_url[:80]}")
    unpacked = _porna_unpack(play_html)
    if not unpacked:
        _porna_log("abort: packer2 unpack failed")
        return None
    m = re.search(r'https://[^\s\'"]+\.m3u8\?[^\s\'"]+', unpacked)
    return m.group(0) if m else None


def _porna_parse_m3u8(text, base_url):
    """m3u8 → (segments, key_url, iv_hex)。segments 为完整 URL 列表"""
    segs, key_url, iv_hex = [], None, None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXT-X-KEY"):
            mk = re.search(r'URI="([^"]+)"', line)
            mi = re.search(r'IV=0x([0-9a-fA-F]+)', line)
            if mk: key_url = mk.group(1)
            if mi: iv_hex = mi.group(1)
        elif line and not line.startswith("#"):
            if not line.startswith("http"):
                from urllib.parse import urljoin
                line = urljoin(base_url, line)
            segs.append(line)
    return segs, key_url, iv_hex


def _porna_aes_decrypt(data, key, iv):
    """AES-128-CBC 解密 + 去 PKCS7 padding；安卓端走 javax.crypto，PC 端 pycryptodome"""
    try:
        from Crypto.Cipher import AES
        cipher = AES.new(key, AES.MODE_CBC, iv)
        dec = cipher.decrypt(data[:len(data) // 16 * 16])
    except ImportError:
        from javax.crypto import Cipher
        from javax.crypto.spec import SecretKeySpec, IvParameterSpec
        c = Cipher.getInstance("AES/CBC/PKCS5Padding")
        c.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), IvParameterSpec(iv))
        dec = c.doFinal(bytearray(data))
    pad = dec[-1]
    if 1 <= pad <= 16:
        dec = dec[:-pad]
    return bytes(dec)


def _porna_download_hls(m3u8_url, dl_dir, safe_title, progress_callback=None):
    """下载 m3u8（AES 解密每段）→ concat TS → ffmpeg remux MP4
    返回 needs_remux JSON（files=[ts]），或 None 降级"""
    import time
    text = _porna_get(m3u8_url, referer="https://91porna.com/")
    if not text or "#EXTM3U" not in text:
        _porna_log("abort: m3u8 fetch failed")
        return None
    segs, key_url, iv_hex = _porna_parse_m3u8(text, m3u8_url)
    if not segs:
        _porna_log("abort: no segments")
        return None
    _porna_log(f"m3u8: {len(segs)} segments, encrypted={bool(key_url)}")

    import requests as req
    s = req.Session()
    s.verify = False
    s.headers.update({"User-Agent": _PORNA_UA, "Referer": "https://91porna.com/"})
    key = None
    iv = bytes.fromhex(iv_hex) if iv_hex else b"\x00" * 16
    if key_url:
        rk = s.get(key_url, timeout=20)
        if rk.status_code != 200 or len(rk.content) != 16:
            _porna_log(f"abort: key fetch {rk.status_code} len={len(rk.content)}")
            return None
        key = rk.content

    ts_file = os.path.join(dl_dir, f"UD_{safe_title}.ts")
    total = len(segs)
    with open(ts_file, "wb") as f:
        for i, seg in enumerate(segs):
            for attempt in range(3):
                try:
                    r = s.get(seg, timeout=30)
                    if r.status_code == 200 and len(r.content) > 0:
                        break
                except Exception as e:
                    if attempt == 2:
                        _porna_log(f"seg {i} failed: {type(e).__name__}")
                        return None
                time.sleep(1)
            else:
                return None
            data = r.content
            if key:
                data = _porna_aes_decrypt(data, key, iv)
            f.write(data)
            if progress_callback and total:
                try:
                    progress_callback(min(int((i + 1) * 99 / total), 99), f"{i+1}/{total} 分片")
                except Exception:
                    pass

    size = os.path.getsize(ts_file)
    if size < 100 * 1024:
        _porna_log(f"abort: ts too small ({size}B)")
        try: os.remove(ts_file)
        except Exception: pass
        return None
    _porna_log(f"ok: {size/1048576:.1f}MB")
    if progress_callback:
        try: progress_callback(100, "处理中...")
        except Exception: pass
    return _safe_json({
        "success": True, "needs_remux": True,
        "filename": safe_title, "path": ts_file, "files": [ts_file],
        "size_mb": round(size / (1048576), 2),
        "note": "91porna HLS (AES-128 解密)",
    })


def _porna_download(url, dl_dir, progress_callback=None):
    """91porna 主入口：detail 页 → packer×2 → m3u8 → HLS 下载。失败返回 None 降级 yt-dlp"""
    _porna_log(f"enter: url={url[:80]}")
    try:
        kv = re.search(r'video_key=(\d+)', url)
        if not kv:
            _porna_log("abort: no video_key")
            return None
        # 1. 详情页
        html = _porna_detail_page(url)
        if not html:
            _porna_log("abort: detail page fetch failed")
            return None
        # 2. 第一层 packer → detail_play URL
        play_url = _porna_extract_play_js(html, url)
        if not play_url:
            return None
        _porna_log(f"detail_play: {play_url[:100]}")
        # 3. 第二层 packer → m3u8
        play_html = _porna_get(play_url, referer=url)
        if not play_html:
            _porna_log("abort: detail_play fetch failed")
            return None
        m3u8_url = _porna_extract_m3u8(play_html)
        if not m3u8_url:
            return None
        _porna_log(f"m3u8: {m3u8_url[:100]}")
        # 4. 标题
        title = "porna_" + kv.group(1)
        mt = re.search(r'<title>(.*?)</title>', html, re.S)
        if mt:
            t = mt.group(1).strip().split(" - ")[0]
            if t:
                title = t
        safe_title = re.sub(r'[\\/*?:"<>|]', '', title)[:60] or f"porna_{kv.group(1)}"
        # 5. HLS 下载
        return _porna_download_hls(m3u8_url, dl_dir, safe_title, progress_callback)
    except Exception as e:
        _porna_log(f"abort: unexpected {type(e).__name__}: {str(e)[:200]}")
        return None


# ========== missav 专管线（纯 Python，单层 packer + surrit HLS 无加密） ==========
# 详情页(missav.ws/cn/xxx) → 页内 eval(function(p,a,c,k,e,d)...) 单层 packer（radix=16
# 简单版 e(c)=c.toString(a)）→ 解出 surrit.com/<uuid>/{playlist,720p,1080p}/video.m3u8
# → 分片名为 videoN.jpeg（伪扩展名 ts，无加密）→ concat → remux MP4。无需登录。
# surrit SSL EOF 属瞬态抖动，分片下载必须带重试。

_MISSAV_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36"


def _missav_log(msg):
    try:
        print(f"[missav] {msg}", flush=True)
    except Exception:
        pass


def _missav_unpack(source):
    """missav 单层 packer 解包：eval(function(p,a,c,k,e,d){e=function(c){return c.toString(a)}...})
    简单版（index 索引直接 toString(radix)），与 Dean Edwards 完整版不同。
    按「end 标记往前定位」解析（payload 含 \\' 转义时整体正则会匹配失败）。
    返回解包后的 JS；非 packer 输入返回 None。"""
    end = source.rfind(".split('|'),0,{}))")
    if end < 0:
        return None
    pre = source[:end]
    markers = list(re.finditer(r"',(\d+),(\d+),'", pre))
    if not markers:
        return None
    mm = markers[-1]
    radix = int(mm.group(1))
    keys = pre[mm.end():]
    payload = pre[:mm.start()]
    ps = payload.rfind("}('")
    if ps < 0:
        return None
    payload = payload[ps + 3:]
    def _e(c):
        digits = "0123456789abcdefghijklmnopqrstuvwxyz"
        if c == 0:
            return "0"
        out = ""
        while c:
            out = digits[c % radix] + out
            c //= radix
        return out
    k = keys.split('|')
    d = {_e(i): (k[i] if i < len(k) else _e(i)) for i in range(max(len(k), radix))}
    return re.sub(r'\b\w+\b', lambda m: d.get(m.group(0), m.group(0)), payload)


def _missav_get(url, referer=None, tries=4):
    """GET 带重试（missav/surrit SSL EOF 属瞬态抖动），返回 text 或 None"""
    import requests as req
    import time
    headers = {"User-Agent": _MISSAV_UA, "Accept-Language": "zh-CN,zh;q=0.9"}
    if referer:
        headers["Referer"] = referer
    for i in range(tries):
        try:
            r = req.get(url, headers=headers, timeout=25, verify=False)
            if r.status_code == 200:
                return r.text
            _missav_log(f"get {i+1}/{tries}: HTTP {r.status_code}")
        except Exception as e:
            _missav_log(f"get {i+1}/{tries} failed: {type(e).__name__}: {str(e)[:100]}")
        time.sleep(1.5)
    return None


def _missav_extract_m3u8(detail_html):
    """从详情页解单层 packer，拿 m3u8 直链（1080p 优先 → 720p → playlist）"""
    m = re.search(r'eval\(function\(p,a,c,k,e,d\)', detail_html)
    if not m:
        _missav_log("abort: no packer")
        return None
    # 从 eval 起点开始截取 packer 完整结构
    seg = detail_html[m.start():m.start() + 15000]
    unpacked = _missav_unpack(seg)
    if not unpacked:
        _missav_log("abort: packer unpack failed")
        return None
    urls = re.findall(r'https://[^\s\'"]+\.m3u8', unpacked)
    if not urls:
        _missav_log(f"abort: no m3u8 in unpacked: {unpacked[:150]}")
        return None
    # 1080p 优先 → 720p → playlist
    for prefer in ("1080p", "720p"):
        for u in urls:
            if prefer in u:
                return u
    return urls[0]


def _missav_parse_m3u8(text, base_url):
    """m3u8 → segments（完整 URL 列表；分片伪扩展名 .jpeg 实为 ts）"""
    from urllib.parse import urljoin
    segs = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            if not line.startswith("http"):
                line = urljoin(base_url, line)
            segs.append(line)
    return segs


def _missav_download_hls(m3u8_url, dl_dir, safe_title, progress_callback=None):
    """下载 m3u8 分片（无加密）→ concat TS → FFmpegKit remux MP4
    返回 needs_remux JSON（files=[ts]），或 None 降级"""
    import time
    text = _missav_get(m3u8_url, referer="https://missav.ws/")
    if not text or "#EXTM3U" not in text:
        _missav_log("abort: m3u8 fetch failed")
        return None
    segs = _missav_parse_m3u8(text, m3u8_url)
    if not segs:
        _missav_log("abort: no segments")
        return None
    _missav_log(f"m3u8: {len(segs)} segments (no encryption)")

    import requests as req
    s = req.Session()
    s.verify = False
    s.headers.update({"User-Agent": _MISSAV_UA, "Referer": "https://missav.ws/"})

    ts_file = os.path.join(dl_dir, f"UD_{safe_title}.ts")
    # 分片断点续传：manifest 记录已下载分片 URL（md5 去重跨次任务），重跑时
    # 跳过已完成分片、追加写入；全部完成或校验失败时清 manifest。
    import hashlib
    m3u8_key = hashlib.md5(m3u8_url.encode("utf-8")).hexdigest()[:12]
    manifest = os.path.join(dl_dir, f".ud_hls_{m3u8_key}.json")
    done_urls = set()
    if os.path.exists(ts_file) and os.path.exists(manifest):
        try:
            with open(manifest, "r", encoding="utf-8") as mf:
                md = json.load(mf)
            if md.get("m3u8") == m3u8_url:
                done_urls = set(md.get("done", []))
                _missav_log(f"resume: {len(done_urls)}/{len(segs)} segments done")
            else:
                done_urls = set()  # m3u8 变了，半截 ts 作废重下
        except Exception:
            done_urls = set()
    elif os.path.exists(ts_file) and not os.path.exists(manifest):
        os.remove(ts_file)  # 无 manifest 的残留 ts 不可信，重下

    total = len(segs)
    resume_from = len(done_urls)
    with open(ts_file, "ab" if resume_from else "wb") as f:
        for i, seg in enumerate(segs):
            if seg in done_urls:
                if progress_callback and total:
                    try:
                        progress_callback(min(int((i + 1) * 99 / total), 99), f"{i+1}/{total} 分片(续传)")
                    except Exception:
                        pass
                continue
            ok = False
            for attempt in range(4):
                try:
                    r = s.get(seg, timeout=30)
                    if r.status_code == 200 and len(r.content) > 0:
                        f.write(r.content)
                        done_urls.add(seg)
                        # 每 5 片持久化一次 manifest（中断后最多丢 5 片）
                        if i % 5 == 0:
                            try:
                                with open(manifest, "w", encoding="utf-8") as mf:
                                    json.dump({"m3u8": m3u8_url, "done": list(done_urls)}, mf)
                            except Exception:
                                pass
                        ok = True
                        break
                except Exception as e:
                    if attempt == 3:
                        _missav_log(f"seg {i} failed: {type(e).__name__}")
                time.sleep(1)
            if not ok:
                # 保留半截文件 + manifest 供下次续传
                try:
                    with open(manifest, "w", encoding="utf-8") as mf:
                        json.dump({"m3u8": m3u8_url, "done": list(done_urls)}, mf)
                except Exception:
                    pass
                return None
            if progress_callback and total:
                try:
                    progress_callback(min(int((i + 1) * 99 / total), 99), f"{i+1}/{total} 分片")
                except Exception:
                    pass

    try: os.remove(manifest)  # 全部完成，清 manifest
    except Exception: pass

    size = os.path.getsize(ts_file)
    if size < 100 * 1024:
        _missav_log(f"abort: ts too small ({size}B)")
        try: os.remove(ts_file)
        except Exception: pass
        return None
    _missav_log(f"ok: {size/1048576:.1f}MB")
    if progress_callback:
        try: progress_callback(100, "处理中...")
        except Exception: pass
    return _safe_json({
        "success": True, "needs_remux": True,
        "filename": safe_title, "path": ts_file, "files": [ts_file],
        "size_mb": round(size / (1048576), 2),
        "note": "missav HLS (surrit 无加密)",
    })


def _missav_download(url, dl_dir, progress_callback=None):
    """missav 主入口：detail 页 → packer → m3u8 → HLS 下载。失败返回 None 降级 yt-dlp"""
    _missav_log(f"enter: url={url[:80]}")
    try:
        html = _missav_get(url, referer="https://missav.ws/")
        if not html:
            _missav_log("abort: detail page fetch failed")
            return None
        m3u8_url = _missav_extract_m3u8(html)
        if not m3u8_url:
            return None
        _missav_log(f"m3u8: {m3u8_url[:100]}")
        # 标题：<title> 去站点后缀
        title = "missav_video"
        mt = re.search(r'<title>(.*?)</title>', html, re.S)
        if mt:
            t = mt.group(1).strip()
            t = re.split(r'\s*[-–|]\s*(?:MISSAV|MissAV|missav).*$', t)[0].strip()
            if t:
                title = t
        safe_title = re.sub(r'[\\/*?:"<>|]', '', title)[:60] or "missav_video"
        return _missav_download_hls(m3u8_url, dl_dir, safe_title, progress_callback)
    except Exception as e:
        _missav_log(f"abort: unexpected {type(e).__name__}: {str(e)[:200]}")
        return None


# ========== avbebe 专管线（纯 Python，iframe 主/分流识别 + Dean Edwards packer + 无加密 HLS） ==========
# 详情页(avbebe.com/archives/N) → 页内 iframe：
#   主流（"分流：" 标注之外的第一个，hgcloud.to 系）→ 混淆 JS 壳按域名规则随机映射
#   白名单域 hanerix.com/audinifer.com/vibuxer.com，同路径跳转 → /e/<ID> 页内嵌
#   Dean Edwards packer → jwplayer 配置（hls4 优先，同域 /stream/ 相对路径）
#   → master.m3u8 三档 480/720/1080p（按 BANDWIDTH 取最高）→ 变体无加密
#   → 分片为 tiktokcdn 假 .image（实为 ts）→ concat → remux MP4。
#   只走一条链路：主流成功即返回，不碰分流（省空间/流量）；主流失败降级分流
#   （turbovidhls.com 壳）。
_AVBEBE_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
# hgcloud 系壳域名规则解出的三个白名单落点域（RC4 字符串数组已离线解出）
_AVBEBE_MIRROR_DOMAINS = ["audinifer.com", "vibuxer.com", "hanerix.com"]


def _avbebe_log(msg):
    try:
        print(f"[avbebe] {msg}", flush=True)
    except Exception:
        pass


def _avbebe_get(url, referer=None, tries=3):
    """GET 带重试，返回 text 或 None"""
    import requests as req
    import time
    headers = {"User-Agent": _AVBEBE_UA, "Accept-Language": "zh-CN,zh;q=0.9"}
    if referer:
        headers["Referer"] = referer
    for i in range(tries):
        try:
            r = req.get(url, headers=headers, timeout=25, verify=False)
            if r.status_code == 200:
                return r.text
            _avbebe_log(f"get {i+1}/{tries}: HTTP {r.status_code}")
        except Exception as e:
            _avbebe_log(f"get {i+1}/{tries} failed: {type(e).__name__}: {str(e)[:100]}")
        time.sleep(1.5)
    return None


def _avbebe_extract_iframes(html):
    """详情页 → [(src, is_primary)]。主流=「分流：」标注之外的 iframe（hgcloud 系），
    分流=「分流：」标注后的 iframe（turbovid 系）。"""
    result = []
    for m in re.finditer(r'<iframe[^>]+src="([^"]+)"', html, re.I):
        src = m.group(1)
        before = html[max(0, m.start() - 200):m.start()]
        is_backup = "分流" in before
        # 广告 iframe 过滤（creative.* 推广窗）
        if "creative." in src:
            continue
        result.append((src, not is_backup))
    return result


def _avbebe_resolve_primary(iframe_src, referer):
    """主流 iframe → 播放页 HTML。
    hgcloud.to/e/<ID> 壳 JS 将 hglink/hgcloud/dhcplay 随机映射到白名单域
    同路径跳转：直接请求白名单域 /e/<ID>（跳过壳，拿内嵌 packer 的播放页）。"""
    m = re.search(r'https?://[^/]+/(e/[A-Za-z0-9]+)', iframe_src)
    if not m:
        _avbebe_log(f"abort: unrecognized primary iframe {iframe_src[:80]}")
        return None
    path = m.group(1)
    for dom in _AVBEBE_MIRROR_DOMAINS:
        html = _avbebe_get(f"https://{dom}/{path}", referer=referer)
        if html and "eval(function(p,a,c,k,e,d)" in html:
            _avbebe_log(f"play page via {dom}")
            return html
    _avbebe_log("abort: no mirror play page")
    return None


def _avbebe_unpack(source):
    """avbebe Dean Edwards packer 解包（radix=36，3 参收尾 '.split(|)))'，
    与 porna 的 '.split(|),0,{}))' 4 参收尾不同）。返回解包 JS 或 None。"""
    end = source.rfind(".split('|')))")
    if end < 0:
        return None
    seg = source[max(0, end - 20000):end]
    markers = list(re.finditer(r"',(\d+),(\d+),'", seg))
    if not markers:
        return None
    mm = markers[-1]
    radix = int(mm.group(1))
    count = int(mm.group(2))
    keys = seg[mm.end():].split('|')
    payload = seg[:mm.start()]
    ps = payload.rfind("}('")
    if ps < 0:
        return None
    payload = payload[ps + 3:]

    def _e(c):
        chars = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
        s = ''
        while True:
            s = chars[c % radix] + s
            c //= radix
            if c == 0:
                break
        return s
    out = payload
    for i in range(count - 1, -1, -1):
        k = keys[i] if i < len(keys) else ''
        if k:
            out = re.sub(r'\b' + _e(i) + r'\b', k, out)
    return out


def _avbebe_extract_m3u8(play_html, play_path):
    """播放页 → Dean Edwards packer 解包 → hls4 优先 m3u8（相对 /stream/ 路径）
    → master.m3u8 抓 BANDWIDTH 最高档变体 URL。"""
    unpacked = _avbebe_unpack(play_html)
    if not unpacked:
        _avbebe_log("abort: packer unpack failed")
        return None
    # jwplayer sources: links.hls4 || links.hls3 || links.hls2（hls4=相对路径）
    m4 = re.search(r'"hls4"\s*:\s*"([^"]+)"', unpacked)
    m2 = re.search(r'"hls2"\s*:\s*"([^"]+)"', unpacked)
    m3 = re.search(r'"hls3"\s*:\s*"([^"]+)"', unpacked)
    master = m4.group(1) if m4 else (m3.group(1) if m3 else (m2.group(1) if m2 else None))
    if not master:
        _avbebe_log(f"abort: no hls links in unpacked: {unpacked[:150]}")
        return None
    # 相对路径补域（hls4 是同域 /stream/...，同域=播放页落点域非 hgcloud 壳域）
    if master.startswith("/"):
        origin = "/".join(play_path.split("/")[:3])
        master = origin + master
    # hls4 相对路径是相对播放页落点域；play_path 若是壳域(hgcloud.to 等)则换成落点域
    # 上面 resolve 用白名单域请求成功 → play_path 的域可能仍是壳域。修正：
    if "hgcloud.to" in master or "hglink.to" in master or "dhcplay" in master:
        from urllib.parse import urlparse
        # 播放页真正落点域 = 请求成功返回 play_html 的域；从 resolve 侧传入。
        # 这里兜底：换第一个白名单域
        for dom in _AVBEBE_MIRROR_DOMAINS:
            test = re.sub(r'https?://[^/]+', f'https://{dom}', master)
            text0 = _avbebe_get(test, referer="https://avbebe.com/")
            if text0 and "#EXTM3U" in text0:
                master = test
                text = text0
                break
        else:
            text = None
    else:
        text = _avbebe_get(master, referer="https://avbebe.com/")
    _avbebe_log(f"master: {master[:100]}")
    if not text or "#EXT-X-STREAM-INF" not in text:
        # master 本身可能已是媒体 playlist
        if text and "#EXTINF" in text:
            return master
        _avbebe_log("abort: master fetch failed")
        return None
    best_bw, best_uri = -1, None
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF"):
            mb = re.search(r'BANDWIDTH=(\d+)', line)
            bw = int(mb.group(1)) if mb else 0
            # 变体 URI 在下一非注释行
            for j in range(i + 1, len(lines)):
                nl = lines[j].strip()
                if nl and not nl.startswith("#"):
                    if bw > best_bw:
                        best_bw, best_uri = bw, nl
                    break
    if not best_uri:
        _avbebe_log("abort: no variant in master")
        return None
    from urllib.parse import urljoin
    return urljoin(master, best_uri)


def _avbebe_strip_png(seg_data):
    """分片 PNG 壳剥离：伪 .image 分片是 PNG 容器（PNG 框架 70 字节 + 裸 ts）。
    返回纯 ts 数据；非 PNG 输入原样返回。"""
    if seg_data[:8] == b"\x89PNG\r\n\x1a\n":
        # ts 起点：PNG 框架后第一个 0x47，验证 188 周期
        idx = seg_data.find(b"\x47", 8, 120)
        if idx > 0:
            body = seg_data[idx:]
            body = body[:len(body) // 188 * 188]
            return body
    return seg_data


def _avbebe_download_hls(m3u8_url, dl_dir, safe_title, progress_callback=None):
    """下载变体分片（无加密，假 .image 实为 ts）→ concat → needs_remux JSON"""
    text = _avbebe_get(m3u8_url, referer="https://avbebe.com/")
    if not text or "#EXTM3U" not in text:
        _avbebe_log("abort: variant fetch failed")
        return None
    segs = _missav_parse_m3u8(text, m3u8_url)
    if not segs:
        _avbebe_log("abort: no segments")
        return None
    _avbebe_log(f"variant: {len(segs)} segments (no encryption)")

    import requests as req
    s = req.Session()
    s.verify = False
    s.headers.update({"User-Agent": _AVBEBE_UA, "Referer": "https://avbebe.com/"})

    ts_file = os.path.join(dl_dir, f"UD_{safe_title}.ts")
    # 分片断点续传：同 missav _download_hls 的 manifest 方案
    import hashlib
    m3u8_key = hashlib.md5(m3u8_url.encode("utf-8")).hexdigest()[:12]
    manifest = os.path.join(dl_dir, f".ud_hls_{m3u8_key}.json")
    done_urls = set()
    if os.path.exists(ts_file) and os.path.exists(manifest):
        try:
            with open(manifest, "r", encoding="utf-8") as mf:
                md = json.load(mf)
            if md.get("m3u8") == m3u8_url:
                done_urls = set(md.get("done", []))
                _avbebe_log(f"resume: {len(done_urls)}/{len(segs)} segments done")
            else:
                done_urls = set()
        except Exception:
            done_urls = set()
    elif os.path.exists(ts_file) and not os.path.exists(manifest):
        os.remove(ts_file)  # 无 manifest 的残留 ts 不可信，重下

    total = len(segs)
    resume_from = len(done_urls)
    with open(ts_file, "ab" if resume_from else "wb") as f:
        for i, seg in enumerate(segs):
            if seg in done_urls:
                if progress_callback and total:
                    try:
                        progress_callback(min(int((i + 1) * 99 / total), 99), f"{i+1}/{total} 分片(续传)")
                    except Exception:
                        pass
                continue
            ok = False
            for attempt in range(4):
                try:
                    r = s.get(seg, timeout=30)
                    if r.status_code == 200 and len(r.content) > 0:
                        f.write(_avbebe_strip_png(r.content))
                        done_urls.add(seg)
                        if i % 5 == 0:
                            try:
                                with open(manifest, "w", encoding="utf-8") as mf:
                                    json.dump({"m3u8": m3u8_url, "done": list(done_urls)}, mf)
                            except Exception:
                                pass
                        ok = True
                        break
                except Exception as e:
                    if attempt == 3:
                        _avbebe_log(f"seg {i} failed: {type(e).__name__}")
                time.sleep(1)
            if not ok:
                try:
                    with open(manifest, "w", encoding="utf-8") as mf:
                        json.dump({"m3u8": m3u8_url, "done": list(done_urls)}, mf)
                except Exception:
                    pass
                return None
            if progress_callback and total:
                try:
                    progress_callback(min(int((i + 1) * 99 / total), 99), f"{i+1}/{total} 分片")
                except Exception:
                    pass

    try: os.remove(manifest)  # 全部完成，清 manifest
    except Exception: pass

    size = os.path.getsize(ts_file)
    if size < 100 * 1024:
        _avbebe_log(f"abort: ts too small ({size}B)")
        try: os.remove(ts_file)
        except Exception: pass
        return None
    _avbebe_log(f"ok: {size/1048576:.1f}MB")
    if progress_callback:
        try: progress_callback(100, "处理中...")
        except Exception: pass
    return _safe_json({
        "success": True, "needs_remux": True,
        "filename": safe_title, "path": ts_file, "files": [ts_file],
        "size_mb": round(size / (1048576), 2),
        "note": "avbebe HLS (hgcloud 无加密)",
    })

def _avbebe_download_backup(iframe_src, dl_dir, safe_title, progress_callback=None):
    """分流（turbovidhls 壳）降级：仅主流失败时调用。
    壳 JS 混淆更深，PC 侧解包成本高 → 直接丢给 yt-dlp 兜底（turbovid 常有通用
    m3u8 模式），此处只做占位日志，download_video 外层已有 yt-dlp 降级。"""
    _avbebe_log(f"primary failed; backup iframe: {iframe_src[:80]} (yt-dlp fallback)")
    return None


def _avbebe_download(url, dl_dir, progress_callback=None):
    """avbebe 主入口：详情页 → 主流 iframe → 域名跳转 → packer → 最高档 m3u8 → HLS。
    主流失败试分流占位（最终 yt-dlp 兜底）。失败返回 None 降级 yt-dlp"""
    _avbebe_log(f"enter: url={url[:80]}")
    try:
        html = _avbebe_get(url, referer="https://avbebe.com/")
        if not html:
            _avbebe_log("abort: detail page fetch failed")
            return None
        iframes = _avbebe_extract_iframes(html)
        primary = next((src for src, is_primary in iframes if is_primary), None)
        backup = next((src for src, is_primary in iframes if not is_primary), None)
        if not primary and not backup:
            _avbebe_log("abort: no video iframes")
            return None
        if not primary:
            # 只有分流 → 仍走主流管线结构（结构相同概率低），直接降级
            if backup:
                return _avbebe_download_backup(backup, dl_dir, "", progress_callback)
            return None
        # 标题：<title> 去站点后缀
        title = "avbebe_video"
        mt = re.search(r'<title>(.*?)</title>', html, re.S)
        if mt:
            t = mt.group(1).strip()
            t = re.split(r'\s*[-–|]\s*(?:AVBEBE|Avbebe|avbebe).*$', t)[0].strip()
            if t:
                title = t
        safe_title = re.sub(r'[\\/*?:"<>|]', '', title)[:60] or "avbebe_video"
        # 主流：域名跳转 → packer → 最高档 m3u8
        play_html = _avbebe_resolve_primary(primary, referer=url)
        if play_html:
            origin = "/".join(primary.split("/")[:3])
            m3u8_url = _avbebe_extract_m3u8(play_html, primary.replace(primary.split("//")[0] + "//", "https://", 1))
            if m3u8_url:
                _avbebe_log(f"m3u8: {m3u8_url[:100]}")
                return _avbebe_download_hls(m3u8_url, dl_dir, safe_title, progress_callback)
        # 主流失败 → 分流占位（yt-dlp 兜底）
        if backup:
            return _avbebe_download_backup(backup, dl_dir, safe_title, progress_callback)
        return None
    except Exception as e:
        _avbebe_log(f"abort: unexpected {type(e).__name__}: {str(e)[:200]}")
        return None


# ========== 西瓜视频专管线（纯 Python 极简链路） ==========
# 分享短链(v.douyin.com/v.ixigua.com) → 302 到 iesdouyin.com/xg/video/{item_id}
# → 页面 regex 提取 video_id(v0xx...) → GET /aweme/v1/play/?video_id=...&ratio=1080p
# → 302 douyinvod 直链 → 标准 MP4（h264+aac 已拼好），无需登录/签名/拼装。

_IXIGUA_UA_PAGE = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36"
_IXIGUA_UA_PLAY = "com.ss.android.ugc.aweme/110101"


def _ixigua_log(msg):
    """降级可观测性：print 进 stdout，Chaquopy 桥接到 logcat（tag: python.stdout）"""
    try:
        print(f"[ixigua] {msg}", flush=True)
    except Exception:
        pass


def _ixigua_shortlink_resolve(url):
    """分享短链逐跳 302（最多 5 跳），返回最终页面 URL；失败原样返回"""
    import requests as req
    cur = url
    try:
        for _ in range(5):
            r = req.get(cur, headers={"User-Agent": _IXIGUA_UA_PAGE},
                        allow_redirects=False, stream=True, timeout=15)
            loc = r.headers.get("Location")
            r.close()
            if not loc or r.status_code not in (301, 302, 303, 307, 308):
                break
            cur = loc if loc.startswith("http") else f"https://{urlparse(cur).netloc}{loc}"
    except Exception as e:
        _ixigua_log(f"shortlink resolve failed: {type(e).__name__}: {str(e)[:120]}")
    return cur


def _ixigua_4k(url, dl_dir, progress_callback=None):
    """
    西瓜极简管线：短链 302 → iesdouyin 页面 regex 提取 video_id → play API 302 直链
    → requests 直下完整 MP4（音轨已拼好，needs_remux=False）。
    任一步失败打 [ixigua] 日志并返回 None，调用方降级 yt-dlp 通用路径。
    ratio=1080p 为服务端最高可用档（4K 片源亦从此口下发实际最优）。
    """
    _ixigua_log(f"enter: url={url[:80]}")
    try:
        import requests as req

        # ① 短链 302 拿最终页（含 item_id）
        page_url = _ixigua_shortlink_resolve(url)
        # 落点判定：v.douyin.com 分享码可能是抖音（落点 /share/video/）也可能是西瓜
        # （落点 /xg/video/）。抖音落点继续跑西瓜正则会把抖音 id 塞进 xg/video
        # 下载到错误内容，必须在此分流，抖音交还调用方降级 yt-dlp 抖音路径
        if "/share/video/" in page_url:
            _ixigua_log("abort: not ixigua (is douyin)")
            return None
        if not ("xg/video" in page_url or "ixigua.com" in page_url):
            _ixigua_log(f"abort: unknown landing: {page_url[:80]}")
            return None
        m = re.search(r"/(?:xg/)?video/(\d{15,})", page_url)
        if not m:
            # 标准长链两种形态：ixigua.com/{id}（无 video/ 前缀）与 ixigua.com/video/{id}
            m = re.search(r"ixigua\.com/(?:video/)?(\d{15,})", page_url)
        if not m:
            _ixigua_log("abort: no item id after resolve")
            return None
        item_id = m.group(1)

        # ② 页面 regex 提取 video_id
        # 标准长链直访会被 jsvmp 风控壳拦截（分享链 302 落点 iesdouyin 无此拦截），
        # 统一改走 iesdouyin 移动页：m.ixigua.com 与 iesdouyin/xg/video 同源同构
        page = page_url
        if "iesdouyin.com" not in page_url:
            page = f"https://www.iesdouyin.com/xg/video/{item_id}/"
        headers = {"User-Agent": _IXIGUA_UA_PAGE, "Referer": "https://www.douyin.com/"}
        resp = req.get(page, headers=headers, timeout=20)
        resp.raise_for_status()
        # 优先 video_id 上下文命中（页面含封面 vid 等干扰串，无上下文匹配会选错）
        vm = re.search(r'video_id["\':= ]{1,4}(v0[0-9a-zA-Z]{18,})', resp.text)
        vid = vm.group(1) if vm else None
        vids = [vid] if vid else []
        if not vids:
            _ixigua_log("abort: no video_id in page (deleted/risk?)")
            return None
        _ixigua_log(f"item_id={item_id} video_id={vid[:20]}...")

        # ③ play API → 302 直链
        api = f"https://www.iesdouyin.com/aweme/v1/play/?video_id={vid}&ratio=1080p&line=0"
        r2 = req.get(api, headers={"User-Agent": _IXIGUA_UA_PLAY}, allow_redirects=False, timeout=15)
        direct = r2.headers.get("Location") or api
        if r2.status_code not in (301, 302, 303, 307, 308):
            _ixigua_log(f"abort: play api no redirect ({r2.status_code})")
            return None

        safe_title = f"ixigua_{item_id}"
        out_file = os.path.join(dl_dir, f"UD_{safe_title}.mp4")

        def _cb(done, total):
            if progress_callback and total:
                try:
                    progress_callback(min(int(done * 99 / total), 99), f"{done/1048576:.1f}MB")
                except Exception:
                    pass

        # ④ 直下完整 MP4（复用重试逻辑）
        if not _requests_download_retry(direct, out_file,
                                        {"User-Agent": _IXIGUA_UA_PLAY, "Referer": "https://www.ixigua.com/"},
                                        progress_cb=_cb):
            return None
        if progress_callback:
            try:
                progress_callback(100, "处理中...")
            except Exception:
                pass

        size = os.path.getsize(out_file)
        if size < 100 * 1024:
            _ixigua_log(f"file too small ({size}B), suspected risk response")
            try:
                os.remove(out_file)
            except Exception:
                pass
            return None
        _ixigua_log(f"ok: {size/1048576:.1f}MB direct mp4 (h264+aac muxed)")
        return _safe_json({
            "success": True,
            "needs_remux": False,  # 服务端已拼好音轨
            "filename": f"{safe_title}.mp4",
            "path": out_file,
            "size_mb": round(size / (1024 * 1024), 2),
            "note": "ixigua 极简直链 (ratio=1080p)",
        })
    except Exception as e:
        _ixigua_log(f"exception: {type(e).__name__}: {str(e)[:200]}")
        return None


# ========== 抖音专管线（302 落点提 id + ttwid 领 cookie + play 网关直链） ==========
# 服务端 API 全被 Argus 拦（aweme/detail 需 a_bogus 签名），纯 Python 拿不到 video_id；
# 数字 aweme_id 从短链 302 落点 URL 直提（share 页路径自带 /share/video/{id}/），无签名无 WebView。
# 关键：aweme/v1/play 网关只认 play_addr.uri 文件ID（形如 v0xx00fgi0000...），打数字 id 会 200 空响应；
# uri 通过 share 页 HTML 内 _ROUTER_DATA 提取，而 share 页 data 需 ttwid cookie（ttwid.bytedance.com
# 免签名领取，~127B，失败返回空串=空壳 data）。拿到 uri 后走 play 网关 302 直链
# （UA 用 app 标识；ratio 阶梯 540p/720p/1080p 实测递增，2k/4k 接受但片源封顶 1080）。

_DY_UA_PLAY = "com.ss.android.ugc.aweme/110101"
_DY_UA_PAGE = _IXIGUA_UA_PAGE  # share 页用安卓 Chrome 移动 UA（与西瓜同款）


def _douyin_ttwid():
    """ttwid 免签名领取：POST ttwid.bytedance.com/union/register → Set-Cookie ttwid（失败返回空串）"""
    try:
        import requests as _req
        r = _req.post(
            "https://ttwid.bytedance.com/ttwid/union/register/",
            json={
                "region": "cn",
                "aid": 1768,
                "needFid": False,
                "service": "www.iesdouyin.com",
                "migrate_info": {"ticket": "", "source": "node"},
                "cbUrlProtocol": "https",
                "union": True,
            },
            timeout=15,
        )
        # requests 自动解析 Set-Cookie 进 cookiejar（App 内 Chaquopy 环境无 headers.raw，主路径走 cookies）
        ttwid = ""
        try:
            ttwid = r.cookies.get("ttwid") or ""
        except Exception:
            pass
        if not ttwid:
            raw = getattr(r.headers, "raw", None) or []
            for k, v in raw:
                if k.decode() == "Set-Cookie" and v.decode().startswith("ttwid="):
                    ttwid = v.decode().split(";")[0][len("ttwid="):]
                    break
        _douyin_log(f"ttwid: {'ok ' + str(len(ttwid)) + 'B' if ttwid else 'empty'}")
        return ttwid
    except Exception as e:
        _douyin_log(f"ttwid exception: {type(e).__name__}: {str(e)[:150]}")
        return ""


def _douyin_log(msg):
    try:
        print(f"[douyin] {msg}", flush=True)
    except Exception:
        pass


def _douyin_is_share(url):
    """抖音链接形态识别：v.douyin.com 分享码 / iesdouyin share 页 / douyin.com 长链"""
    return ("v.douyin.com" in url
            or "iesdouyin.com/share" in url
            or "iesdouyin.com/video" in url
            or re.search(r'douyin\.com/(?:video/)?\d{15,}', url) is not None)


def _dy_pre(text, allow_search=True):
    """抖音分享文本前置处理。

    - 含链接的分享文案（口令+短链混排）：抽出 http(s) URL；
    - 极速版纯文本口令（无链接）：**原样透传**——候选必须按文案相似度打分，
      这一步在 dy_note.probe/download_note 内部做，这里替换会把广告位当结果。
    非抖音输入原样返回，其它平台零影响。
    """
    try:
        import dy_note
        if dy_note.looks_like_douyin_handle(text):
            _douyin_log("pre: douyin handle text, defer to dy_note")
            return text
        u = dy_note.extract_url(text)
        if u and u != text and ("douyin.com" in u or "iesdouyin.com" in u):
            _douyin_log("pre: url extracted -> " + u[:70])
            return u
    except Exception as e:
        _douyin_log("pre: " + type(e).__name__ + ": " + str(e)[:100])
    return text


def _douyin_direct(url, dl_dir, progress_callback=None):
    """
    抖音直链管线：Kotlin DouyinWebViewResolver.resolve(短链) 拿 video_id
    → aweme/v1/play 网关 302 直链 → requests 直下完整 MP4（音轨已拼好，needs_remux=False）。
    ratio 从 1080p 起阶梯降级探测（4k/2k 对无高画源服务端自动回落 1080p）。
    任一步失败打 [douyin] 日志并返回 None，调用方降级 yt-dlp DouyinIE。
    """
    _douyin_log(f"enter: url={url[:80]}")
    try:
        import requests as req

        # ① video_id 提取：302 落点 URL 直提（share 页路径自带 /share/video/{id}/），
        # 完全绕开 WebView 渲染——抖音风控已能识别自动化 WebView，resolve 25s 必败（Tester 99644f2 复验实锤）
        page_url = _ixigua_shortlink_resolve(url)  # v.douyin.com 短链先 302 展开（无风险，纯 302）
        vid = None
        m = (re.search(r"/share/(?:slides|video|note)/(\d{15,})", page_url)
             or re.search(r"/(?:slides|video|note)/(\d{15,})", page_url))
        if m:
            vid = m.group(1)
            _douyin_log(f"video_id from 302 url: {vid[:26]}...")
        if not vid:
            # 兜底：302 落点无 id（如口令式链接）才走 WebView 渲染
            from com.min0777.universaldownloader import DouyinWebViewResolver
            target = page_url if ("iesdouyin.com/share" in page_url or "iesdouyin.com/video" in page_url) else url
            vid = DouyinWebViewResolver.resolve(target)
            DouyinWebViewResolver.cleanup()
            if not vid:
                _douyin_log("abort: 302 no vid + resolver returned no video_id")
                return None
            _douyin_log(f"video_id from resolver: {vid[:26]}...")

        # ② share 页 _ROUTER_DATA 提 play_addr.uri（文件ID，play 网关唯一认的形态；
        # 打数字 id 服务端 200 空响应=实机必现下载失败根因）。
        # 无 ttwid 时 videoInfoRes 为空壳，ttwid 是钥匙（免签名领取，失败时页面仍可取只是无数据）
        uri = None
        title = ""
        ttwid = _douyin_ttwid()
        page_headers = {"User-Agent": _DY_UA_PAGE}
        if ttwid:
            page_headers["Cookie"] = f"ttwid={ttwid}"
        share_url = f"https://www.iesdouyin.com/share/video/{vid}/"
        r1 = req.get(share_url, headers=page_headers, timeout=20)
        _douyin_log(f"share page: {r1.status_code}, {len(r1.text)}B, router_data={'yes' if '_ROUTER_DATA' in r1.text else 'no'}")
        m_router = re.search(r"window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*</script>", r1.text, re.S)
        if m_router:
            try:
                router = json.loads(m_router.group(1))
                loader = (router.get("loaderData") or {})
                # key 是字面 "video_(id)/page"（"(id)" 为字面占位符，不含真实视频 id）
                page_data = loader.get("video_(id)/page") or {}
                item_list = ((page_data.get("videoInfoRes") or {}).get("item_list")) or []
                # 校验 item 与请求的 aweme_id 一致（页面理论固定单条）
                item = next((x for x in item_list if str(x.get("aweme_id")) == vid), item_list[0] if item_list else None)
                if item:
                    play_addr = (item.get("video") or {}).get("play_addr") or {}
                    uri = play_addr.get("uri") or ""
                    title = (item.get("desc") or "").strip()
                    _douyin_log(f"uri from _ROUTER_DATA: {uri[:30]}... desc={title[:20]}")
                else:
                    _douyin_log("router data ok but item_list empty (ttwid rejected?)")
            except Exception as e:
                _douyin_log(f"router parse fail: {type(e).__name__}: {str(e)[:150]}")
        else:
            _douyin_log("no _ROUTER_DATA in share page html")
        if not uri:
            _douyin_log("abort: no play_addr.uri (gateway rejects numeric id)")
            return None

        # ③ play 网关 302 → 直链（video_id 传 uri 文件ID；ratio 阶梯：1080p 起步）
        play_headers = {"User-Agent": _DY_UA_PLAY}
        dy_cookie = _get_cookies("douyin.com") or ""
        if dy_cookie:
            play_headers["Cookie"] = dy_cookie
            _douyin_log(f"cookie injected ({len(dy_cookie)}B)")
        direct = None
        for ratio in ("1080p", "720p", "540p", "default"):
            api = f"https://www.iesdouyin.com/aweme/v1/play/?video_id={uri}&ratio={ratio}&line=0"
            r2 = req.get(api, headers=play_headers, allow_redirects=False, timeout=15)
            if r2.status_code in (301, 302, 303, 307, 308):
                loc = r2.headers.get("Location") or ""
                if loc.startswith("http"):
                    direct = loc
                    _douyin_log(f"ratio={ratio} -> 302 ok")
                    break
        if not direct:
            _douyin_log("abort: play gateway no redirect on all ratios")
            return None

        safe_title = re.sub(r'[\\/:*?"<>|\s]+', "_", (title or f"dy_{vid[:26]}"))[:40] or f"dy_{vid[:26]}"
        out_file = os.path.join(dl_dir, f"UD_{safe_title}.mp4")

        def _cb(done, total):
            if progress_callback and total:
                try:
                    progress_callback(min(int(done * 99 / total), 99), f"{done/1048576:.1f}MB")
                except Exception:
                    pass

        # ④ 直下完整 MP4（UA 用 app 标识 + douyin Referer）
        if not _requests_download_retry(direct, out_file,
                                        dict(play_headers, Referer="https://www.douyin.com/"),
                                        progress_cb=_cb):
            return None
        if progress_callback:
            try:
                progress_callback(100, "处理中...")
            except Exception:
                pass

        size = os.path.getsize(out_file)
        if size < 100 * 1024:
            _douyin_log(f"file too small ({size}B), suspected risk response")
            try:
                os.remove(out_file)
            except Exception:
                pass
            return None
        _douyin_log(f"ok: {size/1048576:.1f}MB direct mp4 (muxed)")
        return _safe_json({
            "success": True,
            "needs_remux": False,  # 服务端已拼好音轨
            "filename": f"{safe_title}.mp4",
            "path": out_file,
            "size_mb": round(size / (1024 * 1024), 2),
            "note": "douyin WebView 直链 (aweme/v1/play 302)",
        })
    except Exception as e:
        _douyin_log(f"exception: {type(e).__name__}: {str(e)[:200]}")
        return None


def _cookies_file(domain):
    """创建临时 cookies 文件"""
    c = _get_cookies(domain)
    if not c:
        return None
    try:
        import tempfile, os
        fd, path = tempfile.mkstemp(suffix='.txt', prefix='cookies_')
        with os.fdopen(fd, 'w') as f:
            f.write("# Netscape HTTP Cookie File\n\n")
            for item in c.split(';'):
                item = item.strip()
                if '=' in item:
                    name, _, value = item.partition('=')
                    f.write(f"{domain}\tFALSE\t/\tFALSE\t0\t{name.strip()}\t{value.strip()}\n")
        return path
    except Exception:
        return None


# ========== URL 处理 ==========

def normalize_url(url):
    """预处理各平台特殊 URL"""
    parsed = urlparse(url)
    path = parsed.path
    netloc = parsed.netloc
    qs = parse_qs(parsed.query)

    # 小红书 shortlink → 完整 URL (保留 xsec_token)
    # X (Twitter): twitter.com 短域统一改写 x.com（旧链接 fxtwitter 同样支持）
    if "xhslink.com" in netloc or ("xiaohongshu.com" in netloc and "/discovery/item/" in path):
        m = re.search(r'/discovery/item/([a-f0-9]+)', path)
        if m:
            note_id = m.group(1)
            xsec = qs.get('xsec_token', [None])[0] or ''
            if xsec:
                return f"https://www.xiaohongshu.com/explore/{note_id}?xsec_token={xsec}"
            return f"https://www.xiaohongshu.com/explore/{note_id}"

    # B站: 清理参数，只保留 BV/av 号
    if "bilibili.com" in netloc:
        bv = re.search(r'BV[a-zA-Z0-9]+', url)
        if bv:
            return f"https://www.bilibili.com/video/{bv.group(0)}"
        av = re.search(r'av(\d+)', url, re.IGNORECASE)
        if av:
            return f"https://www.bilibili.com/video/av{av.group(1)}"

    # 西瓜/字节分享链: v.ixigua.com 与 v.douyin.com 分享码 → 由 _ixigua_4k 内部 302 解析
    # （短链码≠item_id，需网络跳转；此处透传不做破坏性改写）
    if "ixigua.com" in netloc:
        m = re.search(r'ixigua\.com/(?:video/)?(\d{6,})', url)
        if m:
            return f"https://www.ixigua.com/{m.group(1)}"
        return url  # v.ixigua.com 分享码等

    # X (Twitter): twitter.com → x.com 统一改写（fxtwitter API 两者通吃，统一域便于路由）
    if "twitter.com" in netloc:
        m = re.search(r'twitter\.com/([A-Za-z0-9_]{1,20})/status(?:es)?/(\d{10,})', url)
        if m:
            return f"https://x.com/{m.group(1)}/status/{m.group(2)}"

    # Instagram: 去追踪参数（igsh/utm_*），统一路径形态
    if "instagram.com" in netloc:
        m = re.search(r'instagram\.com/(?:[^/]+/)?(p|reel|reels|tv)/([A-Za-z0-9_-]+)', url)
        if m:
            kind = "reel" if m.group(1) in ("reel", "reels") else m.group(1)
            return f"https://www.instagram.com/{kind}/{m.group(2)}/"
        return url   # 主页/探索/stories 等透传

    # Pixiv: 去语言前缀 / 旧格式归一 / 去追踪参数（设计 §4.4）
    if "pixiv.net" in netloc:
        # /en/artworks/{id}、/{lang}/artworks/{id} → 去语言前缀
        m = re.search(r'pixiv\.net/(?:[a-z]{2}/)?artworks/(\d+)', url)
        if m:
            return f"https://www.pixiv.net/artworks/{m.group(1)}"
        # 旧格式 member_illust.php?mode=medium&illust_id={id} → artworks
        iid = qs.get("illust_id", [None])[0]
        if iid and iid.isdigit():
            return f"https://www.pixiv.net/artworks/{iid}"
        return url   # 主页/搜索/tag 等透传

    # 微博：去 tracking 参数（refer_flag/wm/from/s_trans 等），status/detail 形态归一。
    # t.cn 短链需网络 302 展开，normalize_url 是纯函数不发请求 → 透传，
    # 由管线内 _wb_extract_id/_wb_expand_short 处理（同西瓜/抖音短链设计）。
    if "weibo.com" in netloc or "weibo.cn" in netloc:
        # ① m.weibo.cn/status/{wid}、/detail/{wid} → 规范形态（wid 直取）
        m = re.search(r'm\.weibo\.cn/(?:status|detail)/(\d{10,})', url)
        if m:
            return f"https://m.weibo.cn/detail/{m.group(1)}"
        # ② weibo.com|weibo.cn/{uid}/{bid或mid} → 原样保留 + 去 tracking 参数
        #   （bid 由管线内 _wb_bid2mid 转换；weibo.cn/{uid}/{bid} 同形）
        if re.search(r'(?:weibo\.com|weibo\.cn)/\d{5,20}/[0-9A-Za-z]{9,20}', url):
            return url.split("?")[0]
        # ③ 其他微博形态（主页/话题/搜索等）透传
        return url

    # 贴吧：/f?kz={tid} → /p/{tid} 归一；/p/{tid} 剥追踪参数。
    # 保留 pn（用户指定页）与 pid（定位楼层）；tiebapic/imgsrc/tb-video 直链
    # 原样透传——query 里有 tbpicau/tbau token（设计 §4 #2），任何环节禁止剥 query。
    if "tieba.baidu.com" in netloc:
        m = re.search(r'[?&]kz=(\d{6,20})', url)
        if m:
            return f"https://tieba.baidu.com/p/{m.group(1)}"
        m = re.search(r'tieba\.baidu\.com/p/(\d{6,20})', url)
        if m:
            keep = []
            for key in ("pn", "pid", "see_lz"):
                mm = re.search(rf'[?&]{key}=(\d+)', url)
                if mm:
                    keep.append(f"{key}={mm.group(1)}")
            base = f"https://tieba.baidu.com/p/{m.group(1)}"
            return base + ("?" + "&".join(keep) if keep else "")
        return url  # 吧列表 /f?kw= 等透传（analyze 明确报不支持）

    return url


def get_download_dir():
    """获取临时下载目录"""
    dl_dir = os.path.join(tempfile.gettempdir(), "ud_downloads")
    os.makedirs(dl_dir, exist_ok=True)
    return dl_dir


def is_image_url(url):
    """判断是否为图片直链"""
    image_exts = [".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".avif"]
    url_lower = url.lower()
    return any(url_lower.endswith(ext) or (ext + "?") in url_lower for ext in image_exts)


def _safe_json(obj):
    try:
        return json.dumps(obj, ensure_ascii=False)
    except Exception:
        return json.dumps({"success": False, "error": "JSON 序列化失败"})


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
        resp = _req.get(url, headers={"User-Agent": _WX_UA}, timeout=20, proxies={})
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


# ========== 微信视频号专管线（纯 Python，元宝 cookie 代理解析链） ==========
# weixin.qq.com/sph/<id>（302 → channels.weixin.qq.com finder-preview SPA，数据接口
# get_feed_info 对无身份请求只下发元数据+封面，视频流是身份级下发）→
# 元宝(tencent.com)代理解析两跳：
#   ① POST yuanbao.tencent.com/api/weixin/get_parse_result（body {"type":"video_channel_url",
#      "url":分享链,"scene":1}，带 hy_user/hy_token 登录 cookie + ltaoo 已验证 x-* 头）
#      → 200 {"data":{"playable_url":"...token=<generalToken>&eid=<exportId>..."}}
#   ② POST channels.weixin.qq.com/finder-preview/api/feed/get_feed_info?_rid=<hex时间戳-随机>
#      &_pageUrl=<finder-preview/pages/feed>（body {"baseReq":{"generalToken":token},"exportId":eid}，
#      Referer 带 token/eid）→ 201 feedInfo 含 h264VideoInfo.videoUrl（h265VideoInfo 勿选，
#      MediaMuxer 不支持 h265）
# ③ 视频直链 finder.video.qq.com stodownload **未加密**（首块 ftyp 魔数，2026-09-19 实测），
#    带 Referer: https://channels.weixin.qq.com/ 直下完整 MP4（h264+aac 已拼好，needs_remux=False）。
# cookie 来源：Kotlin 元宝 WebView 登录入口（_get_cookies("tencent.com")），无 cookie 返回 None。
# PC E2E 已验证出片（h264 720x1280 15s，902KB）。

_YSX_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


def _ysx_log(msg):
    try:
        print(f"[weixin-sph] {msg}", flush=True)
    except Exception:
        pass


def _ysx_extract_id(url):
    """sph 分享链 → 短码 id；非 sph 形态返回 None"""
    m = re.search(r'weixin\.qq\.com/sph/([A-Za-z0-9_-]+)', url)
    return m.group(1) if m else None


def _ysx_cookie_header():
    """元宝登录 cookie（Kotlin 元宝 WebView 登录入口捕获，存 .tencent.com 域）。
    CookieManager 按请求 URL 域匹配：yuanbao.tencent.com 命中 .tencent.com + yuanbao.tencent.com 两组。"""
    ck = _get_cookies("yuanbao.tencent.com")
    if not ck:
        ck = _get_cookies("tencent.com")
    return ck or ""


def _ysx_parse_result(session, share_url):
    """step1: 元宝代理解析 → (generalToken, exportId) 或 None"""
    import secrets
    headers = {
        "User-Agent": _YSX_UA,
        "Content-Type": "application/json",
        "Origin": "https://yuanbao.tencent.com",
        # Referer 带 agentid 形态（ltaoo 已验证配方）
        "Referer": "https://yuanbao.tencent.com/chat/naQivTmsDa/cf4d0079-ed1b-4c55-a3f3-2ca1379727d1",
        "Accept": "application/json, text/plain, */*",
        "X-Source": "web",
        "X-Requested-With": "XMLHttpRequest",
    }
    ck = _ysx_cookie_header()
    if ck:
        headers["Cookie"] = ck
    for i in range(2):
        try:
            r = session.post("https://yuanbao.tencent.com/api/weixin/get_parse_result",
                             json={"type": "video_channel_url", "url": share_url, "scene": 1},
                             headers=headers, timeout=20, proxies={})
            if r.status_code == 200:
                d = r.json()
                if d.get("code") == 0 and (d.get("data") or {}).get("playable_url"):
                    from urllib.parse import urlparse as _up, parse_qs as _pq
                    q = _pq(_up(d["data"]["playable_url"]).query)
                    token = (q.get("token") or [""])[0]
                    eid = (q.get("eid") or [""])[0]
                    if token and eid:
                        return token, eid
                    _ysx_log(f"parse {i+1}: playable_url missing token/eid")
                else:
                    _ysx_log(f"parse {i+1}: code={d.get('code')} msg={str(d.get('msg'))[:80]}")
            else:
                _ysx_log(f"parse {i+1}: HTTP {r.status_code}")
        except Exception as e:
            _ysx_log(f"parse {i+1} failed: {type(e).__name__}: {str(e)[:100]}")
    return None


def _ysx_feed_info(session, general_token, export_id):
    """step2: get_feed_info → feedInfo dict 或 None"""
    import time as _time
    import secrets as _secrets
    from urllib.parse import quote
    rid = format(int(_time.time()), 'x') + "-" + ''.join(
        _secrets.choice('0123456789abcdef') for _ in range(8))
    api_url = ("https://channels.weixin.qq.com/finder-preview/api/feed/get_feed_info"
               f"?_rid={rid}&_pageUrl=https%3A%2F%2Fchannels.weixin.qq.com%2Ffinder-preview%2Fpages%2Ffeed")
    referer = ("https://channels.weixin.qq.com/finder-preview/pages/feed"
               "?entry_card_type=48&comment_scene=39&appid=0"
               f"&token={quote(general_token)}&entry_scene=0&eid={quote(export_id)}")
    headers = {
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Origin": "https://channels.weixin.qq.com",
        "Referer": referer,
        "User-Agent": _YSX_UA,
    }
    for i in range(2):
        try:
            r = session.post(api_url,
                             json={"baseReq": {"generalToken": general_token}, "exportId": export_id},
                             headers=headers, timeout=20, proxies={})
            if r.status_code in (200, 201):
                d = r.json()
                fi = (d.get("data") or {}).get("feedInfo") or {}
                if fi.get("videoUrl") or fi.get("h264VideoInfo"):
                    return fi
                err = (d.get("data") or {}).get("errMsg") or {}
                _ysx_log(f"feed {i+1}: no video in feedInfo (errMsg={str(err.get('title'))[:60]})")
            else:
                _ysx_log(f"feed {i+1}: HTTP {r.status_code}")
        except Exception as e:
            _ysx_log(f"feed {i+1} failed: {type(e).__name__}: {str(e)[:100]}")
    return None


def _ysx_pick_video_url(feed_info):
    """h264 优先（h265 勿选，MediaMuxer 不支持）；顶层 videoUrl 兜底"""
    h264 = (feed_info.get("h264VideoInfo") or {}).get("videoUrl") or ""
    if h264:
        return h264
    return feed_info.get("videoUrl") or None


def _ysx_analyze(url):
    """识别阶段: 确认 sph 形态即放行（与 TikTok/X 同款），真实解析留给下载阶段"""
    if not _ysx_extract_id(url):
        return None
    return _safe_json({
        "success": True,
        "title": "微信视频号",
        "duration": 0,
        "uploader": "",
        "thumbnail": "",
        "formats_count": 1,
        "ext": "mp4",
    })


def _ysx_download(url, dl_dir, progress_callback=None):
    """视频号主入口：元宝两跳 → h264 直链下载（未加密，needs_remux=False）。
    无 cookie/解析失败返回 None 交给调用方（前端提示登录元宝）。"""
    _ysx_log(f"enter: url={url[:80]}")
    try:
        import requests as req
        import secrets

        sid = _ysx_extract_id(url)
        if not sid:
            _ysx_log("abort: not a sph url")
            return None

        share_url = f"https://weixin.qq.com/sph/{sid}"
        ck = _ysx_cookie_header()
        if not ck or "hy_token" not in ck:
            _ysx_log("abort: no yuanbao cookie (not logged in)")
            return None

        session = req.Session()
        parsed = _ysx_parse_result(session, share_url)
        if not parsed:
            return None
        general_token, export_id = parsed
        _ysx_log(f"parse ok: token={len(general_token)}B eid={export_id[:40]}")

        fi = _ysx_feed_info(session, general_token, export_id)
        if not fi:
            return None
        title = str(fi.get("description") or "weixin_sph")[:60]
        _ysx_log(f"feed ok: title={title!r}")

        video_url = _ysx_pick_video_url(fi)
        if not video_url:
            _ysx_log("no downloadable video url")
            return None

        safe_title = re.sub(r'[\\/*?:"<>|\s]+', "_", title)[:40] or "weixin_sph"
        out_file = os.path.join(dl_dir, f"UD_ysx_{safe_title}.mp4")

        def _cb(done, total):
            if progress_callback and total:
                try:
                    progress_callback(min(int(done * 99 / total), 99),
                                      f"{done}/{total} bytes")
                except Exception:
                    pass

        ok = _requests_download_retry(video_url, out_file,
                                      {"User-Agent": _YSX_UA,
                                       "Referer": "https://channels.weixin.qq.com/"},
                                      progress_cb=_cb)
        if not ok:
            _ysx_log("video download failed")
            return None
        # 魔数校验
        with open(out_file, "rb") as f:
            head = f.read(12)
        if b"ftyp" not in head:
            _ysx_log(f"not mp4: {head!r}")
            os.remove(out_file)
            return None

        total_size = os.path.getsize(out_file)
        if progress_callback:
            try:
                progress_callback(100, "完成")
            except Exception:
                pass
        _ysx_log(f"ok: {total_size/1048576:.1f}MB")
        return _safe_json({
            "success": True,
            "needs_remux": False,
            "filename": f"ysx_{safe_title}",
            "path": out_file,
            "files": [out_file],
            "size_mb": round(total_size / (1024 * 1024), 2),
            "note": "微信视频号 元宝代理解析 h264 直链",
        })
    except Exception as e:
        _ysx_log(f"abort: {type(e).__name__}: {str(e)[:200]}")
        return None


def _get_domain(url):
    """从 URL 提取域名"""
    return urlparse(url).netloc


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
                        timeout=20, proxies={})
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
                               stream=True, timeout=30, proxies={})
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
                        proxies={})  # TikTok 必须直连，勿吃 env 代理（模拟器 _fix_proxy 代理对 TikTok 是坏的）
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


# ========== YouTube 专属管线 ==========

def _yt_log(msg):
    try:
        print(f"[youtube] {msg}", flush=True)
    except Exception:
        pass


def _yt_extract_id(url):
    """youtu.be/VIDEOID、youtube.com/watch?v=、/shorts/、/embed/ → 视频ID；否则 None"""
    m = re.search(r'youtu\.be/([A-Za-z0-9_-]{11})', url)
    if m:
        return m.group(1)
    m = re.search(r'youtube\.com/(?:watch\?[^#]*v=|shorts/|embed/|live/)([A-Za-z0-9_-]{11})', url)
    return m.group(1) if m else None


def _yt_cookie_header():
    """YouTube 登录 cookie（Kotlin YouTube WebView 登录入口捕获，存 .youtube.com 域）"""
    ck = _get_cookies("youtube.com")
    if not ck:
        ck = _get_cookies("m.youtube.com")
    return ck or ""


def _yt_download(url, dl_dir, progress_callback=None, base_opts=None):
    """YouTube 专管线（标准最高码率，不追 Premium 增强码率）。

    yt-dlp 路径 + YouTube 特化：
    ① 代理注入：YouTube 需代理环境，requests 全局代理环境变量 yt-dlp 也会读
      （http_proxy/https_proxy），无需额外处理；显式补 proxy 选项兜底。
    ② 登录 cookie：WebView 登录口捕获的 .youtube.com cookie 注入（有会员的
      用户登录后可拿会员级流；无登录拿标准最高，降级安全）。
    ③ 格式策略：标准最高码率 h264+ac 优先（MediaMuxer/FFmpegKit 兼容），
      格式链 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best'；
      ffmpeg 可用走单次合并，无 ffmpeg 走 _two_pass_streams 双流交 MediaMuxer。
    ④ Po Token / JS runtime：新 yt-dlp  warn 缺 JS runtime 时部分格式缺失
      （visionos 客户端仍可拿 1080p）；Chaquopy 无 node，属已知限制，
      拿不到时降级 m3u8 流（yt-dlp 自处理）。
    返回 needs_remux JSON（has_ff=True 时已合并出完整 mp4，needs_remux=False）。
    """
    _yt_log(f"enter: url={url[:80]}")
    try:
        from yt_dlp import YoutubeDL

        opts = dict(base_opts or {})
        opts.update({
            "outtmpl": os.path.join(dl_dir, "UD_yt_%(id)s.%(ext)s"),
            "max_filesize": 2 * 1024 * 1024 * 1024,  # YouTube 上限放宽到 2GB
        })

        # 登录 cookie 注入（可选：未登录拿标准最高，登录拿会员级流）
        ck = _yt_cookie_header()
        if ck:
            opts["http_headers"] = dict(opts.get("http_headers") or {}, Cookie=ck)
            _yt_log("login cookie injected")

        has_ff = _has_ffmpeg()
        if has_ff:
            opts["ffmpeg_location"] = os.environ.get("UD_FFMPEG_PATH") or "ffmpeg"

        # 标准最高码率格式链：h264+m4a 优先（兼容性最好），VP9/AV1 兜底，last best
        opts["format"] = ("bestvideo[ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]/"
                          "bestvideo+bestaudio/best")
        # 网络抖动重试：设备/PC 环境 SSL EOF 属瞬态，yt-dlp 内置 10 次重试
        # （含 Range 断点续传——yt-dlp 的 .part 机制自带续传）
        opts["retries"] = 10
        opts["fragment_retries"] = 10
        opts["continuedl"] = True  # .part 断点续传（默认开，显式声明）

        if not has_ff:
            # 无 ffmpeg（Android Chaquopy）：双流单遍下载（视频 mp4 + 音频 m4a），
            # 交 Kotlin MediaMerger/FFmpegKit 拼装。合并格式在此直接报
            # "ffmpeg is not installed"（模拟器实测），必须分流。
            opts["format"] = ("bestvideo[ext=mp4][vcodec^=avc1]/"
                              "bestvideo[ext=mp4]/bestvideo")

        with YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)

        # 产物查找：按 outtmpl 前缀匹配（本次时间戳之后的最新文件）
        vid = _yt_extract_id(url) or "yt"
        f = _pick_newest_by_template(dl_dir, "UD_yt_", ("mp4", "mkv", "webm", "m4a"))
        if not f:
            _yt_log("no output file found")
            return None
        ext = os.path.splitext(f)[1].lower().strip(".")
        needs_remux = ext in ("m4a", "webm", "mkv")  # 单流/非mp4容器需拼装
        _yt_log(f"done: {os.path.basename(f)}")
        return _safe_json({
            "success": True,
            "files": [f],
            "needs_remux": needs_remux,
            "filename": os.path.basename(f),
            "path": f,
            "size_mb": round(os.path.getsize(f) / (1024 * 1024), 2),
            "title": os.path.basename(f),
            "platform": "youtube",
        })
    except Exception as e:
        _yt_log(f"failed: {type(e).__name__}: {str(e)[:160]}")
        return None


# ========== Instagram 专属管线 ==========
# A 线定义（docs/design_instagram.md）：单账号 + yt-dlp InstagramIE（不自研 GraphQL）。
# cookie 由 WebView 登录入口捕获，双域 fallback（.instagram.com / www.instagram.com）。
# 风控收紧：Instagram 对高频请求会 429 / challenge，retries=2（对比 YouTube 的 10），
# 不做外层循环重试，一次失败即 return None 交上层降级链。

def _ig_log(msg):
    try:
        print(f"[instagram] {msg}", flush=True)
    except Exception:
        pass


def _ig_extract_id(url):
    """instagram.com/(p|reel|reels|tv)/{shortcode} → shortcode；否则 None
    兼容 /{username}/p/{code}/ 前缀形态"""
    m = re.search(r'instagram\.com/(?:[^/?#]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)', url)
    return m.group(1) if m else None


def _ig_cookie_header():
    """Instagram 登录 cookie（WebView 登录入口捕获）。
    双域尝试：cookie 可能记在 .instagram.com 或 www.instagram.com。"""
    ck = _get_cookies("instagram.com")
    if not ck:
        ck = _get_cookies("www.instagram.com")
    return ck or ""


def _ig_media_info_download(url, dl_dir, code, progress_callback=None):
    """media info API 主路径：shortcode → media_id → /api/v1/media/{id}/info/。

    需要：HTML 抽 media_id（登录态页面内嵌 JSON）或直接从 API 拿。
    返回 files 列表；无 cookie / 接口死 / 单帖无数据 return None 降级 yt-dlp。
    """
    import requests as _req
    import json as _json
    import time as _time

    ck = _ig_cookie_header()
    if not ck:
        return None
    csrf = ""
    for pair in ck.split("; "):
        if pair.startswith("csrftoken="):
            csrf = pair.split("=", 1)[1]
            break

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Cookie": ck,
        "X-IG-App-ID": "936619743392459",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://www.instagram.com/",
    }
    if csrf:
        headers["X-CSRFToken"] = csrf

    # 1) 登录态页面 bootstrap JSON 抽 media_id（"id"/"pk":"<15位数字>"，
    #    明文 HTML 无 mediaid 字段，bootstrap JSON 才有——实测登录态页面）
    page = _req.get(url, headers={"User-Agent": headers["User-Agent"], "Cookie": ck}, timeout=30)
    if page.status_code != 200:
        _ig_log(f"page fetch {page.status_code}")
        return None
    media_id = None
    for m_bs in re.finditer(r'<script type="application/json"[^>]*>([^<]{100,})</script>', page.text):
        if "instagram" not in m_bs.group(1)[:5000] and "DS7GO9ckupb" not in m_bs.group(1):
            continue
        ids = re.findall(r'"(?:id|pk|media_id|mediaid)":\s*"?(\d{15,})', m_bs.group(1))
        if ids:
            media_id = ids[0]
            break
    if not media_id:
        m_mid = re.search(r'"id":"(\d{15,})"', page.text)
        media_id = m_mid.group(1) if m_mid else None
    if not media_id:
        _ig_log("media_id not found in page")
        return None
    _ig_log(f"media_id: {media_id}")

    # 2) media info API 两路尝试：先走环境代理（模拟器→PC 代理可连但可能截断），
    #    截断（非 JSON）再显式直连（模拟器直连 instagram 偶发 SSL EOF，多试一次）。
    #    PC/真机无代理环境直连 200（实测 88KB JSON 正常）。
    def _ig_api_call():
        return _req.get(f"https://www.instagram.com/api/v1/media/{media_id}/info/", headers=headers, timeout=30)
    r = _ig_api_call()
    if r.status_code != 200:
        _ig_log(f"media info {r.status_code}")
        return None
    if not r.text.lstrip().startswith("{"):
        _ig_log("api response truncated via proxy, retry direct")
        try:
            r = _req.get(f"https://www.instagram.com/api/v1/media/{media_id}/info/", headers=headers, timeout=30, proxies={"http": None, "https": None})
        except Exception:
            r = _ig_api_call()
    if r.status_code != 200:
        _ig_log(f"media info {r.status_code}")
        return None
    item = r.json()["items"][0]
    carousel = item.get("carousel_media") or [item]

    files = []
    for i, c in enumerate(carousel):
        mt = c.get("media_type")
        # 视频 carousel 项：video_versions 按分辨率取最大
        vv = c.get("video_versions") or []
        if vv:
            best = max(vv, key=lambda x: (x.get("width", 0) or 0) * (x.get("height", 0) or 0))
            vurl = best["url"]
            ext = "mp4"
        else:
            iv = (c.get("image_versions2") or {}).get("candidates") or []
            if not iv:
                continue
            best = max(iv, key=lambda x: (x.get("width", 0) or 0) * (x.get("height", 0) or 0))
            vurl = best["url"]
            ext = "jpg"
        suffix = f"_{i+1}" if len(carousel) > 1 else ""
        fp = os.path.join(dl_dir, f"UD_ig_{code}{suffix}.{ext}")
        resp = _req.get(vurl, headers={"User-Agent": headers["User-Agent"]}, timeout=60)
        if resp.status_code != 200:
            _ig_log(f"item {i} download {resp.status_code}")
            continue
        data = resp.content
        # 魔数校验（JPEG/PNG/WEBP/MP4），防 HTML 假产物
        ok = (data[:2] == b"\xff\xd8" or data[:8] == b"\x89PNG\r\n\x1a\n"
              or data[:4] == b"RIFF" or data[4:8] == b"ftyp")
        if not ok or len(data) < 1024:
            _ig_log(f"item {i} bad magic/size: {data[:4]}")
            continue
        with open(fp, "wb") as fh:
            fh.write(data)
        w, hgt = best.get("width"), best.get("height")
        _ig_log(f"item {i}: {w}x{hgt} {len(data)}B")
        files.append(fp)
        if progress_callback is not None:
            try:
                progress_callback(int(100 * (i + 1) / len(carousel)), "saved " + os.path.basename(fp))
            except Exception:
                pass
        _time.sleep(0.5)  # 风控收紧：单帖内逐张 0.5s 间隔
    return files or None


def _ig_download(url, dl_dir, progress_callback=None, base_opts=None):
    """Instagram 专管线（A 线：单账号 + yt-dlp + WebView 登录 cookie）。

    结构对齐 _yt_download，差异：
    ① cookie 双保险：http_headers["Cookie"] + cookiefile（Netscape，
       域必须精确匹配请求 host www.instagram.com——不以 . 开头按精确匹配，
       误用 instagram.com 会导致 cookie 静默失效，见设计 §4.2）。
    ② 格式策略：Instagram 通常单文件 mp4，'best[ext=mp4]/best' 单文件直下，
       无 ffmpeg 也直接可用（needs_remux=False）。
    ③ 风控收紧：retries=2 / fragment_retries=2 / continuedl=True，
       不设 sleep_interval（单次下载），不做循环重试。
    ④ 产物收集：视频单文件按 UD_ig_ 模板；图片/carousel 多文件按前缀+min_mtime
       收集（魔数校验，参考 _wx_download）。
    失败 return None 作降级信号（上层降级通用 yt-dlp）。
    """
    _ig_log(f"enter: url={url[:80]}")
    code = _ig_extract_id(url) or "ig"

    # ===== 主路径：media info API（登录态，多图 carousel + 原图分辨率全量返回）=====
    # 实测：/api/v1/media/{media_id}/info/ 带 cookie + X-IG-App-ID 返回 200，
    # image_versions2.candidates 按分辨率取最大（1440x1920 原图，og:image 只有
    # s640x640 裁剪缩略 25KB）；video_versions 覆盖视频 carousel 项。
    try:
        api_files = _ig_media_info_download(url, dl_dir, code, progress_callback)
        if api_files:
            total = sum(os.path.getsize(x) for x in api_files)
            _ig_log(f"done (media info API): {len(api_files)} file(s)")
            return _safe_json({
                "success": True,
                "files": api_files,
                "filename": f"ig_{code} ({len(api_files)}文件)" if len(api_files) > 1 else os.path.basename(api_files[0]),
                "path": api_files[0],
                "needs_remux": False,
                "size_mb": round(total / (1024 * 1024), 2),
                "title": os.path.basename(api_files[0]),
                "platform": "instagram",
            })
    except Exception as e:
        _ig_log(f"media info API failed: {type(e).__name__}: {str(e)[:120]} — 降级 yt-dlp")
        # SSL EOF / 网络抖动瞬态：退避重试一次（风控收紧：仅 1 次）
        if any(k in str(e).lower() for k in ("ssl", "timeout", "connection", "jsondecode")):
            import time as _t
            _t.sleep(2)
            try:
                api_files = _ig_media_info_download(url, dl_dir, code, progress_callback)
                if api_files:
                    total = sum(os.path.getsize(x) for x in api_files)
                    _ig_log(f"done (media info API retry): {len(api_files)} file(s)")
                    return _safe_json({
                        "success": True,
                        "files": api_files,
                        "filename": f"ig_{code} ({len(api_files)}文件)" if len(api_files) > 1 else os.path.basename(api_files[0]),
                        "path": api_files[0],
                        "needs_remux": False,
                        "size_mb": round(total / (1024 * 1024), 2),
                        "title": os.path.basename(api_files[0]),
                        "platform": "instagram",
                    })
            except Exception as e2:
                _ig_log(f"media info API retry failed: {type(e2).__name__} — 降级 yt-dlp")

    try:
        from yt_dlp import YoutubeDL

        opts = dict(base_opts or {})
        opts.update({
            "outtmpl": os.path.join(dl_dir, "UD_ig_%(id)s.%(ext)s"),
            "max_filesize": 500 * 1024 * 1024,
        })

        # cookie 注入（双保险：header + cookiefile）
        ck = _ig_cookie_header()
        if ck:
            opts["http_headers"] = dict(opts.get("http_headers") or {}, Cookie=ck)
            _ig_log("login cookie injected (header)")
        # cookiefile 域必须精确匹配请求 host：www.instagram.com（设计 §4.2 坑）
        cf = _cookies_file("www.instagram.com")
        if cf:
            opts["cookiefile"] = cf
            _ig_log("login cookie injected (cookiefile)")

        has_ff = _has_ffmpeg()
        if has_ff:
            opts["ffmpeg_location"] = os.environ.get("UD_FFMPEG_PATH") or "ffmpeg"

        # 格式策略：Instagram 通常单文件 mp4（无需分轨，无 ffmpeg 直接可用）
        opts["format"] = "best[ext=mp4]/best"
        # 风控收紧：低重试（对比 YouTube 的 10），不轮询
        opts["retries"] = 2
        opts["fragment_retries"] = 2
        opts["continuedl"] = True

        with YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)

        # 产物收集：先视频单文件，无则按图片多文件收集（carousel）
        code = _ig_extract_id(url) or "ig"
        f = _pick_newest_by_template(dl_dir, "UD_ig_", ("mp4", "mkv", "webm", "m4a"))
        if f:
            files = [f]
        else:
            # 图片多文件收集：本轮新增 UD_ig_* 图片（魔数校验，参考 _wx_download）
            import time as _time
            min_mtime = _time.time() - 300
            files = []
            for name in sorted(os.listdir(dl_dir)):
                if not name.startswith("UD_ig_"):
                    continue
                fp = os.path.join(dl_dir, name)
                ext = os.path.splitext(name)[1].lower().strip(".")
                if ext not in ("jpg", "jpeg", "png", "webp"):
                    continue
                if os.path.getmtime(fp) < min_mtime or os.path.getsize(fp) < 1024:
                    continue
                with open(fp, "rb") as fh:
                    head = fh.read(12)
                ok = (head[:2] == b"\xff\xd8" or head[:8] == b"\x89PNG\r\n\x1a\n"
                      or head[:4] == b"RIFF" or head[8:12] == b"WEBP")
                if ok:
                    files.append(fp)
            if not files:
                _ig_log("no output file found")
                return None
        total = sum(os.path.getsize(x) for x in files)
        _ig_log(f"done: {len(files)} file(s)")
        return _safe_json({
            "success": True,
            "files": files,
            "filename": f"ig_{code} ({len(files)}文件)" if len(files) > 1 else os.path.basename(files[0]),
            "path": files[0],
            "needs_remux": False,     # Instagram 单文件 mp4 / 纯图片
            "size_mb": round(total / (1024 * 1024), 2),
            "title": os.path.basename(files[0]),
            "platform": "instagram",
        })
    except Exception as e:
        msg = str(e)
        # 友好原因分类（供上层文案，设计 §4.3）
        low = msg.lower()
        if any(k in low for k in ("login", "rate", "429", "challenge")):
            _ig_log("failed: login required / rate limit — 请先登录 Instagram")
        elif any(k in low for k in ("not available", "private")):
            _ig_log("failed: post private or unavailable")
        elif any(k in low for k in ("ssl", "timeout", "connection")):
            _ig_log("failed: network error")
        else:
            _ig_log(f"failed: {type(e).__name__}: {msg[:160]}")
        return None


# ========== Pixiv 专属管线 ==========
# 接口选型（docs/design_pixiv.md §1）：Web API（www.pixiv.net/ajax/...），
# PHPSESSID cookie 与现有「WebView 登录 → cookie → Python 注入」架构零阻抗；
# AppAPI 的 OAuth token 管理是项目不存在的新范式，收益不抵成本（备案备选）。
# 第一大坑：i.pximg.net 强校验 Referer: https://www.pixiv.net/，缺失即 403，
# 全链路（API 请求 / 图片下载 / ugoira zip）必须带 Referer（设计 §4.1）。
# 风控收紧（对齐 Instagram 已落地策略）：多图逐张 sleep(0.5)，单次失败即
# return None，不做外层轮询重试。

def _px_log(msg):
    try:
        print(f"[pixiv] {msg}", flush=True)
    except Exception:
        pass


def _px_extract_id(url):
    """pixiv.net/artworks/{id}、/{lang}/artworks/{id}、member_illust.php?illust_id={id}
    → illust id；否则 None"""
    m = re.search(r'pixiv\.net/(?:[a-z]{2}/)?artworks/(\d+)', url)
    if m:
        return m.group(1)
    m = re.search(r'illust_id=(\d+)', url)
    return m.group(1) if m else None


def _px_cookie_header():
    """Pixiv 登录 cookie（WebView 登录入口捕获，PHPSESSID 等）。
    双域尝试：cookie 可能记在 .pixiv.net 或 www.pixiv.net。"""
    ck = _get_cookies("pixiv.net")
    if not ck:
        ck = _get_cookies("www.pixiv.net")
    return ck or ""


def _px_api(path):
    """统一 ajax API getter：UA + Cookie + Referer + X-Requested-With。
    解析 {"error":false,"body":...}；error==true/非 200 写 _px_last_error 后返回 None。"""
    global _px_last_error
    import requests as _req
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://www.pixiv.net/",
        "X-Requested-With": "XMLHttpRequest",
    }
    ck = _px_cookie_header()
    if ck:
        headers["Cookie"] = ck
    try:
        r = _req.get(f"https://www.pixiv.net{path}", headers=headers, timeout=30)
    except Exception as e:
        _px_last_error = f"网络请求失败：{type(e).__name__}"
        _px_log(f"api {path} exception: {type(e).__name__}")
        return None
    if r.status_code != 200:
        # P1-1 错误归因：API 失败也写原因（带真实状态码）
        if r.status_code == 403:
            _px_last_error = "403 防盗链校验失败（Referer 缺失或 IP 受限）"
        elif r.status_code == 404:
            _px_last_error = "404 作品不存在或已删除"
        else:
            _px_last_error = f"HTTP {r.status_code}（Pixiv 接口请求失败）"
        _px_log(f"api {path} -> {r.status_code}")
        return None
    data = r.json()
    if data.get("error"):
        _px_last_error = ("Pixiv 接口返回错误：" + str(data.get("message", "") or "")[:120]) or "Pixiv 接口返回错误"
        _px_log(f"api error: {data.get('message', '')[:120]}")
        return None
    _px_last_error = ""  # 成功即清零（P1-1）
    return data.get("body")


# Pixiv 最近一次失败原因（供 _px_download 下载失败时组用户友好文案）
_px_last_error = ""

def _px_fetch_bytes(url, referer="https://www.pixiv.net/", allow_zip=False):
    """带 Referer 的二进制下载 + 魔数校验（JPEG/PNG/WEBP/MP4），防 HTML 假产物。
    i.pximg.net 缺 Referer 即 403（设计 §4.1）。
    allow_zip=True 时放行 zip 魔数（PK\x03\x04）——ugoira 帧包专用，
    zip 不进图片白名单（图片路径仍拒绝 zip 假产物）。"""
    global _px_last_error
    import requests as _req
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": referer,
    }
    r = _req.get(url, headers=headers, timeout=60)
    if r.status_code != 200:
        # P1-1 错误归因：带真实状态码（403=防盗链，其余如实），不硬编码 403
        if r.status_code == 403:
            _px_last_error = "403 防盗链校验失败（Referer 缺失或 IP 受限）"
        else:
            _px_last_error = f"HTTP {r.status_code}（图片下载失败）"
        _px_log(f"fetch {url[:80]} -> {r.status_code}")
        return None
    data = r.content
    ok = (data[:2] == b"\xff\xd8" or data[:8] == b"\x89PNG\r\n\x1a\n"
          or data[:4] == b"RIFF" or data[4:8] == b"ftyp")
    if allow_zip and data[:4] == b"PK\x03\x04":
        ok = True
    if not ok or len(data) < 1024:
        _px_last_error = "响应内容不是有效图片数据"
        _px_log(f"bad magic/size: {data[:8]}")
        return None
    _px_last_error = ""  # 成功即清零（P1-1：防旧归因漂移到下一次失败）
    return data


def _px_ugoira(illust_id, dl_dir, progress_callback=None):
    """ugoira（动图）链：ugoira_meta → zip 下载（带 Referer）→ 解压 → concat 清单。

    ugoira = zip（多帧 jpg/png）+ 每帧独立延迟（ms）。Chaquopy 无 ffmpeg，
    合成交 Kotlin FFmpegKit（MediaMerger.assembleUgoira），Python 出：
    - 解压帧文件（dl_dir/UD_px_{id}_ugoira/）
    - concat demuxer 清单（每帧 file + duration=delay/1000；末尾重复最后一帧，
      否则 concat demuxer 丢弃末帧时长）
    返回 §3.3 ugoira 契约；失败 return None。
    """
    import zipfile as _zip
    import time as _time

    body = _px_api(f"/ajax/illust/{illust_id}/ugoira_meta")
    if not body:
        _px_log("ugoira_meta failed")
        return None
    src = body.get("originalSrc") or (body.get("src") or "")
    frames = body.get("frames") or []
    if not src or not frames:
        _px_log("ugoira meta incomplete")
        return None

    # zip 下载（i.pximg.net/img-zip-ugoira/ 同样需要 Referer；显式放行 zip 魔数）
    data = _px_fetch_bytes(src, allow_zip=True)
    if not data:
        _px_log("ugoira zip download failed")
        return None
    zip_path = os.path.join(dl_dir, f"UD_px_{illust_id}_ugoira.zip")
    with open(zip_path, "wb") as fh:
        fh.write(data)

    # 解压到独立目录
    out_dir = os.path.join(dl_dir, f"UD_px_{illust_id}_ugoira")
    os.makedirs(out_dir, exist_ok=True)
    frame_files = []
    with _zip.ZipFile(zip_path) as zf:
        for name in sorted(zf.namelist()):
            if name.endswith("/"):
                continue
            zf.extract(name, out_dir)
            frame_files.append(os.path.join(out_dir, name))
    os.remove(zip_path)
    if not frame_files:
        _px_log("ugoira zip empty")
        return None

    # concat demuxer 清单（每帧 file + duration=delay/1000；末尾重复最后一帧）
    list_path = os.path.join(dl_dir, f"UD_px_{illust_id}_ugoira_list.txt")
    with open(list_path, "w", encoding="utf-8") as fh:
        for i, fr in enumerate(frames):
            fname = fr.get("file")
            delay = (fr.get("delay") or 100) / 1000.0
            fp = os.path.join(out_dir, fname)
            if not os.path.exists(fp):
                continue
            fh.write(f"file '{fp}'\n")
            fh.write(f"duration {delay:.3f}\n")
        # 末尾重复最后一帧（concat demuxer 要求）
        last = frame_files[-1]
        fh.write(f"file '{last}'\n")

    total_bytes = sum(os.path.getsize(fp) for fp in frame_files if os.path.exists(fp))
    _px_log(f"ugoira: {len(frame_files)} frames, list ready")
    return _safe_json({
        "success": True,
        "files": frame_files,                # 解压出的帧文件（合成失败时保底可见）
        "filename": f"px_{illust_id}_ugoira",
        "path": frame_files[0],
        "needs_ugoira": True,                # Kotlin 新分支开关
        "ugoira_list": list_path,
        "ugoira_frames": len(frame_files),
        "platform": "pixiv",
        "size_mb": round(total_bytes / (1024 * 1024), 2),
    })


def _px_download(url, dl_dir, progress_callback=None, base_opts=None):
    """Pixiv 主入口：cookie → /ajax/illust/{id} 详情 → 分流（ugoira/单图/多图）。

    链路（设计 §3.1）：详情 API → illustType==2 走 _px_ugoira；pageCount==1 走
    urls.original 单张；pageCount>1 走 /pages 逐张（UD_px_{id}_p{n}.{ext}，
    魔数校验，逐张进度，sleep(0.5)）。无 cookie 公开作品兜底可下，R-18/需登录
    作品失败给友好提示。失败 return None 交上层。
    """
    import time as _time

    _px_log(f"enter: url={url[:80]}")
    illust_id = _px_extract_id(url)
    # pximg.net 直链（无 illust id）：带 Referer 落盘（防盗链 403，文件名取 URL 末段）
    if "pximg.net" in url and not illust_id:
        data = _px_fetch_bytes(url)
        if not data:
            return None
        ext = "jpg"
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            ext = "png"
        elif data[:4] == b"RIFF":
            ext = "webp"
        base = url.rstrip("/").split("/")[-1].split("?")[0] or "pximg"
        fp = os.path.join(dl_dir, f"UD_px_{base}.{ext}")
        with open(fp, "wb") as fh:
            fh.write(data)
        _px_log(f"direct: {os.path.basename(fp)} {len(data)}B")
        return _safe_json({
            "success": True,
            "files": [fp],
            "filename": os.path.basename(fp),
            "path": fp,
            "needs_remux": False,
            "size_mb": round(len(data) / (1024 * 1024), 2),
            "platform": "pixiv",
            "title": os.path.basename(fp),
        })

    if not illust_id:
        _px_log("illust id not found")
        return None

    try:
        body = _px_api(f"/ajax/illust/{illust_id}")
        if not body:
            _px_log("illust detail failed (可能需要登录/R-18)")
            return _safe_json({
                "success": False,
                "error": "Pixiv 作品获取失败：" + (_px_last_error or "作品可能需要登录（R-18/关注限定）或网络受限") + "，请先点 Pixiv 登录后重试",
            })

        illust_type = body.get("illustType")
        page_count = body.get("pageCount", 1)
        title = (body.get("title") or f"px_{illust_id}")[:80]
        user_name = (body.get("userName") or body.get("userId") or "")[:40]
        _px_log(f"illust {illust_id}: type={illust_type} pages={page_count} title={title}")

        # ugoira（动图 illustType=2）
        if str(illust_type) == "2":
            return _px_ugoira(illust_id, dl_dir, progress_callback)

        # 单图 / 多图：urls.original 或 /pages 逐张
        img_urls = []
        if page_count == 1:
            original = (body.get("urls") or {}).get("original")
            if original:
                img_urls = [original]
        if not img_urls:
            pages = _px_api(f"/ajax/illust/{illust_id}/pages")
            if not pages:
                _px_log("pages api failed")
                return None
            img_urls = [p.get("urls", {}).get("original") or p.get("urls", {}).get("regular")
                        for p in pages]
            img_urls = [u for u in img_urls if u]
        if not img_urls:
            _px_log("no image urls")
            return None

        files = []
        total = 0
        for i, u in enumerate(img_urls):
            data = _px_fetch_bytes(u)
            if not data:
                _px_log(f"page {i} download failed")
                continue
            ext = "jpg"
            if data[:8] == b"\x89PNG\r\n\x1a\n":
                ext = "png"
            elif data[:4] == b"RIFF":
                ext = "webp"
            suffix = f"_p{i}" if len(img_urls) > 1 else ""
            fp = os.path.join(dl_dir, f"UD_px_{illust_id}{suffix}.{ext}")
            with open(fp, "wb") as fh:
                fh.write(data)
            files.append(fp)
            total += len(data)
            _px_log(f"page {i}: {len(data)}B")
            if progress_callback is not None:
                try:
                    progress_callback(int(100 * (i + 1) / len(img_urls)), "saved " + os.path.basename(fp))
                except Exception:
                    pass
            if i < len(img_urls) - 1:
                _time.sleep(0.5)  # 风控收紧：逐张 0.5s 间隔
        if not files:
            _px_log("no output file")
            return None

        _px_log(f"done: {len(files)} file(s)")
        return _safe_json({
            "success": True,
            "files": files,
            "filename": f"px_{illust_id} ({len(files)}图)" if len(files) > 1 else os.path.basename(files[0]),
            "path": files[0],
            "needs_remux": False,
            "size_mb": round(total / (1024 * 1024), 2),
            "platform": "pixiv",
            "title": title,
        })
    except Exception as e:
        msg = str(e)
        low = msg.lower()
        # 失败分类（设计 §4.6）：需登录/R-18 / 作品不存在 / 网络
        if any(k in low for k in ("login", "r-18", "r18", "auth")):
            _px_log("failed: 需登录或 R-18 作品 — 请先登录 Pixiv")
        elif "404" in low or "not found" in low:
            _px_log("failed: 作品不存在或已删除")
        elif any(k in low for k in ("ssl", "timeout", "connection")):
            _px_log("failed: network error")
        else:
            _px_log(f"failed: {type(e).__name__}: {msg[:160]}")
        return None


# ========== 微博专属管线 ==========
# 接口选型（docs/design_weibo.md §1）：A 线主路径 m.weibo.cn/statuses/show?id={wid}，
# 零 cookie 可得完整 mblog（图文 + 视频直链）；weibo.com PC ajax 被 Sina Visitor
# System 统一拦截（无 cookie 返 HTML、无 Referer 403）、container/getIndex 实测
# 432 风控，均不作主路径。
# 第一大坑（同 i.pximg.net）：sinaimg.cn 与 weibocdn.com 强校验 Referer，
# 无 Referer 一律 403 → 全链路（图片 + 视频 + 直链）必须带 Referer: https://m.weibo.cn/。
# 原图规则（设计 §3.1 实测）：pics[].large.url 的 size 段是 mw2000（≈2000px 压缩档，
# 1.12MB），改写为 large 得真原图（3.64MB；large 与 original 字节等价，取 large 规范值）。
# 视频：page_info.urls 清晰度实测序 mp4_720p_mp4 > mp4_hd_mp4 > mp4_ld_mp4 >
# media_info.stream_url_hd > stream_url；直链带 Expires 签名 → 即取即下，不缓存不复用。
# 风控收紧（对齐 IG/Pixiv 已落地策略）：主路径只打 1 次 show（+ 必要时 1 次 extend），
# 多图逐张 sleep(0.5)，失败即 return None / error JSON，不做外层轮询重试。

_WB_UA_API = ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) "
              "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1")
_WB_UA_DESKTOP = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
_WB_REFERER = "https://m.weibo.cn/"

# _wb_fetch_bytes 内存上限（字节）：全量读内存仅限图片/直链小文件；视频直链必须
# 走 _requests_download_retry 流式（心跳防看门狗误杀 + 防 OOM）
_WB_FETCH_MAX_BYTES = 8 * 1024 * 1024

# 微博最近一次失败原因（供 _wb_download / download_image 分流组用户友好文案；
# 写读同源、成功清零，对齐 Pixiv _px_last_error 范式）
_wb_last_error = ""


def _wb_log(msg):
    try:
        print(f"[weibo] {msg}", flush=True)
    except Exception:
        pass


_WB_ALPHA = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _wb_bid2mid(bid):
    """weibo.com/{uid}/{bid} 的 base62 短 ID → 十进制 mid。
    算法（设计 §3.4 实测双向验证）：从右往左每 4 字符一组（非整串 base62），
    4 字符组结果左补零到 7 位。实测真值："RiqoY4sQ5" → "5343913961064173"。"""
    out, i = "", len(bid)
    while i > 0:
        seg = bid[max(0, i - 4): i]
        n = 0
        for c in seg:
            n = n * 62 + _WB_ALPHA.index(c)
        out = (str(n).zfill(7) if len(seg) == 4 else str(n)) + out
        i -= 4
    return out


def _wb_mid2bid(mid):
    """_wb_bid2mid 的逆变换：mid 从右往左每 7 位十进制一组，逐组转 base62，
    7 位组左补零到 4 字符。实测真值："5343913961064173" → "RiqoY4sQ5"。"""
    out, i = "", len(str(mid))
    m = str(mid)
    while i > 0:
        seg = m[max(0, i - 7): i]
        n, s = int(seg), ""
        while n > 0:
            s = _WB_ALPHA[n % 62] + s
            n //= 62
        out = (s.zfill(4) if len(seg) == 7 else s) + out
        i -= 7
    return out


def _wb_expand_short(url, max_hops=2):
    """t.cn 短链逐跳 302 展开（纯 302、无登录/无风控，设计 §3.4）；
    最多 max_hops 跳，失败原样返回。"""
    import requests as _req
    cur = url
    try:
        for _ in range(max_hops):
            r = _req.get(cur, headers={"User-Agent": _WB_UA_DESKTOP},
                         allow_redirects=False, stream=True, timeout=15)
            loc = r.headers.get("Location")
            r.close()
            if not loc or r.status_code not in (301, 302, 303, 307, 308):
                break
            cur = loc if loc.startswith("http") else f"https://{urlparse(cur).netloc}{loc}"
    except Exception as e:
        _wb_log(f"shortlink resolve failed: {type(e).__name__}: {str(e)[:120]}")
    return cur


def _wb_extract_id(url):
    """微博单帖 URL → wid（mid/bid 统一归一为十进制 mid 串）；否则 None。

    覆盖形态（设计 §3.4）：m.weibo.cn/status|detail/{mid}、weibo.com|weibo.cn/{uid}/{bid或mid}、
    t.cn/{code}（302 展开后递归判定）。bid 段 9-10 位（正则预筛 9-20 字符，换算前
    再限 9-10 位，排除 /{uid}/profile、/home 等子页路径误判）；用户主页/话题/搜索等非单帖形态 → None。"""
    low = (url or "").lower()
    m = re.search(r'm\.weibo\.cn/(?:status|detail)/(\d{10,})', url)
    if m:
        return m.group(1)
    m = re.search(r'(?:weibo\.com|weibo\.cn)/(\d{5,20})/([0-9A-Za-z]{9,20})', url)
    if m:
        tail = m.group(2)
        if tail.isdigit():
            return tail
        # bid 段 9-10 位校验（真实 bid 均 9-10 位）：更长的字母段是畸形/子页链接，
        # 不进 base62 换算（防纯数字组误判出荒谬 mid）
        if not (9 <= len(tail) <= 10):
            return None
        try:
            return _wb_bid2mid(tail)
        except Exception:
            return None
    if "t.cn/" in low:
        target = _wb_expand_short(url)
        if target and target != url:
            return _wb_extract_id(target)
    return None


def _wb_orig_url(pic):
    """pics[i] → 真原图 URL：large.url 的 size 段改写为 large（host/pid/扩展名不变，
    设计 §3.1；gif 帖 pid 尾即 .gif，替换后扩展名不变）。幂等：已是 large 原样返回；
    结构异常返回 None。"""
    if not isinstance(pic, dict):
        return None
    u = ((pic.get("large") or {}).get("url")) or pic.get("url") or ""
    if not u:
        return None
    m = re.search(r"(sinaimg\.cn/)([a-z0-9]+)(/)", u, re.IGNORECASE)
    if m:
        return u[:m.start(2)] + "large" + u[m.end(2):]
    return u


def _wb_cookie_header():
    """微博登录 cookie（WebView 登录入口捕获，SUB/SUBP 等）。
    三域 fallback：weibo.com → m.weibo.cn → weibo.cn（设计 §6.4/R13）。"""
    for dom in ("weibo.com", "m.weibo.cn", "weibo.cn"):
        ck = _get_cookies(dom)
        if ck:
            return ck
    return ""


def _wb_visitor_cookies():
    """访客 cookie 链（B 线/可选加固，设计 §5 已实测通）：genvisitor → incarnate
    换 SUB/SUBP/SVB/SRT/SRF。主路径零 cookie 可用，仅 R1 高频 432 时的加固备案。"""
    import requests as _req
    try:
        r = _req.post(
            "https://passport.weibo.com/visitor/genvisitor",
            data={"cb": "gen_callback",
                  "fp": '{"os":"1","browser":"chrome","fonts":"[]","screenInfo":"1920*1080*24"}'},
            headers={"User-Agent": _WB_UA_DESKTOP, "Referer": "https://weibo.com/"},
            timeout=15)
        tid = (r.json().get("data") or {}).get("tid")
        if not tid:
            _wb_log("visitor: genvisitor no tid")
            return ""
        r2 = _req.get(
            "https://weibo.com/guest/visitor?a=incarnate",
            params={"t": tid, "w": "2", "c": "100", "gc": "",
                    "cb": "cross_domain", "from": "weibo", "_rand": "0.1"},
            headers={"User-Agent": _WB_UA_DESKTOP, "Referer": "https://weibo.com/"},
            timeout=15)
        pairs = re.findall(r'"(SUB|SUBP|SVB|SRT|SRF)"\s*:\s*"([^"]*)"', r2.text)
        ck = "; ".join(f"{k}={v}" for k, v in pairs if v)
        _wb_log(f"visitor cookies: {len(pairs)} item(s)")
        return ck
    except Exception as e:
        _wb_log(f"visitor cookies failed: {type(e).__name__}: {str(e)[:120]}")
        return ""


def _wb_api_show(wid):
    """A 线主路径：GET m.weibo.cn/statuses/show?id={wid} → data.mblog dict。
    头 = 移动 UA + Referer + X-Requested-With + MWeibo-Pwa（设计 §5）。
    响应不以 { 开头 = Visitor System HTML 拦截（200 假成功陷阱，R5）→ 判失败。
    ok!=1 按errno/文案分类写 _wb_last_error；成功清零并返回 data。"""
    global _wb_last_error
    import requests as _req
    headers = {
        "User-Agent": _WB_UA_API,
        "Referer": _WB_REFERER,
        "X-Requested-With": "XMLHttpRequest",
        "MWeibo-Pwa": "1",
    }
    ck = _wb_cookie_header()  # 登录用户加固（降低 432 概率）；访客为空不影响主路径
    if ck:
        headers["Cookie"] = ck
    try:
        r = _req.get(f"https://m.weibo.cn/statuses/show?id={wid}", headers=headers, timeout=20)
    except Exception as e:
        _wb_last_error = f"网络请求失败：{type(e).__name__}"
        _wb_log(f"show {wid} exception: {type(e).__name__}")
        return None
    if r.status_code != 200:
        if r.status_code == 432:
            _wb_last_error = "432 微博风控拦截（请求过于频繁），请稍后再试"
        else:
            _wb_last_error = f"HTTP {r.status_code}（微博接口请求失败）"
        _wb_log(f"show {wid} -> {r.status_code}")
        return None
    text = r.text.lstrip("\ufeff").lstrip()
    if not text.startswith("{"):
        _wb_last_error = "微博返回了网页而非数据（访客校验拦截），请稍后再试"
        _wb_log(f"show {wid}: non-JSON body ({len(text)}B)")
        return None
    try:
        data = r.json()
    except Exception:
        _wb_last_error = "微博接口返回无法解析的数据"
        return None
    if data.get("ok") != 1:
        errno = data.get("errno")
        msg = str(data.get("msg") or "")
        low = msg.lower()
        if "频繁" in msg or "fast" in low or "frequent" in low:
            _wb_last_error = "微博接口限流，请稍后再试"
        elif any(k in msg for k in ("不存在", "已删除", "已取消")):
            _wb_last_error = "微博不存在或已删除"
        else:
            _wb_last_error = f"微博接口返回错误（errno={errno}）：{msg[:120]}" if msg else \
                f"微博接口返回错误（errno={errno}）"
        _wb_log(f"show {wid}: ok!=1 errno={errno} msg={msg[:80]}")
        return None
    _wb_last_error = ""  # 成功即清零
    return data.get("data") or {}


def _wb_api_longtext(wid):
    """长文正文：/statuses/extend?id={wid} → data.longTextContent（HTML，仅文案用途）。
    失败/未命中返回空串（不影响产物管线）。"""
    import requests as _req
    headers = {
        "User-Agent": _WB_UA_API,
        "Referer": _WB_REFERER,
        "X-Requested-With": "XMLHttpRequest",
        "MWeibo-Pwa": "1",
    }
    try:
        r = _req.get(f"https://m.weibo.cn/statuses/extend?id={wid}", headers=headers, timeout=20)
        if r.status_code != 200:
            _wb_log(f"extend {wid} -> {r.status_code}")
            return ""
        data = r.json()
        if data.get("ok") == 1:
            return (data.get("data") or {}).get("longTextContent") or ""
    except Exception as e:
        _wb_log(f"extend failed: {type(e).__name__}")
    return ""


def _wb_fetch_bytes(url, referer=_WB_REFERER):
    """带 Referer 的二进制下载 + 魔数校验（JPEG/PNG/GIF/WEBP/MP4 ftyp）+ 大小下限，
    防 Visitor System/风控 HTML 假产物（200 + HTML 陷阱，R5）。
    sinaimg.cn 与 weibocdn.com 无 Referer 一律 403（实测矩阵 §3.3）。
    失败写 _wb_last_error 并返回 None。视频大文件请走 _requests_download_retry 流式
    （心跳防看门狗误杀），本函数面向图片/直链小文件：stream 流式读入，超
    _WB_FETCH_MAX_BYTES（Content-Length 预检 + 累计双保险）即拒绝，防大文件 OOM。"""
    global _wb_last_error
    import requests as _req
    headers = {"User-Agent": _WB_UA_DESKTOP, "Referer": referer}
    try:
        r = _req.get(url, headers=headers, timeout=60, stream=True)
    except Exception as e:
        _wb_last_error = f"网络请求失败：{type(e).__name__}"
        _wb_log(f"fetch {url[:80]} exception: {type(e).__name__}")
        return None
    if r.status_code != 200:
        if r.status_code == 403:
            _wb_last_error = "403 防盗链校验失败（Referer 缺失或链接过期）"
        elif r.status_code == 432:
            _wb_last_error = "432 微博风控拦截，请稍后再试"
        else:
            _wb_last_error = f"HTTP {r.status_code}（下载失败）"
        _wb_log(f"fetch {url[:80]} -> {r.status_code}")
        return None
    total = int(r.headers.get("content-length", 0) or 0)
    if total > _WB_FETCH_MAX_BYTES:
        _wb_last_error = f"文件过大（{round(total / (1024 * 1024), 1)}MB），超出直接下载上限"
        _wb_log(f"fetch oversize: {total}B")
        # 同下：close 独立设防，异常不逃逸（直链图片分支不在大 try 内）
        try:
            r.close()
        except Exception:
            pass
        return None
    chunks, got = [], 0
    # 读流循环必须自带 try：改 stream=True 后真正的数据读取发生在 iter_content
    # （外层 try 只包 get），中途断流异常若逃逸 → 图文帖整帖中断丢已下图片 /
    # 直链图片分支把英文异常暴露给上层。旧非流式实现整个响应体在 get 内读完、
    # 异常可被捕获，此处恢复等价的失败归档契约（None + _wb_last_error）。
    try:
        for chunk in r.iter_content(1 << 16):
            chunks.append(chunk)
            got += len(chunk)
            if got > _WB_FETCH_MAX_BYTES:
                _wb_last_error = f"文件超过 {round(_WB_FETCH_MAX_BYTES / (1024 * 1024))}MB 上限"
                _wb_log(f"fetch over cap while streaming: {got}B")
                # close 独立设防：若落在外层 try 内，close 抛异常会被下方 except
                # 捕获并覆盖「超上限」归因
                try:
                    r.close()
                except Exception:
                    pass
                return None
    except Exception as e:
        _wb_last_error = f"数据传输中断：{type(e).__name__}"
        _wb_log(f"fetch {url[:80]} stream exception: {type(e).__name__}")
        try:
            r.close()
        except Exception:
            pass
        return None
    data = b"".join(chunks)
    ok = (data[:2] == b"\xff\xd8" or data[:8] == b"\x89PNG\r\n\x1a\n"
          or data[:4] == b"GIF8" or data[:4] == b"RIFF"
          or data[4:8] == b"ftyp")
    if not ok or len(data) < 256:
        _wb_last_error = "响应内容不是有效图片/视频数据"
        _wb_log(f"bad magic/size: {data[:8]!r}")
        return None
    _wb_last_error = ""  # 成功即清零
    return data


def _wb_pick_video_url(page_info):
    """视频直链选取：清晰度实测序 mp4_720p_mp4 > mp4_hd_mp4 > mp4_ld_mp4 >
    media_info.stream_url_hd > stream_url（设计 §3.2）。无直链/游客受限帖 → None。"""
    if not page_info:
        return None
    urls = page_info.get("urls") or {}
    for k in ("mp4_720p_mp4", "mp4_hd_mp4", "mp4_ld_mp4"):
        u = urls.get(k)
        if u:
            return u
    mi = page_info.get("media_info") or {}
    return mi.get("stream_url_hd") or mi.get("stream_url") or None


def _wb_download(url, dl_dir, progress_callback=None, base_opts=None):
    """微博主入口（设计 §4.1 数据流）：wid 解析（t.cn 短链在 _wb_extract_id 内 302
    展开）→ /statuses/show API → 图片/视频/混合分流 → _safe_json 契约。

    - sinaimg.cn / weibocdn.com 直链（无 wid）：带 Referer 直接落盘（防 403 防盗链）。
    - 图片：pics[] → _wb_orig_url size 段改写 large → _wb_fetch_bytes →
      UD_wb_{wid}_p{i}.{ext}；魔数校验；逐张 progress("saved …")；sleep(0.5)。
    - 视频：_wb_pick_video_url → _requests_download_retry 流式（带 Referer + 心跳，
      直链带 Expires 签名即取即下，R8）→ UD_wb_{wid}.mp4；落盘后验 ftyp 魔数。
    - 混合帖：图片与视频都下，产物合并 files[]。
    - 失败（接口失败/无产物/直链失败）：返回 success=false 的 error JSON（短路，
      不透传通用提取器）；非单帖形态返回 None 交上层降级链。
    """
    global _wb_last_error
    import time as _time

    _wb_log(f"enter: url={url[:80]}")
    _wb_last_error = ""  # 入口清零：防上次失败残值漏进本次归因（串味）
    wid = _wb_extract_id(url)
    if not wid and "t.cn/" in url.lower():
        # t.cn 展开后落点非单帖形态（R12：短链可能复用成非微博落地页）→ 不硬下
        return _safe_json({"success": False, "error": "微博短链落点不是可下载的单帖内容"})
    if not wid:
        if "sinaimg.cn" in url or "weibocdn.com" in url:
            # 视频直链（.mp4，带 Expires 签名即取即下）：流式落盘。_wb_fetch_bytes
            # 全量读内存且无 progress 回调 → downloadVideo 看门狗 120s 无心跳判停滞
            # 误杀（PythonBridge stallS=120）+ 大文件 OOM 面；与 show 主路径视频段
            # 同款 _requests_download_retry（Referer + 心跳 + 重试 + 断点续传）。
            if re.search(r"\.mp4([?#]|$)", url, re.IGNORECASE):
                # 文件名带 URL 指纹：固定名 UD_wb_direct.mp4 + resume=True 会让
                # 上次失败残留的半截文件被当断点续传基底（旧字节 + 新视频尾部 =
                # 损坏文件却判 success，真网已复现），指纹隔离不同直链的残留。
                import hashlib
                _direct_name = "UD_wb_" + hashlib.md5(
                    url.encode("utf-8")).hexdigest()[:10] + ".mp4"
                _vpath = os.path.join(dl_dir, _direct_name)
                # .part 中转落盘：下载期间写 _vpath + ".part"，成功后 os.replace
                # 原子转正。_requests_download_retry 失败时半截残留在 .part 里，
                # 由下方统一清理——既不污染用户既有完整文件（同 URL 二次下载是
                # 常态：签名在 Expires 窗口内逐字符稳定），也杜绝残留被 resume
                # 当基底。失败删除仅针对本次新建的 .part，永不触碰成品名文件。
                _part = _vpath + ".part"

                def _dcb(done, tot):
                    if progress_callback is not None and tot:
                        try:
                            progress_callback(min(99, int(100 * done / tot)), "下载中")
                        except Exception:
                            pass

                if _requests_download_retry(
                        url, _part,
                        {"User-Agent": _WB_UA_DESKTOP, "Referer": _WB_REFERER},
                        progress_cb=_dcb):
                    with open(_part, "rb") as fh:
                        _vhead = fh.read(12)
                    _vsize = os.path.getsize(_part)
                    if _vhead[4:8] != b"ftyp" or _vsize < 100 * 1024:
                        _wb_log(f"direct video bad magic/size: {_vhead[:8]!r} {_vsize}B")
                        try:
                            os.remove(_part)
                        except Exception:
                            pass
                        _wb_last_error = "视频响应不是有效 MP4 数据"
                        return _safe_json({
                            "success": False,
                            "error": "微博直链下载失败：" + _wb_last_error,
                        })
                    os.replace(_part, _vpath)  # 原子转正：成品名文件只在此处产生
                    _wb_last_error = ""  # 成功即清零
                    _wb_log(f"direct video: {os.path.basename(_vpath)} {_vsize}B")
                    return _safe_json({
                        "success": True,
                        "files": [_vpath],
                        "filename": os.path.basename(_vpath),
                        "path": _vpath,
                        "needs_remux": False,
                        "size_mb": round(_vsize / (1024 * 1024), 2),
                        "platform": "weibo",
                        "title": os.path.basename(_vpath),
                    })
                _wb_log("direct video download failed (3 tries)")
                # 失败清理：只删本次的 .part 半截文件，成品名文件（含用户既有
                # 完整视频）永不触碰。空 .part（连接层失败一个字节没写）也删。
                try:
                    os.remove(_part)
                except Exception:
                    pass
                return _safe_json({
                    "success": False,
                    "error": "微博直链下载失败：" + (_wb_last_error or "视频下载失败（网络重试耗尽）"),
                })
            # 图片直链：_wb_fetch_bytes（小文件，内存上限 _WB_FETCH_MAX_BYTES）
            data = _wb_fetch_bytes(url)
            if not data:
                return _safe_json({
                    "success": False,
                    "error": "微博直链下载失败：" + (_wb_last_error or "防盗链校验失败"),
                })
            ext = "jpg"
            if data[:8] == b"\x89PNG\r\n\x1a\n":
                ext = "png"
            elif data[:4] == b"GIF8":
                ext = "gif"
            elif data[:4] == b"RIFF":
                ext = "webp"
            elif data[4:8] == b"ftyp":
                ext = "mp4"
            base = url.rstrip("/").split("/")[-1].split("?")[0] or "wb"
            # URL 末段自带扩展名时剥离，防与魔数推导 ext 拼成 .jpg.jpg 双扩展名
            base = re.sub(r"\.(jpg|jpeg|png|gif|webp|mp4)$", "", base, flags=re.IGNORECASE) or "wb"
            fp = os.path.join(dl_dir, f"UD_wb_{base}.{ext}")
            with open(fp, "wb") as fh:
                fh.write(data)
            _wb_log(f"direct: {os.path.basename(fp)} {len(data)}B")
            return _safe_json({
                "success": True,
                "files": [fp],
                "filename": os.path.basename(fp),
                "path": fp,
                "needs_remux": False,
                "size_mb": round(len(data) / (1024 * 1024), 2),
                "platform": "weibo",
                "title": os.path.basename(fp),
            })
        _wb_log("weibo id not found")
        _wb_last_error = "未识别到微博单帖链接（非单帖形态交上层降级链处理）"
        return None

    try:
        mblog = _wb_api_show(wid)
        if not mblog:
            _wb_log(f"show failed: {_wb_last_error[:60]}")
            return _safe_json({
                "success": False,
                "error": "微博获取失败：" + (_wb_last_error or "微博可能已删除或网络受限"),
            })

        # 转发帖：正文是转发语、媒体在被转发微博里 → 取 retweeted_status 的媒体
        retweeted = mblog.get("retweeted_status")
        if isinstance(retweeted, dict) and (retweeted.get("pics") or retweeted.get("page_info")):
            mblog = retweeted

        text = re.sub(r"<[^>]+>", "", str(mblog.get("text") or "")).strip()
        title = (text.splitlines()[0] if text else "")[:80] or f"wb_{wid}"
        _wb_log(f"wid {wid}: pic_num={mblog.get('pic_num')} has_video={bool(_wb_pick_video_url(mblog.get('page_info')))}")

        files = []
        total = 0

        # ① 图片：pics[] → size 段改写 large → 逐张（单图/多图/混合帖图片部分）
        pics = mblog.get("pics") or []
        for i, pic in enumerate(pics):
            u = _wb_orig_url(pic)
            if not u:
                _wb_log(f"pic {i}: no url, skip")
                continue
            data = _wb_fetch_bytes(u)
            if not data:
                _wb_log(f"pic {i} download failed: {_wb_last_error[:60]}")
                continue
            ext = "jpg"
            if data[:8] == b"\x89PNG\r\n\x1a\n":
                ext = "png"
            elif data[:4] == b"GIF8":
                ext = "gif"
            elif data[:4] == b"RIFF":
                ext = "webp"
            fp = os.path.join(dl_dir, f"UD_wb_{wid}_p{i}.{ext}")
            with open(fp, "wb") as fh:
                fh.write(data)
            files.append(fp)
            total += len(data)
            _wb_log(f"pic {i}: {len(data)}B ({ext})")
            if progress_callback is not None:
                try:
                    progress_callback(int(100 * (i + 1) / max(1, len(pics))),
                                      "saved " + os.path.basename(fp))
                except Exception:
                    pass
            if i < len(pics) - 1:
                _time.sleep(0.5)  # 风控收紧：逐张 0.5s 间隔

        # ② 视频：清晰度选取 → 流式直下（心跳防看门狗误杀；Expires 签名即取即下 R8）。
        # .part 中转同直链分支：失败半截留 .part 统一删，成品名文件与用户既有
        # 完整视频不被触碰（连接层失败一个字节没写也按保留成品处理）。
        # .part 名带 URL 指纹：vpath 是 wid 级而 video_url 随 rendition 变
        # （游客→登录、清晰度档变化），崩溃孤儿 .part 若按 wid 命名，下一次
        # 换 rendition 会被 Range 续传当基底 → 旧段+新段拼接损坏却判 success
        # （同直链分支已修的残留类）。同一次调用内 video_url 恒定，attempt
        # 2/3 的续传不受影响；崩溃孤儿代价是不再被同名复用回收（可接受）。
        video_url = _wb_pick_video_url(mblog.get("page_info"))
        if video_url:
            vpath = os.path.join(dl_dir, f"UD_wb_{wid}.mp4")
            import hashlib as _hl
            vpart = "{}.{}.part".format(
                vpath, _hl.md5(video_url.encode("utf-8")).hexdigest()[:8])

            def _vcb(done, tot):
                if progress_callback is not None and tot:
                    try:
                        progress_callback(min(99, int(100 * done / tot)), "下载中")
                    except Exception:
                        pass

            if _requests_download_retry(
                    video_url, vpart,
                    {"User-Agent": _WB_UA_DESKTOP, "Referer": _WB_REFERER},
                    progress_cb=_vcb):
                with open(vpart, "rb") as fh:
                    head = fh.read(12)
                vsize = os.path.getsize(vpart)
                if head[4:8] != b"ftyp" or vsize < 100 * 1024:
                    _wb_log(f"video bad magic/size: {head[:8]!r} {vsize}B")
                    try:
                        os.remove(vpart)
                    except Exception:
                        pass
                    _wb_last_error = "视频响应不是有效 MP4 数据"
                else:
                    os.replace(vpart, vpath)  # 原子转正：成品名文件只在此处产生
                    files.append(vpath)
                    total += vsize
                    _wb_log(f"video: {vsize}B")
                    if progress_callback is not None:
                        try:
                            progress_callback(100, "saved " + os.path.basename(vpath))
                        except Exception:
                            pass
            else:
                _wb_log("video download failed (3 tries)")
                _wb_last_error = "视频下载失败（网络重试耗尽）"
                # 只删本次 .part，成品名文件（既有完整视频）保留
                try:
                    os.remove(vpart)
                except Exception:
                    pass

        # ③ 长文补充：isLongText → /statuses/extend（仅文案，不参与落盘，R11）
        if mblog.get("isLongText"):
            long_html = _wb_api_longtext(wid)
            if long_html:
                long_text = re.sub(r"<[^>]+>", "", long_html).strip()
                if long_text:
                    title = long_text.splitlines()[0][:80]

        if not files:
            _wb_log("no output file")
            err = _wb_last_error or "微博无可下载的图片/视频（游客受限或内容为外链）"
            return _safe_json({"success": False, "error": "微博下载失败：" + err})

        _wb_log(f"done: {len(files)} file(s)")
        return _safe_json({
            "success": True,
            "files": files,
            "filename": f"wb_{wid} ({len(files)}文件)" if len(files) > 1 else os.path.basename(files[0]),
            "path": files[0],
            "needs_remux": False,
            "size_mb": round(total / (1024 * 1024), 2),
            "platform": "weibo",
            "title": title,
        })
    except Exception as e:
        _wb_log(f"failed: {type(e).__name__}: {str(e)[:160]}")
        _wb_last_error = f"微博下载内部异常：{type(e).__name__}"
        return None


# ========== 贴吧专属管线（客户端 JSON 协议） ==========
# 接口选型（docs/design_tieba.md §1 实测）：A 线 c.tieba.baidu.com/c/f/pb/page
# （FormUrlEncoded + sign=md5(排序 k=v 拼接+"tiebaclient!!!")，实测去 sign→110001），
# 零 cookie 可用；web 路线全 403（百度安全验证）、protobuf 重写无收益，均不采用。
# 三条实测红线（§2.3/§3，PC 逐字节复现）：
# ① 图片 origin_src 的 ?tbpicau= token 必须保留、host 不得改写——否则 200 + 3.8–4.3KB
#   合法 JPEG 占位图（魔数 ffd8ffe0 完全通过）→ 仅验魔数不够，必须叠加
#   响应字节数 >= origin_size*0.9 的尺寸校验（实测占位图 4262/3802B vs 原图 1512454B）；
# ② 视频（type=5）只有带 tbau token 的 link 可下（去 query/vhsrc 均 401），token 日期
#   绑定 → 解析后立即下载，不缓存不跨任务复用；
# ③ 服务端 page 元数据不可信（PC 实测 total_page 随 rn 漂移、pn=1 谎报 has_more=0，
#   floor 的 total_page=1 但 pn=2 仍有数据）→ 终止条件以「无新增 id」为首要，
#   空列表兜底，最大页数封顶。
# 风控收紧（对齐 IG/Pixiv/微博已落地策略）：串行 + 逐张 sleep(0.3)，失败即 return
# None / error JSON，不并发轰炸；视频 .part 中转 + os.replace 原子转正（微博返工同款）。

_TB_UA = "bdtb for Android 12.25.1.0"
_TB_SECRET = "tiebaclient!!!"
_TB_API_BASE = "https://c.tieba.baidu.com"

# 贴吧最近一次失败原因（写读同源、成功清零，对齐 _px_last_error/_wb_last_error 范式）
_tb_last_error = ""


def _tb_log(msg):
    try:
        print(f"[tieba] {msg}", flush=True)
    except Exception:
        pass


def _tb_sign(params):
    """贴吧客户端协议签名：参数按 key 排序后 k=v 直接拼接（无分隔符），
    md5(拼接串 + 'tiebaclient!!!')。与 TiebaLite SortAndSignInterceptor 口径一致，
    PC 实测被服务端接受（去掉 sign → error_code=110001，单测覆盖）。"""
    import hashlib as _hashlib
    raw = "".join(f"{k}={params[k]}" for k in sorted(params))
    return _hashlib.md5((raw + _TB_SECRET).encode()).hexdigest()


def _tb_common_params(extra=None):
    """公共参数（设计 §1.3 实测最小可用集合；BDUSS 留空——公开贴全接口免登录）。
    字段名以 TiebaLite HttpConstant.kt / ProtobufRequest 为准。"""
    import time as _time
    ms = int(_time.time() * 1000)
    p = {
        "_client_id": f"wappc_{ms}_{ms % 100000}",
        "_client_type": "2", "_os_version": "33", "model": "M2012K11AC",
        "net_type": "1", "_phone_imei": "", "timestamp": str(ms),
        "active_timestamp": str(ms // 1000),
        "android_id": "YmR0Yi10ZXN0LXByb3Zl", "baiduid": "0" * 32,
        "brand": "google", "cmode": "1", "cuid": "bdtbtestprove01",
        "cuid_galaxy2": "bdtbtestprove01", "cuid_gid": "", "c3_aid": "A00-",
        "event_day": _time.strftime("%Y%m%d"), "extra": "",
        "first_install_time": str(ms), "framework_ver": "3340042",
        "from": "tieba", "is_teenager": "0", "last_update_time": str(ms),
        "mac": "02:00:00:00:00:00", "sample_id": "1", "sdk_ver": "2.34.0",
        "start_scheme": "", "start_type": "1", "swan_game_ver": "1038000",
        "_client_version": "12.25.1.0", "oaid": "",
    }
    if extra:
        p.update(extra)
    p["sign"] = _tb_sign(p)
    return p


def _tb_api(path, extra, allow_retry=True):
    """统一 API getter：POST FormUrlEncoded（公共参数 + sign）→ JSON dict。
    错误码映射（设计 §2.2 实测）：350008=贴已删除，4=贴不存在/可能已删除，
    110001=签名错误（自检信号），404 类=楼中楼 pid 不存在。失败返回 None。
    allow_retry=False 供 401 重取元数据的单次重试用（防递归放大）。"""
    global _tb_last_error
    import requests as _req
    data = _tb_common_params(extra)
    headers = {"User-Agent": _TB_UA, "Content-Type": "application/x-www-form-urlencoded",
               "Cookie": "ka=open"}
    try:
        r = _req.post(f"{_TB_API_BASE}{path}", data=data, headers=headers, timeout=20)
    except Exception as e:
        _tb_last_error = f"网络请求失败：{type(e).__name__}"
        _tb_log(f"api {path} exception: {type(e).__name__}")
        return None
    if r.status_code != 200:
        if r.status_code == 403:
            _tb_last_error = "403 百度安全验证拦截，请稍后再试"
        else:
            _tb_last_error = f"HTTP {r.status_code}（贴吧接口请求失败）"
        _tb_log(f"api {path} -> {r.status_code}")
        return None
    try:
        j = r.json()
    except Exception:
        _tb_last_error = "贴吧接口返回无法解析的数据"
        return None
    ec = j.get("error_code")
    if ec != 0:
        if ec == 110001 and allow_retry:
            # 签名被拒：时间戳参数跨秒边界时可能过期——刷新公共参数重试一次
            _tb_log(f"api {path} sign rejected, retrying once with fresh params")
            return _tb_api(path, extra, allow_retry=False)
        _tb_last_error = {
            350008: "该贴已被删除",
            4: "贴子不存在或可能已删除",
            110001: "贴吧签名校验失败（程序缺陷，请反馈日志）",
        }.get(ec) or f"贴吧接口错误（error_code={ec}）：{str(j.get('error_msg') or '')[:80]}"
        _tb_log(f"api {path} error_code={ec}")
        return None
    _tb_last_error = ""  # 成功即清零
    return j


def _tb_extract_id(url):
    """贴吧单贴 URL → tid（十进制串）；否则 None。
    覆盖：tieba.baidu.com/p/{tid}（含 share/frs 等追踪参数路径）、
    tieba.baidu.com/f?kz={tid}、m.tieba.baidu.com/mo/q/m?kz={tid}。
    /f?kw=（吧列表）等非单贴形态 → None（由 analyze 明确报不支持，不静默）。"""
    if not url:
        return None
    m = re.search(r'tieba\.baidu\.com/p/(\d{6,20})', url)
    if m:
        return m.group(1)
    m = re.search(r'[?&]kz=(\d{6,20})', url)
    if m:
        return m.group(1)
    return None


def _tb_is_direct_media(url):
    """tiebapic/imgsrc 图片直链 / tb-video 视频直链判定（用户复制直链场景）。
    直链的 query 里带 token，外层任何环节禁止剥 query。"""
    low = (url or "").lower()
    if "tiebapic.baidu.com" in low or "imgsrc.baidu.com" in low:
        return "image"
    if "tb-video.bdstatic.com" in low:
        return "video"
    return None


def _tb_fetch_bytes(url, expected_size=0, min_bytes=8192):
    """图片二进制下载 + 魔数校验 + 尺寸门（设计 §2.3 红线：占位图是合法 JPEG，
    仅验魔数抓不到）：
    - 魔数：JPEG/PNG/GIF/WEBP 任一；
    - 尺寸门：expected_size（origin_size）已知时要求 >= expected_size*0.9；
      未知时要求 >= min_bytes（8KB——实测占位图 3.8–4.3KB，8KB 下限可拦）。
    - URL 原样使用（含 query token），不改 host、不去参数。
    校验失败报错不落盘，返回 None 并写 _tb_last_error。"""
    global _tb_last_error
    import requests as _req
    headers = {"User-Agent": _TB_UA}
    try:
        r = _req.get(url, headers=headers, timeout=60)
    except Exception as e:
        _tb_last_error = f"网络请求失败：{type(e).__name__}"
        _tb_log(f"fetch {url[:80]} exception: {type(e).__name__}")
        return None
    if r.status_code != 200:
        if r.status_code == 403:
            _tb_last_error = "403 资源被拦截（token 失效或触发风控）"
        else:
            _tb_last_error = f"HTTP {r.status_code}（图片下载失败）"
        _tb_log(f"fetch {url[:80]} -> {r.status_code}")
        return None
    data = r.content
    ok_magic = (data[:2] == b"\xff\xd8" or data[:8] == b"\x89PNG\r\n\x1a\n"
                or data[:4] == b"GIF8" or data[:4] == b"RIFF")
    if not ok_magic:
        _tb_last_error = "响应内容不是有效图片数据"
        _tb_log(f"bad magic: {data[:8]!r}")
        return None
    if expected_size and len(data) < expected_size * 0.9:
        _tb_last_error = "图片疑似占位图（尺寸校验失败）"
        _tb_log(f"size gate: got {len(data)}B expect >={int(expected_size * 0.9)}B (origin {expected_size}B)")
        return None
    if not expected_size and len(data) < min_bytes:
        _tb_last_error = "图片疑似占位图（尺寸异常过小）"
        _tb_log(f"size gate: got {len(data)}B < min {min_bytes}B")
        return None
    _tb_last_error = ""  # 成功即清零
    return data


def _tb_pick_image_url(content_item):
    """图片字段优先级（设计 §2.3）：origin_src → big_cdn_src → cdn_src → src。
    返回 (url, expected_size)。expected_size（origin_size）只在命中 origin_src
    时返回——回退档（big_cdn/cdn/src）是服务端缩图，尺寸必然远小于 origin_size，
    拿它判尺寸门会假阴性（真图被当占位图拒掉）。无可用字段返回 (None, 0)。"""
    for k in ("origin_src", "big_cdn_src", "cdn_src", "src"):
        u = content_item.get(k)
        if u:
            # 只有 origin_src 才配 origin_size 判门；其余档位尺寸未知走 8KB 下限
            esz = int(content_item.get("origin_size") or 0) if k == "origin_src" else 0
            return u, esz
    return None, 0


def _tb_pick_video_url(content_item):
    """视频（type=5）直链：只有 link（带 tbau token 的转码版）可下（设计 §3 实测：
    去 query 401、vhsrc 401、播放页 JS 壳）。返回 link 或 None。"""
    return content_item.get("link") or None


def _tb_ext_from_magic(data):
    """魔数 → 扩展名（jpg/png/gif/webp）。"""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"GIF8":
        return "gif"
    if data[:4] == b"RIFF":
        return "webp"
    return "jpg"


def _tb_collect_posts(url, tid, max_pages=50):
    """主贴楼层数据收集：/c/f/pb/page 逐页（rn=30），楼中楼并入。
    终止条件（设计 §2.2 + PC 实测强化）：has_more/total_page 均不可信
    （pn=1 谎报 has_more=0、total_page 随 rn 漂移）→ 唯一可靠终止条件是
    「本页无新增 id」，空列表兜底，max_pages 封顶。
    URL 参数接入（P2：normalize 保留但此前被完全忽略）：
    - ?pn=N：从第 N 页开始收集（用户指定起始页；仍按「无新增 id」翻到尾，
      全贴语义不变，只是起点前移，pn=1 缺省行为不变）。
    - ?see_lz=1：只看楼主（lz=1 服务端过滤，单页模式——楼主楼层可能跨多页，
      同样按「无新增 id」翻页；lz=1 时服务端已按 lz 过滤，翻页仍可靠）。
    返回 post dict 列表（按楼层序，已去重）。"""
    global _tb_last_error
    import time as _time
    # URL 参数解析（直链无 tid 不进本函数；缺省 pn=1 / see_lz=0）
    start_pn = 1
    see_lz = False
    try:
        m = re.search(r'[?&]pn=(\d+)', url or "")
        if m:
            start_pn = max(1, int(m.group(1)))
        see_lz = bool(re.search(r'[?&]see_lz=1', url or ""))
    except Exception:
        pass
    seen = set()
    posts = []
    for pn in range(start_pn, start_pn + max_pages):
        j = _tb_api("/c/f/pb/page", {"kz": tid, "pn": str(pn), "rn": "30", "lz": "1" if see_lz else "0",
                                     "with_floor": "1", "floor_rn": "10", "r": "1"})
        if j is None:
            # 已删除/不存在等业务错误：首页直接失败，翻页中途失败用已有产出继续
            if pn == 1:
                return None
            _tb_log(f"page {pn} failed mid-scan: {_tb_last_error[:60]}")
            break
        page_posts = j.get("post_list") or []
        new_ids = [p.get("id") for p in page_posts if p.get("id") not in seen]
        if not new_ids:
            break  # 无新增 = 到尾（首要且唯一的可靠终止条件）
        seen.update(new_ids)
        posts.extend(p for p in page_posts if p.get("id") in new_ids)
        _tb_log(f"page {pn}: +{len(new_ids)} (total {len(posts)}, "
                f"has_more={(j.get('page') or {}).get('has_more')}, "
                f"total_page={(j.get('page') or {}).get('total_page')})")
        # has_more/total_page 均不作为终止依据（PC 实测：rn=10 pn=1 谎报 has_more=0
        # 但 total_page=32，rn=30 报 11 页——完全不可信）。仅靠无新增 id 终止，
        # 代价是贴尾多一次空页请求（0.3s 间隔内，换确定性）。
        if pn < max_pages:
            _time.sleep(0.3)  # 频率收紧：页间 0.3s（R4）
    if not posts:
        _tb_log("no posts collected")
        return None
    return posts


def _tb_iter_content_images(posts):
    """遍历主楼 + 楼中楼（sub_post_list 是 {sub_post_list:[…], pid} 的 dict 包裹，
    PC 实测）的 content，产出 (楼层标签, content_item, 图或视频) 序列。
    只产出 type=3（图片）与 type=5（视频）项。"""
    for post in posts:
        for c in (post.get("content") or []):
            t = c.get("type")
            if t == 3:
                yield f"p{post.get('id')}", c, "image"
            elif t == 5:
                yield f"p{post.get('id')}", c, "video"
        spl = post.get("sub_post_list")
        subs = spl.get("sub_post_list") if isinstance(spl, dict) else spl
        for sub in (subs or []):
            if not isinstance(sub, dict):
                continue
            for c in (sub.get("content") or []):
                t = c.get("type")
                if t == 3:
                    yield f"p{post.get('id')}-s{sub.get('pid') or sub.get('id')}", c, "image"
                elif t == 5:
                    yield f"p{post.get('id')}-s{sub.get('pid') or sub.get('id')}", c, "video"


def _tb_download(url, dl_dir, progress_callback=None, base_opts=None):
    """贴吧主入口（设计 §2/§3/§4）：tid/直链识别 → /c/f/pb/page 逐页收集 →
    图片（token 保留 + 尺寸门）与视频（link 现取现用 + .part 原子转正）统一落盘
    → _safe_json 契约（files 数组多文件）。

    - 图片直链（tiebapic/imgsrc）：expected_size 未知 → 走 8KB 下限 + 魔数门。
    - 视频直链（tb-video）：用户提供带 token 的完整 link 才可下（去 query 401），
      .part 中转 + os.replace 原子转正，失败不触碰成品名文件（微博返工同款）。
    - 失败：返回 success=false error JSON（短路，不透传通用提取器——status 页是
      403 风控墙，透传必产假产物）；非单贴形态返回 None 交上层。
    """
    global _tb_last_error
    import time as _time

    _tb_log(f"enter: url={url[:80]}")

    # 直链分支：图片 / 视频（用户复制直链场景）
    direct = _tb_is_direct_media(url)
    if direct == "image":
        data = _tb_fetch_bytes(url)
        if not data:
            return _safe_json({
                "success": False,
                "error": "贴吧直链下载失败：" + (_tb_last_error or "token 失效或资源受限"),
            })
        fp = os.path.join(dl_dir, f"UD_tieba_{hashlib.md5(url.encode()).hexdigest()[:10]}.{_tb_ext_from_magic(data)}")
        with open(fp, "wb") as fh:
            fh.write(data)
        _tb_log(f"direct image: {os.path.basename(fp)} {len(data)}B")
        return _safe_json({
            "success": True, "files": [fp], "filename": os.path.basename(fp),
            "path": fp, "needs_remux": False,
            "size_mb": round(len(data) / (1024 * 1024), 2),
            "platform": "tieba", "title": os.path.basename(fp),
        })
    if direct == "video":
        # token 现取现用（tbau 日期绑定，R2）：立即下载不缓存
        name = "UD_tieba_v" + hashlib.md5(url.encode()).hexdigest()[:10] + ".mp4"
        vpath = os.path.join(dl_dir, name)
        part = vpath + ".part"

        def _dcb(done, tot):
            if progress_callback is not None and tot:
                try:
                    progress_callback(min(99, int(100 * done / tot)), "下载中")
                except Exception:
                    pass

        if _requests_download_retry(url, part, {"User-Agent": _TB_UA}, progress_cb=_dcb):
            with open(part, "rb") as fh:
                head = fh.read(12)
            vsize = os.path.getsize(part)
            if head[4:8] != b"ftyp" or vsize < 100 * 1024:
                _tb_log(f"direct video bad magic/size: {head[:8]!r} {vsize}B")
                try:
                    os.remove(part)
                except Exception:
                    pass
                return _safe_json({
                    "success": False,
                    "error": "贴吧视频直链下载失败：响应不是有效 MP4（token 可能失效，请重新分享链接）",
                })
            os.replace(part, vpath)  # 原子转正：成品名文件只在此处产生
            _tb_log(f"direct video: {name} {vsize}B")
            return _safe_json({
                "success": True, "files": [vpath], "filename": name,
                "path": vpath, "needs_remux": False,
                "size_mb": round(vsize / (1024 * 1024), 2),
                "platform": "tieba", "title": name,
            })
        try:
            os.remove(part)  # 失败清理：只删本次 .part 半截，成品名永不触碰
        except Exception:
            pass
        return _safe_json({
            "success": False,
            "error": "贴吧视频直链下载失败：" + (_tb_last_error or "网络重试耗尽（token 现取现用，请重新分享链接）"),
        })

    # 单贴分支
    tid = _tb_extract_id(url)
    if not tid:
        _tb_log("tieba id not found")
        return None

    try:
        posts = _tb_collect_posts(url, tid)
        if posts is None:
            return _safe_json({
                "success": False,
                "error": "贴吧获取失败：" + (_tb_last_error or "贴子可能已删除或网络受限"),
            })

        # 逐楼逐内容收集下载任务（图片 + 视频，主楼 + 楼中楼）
        jobs = []  # (楼层标签, kind, url, expected_size)
        seen_urls = set()
        for tag, item, kind in _tb_iter_content_images(posts):
            if kind == "image":
                u, esz = _tb_pick_image_url(item)
                if u and u not in seen_urls:
                    seen_urls.add(u)
                    jobs.append((tag, "image", u, esz))
            else:
                u = _tb_pick_video_url(item)
                if u and u not in seen_urls:
                    seen_urls.add(u)
                    jobs.append((tag, "video", u, int(item.get("origin_size") or 0)))

        # 楼中楼页码兜底收集：floor_rn=10 只内联前 10 条，超出部分 /c/f/pb/floor 逐页
        # （设计 §2.4：floor 的 total_page 不可信，翻到空列表为止 + 去重 + 页数上限）
        import time as _time2
        for post in posts:
            spl = post.get("sub_post_list")
            subs = spl.get("sub_post_list") if isinstance(spl, dict) else spl
            if not subs:
                continue
            sp0 = subs[0] if isinstance(subs, list) and subs else None
            if not isinstance(sp0, dict):
                continue
            pid = sp0.get("pid") or sp0.get("id")
            if not pid:
                continue
            known = {s.get("pid") or s.get("id") for s in subs if isinstance(s, dict)}
            # pn 从 1 起翻（设计红线：内联受 floor_rn=10 截断——实测样本贴 pn1=29
            # 条/pn2=28 条且交集 0，从 2 翻会永久丢第 11–29 条楼中楼）。
            # known 已含内联 pid，pn=1 与内联重复的子楼会被下方去重过滤，不重复入 jobs。
            for pn in range(1, 31):
                j = _tb_api("/c/f/pb/floor", {"kz": tid, "pid": str(pid), "pn": str(pn), "rn": "30"})
                if j is None:
                    _tb_log(f"floor {pid} pn={pn} failed: {_tb_last_error[:60]}")
                    break
                page_subs = j.get("subpost_list") or j.get("sub_post_list") or []
                if isinstance(page_subs, dict):
                    page_subs = page_subs.get("sub_post_list") or []
                new_subs = [s for s in page_subs
                            if isinstance(s, dict) and (s.get("pid") or s.get("id")) not in known]
                if not new_subs:
                    break
                for s in new_subs:
                    known.add(s.get("pid") or s.get("id"))
                    for c in (s.get("content") or []):
                        if c.get("type") == 3:
                            u, esz = _tb_pick_image_url(c)
                            if u and u not in seen_urls:
                                seen_urls.add(u)
                                jobs.append((f"p{post.get('id')}-s{s.get('pid') or s.get('id')}", "image", u, esz))
                        elif c.get("type") == 5:
                            u = _tb_pick_video_url(c)
                            if u and u not in seen_urls:
                                seen_urls.add(u)
                                jobs.append((f"p{post.get('id')}-s{s.get('pid') or s.get('id')}", "video", u, 0))
                _time2.sleep(0.3)

        if not jobs:
            _tb_log("no media in thread")
            return _safe_json({
                "success": False,
                "error": "贴吧下载失败：贴内未发现图片/视频（纯文字贴或接口未下发媒体）",
            })
        _tb_log(f"media jobs: {len(jobs)} (img: {sum(1 for x in jobs if x[1] == 'image')}, "
                f"video: {sum(1 for x in jobs if x[1] == 'video')})")

        # 串行下载（R4 频率收紧）：图片 _tb_fetch_bytes（尺寸门），视频流式 .part
        files = []
        total = 0
        idx = 0
        for tag, kind, u, esz in jobs:
            idx += 1
            if kind == "image":
                data = _tb_fetch_bytes(u, expected_size=esz)
                if not data:
                    _tb_log(f"img {idx}/{len(jobs)} failed ({tag}): {_tb_last_error[:60]}")
                    continue  # 单张失败跳过，不中断整贴
                fp = os.path.join(dl_dir, f"UD_tieba_{tid}_{idx:03d}.{_tb_ext_from_magic(data)}")
                with open(fp, "wb") as fh:
                    fh.write(data)
                files.append(fp)
                total += len(data)
                _tb_log(f"img {idx}/{len(jobs)}: {len(data)}B ({tag})")
                if progress_callback is not None:
                    try:
                        progress_callback(int(100 * idx / len(jobs)), "saved " + os.path.basename(fp))
                    except Exception:
                        pass
                _time.sleep(0.3)  # 逐张间隔（R4）
            else:
                vpath = os.path.join(dl_dir, f"UD_tieba_{tid}_{idx:03d}.mp4")
                # .part 名带 URL 指纹（微博 d763e67 同款）：vpath 按 idx 命名，
                # 崩溃孤儿 .part 若按 idx 复用，重跑时同 idx 可能对应不同媒体
                # URL（楼层增删/接口排序变化）→ Range 续传把旧媒体字节拼进新
                # 视频判 success。指纹隔离：同 URL 崩溃续传保留，跨 URL 永不复用。
                import hashlib as _hl
                part = "{}.{}.part".format(
                    vpath, _hl.md5(u.encode("utf-8")).hexdigest()[:8])

                def _vcb(done, tot):
                    if progress_callback is not None and tot:
                        try:
                            progress_callback(min(99, int(100 * idx / len(jobs)) +
                                                  int(99 * done / tot / len(jobs))), "下载中")
                        except Exception:
                            pass

                if _requests_download_retry(u, part, {"User-Agent": _TB_UA}, progress_cb=_vcb):
                    with open(part, "rb") as fh:
                        head = fh.read(12)
                    vsize = os.path.getsize(part)
                    if head[4:8] != b"ftyp" or vsize < 100 * 1024:
                        _tb_log(f"video {idx} bad magic/size: {head[:8]!r} {vsize}B")
                        try:
                            os.remove(part)
                        except Exception:
                            pass
                        continue
                    os.replace(part, vpath)  # 原子转正
                    files.append(vpath)
                    total += vsize
                    _tb_log(f"video {idx}/{len(jobs)}: {vsize}B ({tag})")
                    if progress_callback is not None:
                        try:
                            progress_callback(int(100 * idx / len(jobs)), "saved " + os.path.basename(vpath))
                        except Exception:
                            pass
                else:
                    try:
                        os.remove(part)
                    except Exception:
                        pass
                    _tb_log(f"video {idx} failed: 401/token 失效（现取现用机制下重试需重取整贴元数据）")

        if not files:
            _tb_log("no output file")
            return _safe_json({
                "success": False,
                "error": "贴吧下载失败：" + (_tb_last_error or "全部媒体下载失败（token 失效或网络受限）"),
            })
        _tb_log(f"done: {len(files)} file(s), {len(jobs) - len(files)} failed")
        return _safe_json({
            "success": True,
            "files": files,
            "filename": f"tieba_{tid} ({len(files)}文件)" if len(files) > 1 else os.path.basename(files[0]),
            "path": files[0],
            "needs_remux": False,
            "size_mb": round(total / (1024 * 1024), 2),
            "platform": "tieba",
            "title": f"tieba_{tid}",
        })
    except Exception as e:
        _tb_log(f"failed: {type(e).__name__}: {str(e)[:160]}")
        return None


def _tiktok_download(url, dl_dir, progress_callback=None, base_opts=None):
    """
    TikTok 专管线（纯 Python 自研，PC + 模拟器双验证）：
    短链 302 展开长链 → session GET 详情页拿 cookies（tt_chain_token 在
    Set-Cookie 里）→ __UNIVERSAL_DATA_FOR_REHYDRATION__ JSON 提取 playAddr
    → 同 session 直下完整 MP4（h264+aac 已拼音轨）。
    关键：① playAddr 裸 requests 403，必须带详情页 session 的 cookies；
    ② 不走 yt-dlp——其网页抓取在模拟器 Chaquopy 里有清不掉的代理来源
    （_fix_proxy 启用的 PC 代理对 TikTok 坏），自研管线全程 requests+proxies={}
    显式直连。失败降级 yt-dlp（PC 环境可用）。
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
        s = req.Session()
        s.headers["User-Agent"] = ua
        r = s.get(page_url, timeout=25, proxies={})  # 显式直连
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
                title = safe  # 标题派生文件名（_find_downloaded 按模板+mtime 捞）

        out = os.path.join(dl_dir, f"UD_{title}.mp4")
        # 同 session 带 cookies 直下（裸 requests 403；session 已有 tt_chain_token）
        total = 0
        with s.get(play, stream=True, timeout=30, proxies={},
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
        # 验证 MP4 魔数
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


def _ytdlp_base_opts():
    """yt-dlp 基础配置，包含 cookies。
    socket_timeout=8：识别链路 Kotlin 侧 25s 守护，网络抖动一次若耗 20s（默认）即
    误判超时（合法分析被抛弃且任务仍在后台跑）；8s 内失败即快速报错重试。"""
    opts = {
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": False,
        "nocheckcertificate": False,
        "socket_timeout": 8,
        "user_agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36",
    }
    return opts


# ========== 核心功能 ==========

def analyze_url(url):
    # 抖音纯文本口令：识别阶段不搜（25s 守护必超时），直接乐观放行，
    # 真实解析（WebView 搜索 + 作品形态探测）留到 download 阶段。
    try:
        import dy_note as _dyn
        if _dyn.looks_like_douyin_handle(url):
            _douyin_log("analyze: douyin handle text, defer to download")
            return _safe_json({
                "success": True,
                "title": "抖音图文/实况（口令）",
                "duration": 0,
                "uploader": "",
                "thumbnail": "",
                "formats_count": 1,
                "ext": "jpg",
                "is_image": True,
            })
    except Exception:
        pass
    # 抖音短链/分享文案：先解析落点判形态。图文作品(note/slides)落点若不是 /video/，
    # 误判成视频会掉进视频管线（yt-dlp 不支持 www.douyin.com/note/）直接失败。
    try:
        import dy_note as _dyn2
        _u = _dyn2.extract_url(url)
        if _u and ("douyin.com" in _u or "iesdouyin.com" in _u) and "/video/" not in _u:
            _inf = _dyn2.probe(_u, timeout=5)
            if _inf and _inf.get("kind") == "note":
                _n = len(_inf.get("images") or [])
                _douyin_log("analyze: short link -> note/slides, is_image=True, imgs=" + str(_n))
                return _safe_json({
                    "success": True,
                    "title": (_inf.get("title") or "抖音图文")[:40],
                    "duration": 0,
                    "uploader": _inf.get("author") or "",
                    "thumbnail": "",
                    "formats_count": _n,
                    "ext": "jpg",
                    "is_image": True,
                })
    except Exception as e:
        _douyin_log("analyze: shortlink probe " + type(e).__name__ + ": " + str(e)[:80])
    url = normalize_url(_dy_pre(url))
    try:
        from yt_dlp import YoutubeDL

        opts = _ytdlp_base_opts()
        opts["extract_flat"] = False

        # 平台特殊处理
        domain = _get_domain(url)
        cf = _cookies_file(domain)
        if cf:
            opts["cookiefile"] = cf

        # B站特殊处理
        if "bilibili.com" in domain:
            opts["http_headers"] = {
                "Referer": "https://www.bilibili.com/",
                "Origin": "https://www.bilibili.com",
            }

        # 小红书特殊处理：直接尝试 API
        if "xiaohongshu.com" in domain or "xhslink.com" in domain or "xhslink.cn" in domain:
            xhs_result = _analyze_xhs(url)
            if xhs_result:
                parsed = json.loads(xhs_result)
                if parsed.get("success"):
                    return xhs_result  # API 成功，直接返回
                # API 失败：如果 is_image → 让调用方尝试图片提取
                if parsed.get("is_image"):
                    return xhs_result  # 返回错误（is_image=True 会让前端展示图片）
            # fall through to yt-dlp as last resort

        # YouTube 特殊处理：识别阶段不跑 yt-dlp（需 JS runtime 且慢），确认链接
        # 形态即放行，真实解析留给下载阶段 _yt_download。与 TikTok 同款「形态放行」。
        if "youtube.com" in domain or "youtu.be" in domain:
            vid = _yt_extract_id(url)
            if vid:
                return _safe_json({
                    "success": True,
                    "title": f"yt_{vid}",
                    "duration": 0,
                    "uploader": "",
                    "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                    "formats_count": 1,
                    "ext": "mp4",
                })
            # 非标准形态（playlist 等）fall through yt-dlp

        # X (Twitter) 特殊处理：识别阶段不跑 yt-dlp（其 TwitterIE 网页抓取在模拟器
        # Chaquopy 有代理来源问题且慢），确认链接形态即放行，真实解析留给下载阶段
        # _xtw_download。与 TikTok 同款「形态放行」策略。
        if "x.com" in domain or "twitter.com" in domain:
            ids = _xtw_extract(url)
            title = f"xtw_{ids[1]}" if ids else "xtw_video"
            return _safe_json({
                "success": True,
                "title": title[:200],
                "duration": 0,
                "uploader": ids[0] if ids else "",
                "thumbnail": "",
                "formats_count": 1,
                "ext": "mp4",
            })

        # TikTok 特殊处理：识别阶段不跑 yt-dlp（ impersonation 警告+耗时），确认
        # 链接形态即放行，真实解析留给下载阶段 _tiktok_download。
        if "tiktok.com" in domain:
            title = "tiktok_video"
            try:
                page_url = _tiktok_shortlink_resolve(url)
                m = re.search(r"/video/(\d{10,})", page_url)
                if m:
                    mu = re.search(r"@([\w.\-]+)/video/", page_url)
                    title = f"tiktok_{mu.group(1)}_{m.group(1)}" if mu else f"tiktok_{m.group(1)}"
            except Exception:
                pass
            return _safe_json({
                "success": True,
                "title": title[:200],
                "duration": 0,
                "uploader": "",
                "thumbnail": "",
                "formats_count": 1,
                "ext": "mp4",
            })

        # Instagram 特殊处理：识别阶段不跑 yt-dlp（InstagramIE 强依赖登录 cookie，
        # 未登录必失败 → btnDownload 永不 enable → 下载阶段专管线死锁不可达）。
        # 识别只确认 /p/ /reel/ /reels/ /tv/ 形态即放行，真实解析留给 _ig_download。
        # 与抖音/西瓜同款「形态放行」机制。
        if "instagram.com" in domain:
            code = _ig_extract_id(url)
            if code:
                return _safe_json({
                    "success": True,
                    "title": f"ig_{code}"[:200],
                    "duration": 0, "uploader": "", "thumbnail": "",
                    "formats_count": 1, "ext": "mp4",
                })
            # 非帖子形态（主页/探索/话题）fall through yt-dlp

        # Pixiv 特殊处理：识别阶段不调 pixiv API（无 cookie 必失败 → btnDownload
        # 永不 enable → 下载阶段专管线死锁不可达）。识别只确认 /artworks/{id}
        # 形态即放行，真实解析留给 _px_download。与 YouTube/Instagram 同款范式。
        if "pixiv.net" in domain:
            iid = _px_extract_id(url)
            if iid:
                return _safe_json({
                    "success": True, "title": f"px_{iid}"[:200], "duration": 0,
                    "uploader": "", "thumbnail": "", "formats_count": 1, "ext": "mp4",
                })
            # 非作品形态（主页/搜索/tag）fall through yt-dlp
        # pximg.net 直链：图片直链形态即放行（下载走 _px_download 直链分支带 Referer）。
        # zip（ugoira 压缩包）不放行：_px_download 直链分支的 _px_fetch_bytes 不带
        # allow_zip 必拒 zip → 静默失败；zip 只属于动图作品流（_px_ugoira），不作为独立下载目标。
        if "pximg.net" in domain:
            last_seg = url.rstrip("/").split("/")[-1].split("?")[0]
            if last_seg.lower().endswith(".zip"):
                # fall through yt-dlp（必失败但语义正确：不伪造成可下载图片）
                pass
            else:
                ext = "jpg" if last_seg.lower().endswith((".jpg", ".jpeg")) else ("png" if last_seg.lower().endswith(".png") else "jpg")
                return _safe_json({
                    "success": True, "title": f"px_{last_seg}"[:200],
                    "duration": 0, "uploader": "", "thumbnail": "",
                    "formats_count": 1, "ext": ext,
                })

        # 微博特殊处理：识别阶段不跑 yt-dlp/不调微博 API（WeiboIE 访客高频失败 →
        # btnDownload 永不 enable → 下载阶段专管线死锁不可达）。识别只确认链接形态
        # 即放行，真实解析留给下载阶段 _wb_download。与 YouTube/Instagram 同款范式。
        # t.cn 短链与 weibo 同批放行（域名表/detect/download_video 均已含 t.cn，
        # analyze 漏列即 R4 识别死锁同型：t.cn 落 yt-dlp WeiboIE 访客高频必败 →
        # btnDownload 永不 enable）。展开失败/落点非单帖 → fall through yt-dlp，
        # 失败由上层友好提示；不在识别阶段二次展开，防识别超时。
        if ("weibo.com" in domain or "weibo.cn" in domain or "t.cn" in domain):
            wid = _wb_extract_id(url)  # 可能触发 1 次 t.cn 302 展开（纯 302，无风控）
            if wid:
                return _safe_json({
                    "success": True, "title": f"wb_{wid}"[:200],
                    "duration": 0, "uploader": "", "thumbnail": "",
                    "formats_count": 1, "ext": "mp4",
                })
            # 非单帖形态（用户主页/话题/搜索）fall through yt-dlp → 失败由上层友好提示
        # sinaimg.cn / weibocdn.com 直链：图片/视频直链形态即放行（下载走
        # _wb_download 直链分支带 Referer，防 403 防盗链）
        if "sinaimg.cn" in domain or "weibocdn.com" in domain:
            last_seg = url.rstrip("/").split("/")[-1].split("?")[0]
            low_seg = last_seg.lower()
            ext = "jpg"
            if low_seg.endswith(".png"):
                ext = "png"
            elif low_seg.endswith(".gif"):
                ext = "gif"
            elif low_seg.endswith(".mp4"):
                ext = "mp4"
            return _safe_json({
                "success": True, "title": f"wb_{last_seg}"[:200],
                "duration": 0, "uploader": "", "thumbnail": "",
                "formats_count": 1, "ext": ext,
            })

        # 贴吧特殊处理：识别阶段不跑 yt-dlp（无 Tieba extractor 必失败 →
        # btnDownload 永不 enable → 下载阶段专管线死锁不可达）。识别只确认
        # 单贴/直链形态即放行，真实解析留给 _tb_download。
        if "tieba.baidu.com" in domain or "tiebapic.baidu.com" in domain \
                or "imgsrc.baidu.com" in domain or "tb-video.bdstatic.com" in domain \
                or "tiebac.baidu.com" in domain:
            tid = _tb_extract_id(url)
            if tid:
                return _safe_json({
                    "success": True, "title": f"tieba_{tid}"[:200],
                    "duration": 0, "uploader": "", "thumbnail": "",
                    "formats_count": 1, "ext": "mp4",
                })
            if _tb_is_direct_media(url):
                last_seg = url.rstrip("/").split("/")[-1].split("?")[0]
                ext = "jpg"
                low_seg = last_seg.lower()
                if low_seg.endswith(".png"):
                    ext = "png"
                elif low_seg.endswith(".gif"):
                    ext = "gif"
                elif low_seg.endswith(".mp4"):
                    ext = "mp4"
                return _safe_json({
                    "success": True, "title": f"tieba_{last_seg}"[:200],
                    "duration": 0, "uploader": "", "thumbnail": "",
                    "formats_count": 1, "ext": ext,
                })
            # 吧列表 /f?kw=：明确不支持（不静默失败，R9：无 yt-dlp 兜底）
            if "tieba.baidu.com" in domain:
                return _safe_json({
                    "success": False,
                    "error": "暂不支持吧内帖子列表下载，请粘贴具体帖子链接（tieba.baidu.com/p/{帖子ID}）",
                })


        # 抖音/西瓜特殊处理：识别阶段不跑 yt-dlp（DouyinIE/IxiguaIE 强依赖 fresh
        # cookies，识别必失败 → btnDownload 永不 enable → 下载阶段直链管线死锁不可达）。
        # 识别只需确认链接形态即放行，真实解析留给下载阶段直链管线（_douyin_direct/_ixigua_4k）。
        if ("douyin.com" in domain or "iesdouyin.com" in domain or "ixigua.com" in domain):
            label = "西瓜视频" if "ixigua.com" in domain else "抖音视频"
            title = label
            is_img = False
            try:
                # 尽力补可读标题：短链 302 展开（纯 302 无风控），失败不影响放行
                page_url = _ixigua_shortlink_resolve(url)
                m = (re.search(r"/video/(\d{15,})", page_url)
                     or re.search(r"ixigua\.com/(?:video/)?(\d{15,})", page_url))
                if m:
                    if "xg/video" in page_url:
                        label = "西瓜视频"  # v.douyin.com 落点 xg/video = 西瓜分享码
                    title = f"{label}_{m.group(1)}"
                # 图文/实况判定：note 作品必须走图片管线（返回 is_image=True 前端才会调
                # download_image），否则视频管线拿不到 play_addr 必空。落点已带 /note/
                # 直接判定（零成本）；其余形态再探测一次，失败按视频处理不影响放行。
                if "ixigua" not in domain:
                    if "/note/" in page_url:
                        is_img = True
                        label = "抖音图文"
                    else:
                        try:
                            import dy_note
                            _info = dy_note.probe(url, timeout=8)
                            if _info:
                                if _info.get("kind") == "note":
                                    is_img = True
                                    label = "抖音图文"
                                if _info.get("title"):
                                    title = _info.get("title")[:60]
                                    if is_img:
                                        label = "抖音图文"
                        except Exception:
                            pass
                    if is_img:
                        title = title if label in title else f"{label}_{title}"[:60]
            except Exception:
                pass
            return _safe_json({
                "success": True,
                "title": title[:200],
                "duration": 0,
                "uploader": "",
                "thumbnail": "",
                "formats_count": 1,
                "ext": "jpg" if is_img else "mp4",
                "is_image": is_img,
            })

        # 91porna 特殊处理：识别阶段不跑 yt-dlp（yt-dlp 不支持，必失败 → btnDownload
        # 永不 enable → 下载阶段管线死锁不可达）。识别只需确认 video_key 形态即放行。
        if "91porna.com" in domain:
            kv = re.search(r'video_key=(\d+)', url)
            title = f"91porna_{kv.group(1)}" if kv else "91porna_video"
            return _safe_json({
                "success": True,
                "title": title,
                "duration": 0,
                "uploader": "",
                "thumbnail": "",
                "formats_count": 1,
                "ext": "mp4",
            })

        # missav 特殊处理：识别阶段不跑 yt-dlp（yt-dlp 对 missav 常失败/慢），
        # 识别只需确认链接形态即放行，真实解析留给下载阶段 _missav_download。
        if any(d in domain for d in ("missav.ws", "missav.com", "missav.ai", "missav.ru")):
            slug = url.rstrip("/").split("/")[-1]
            return _safe_json({
                "success": True,
                "title": f"missav_{slug}"[:200],
                "duration": 0,
                "uploader": "",
                "thumbnail": "",
                "formats_count": 1,
                "ext": "mp4",
            })

        # 微信图文特殊处理：识别阶段不跑 yt-dlp（不支持，必失败 → 误入网页图片提取），
        # 识别只确认 mp.weixin.qq.com/s/ 形态即放行，真实解析留给下载阶段 _wx_download。
        if "mp.weixin.qq.com" in domain:
            wxa = _wx_analyze(url)
            if wxa:
                return wxa

        # 微信视频号特殊处理：识别阶段不跑 yt-dlp（不支持），确认 sph 形态即放行，
        # 真实解析留给下载阶段 _ysx_download（元宝两跳）。
        if "weixin.qq.com" in domain and "/sph/" in url:
            ya = _ysx_analyze(url)
            if ya:
                return ya

        # avbebe 特殊处理：识别阶段不跑 yt-dlp（不支持，失败 → 误入网页图片提取），
        # 识别只确认 archives/<id> 形态即放行，真实解析留给下载阶段 _avbebe_download。
        if "avbebe.com" in domain:
            ma = re.search(r'/archives/(\d+)', url)
            title = f"avbebe_{ma.group(1)}" if ma else "avbebe_video"
            return _safe_json({
                "success": True,
                "title": title,
                "duration": 0,
                "uploader": "",
                "thumbnail": "",
                "formats_count": 1,
                "ext": "mp4",
            })

        return _analyze_ytdlp(url, opts)

    except ImportError as e:
        return _safe_json({"success": False, "error": f"yt-dlp 未安装: {e}", "is_image": is_image_url(url)})
    except Exception as e:
        return _safe_json({"success": False, "error": str(e)[:300], "is_image": is_image_url(url)})

def _analyze_ytdlp(url, opts):
    """analyze_url 的 yt-dlp 尾段（函数包装：可被测试整体桩掉，防 fall-through 触网）。"""
    from yt_dlp import YoutubeDL
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)

    return _safe_json({
        "success": True,
        "title": str(info.get("title", ""))[:200],
        "duration": info.get("duration", 0),
        "uploader": str(info.get("uploader", "")),
        "thumbnail": str(info.get("thumbnail", "")),
        "formats_count": len(info.get("formats", [])),
        "ext": str(info.get("ext", "mp4")),
    })


def _has_ffmpeg():
    """检测 ffmpeg 是否可用（Android Chaquopy 默认无；PC/内置 ffmpeg-kit 时有）"""
    try:
        import subprocess
        subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=5)
        return True
    except Exception:
        pass
    loc = os.environ.get("UD_FFMPEG_PATH")
    if loc and os.path.isfile(loc):
        return True
    return False


def _pick_newest_by_template(dl_dir, template_prefix, exts, min_mtime=0):
    """
    按 outtmpl 模板前缀匹配产物文件（UD_<title>.<ext>），mtime 需晚于 min_mtime 兜底，
    消除目录内历史残留文件被误认成本次下载的问题。
    """
    cands = []
    for name in os.listdir(dl_dir):
        if not name.startswith(template_prefix):
            continue
        ext = os.path.splitext(name)[1].lower().strip(".")
        if ext not in exts:
            continue
        path = os.path.join(dl_dir, name)
        if os.path.isfile(path) and os.path.getmtime(path) >= min_mtime:
            cands.append(path)
    if not cands:
        return None
    return max(cands, key=os.path.getmtime)


def _pick_newest(names, dl_dir, exts):
    """从文件名集合中选出最新的指定扩展名文件（返回绝对路径或 None）"""
    cands = [os.path.join(dl_dir, n) for n in names
             if os.path.splitext(n)[1].lower().strip(".") in exts]
    if not cands:
        return None
    return max(cands, key=os.path.getmtime)


def _two_pass_streams(url, dl_dir, v_format, a_format, base_opts, progress_callback=None):
    """
    无 ffmpeg 两遍单流下载（B站 ai.1.0.11~14 已验证方案的通用化）：
    先视频流再音频流，单流不触发 yt-dlp 合并器，产物交 Kotlin MediaMuxer/FFmpegKit 拼装。
    产物按 UD_ 模板前缀 + mtime 时间窗匹配。返回 _safe_json 结果 JSON 串。
    """
    import time as _time
    from yt_dlp import YoutubeDL
    opts = dict(base_opts)
    ts_v = _time.time()
    opts_v = dict(opts); opts_v["format"] = v_format
    with YoutubeDL(opts_v) as ydl:
        ydl.extract_info(url, download=True)
    v_file = _pick_newest_by_template(dl_dir, "UD_", ("mp4", "mkv", "webm"), min_mtime=ts_v)
    if not v_file:
        v_file = _pick_newest_by_template(dl_dir, "UD_", ("mp4", "mkv", "webm"))

    ts_a = _time.time()
    opts_a = dict(opts); opts_a["format"] = a_format
    with YoutubeDL(opts_a) as ydl:
        ydl.extract_info(url, download=True)
    a_file = _pick_newest_by_template(dl_dir, "UD_", ("m4a", "mp3", "mp4"), min_mtime=ts_a)
    if a_file and a_file == v_file:
        a_file = None
    if not a_file:
        a_cands = []
        for name in os.listdir(dl_dir):
            if not name.startswith("UD_"):
                continue
            ext = os.path.splitext(name)[1].lower().strip(".")
            if ext in ("m4a", "mp3", "mp4") and os.path.isfile(os.path.join(dl_dir, name)):
                p = os.path.join(dl_dir, name)
                if p != v_file:
                    a_cands.append(p)
        if a_cands:
            a_file = max(a_cands, key=os.path.getmtime)

    if not v_file:
        return _safe_json({"success": False, "error": "视频流下载失败(可能触发风控, 请重试或保持登录)"})
    if not a_file:
        return _safe_json({"success": True, "filename": os.path.basename(v_file),
                           "path": v_file, "size_mb": round(os.path.getsize(v_file)/(1024*1024), 2),
                           "note": "音频流下载失败, 本次无声音"})
    total = os.path.getsize(v_file) + os.path.getsize(a_file)
    return _safe_json({
        "success": True, "needs_remux": True,
        "filename": os.path.splitext(os.path.basename(v_file))[0],
        "path": v_file, "files": [v_file, a_file],
        "size_mb": round(total/(1024*1024), 2),
    })


def download_video(url, progress_callback=None, audio_only=False):
    if audio_only:
        url_norm = normalize_url(_dy_pre(url))
        dom = _get_domain(url_norm)
        ck = ""
        if "bilibili.com" in dom or "b23.tv" in dom:
            ck = _get_cookies("bilibili.com") or ""
        elif "youtube.com" in dom or "youtu.be" in dom:
            ck = _get_cookies("youtube.com") or ""
        from omnidl.audio import download_audio_only
        return download_audio_only(
            url_norm,
            get_download_dir(),
            _ytdlp_base_opts(),
            progress_hook=_make_progress_hook(progress_callback) if progress_callback else None,
            cookie_header=ck or None,
        )
    # 抖音图文作品（落点 note/slides）：视频管线拿不到 play_addr，yt-dlp 也报
    # Unsupported URL，探到图文就整单转交图文管线（前端误判 is_image=False 时自愈）。
    try:
        import dy_note as _dynv
        _uv = _dynv.extract_url(url)
        if _uv and ("douyin.com" in _uv or "iesdouyin.com" in _uv) and "/video/" not in _uv:
            _infv = _dynv.probe(_uv, timeout=8)
            if _infv and _infv.get("kind") == "note":
                _douyin_log("download_video: shortlink is note/slides -> download_image")
                return download_image(url, progress_callback)
    except Exception as _e:
        _douyin_log("download_video: note probe " + type(_e).__name__ + ": " + str(_e)[:80])
    url = normalize_url(_dy_pre(url))
    domain = _get_domain(url)
    dl_dir = get_download_dir()

    try:
        from yt_dlp import YoutubeDL

        opts = _ytdlp_base_opts()
        opts.update({
            "outtmpl": os.path.join(dl_dir, "UD_%(title).80s.%(ext)s"),
            "progress_hooks": [_make_progress_hook(progress_callback)] if progress_callback else [],
            "max_filesize": 500 * 1024 * 1024,
        })

        has_ff = _has_ffmpeg()
        if has_ff:
            opts["ffmpeg_location"] = os.environ.get("UD_FFMPEG_PATH") or "ffmpeg"

        # === 平台特化 format ===
        if "youtube.com" in domain or "youtu.be" in domain:
            # YouTube 专管线（标准最高码率）：yt-dlp + 特化 format 链（h264+m4a 优先），
            # WebView 登录 cookie 注入（可选，登录拿会员级流）。失败降级通用路径。
            yt = _yt_download(url, dl_dir, progress_callback, opts)
            if yt:
                return yt
            # 降级：通用 yt-dlp 路径
            if has_ff:
                opts["format"] = "bestvideo+bestaudio/best"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]/bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)

        elif "instagram.com" in domain:
            # Instagram 专管线（A 线：单账号 + yt-dlp + WebView 登录 cookie）。
            # 主路径 _ig_download；失败降级通用 yt-dlp（无 cookie 的公开帖可能可下）。
            # 风控约束：低重试、友好提示，不做高频重试（设计 §4.3）。
            ig = _ig_download(url, dl_dir, progress_callback, opts)
            if ig:
                return ig
            # 降级：通用 yt-dlp（h264 优先，兼容 MediaMuxer）
            if has_ff:
                opts["format"] = "best[ext=mp4]/best"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[vcodec^=avc1][ext=mp4]/bestvideo[vcodec^=avc1]/bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)

        elif "pixiv.net" in domain or "pximg.net" in domain:
            # Pixiv 专管线（Web API + PHPSESSID cookie）：ugoira/单图/多图统一处理。
            # i.pximg.net 强校验 Referer（管线内已带）；失败降级通用 yt-dlp。
            # P2-2: 详情失败（需登录/R-18/404 等）现在返回 success=false 的 error JSON——
            # 直接收下短路（artwork 页 yt-dlp 无视频格式，降级必失败还慢）。
            # None（管线未处理形态，如纯 pximg 直链已分流走图片路径）→ 透传通用提取器兜底。
            px_raw = _px_download(url, dl_dir, progress_callback)
            if px_raw:
                return px_raw
            # None：降级通用 yt-dlp（公开作品兜底）
            if has_ff:
                opts["format"] = "best[ext=mp4]/best"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[vcodec^=avc1][ext=mp4]/bestvideo[vcodec^=avc1]/bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)

        elif ("weibo.com" in domain or "weibo.cn" in domain or "t.cn" in domain
              or "sinaimg.cn" in domain or "weibocdn.com" in domain):
            # 微博专管线（A 线 m.weibo.cn/statuses/show 零 cookie，设计 §1/§5）：
            # 图片/视频/混合统一处理，全链路 Referer 防 sinaimg/weibocdn 403（§3.3）。
            # sinaimg/weibocdn 需入条件：.mp4 直链 is_image=False 走本函数，
            # _wb_download 直链分支带 Referer 下载（通用 yt-dlp 无 Referer 必 403）。
            # success=false 的 error JSON 直接收下短路（微博不存在/风控限流，降级必失败
            # 还慢，P2-2 同 Pixiv 范式）；None（非单帖形态）→ 降级通用 yt-dlp。
            wb_raw = _wb_download(url, dl_dir, progress_callback, opts)
            if wb_raw:
                return wb_raw
            if has_ff:
                opts["format"] = "best[ext=mp4]/best"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[vcodec^=avc1][ext=mp4]/bestvideo[vcodec^=avc1]/bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)

        elif ("tieba.baidu.com" in domain or "tiebapic.baidu.com" in domain
              or "tb-video.bdstatic.com" in domain or "tiebac.baidu.com" in domain):
            # 贴吧专管线（客户端 JSON 协议，设计 §1/§4）：视频帖（type=5 的 link
            # 带 tbau token）+ tb-video 直链；/p/{tid} 也可能从 image 侧进来
            # （is_image=False 的兜底面）。无 yt-dlp 兜底（无 Tieba extractor，
            # 降级必失败还慢，R9）——直接返回专管线结果或错误。
            tb_raw = _tb_download(url, dl_dir, progress_callback, opts)
            if tb_raw:
                return tb_raw
            return _safe_json({
                "success": False,
                "error": "贴吧下载失败：" + (_tb_last_error or "贴子可能已删除或网络受限"),
            })

        elif "bilibili.com" in domain:
            # 4K 路径优先：直接以 playurl 实际下发为准（SESSDATA+qn=120+fourk=1，
            # 严格筛 id==120 流），不用猜 yt-dlp 元数据（元数据里的 2160 流可能是
            # 需 VIP 的 HEVC Main10，实际不可下载）。拿不到（非VIP/无限免/无4K片源）
            # 自动降级 yt-dlp 现有双轨逻辑。
            grpc_result = _bili_4k(url, dl_dir, progress_callback)
            if grpc_result:
                return grpc_result
            # B站 DASH: 视频/音频分轨
            if has_ff:
                # ffmpeg 可用 → 单次下载并合并出有声视频（实证 1080P+AAC）
                opts["format"] = "bestvideo+bestaudio/best"
                opts["http_headers"] = {"Referer": "https://www.bilibili.com/", "Origin": "https://www.bilibili.com"}
                cf = _cookies_file(domain)
                if cf: opts["cookiefile"] = cf
                with YoutubeDL(opts) as ydl:
                    ydl.extract_info(url, download=True)
                return _find_downloaded(dl_dir)
            # 无 ffmpeg → 两遍单流下载（通用化方案，交 MediaMuxer 拼装）
            # 视频流必须 H.264(avc1)+mp4: MediaMuxer 不支持 AV1(100026) / HEVC 兼容性差(100113)
            opts["http_headers"] = {"Referer": "https://www.bilibili.com/", "Origin": "https://www.bilibili.com"}
            cf = _cookies_file(domain)
            if cf: opts["cookiefile"] = cf
            return _two_pass_streams(
                url, dl_dir,
                "bestvideo[vcodec^=avc1][height<=1080]/bestvideo[vcodec^=avc1]/bestvideo[vcodec^=avc1][ext=mp4]",
                "bestaudio[ext=m4a]/bestaudio",
                opts, progress_callback)

        elif "x.com" in domain or "twitter.com" in domain:
            # X (Twitter) 专管线：fxtwitter 开放 API 变体链 → h264 mp4 直下
            # （年龄限制帖官方页面只有模糊墓碑，guest token GraphQL 也是 tombstone，
            # fxtwitter 是免登录全量源；PC + 模拟器双验证，纯 requests 无 WebView）。
            xtw = _xtw_download(url, dl_dir, progress_callback)
            if xtw:
                return xtw
            # 降级 yt-dlp 通用路径（锁 h264）
            if has_ff:
                opts["format"] = "best[vcodec^=h264][acodec!=none]/download"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[vcodec^=avc1][ext=mp4]/bestvideo[vcodec^=avc1]/bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)
        elif "tiktok.com" in domain:
            # TikTok 专管线：短链/长链 → yt-dlp TikTokIE 自执行下载。
            # 直链不能自己下（CDN 403，需 yt-dlp 内置 tk=tt_chain_token 请求链），
            # format='download' 流天然 h264+aac 单文件（MediaMuxer 兼容，无需拼装）；
            # bytevc1 流是 h265，勿选。
            tk = _tiktok_download(url, dl_dir, progress_callback, opts)
            if tk:
                return tk
            # 降级 yt-dlp 通用路径（锁 h264）
            if has_ff:
                opts["format"] = "best[vcodec^=h264][acodec!=none]/download"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[vcodec^=avc1][ext=mp4]/bestvideo[vcodec^=avc1]/bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)
        elif "v.douyin.com" in domain:
            # v.douyin.com 分享码既可能是抖音也可能是西瓜：先 302 展开按落点分流
            # （落点含 xg/video 或 ixigua → 西瓜；否则一律按抖音处理）
            page_url = _ixigua_shortlink_resolve(url)
            if "xg/video" in page_url or "ixigua.com" in page_url:
                ixg = _ixigua_4k(url, dl_dir, progress_callback)
                if ixg:
                    return ixg
            dy = _douyin_direct(url, dl_dir, progress_callback)
            if dy:
                return dy
            # 抖音降级：走 yt-dlp DouyinIE（无 ffmpeg 时同样避免 bv*+ba 合并需求）
            opts = _douyin_ytdlp_opts(opts)
            if has_ff:
                opts["format"] = "bv*+ba/b"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)
        elif "douyin.com" in domain or "iesdouyin.com" in domain:
            # 抖音主域（www.douyin.com 长链 / iesdouyin share 页）：WebView 直链优先
            dy = _douyin_direct(url, dl_dir, progress_callback)
            if dy:
                return dy
            opts = _douyin_ytdlp_opts(opts)
            if has_ff:
                opts["format"] = "bv*+ba/b"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)
        elif "ixigua.com" in domain:
            # 西瓜专管线（极简）：分享短链 302 → video_id → play API 直链 MP4（h264+aac 已拼好）
            ixg = _ixigua_4k(url, dl_dir, progress_callback)
            if ixg:
                return ixg
            opts["format"] = "bestvideo*+bestaudio/best" if has_ff else "best"
            opts["http_headers"] = {"Referer": "https://www.ixigua.com/", "Origin": "https://www.ixigua.com"}
        elif "91porna.com" in domain:
            # 91porna 专管线（纯 Python）：detail → packer×2 → m3u8 → AES-128 HLS
            pr = _porna_download(url, dl_dir, progress_callback)
            if pr:
                return pr
            # 降级 yt-dlp（大概率不支持，兜底）
            if has_ff:
                opts["format"] = "bestvideo+bestaudio/best"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)
        elif "missav.ws" in domain or "missav.com" in domain or "missav.ai" in domain or "missav.ru" in domain:
            # missav 专管线（纯 Python）：detail → packer → surrit m3u8 → 无加密 HLS
            ms = _missav_download(url, dl_dir, progress_callback)
            if ms:
                return ms
            # 降级 yt-dlp（兜底）
            if has_ff:
                opts["format"] = "bestvideo+bestaudio/best"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)
        elif "avbebe.com" in domain:
            # avbebe 专管线（纯 Python）：详情页 → 主流 iframe（hgcloud 系）→ 域名跳转
            # → packer → master 最高档 → 无加密 HLS。主流失败降级分流 → yt-dlp 兜底
            av = _avbebe_download(url, dl_dir, progress_callback)
            if av:
                return av
            # 降级 yt-dlp（兜底）
            if has_ff:
                opts["format"] = "bestvideo+bestaudio/best"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)
        elif "xiaohongshu.com" in domain or "xhslink.com" in domain or "xhslink.cn" in domain:
            # 小红书直接用 requests 解析 HTML
            return _download_xhs(url, dl_dir, progress_callback)
        elif "mp.weixin.qq.com" in domain:
            # 微信图文专管线（纯 Python）：picture_page_info_list 解析 →
            # original_info 无水印原图直下 + live_photo 实况 mp4 配对下载。
            # 失败(None)降级 yt-dlp 通用路径兜底。
            wx = _wx_download(url, dl_dir, progress_callback)
            if wx:
                return wx
            if has_ff:
                opts["format"] = "bestvideo+bestaudio/best"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)
        elif "weixin.qq.com" in domain and "/sph/" in url:
            # 视频号专管线（纯 Python）：元宝两跳（get_parse_result → get_feed_info）
            # → h264 直链未加密直下。失败(None)降级 yt-dlp 通用路径兜底。
            ysx = _ysx_download(url, dl_dir, progress_callback)
            if ysx:
                return ysx
            if has_ff:
                opts["format"] = "bestvideo+bestaudio/best"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)
        else:
            # 通用/YouTube：新 yt-dlp 无合并流站点 'best' 直接报 not available。
            # 按 _has_ffmpeg 分流（bv*+ba 无合并器时触发 Need merger，与 B站 ai.1.0.9 同款问题）：
            # 有 ffmpeg → bestvideo+bestaudio/best 合并；无 ffmpeg → 两遍单流交 MediaMuxer
            if has_ff:
                opts["format"] = "bestvideo+bestaudio/best"
            else:
                return _two_pass_streams(
                    url, dl_dir,
                    "bestvideo[ext=mp4]/bestvideo",
                    "bestaudio[ext=m4a]/bestaudio",
                    opts, progress_callback)

        cf = _cookies_file(domain)
        if cf: opts["cookiefile"] = cf

        with YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)

        return _find_downloaded(dl_dir)

    except Exception as e:
        return _safe_json({"success": False, "error": str(e)[:300]})


def _make_progress_hook(cb):
    """cb 可为 Python callable 或 Chaquopy 传入的 Java DownloadProgressCallback 对象。
    心跳兜底：total_bytes/estimate 都缺的源（t==0）不能整段零回调——
    看门狗 120s 无进度判停滞会误杀合法下载，此时按 10% 步进发心跳。"""
    class Hook:
        def __init__(s, c):
            s.c = c
            s.last_beat_pct = -10
        def __call__(s, d):
            if d.get("status") == "downloading" and s.c:
                t = d.get("total_bytes") or d.get("total_bytes_estimate", 0)
                dl = d.get("downloaded_bytes", 0)
                if t > 0:
                    try: s.c(int(dl*100/t), f"{d.get('speed',0)/1024/1024:.1f} MB/s" if d.get('speed') else "")
                    except Exception: pass
                else:
                    # 心跳兜底：无总大小的源按已下载 1MB 步进发回调（防看门狗误杀）
                    mb = dl // (1024*1024)
                    if mb != s.last_beat_pct:
                        s.last_beat_pct = mb
                        try: s.c(min(99, mb), f"{dl/1024/1024:.1f} MB")
                        except Exception: pass
            elif d.get("status") == "finished" and s.c:
                try: s.c(100, "处理中...")
                except Exception: pass
    return Hook(cb)


def _fetch_note_detail(note_id, resolved_url):
    """请求笔记页并解析详情，返回 (state, detail) 或 (None, None)。保留 xsec_token。"""
    try:
        import requests as req
        headers = _xhs_headers()
        cookies = _xhs_cookies()
        page_url = f"https://www.xiaohongshu.com/explore/{note_id}"
        qs = urlparse(resolved_url).query
        if qs:
            page_url += "?" + qs  # xsec_token 缺失时详情页不放数据
        resp = req.get(page_url, headers=headers, cookies=cookies, timeout=15)
        if resp.status_code != 200:
            return None, None
        from parse_state import parse_initial_state, unwrap_note_detail
        state = parse_initial_state(resp.text)
        if not state:
            return None, None
        return state, unwrap_note_detail(state, note_id)
    except Exception:
        return None, None


def _download_xhs(url, dl_dir, progress_callback):
    """
    小红书下载 (2026-09 适配版):
      统一先解析页面详情 → 图文帖直接批量下载 / 视频帖直连 masterUrl 下载。
      yt-dlp 仅作视频兜底（其对小红书适配常滞后）。
    """
    clean_url = normalize_url(url)
    clean_url = _resolve_shortlink(clean_url)
    clean_url = normalize_url(clean_url)
    note_id = _extract_note_id(clean_url)

    if note_id:
        state, detail = _fetch_note_detail(note_id, clean_url)
        if detail:
            # 图文帖 → 批量下载
            if (detail.get("imageList") or detail.get("image_list")) and detail.get("type") != "video":
                return _download_xhs_images(detail, dl_dir, progress_callback)
            # 视频帖 → 直连 masterUrl 下载
            media = ((detail.get("video") or {}).get("media")) or {}
            stream = media.get("stream") or {}
            # stream 分组键不固定(旧版 h264/h265, 2026 版 EF4~EF7), 遍历所有组按码率取最优
            candidates = []
            for tier, arr in stream.items():
                if isinstance(arr, list):
                    for s in arr:
                        if isinstance(s, dict) and s.get("masterUrl"):
                            candidates.append(s)
            video_url = ""
            if candidates:
                best = max(candidates, key=lambda s: s.get("videoBitrate") or 0)
                video_url = best.get("masterUrl", "")
            if not video_url:
                video_url = media.get("url") or (detail.get("video") or {}).get("url") or ""
            if video_url:
                if video_url.startswith("//"):
                    video_url = "https:" + video_url
                return _download_xhs_video_direct(video_url, detail, note_id, dl_dir, progress_callback)

    # 兜底: yt-dlp（视频帖解析失败或非 XHS 结构变化）
    result = _download_fallback(clean_url, dl_dir, "www.xiaohongshu.com", progress_callback)
    parsed = json.loads(result)
    if parsed.get("success"):
        return result

    # yt-dlp 也失败 → 最后再试一次页面图片提取（防风控临时失败）
    if note_id:
        state, detail = _fetch_note_detail(note_id, clean_url)
        if detail and (detail.get("imageList") or detail.get("image_list")):
            return _download_xhs_images(detail, dl_dir, progress_callback)

    return result  # 返回原始错误


def _download_xhs_video_direct(video_url, detail, note_id, dl_dir, progress_callback):
    """直连视频 masterUrl 下载（h264 stream，requests 流式）"""
    try:
        import requests as req
        title = str(detail.get("title") or f"xhs_{note_id[:8]}")[:40]
        safe_title = re.sub(r'[\\/*?:"<>|]', '', title) or f"xhs_{note_id[:8]}"
        filepath = os.path.join(dl_dir, f"UD_{safe_title}.mp4")
        headers = dict(_xhs_headers())
        headers["Referer"] = "https://www.xiaohongshu.com/"
        resp = req.get(video_url, headers=headers, stream=True, timeout=30)
        resp.raise_for_status()
        total = int(resp.headers.get("content-length", 0))
        done = 0
        with open(filepath, "wb") as f:
            for chunk in resp.iter_content(1 << 16):
                f.write(chunk)
                done += len(chunk)
                if progress_callback and total:
                    try:
                        progress_callback(int(done * 100 / total), f"{done/1048576:.1f}/{total/1048576:.1f}MB")
                    except Exception:
                        pass
        size = os.path.getsize(filepath)
        if size < 10 * 1024:
            os.remove(filepath)
            return _safe_json({"success": False, "error": f"视频文件过小({size}B)，可能被风控"})
        return _safe_json({"success": True, "filename": f"{safe_title}.mp4",
                           "path": filepath, "size_mb": round(size / 1048576, 2)})
    except Exception as e:
        return _safe_json({"success": False, "error": f"视频直连下载失败: {str(e)[:150]}"})


def _download_raw_images(img_urls, note_id, dl_dir, progress_callback):
    """直接从 HTML 中匹配到的图片 URL 下载"""
    try:
        import requests as req
        total = len(img_urls)
        downloaded = []
        for i, img_url in enumerate(img_urls):
            ext = "jpg"
            if ".png" in img_url.lower(): ext = "png"
            if ".webp" in img_url.lower(): ext = "webp"
            filename = f"UD_xhs_{note_id[:8]}_{i+1}.{ext}"
            filepath = os.path.join(dl_dir, filename)
            resp = req.get(img_url, headers=_xhs_headers(), stream=True, timeout=30)
            with open(filepath, "wb") as f:
                for chunk in resp.iter_content(65536):
                    f.write(chunk)
            downloaded.append(filepath)
            if progress_callback:
                try: progress_callback(int((i+1)*100/total), f"{i+1}/{total}")
                except Exception: pass
        if downloaded:
            tsize = sum(os.path.getsize(p) for p in downloaded)
            return _safe_json({"success": True, "filename": f"xhs_{note_id[:8]} ({len(downloaded)}张)",
                              "path": os.path.dirname(downloaded[0]), "size_mb": round(tsize/(1024*1024), 2)})
    except Exception:
        pass
    return _safe_json({"success": False, "error": "无法下载图片"})


def _download_xhs_images(detail, dl_dir, progress_callback):
    """下载小红书图文帖的所有图片（URL 提取统一走 _xhs_image_urls，兼容新旧字段）"""
    try:
        import requests as req
        title = str(detail.get("title") or f"xhs_images")[:40]
        safe_title = re.sub(r'[\\/*?:"<>|]', '', title)
        img_list = _xhs_image_urls(detail)

        downloaded = []
        total = len(img_list)
        if not total:
            return _safe_json({"success": False, "error": "未找到可下载的图片"})
        for i, img_url in enumerate(img_list):

            ext = "jpg"
            if ".png" in img_url.lower(): ext = "png"
            elif ".webp" in img_url.lower(): ext = "webp"
            elif ".gif" in img_url.lower(): ext = "gif"

            filename = f"UD_{safe_title}_{i+1}.{ext}"
            filepath = os.path.join(dl_dir, filename)

            headers = _xhs_headers()
            resp = req.get(img_url, headers=headers, stream=True, timeout=30)
            with open(filepath, "wb") as f:
                for chunk in resp.iter_content(65536):
                    f.write(chunk)

            downloaded.append(filepath)
            if progress_callback:
                try: progress_callback(int((i+1)*100/total), f"{i+1}/{total}")
                except Exception: pass

        if downloaded:
            total_size = sum(os.path.getsize(p) for p in downloaded)
            return _safe_json({
                "success": True, "filename": f"{safe_title} ({len(downloaded)}张图)",
                # path 指向真实首图文件；files 为全部落盘文件（App 端逐个 MediaStore 落盘）
                "path": downloaded[0],
                "files": downloaded,
                "size_mb": round(total_size/(1024*1024), 2),
            })
        return _safe_json({"success": False, "error": "未找到可下载的图片"})
    except Exception as e:
        return _safe_json({"success": False, "error": f"图片下载异常: {str(e)[:150]}"})


# ========== 小红书工具函数 ==========

def _resolve_shortlink(url):
    """跟踪短链接重定向获取真实 URL (支持 xhslink.com / xhslink.cn)"""
    if "xhslink.com" in url or "xhslink.cn" in url:
        try:
            import requests as req
            resp = req.get(url, headers=_xhs_headers(), cookies=_xhs_cookies(),
                          allow_redirects=True, timeout=10)
            return resp.url
        except Exception:
            pass
    return url


def _extract_note_id(url):
    """从小红书URL提取 note_id (兼容路径式与query式: /explore?target_note_id=xxx)"""
    m = re.search(r'/item/([a-f0-9]{16,26})', url)
    if m: return m.group(1)
    m = re.search(r'/explore/([a-f0-9]{16,26})', url)
    if m: return m.group(1)
    # App 分享长链: id 在 query 里 (target_note_id/note_id)，勿被 appuid 干扰
    try:
        qs = parse_qs(urlparse(url).query)
        for k in ("target_note_id", "note_id", "noteId"):
            v = qs.get(k, [None])[0]
            if v and re.fullmatch(r'[a-f0-9]{16,26}', v):
                return v
    except Exception:
        pass
    # 兜底仅在路径内找（全 URL 扫描会误抓 appuid 等十六进制参数）
    m = re.search(r'([a-f0-9]{16,26})', urlparse(url).path)
    if m: return m.group(1)
    return None


def _xhs_headers():
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Referer": "https://www.xiaohongshu.com/",
        "Origin": "https://www.xiaohongshu.com",
        "Accept": "application/json, text/plain, */*",
    }


def _xhs_cookies():
    """获取小红书 cookies dict"""
    cookies = {}
    c = _get_cookies("www.xiaohongshu.com")
    if c:
        for item in c.split(';'):
            item = item.strip()
            if '=' in item:
                k, v = item.split('=', 1)
                cookies[k.strip()] = v.strip()
    return cookies


def _download_fallback(url, dl_dir, domain, progress_callback):
    """回退到 yt-dlp 下载"""
    try:
        from yt_dlp import YoutubeDL
        opts = _ytdlp_base_opts()
        opts.update({
            "outtmpl": os.path.join(dl_dir, "UD_%(title).80s.%(ext)s"),
            "format": "best",
            "progress_hooks": [_make_progress_hook(progress_callback)] if progress_callback else [],
        })
        cf = _cookies_file(domain)
        if cf: opts["cookiefile"] = cf
        with YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)
        return _find_downloaded(dl_dir)
    except Exception as e:
        return _safe_json({"success": False, "error": str(e)[:200]})


def _find_downloaded(dl_dir):
    """查找最新下载的文件"""
    files = sorted(
        [f for f in Path(dl_dir).iterdir() if f.is_file()],
        key=lambda p: p.stat().st_mtime, reverse=True
    )
    if files:
        f = files[0]
        return _safe_json({"success": True, "filename": f.name, "path": str(f), "size_mb": round(f.stat().st_size/(1024*1024), 2)})
    return _safe_json({"success": False, "error": "下载完成但未找到文件"})


def _analyze_xhs(url):
    """小红书分析：抓HTML提取 __INITIAL_STATE__ (2026-09 适配 new Map/camelCase/xsec_token)"""
    try:
        import requests as req
        try:
            from parse_state import parse_initial_state, unwrap_note_detail
        except ImportError:
            return _safe_json({"success": False, "error": "parse_state 模块缺失", "is_image": True})

        resolved = _resolve_shortlink(url)
        note_id = _extract_note_id(resolved)
        if not note_id:
            return _safe_json({"success": False, "error": f"无法提取 note_id", "is_image": True})

        headers = _xhs_headers()
        cookies = _xhs_cookies()

        page_url = f"https://www.xiaohongshu.com/explore/{note_id}"
        qs = urlparse(resolved).query
        if qs:
            page_url += "?" + qs  # 保留 xsec_token，缺它详情页不给数据

        resp = req.get(page_url, headers=headers, cookies=cookies, timeout=15)
        if resp.status_code != 200:
            return _safe_json({"success": False, "error": f"页面返回 {resp.status_code}", "is_image": True})

        state = parse_initial_state(resp.text)
        if not state:
            return _safe_json({"success": False, "error": "页面数据解析失败(可能被风控)", "is_image": True})

        detail = unwrap_note_detail(state, note_id)
        if not detail:
            return _safe_json({"success": False, "error": "页面不含笔记", "is_image": True})

        title = str(detail.get("title") or detail.get("desc") or f"xhs_{note_id[:8]}")[:60]
        v = detail.get("video") or {}
        # 与下载分支同判定：2026 新版视频笔记仅 video.media.stream{EF4~EF7} 有值，
        # type 可能非 'video'，imageList(视频封面) 总存在——漏判会误报成图片帖
        has_video = bool(detail.get("type") == "video" or (v.get("media") or {}).get("stream")
                         or v.get("url") or v.get("media"))

        images = _xhs_image_urls(detail)

        result = {
            "success": True, "title": title,
            "uploader": str((detail.get("user") or {}).get("nickname", "")),
            "thumbnail": "", "ext": "mp4",
        }
        if has_video:
            # 视频帖：只报视频信息。imageList 是视频封面图，若一并返回，
            # 前端会按「有 images → 图片帖」显示（用户实测误判为图文）
            result["duration"] = v.get("duration", 0)
            result["formats_count"] = 1
        elif images:
            result["images"] = images
            result["images_count"] = len(images)
            result["note_id"] = note_id  # for downloading

        return _safe_json(result)
    except Exception as e:
        return _safe_json({"success": False, "error": f"分析异常: {str(e)[:100]}", "is_image": True})


def _xhs_image_urls(detail):
    """
    从笔记详情提取图片 URL 列表，兼容新旧两种字段命名:
      新版 camelCase: imageList / urlDefault / infoList[].url
      旧版 snake_case: image_list / url_default / info_list[].url_default
    质量优先级: urlDefault(WB_DFT 档) > infoList 非预览场景 > 预览图
    """
    images = []
    img_list = detail.get("imageList") or detail.get("image_list") or []
    for img in img_list:
        if not isinstance(img, dict):
            continue
        u = img.get("urlDefault") or img.get("url_default") or ""
        if not u:
            infos = img.get("infoList") or img.get("info_list") or []
            # 优先非预览(WB_DFT等)，预览(WB_PRV)垫底
            ordered = sorted(infos, key=lambda it: ("PRV" in str(it.get("imageScene", "")), ))
            for it in ordered:
                if isinstance(it, dict):
                    cand = it.get("url") or it.get("urlDefault") or it.get("url_default") or ""
                    if cand:
                        u = cand
                        break
        u = u or img.get("url") or ""
        if u.startswith("//"):
            u = "https:" + u
        if u.startswith("http"):
            if u not in images:
                images.append(u)
    return images


def download_image(url, progress_callback=None):
    try:
        import requests as req, hashlib

        dl_dir = get_download_dir()

        # 抖音极速版纯文本口令（无链接）：搜索候选 + 文案相似度匹配 + 图文/实况批量，
        # 全程在 dy_note 内完成（本函数下面对域名分支的判断对口令文本不成立）。
        try:
            import dy_note as _dyn
            if _dyn.looks_like_douyin_handle(url):
                _douyin_log("download_image: douyin handle -> dy_note")
                _dyres = _dyn.download_note(url, dl_dir, progress_callback,
                                            _get_cookies("douyin.com") or "")
                if _dyres:
                    return _safe_json(_dyres)
                return _safe_json({
                    "success": False,
                    "error": "抖音口令解析失败：先在 App 内用「抖音登录」登录一次，"
                             "或改贴含 v.douyin.com 短链的分享文本",
                })
        except Exception as e:
            _douyin_log("download_image: dy_note handle path " + type(e).__name__ + ": " + str(e)[:120])

        url = _dy_pre(url)

        # 微信图文整页链接：走 _wx_download（picture_page_info_list → 原图+实况配对）
        if "mp.weixin.qq.com" in url:
            wx = _wx_download(url, dl_dir, progress_callback)
            if wx:
                return wx

        # Pixiv 作品链接 + pximg.net 直链：走 _px_download（Web API，ugoira/单图/多图
        # 统一处理；pximg.net 直链由其内部带 Referer 下载，防 403 防盗链）。
        if "pixiv.net" in url or "pximg.net" in url:
            px = _px_download(url, dl_dir, progress_callback)
            if px:
                return px
            # 短路：_px_download 失败（需登录/R-18/403）不透传通用提取器——
            # artwork 页 HTML 无有效 og:image，透传会把 HTML 当图存（Tester 实机 UD_xxx.jpg 魔数 <!D）
            _px_log("download_image: _px_download failed, stop fallback")
            return _safe_json({
                "success": False,
                "error": "Pixiv 下载失败：" + (_px_last_error or "作品可能需要登录（R-18/关注限定）或网络受限") + "，请先点 Pixiv 登录后重试",
            })

        # 微博：status 页 + sinaimg/weibocdn 直链统一走 _wb_download（图文多图逐张
        # _wb_orig_url 原图改写 + 视频直链带 Referer；status 页 HTML 是 JS 壳）。
        if ("weibo.com" in url or "weibo.cn" in url or "sinaimg.cn" in url
                or "weibocdn.com" in url):
            wb = _wb_download(url, dl_dir, progress_callback)
            if wb:
                return wb
            # 短路：不透传通用图片提取器——m.weibo.cn/detail 服务端不渲染（JS 壳，
            # 无 render_data），extract_images_from_page 会把 HTML/无效 og:image 存成
            # 假图（Pixiv 教训同型）；直链无 Referer 通用路径必 403（§9.1）。
            _wb_log("download_image: _wb_download failed, stop fallback")
            return _safe_json({
                "success": False,
                "error": "微博下载失败：" + (_wb_last_error or "内容可能已删除或网络受限"),
            })

        # 贴吧：单贴图文批量 + tiebapic/imgsrc 直链统一走 _tb_download（楼中楼、
        # 分页、尺寸门校验管线内处理）。失败短路：web 页是 403 风控墙，
        # extract_images_from_page 会把 HTML/占位图存成假产物（R9 无 yt-dlp 兜底）。
        if ("tieba.baidu.com" in url or "tiebapic.baidu.com" in url
                or "imgsrc.baidu.com" in url or "tiebac.baidu.com" in url):
            tb = _tb_download(url, dl_dir, progress_callback)
            if tb:
                return tb
            _tb_log("download_image: _tb_download failed, stop fallback")
            return _safe_json({
                "success": False,
                "error": "贴吧下载失败：" + (_tb_last_error or "贴子可能已删除或网络受限"),
            })


        # 抖音图文 / 实况照片：note 作品的 images[] + 实况轨 mp4 由独立模块 dy_note 处理
        # （图片原图档 + _live.mp4 + Motion Photo 合成）。图片 CDN 直链不走这里。
        if ("douyin.com" in url or "iesdouyin.com" in url) and not is_image_url(url):
            dyres = None
            try:
                import dy_note
                dy_cookie = _get_cookies("douyin.com") or ""
                dyres = dy_note.download_note(url, dl_dir, progress_callback, dy_cookie)
            except Exception as e:
                _douyin_log("download_image: dy_note exception " + type(e).__name__ + ": " + str(e)[:120])
            if dyres:
                return _safe_json(dyres)
            _douyin_log("download_image: dy_note failed, stop fallback")
            return _safe_json({
                "success": False,
                "error": "抖音图文解析失败：可能是纯视频作品（请用视频下载）、作品已删除或触发风控",
            })

        # Instagram 帖子/Reels 链接：先 _ig_download（yt-dlp carousel 统一处理），
        # 失败（纯图片帖 yt-dlp 无视频格式）→ og:image 兜底（HTML 内嵌无登录直链，
        # 实测 PC 200 提取成功），再失败透传通用图片提取。
        if "instagram.com" in url:
            ig = _ig_download(url, dl_dir, progress_callback, _ytdlp_base_opts())
            if ig:
                return ig
            try:
                # 移动 UA 才下发 og:image（桌面 UA 200 但 meta 缺失，实测三 UA 对照）
                page = req.get(url, headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36"}, timeout=30)
                if page.status_code == 200:
                    m_og = re.search(r'property="og:image" content="([^"]+)"', page.text)
                    if m_og:
                        img_url = m_og.group(1).replace("&amp;", "&")
                        img_resp = req.get(img_url, headers={"User-Agent": _WX_UA}, timeout=60)
                        if img_resp.status_code == 200 and img_resp.content[:2] == b"\xff\xd8":
                            import hashlib as _hashlib
                            fp = os.path.join(dl_dir, f"UD_ig_{_hashlib.md5(url.encode()).hexdigest()[:10]}.jpg")
                            with open(fp, "wb") as fh:
                                fh.write(img_resp.content)
                            if os.path.getsize(fp) > 1024:
                                _ig_log(f"og:image fallback ok: {os.path.getsize(fp)}B")
                                return _safe_json({
                                    "success": True,
                                    "files": [fp],
                                    "filename": os.path.basename(fp),
                                    "path": fp,
                                    "needs_remux": False,
                                    "size_mb": round(os.path.getsize(fp) / (1024 * 1024), 2),
                                    "title": os.path.basename(fp),
                                    "platform": "instagram",
                                })
            except Exception as e:
                _ig_log(f"og:image fallback failed: {type(e).__name__}")

        # media info API 主路径（与 download_video 同款）：多图 carousel + 原图分辨率
        try:
            code = _ig_extract_id(url) or "ig"
            api_files = _ig_media_info_download(url, dl_dir, code, progress_callback)
            if api_files:
                total = sum(os.path.getsize(x) for x in api_files)
                _ig_log(f"done (media info API via image path): {len(api_files)} file(s)")
                return _safe_json({
                    "success": True,
                    "files": api_files,
                    "filename": f"ig_{code} ({len(api_files)}文件)" if len(api_files) > 1 else os.path.basename(api_files[0]),
                    "path": api_files[0],
                    "needs_remux": False,
                    "size_mb": round(total / (1024 * 1024), 2),
                    "title": os.path.basename(api_files[0]),
                    "platform": "instagram",
                })
        except Exception as e:
            _ig_log(f"media info API (image path) failed: {type(e).__name__}")

        url_hash = hashlib.md5(url.encode()).hexdigest()[:10]
        headers = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36"}
        resp = req.get(url, headers=headers, timeout=30, stream=True)
        resp.raise_for_status()

        ct = resp.headers.get("content-type", "").lower()
        if any(t in ct for t in ["text/html", "text/plain", "application/json", "application/xhtml"]):
            # HTML/文本响应当图存是 bug（Tester 实机 UD_xxx.jpg 魔数 <!D）
            return _safe_json({"success": False, "error": "该链接返回的是网页而非图片，无法直接下载"})

        ext = "jpg"

        for k in ["jpeg", "jpg", "png", "webp", "gif"]:
            if k in ct: ext = k; break

        filename = f"UD_{url_hash}.{ext}"
        filepath = os.path.join(dl_dir, filename)
        # P3: 先读首块验魔数再写盘（超大错误响应整份写盘后才删 → 改为流式边读边验首块）
        first = None
        with open(filepath, "wb") as f:
            for chunk in resp.iter_content(8192):
                if first is None:
                    first = chunk
                    head = chunk[:8]
                    ok_magic = (head[:2] == b"\xff\xd8" or head[:8] == b"\x89PNG\r\n\x1a\n"
                                or head[:4] == b"RIFF" or head[:4] == b"GIF8" or head[4:8] == b"ftyp")
                    if not ok_magic:
                        f.close()
                        os.remove(filepath)
                        return _safe_json({"success": False, "error": "下载内容不是有效图片，已取消保存"})
                f.write(chunk)

        size = os.path.getsize(filepath)
        if size < 1024:
            os.remove(filepath)
            return _safe_json({"success": False, "error": "文件太小"})

        if progress_callback is not None:
            try:
                progress_callback(100, "saved " + filename)
            except Exception:
                pass

        return _safe_json({
            "success": True, "filename": filename, "path": filepath,
            "size_mb": round(size / (1024*1024), 2),
        })
    except Exception as e:
        return _safe_json({"success": False, "error": str(e)[:200]})


def extract_images_from_page(url):
    try:
        import requests as req
        headers = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36"}
        resp = req.get(url, headers=headers, timeout=15)
        html = resp.text

        patterns = [
            r'<img[^>]+src=["\']([^"\']+)["\']',
            r'<meta\s+property="og:image"\s+content=["\']([^"\']+)["\']',
        ]
        images, seen = [], set()
        for pattern in patterns:
            for img in re.findall(pattern, html, re.IGNORECASE):
                if img in seen: continue
                seen.add(img)
                if img.startswith("//"): img = "https:" + img
                elif img.startswith("/"):
                    p = urlparse(url)
                    img = f"{p.scheme}://{p.netloc}{img}"
                elif not img.startswith("http"): continue
                skip = ["icon", "logo", "avatar", "favicon", "emoji", "pixel"]
                if not any(k in img.lower() for k in skip):
                    images.append(img)
        return _safe_json({"success": True, "images": images[:20], "total": len(images)})
    except Exception as e:
        return _safe_json({"success": False, "error": str(e)[:200]})


def detect_platform(url):
    # 抖音纯文本口令（极速版分享无链接）：识别阶段不做 WebView 搜索（要快），
    # 乐观按抖音图文放行，真实解析交给 analyze/download 内的 _dy_pre。
    try:
        import dy_note as _dyn
        if _dyn.looks_like_douyin_handle(url):
            _douyin_log("detect: douyin handle text, optimistic pass")
            return _safe_json({"platform": "douyin", "is_image": True, "success": True})
    except Exception:
        pass
    url_lower = url.lower()
    platforms = {
        "bilibili": ["bilibili.com", "b23.tv"],
        "ixigua": ["ixigua.com", "v.ixigua.com"],
        "youtube": ["youtube.com", "youtu.be"],
        "douyin": ["douyin.com", "iesdouyin.com"],
        "tiktok": ["tiktok.com", "vt.tiktok.com"],
        "x": ["x.com", "twitter.com", "t.co"],
        "kuaishou": ["kuaishou.com"],
        "xiaohongshu": ["xiaohongshu.com", "xhslink.com", "xhslink.cn"],
        "weibo": ["weibo.com", "weibo.cn", "t.cn", "sinaimg.cn", "weibocdn.com", "sina.cn"],
        "tieba": ["tieba.baidu.com", "tiebac.baidu.com", "tiebapic.baidu.com",
                  "imgsrc.baidu.com", "tb-video.bdstatic.com"],
        "twitter": ["twitter.com", "x.com"],
        "instagram": ["instagram.com"],
        "pixiv": ["pixiv.net", "pximg.net", "pixiv.me"],
        "facebook": ["facebook.com", "fb.com", "fb.watch"],
        "reddit": ["reddit.com", "redd.it"],
        "zhihu": ["zhihu.com"],
        "vimeo": ["vimeo.com"],
        "twitch": ["twitch.tv"],
        "pinterest": ["pinterest.com", "pin.it"],
        "porna": ["91porna.com"],
        "missav": ["missav.ws", "missav.com", "missav.ai", "missav.ru"],
        "avbebe": ["avbebe.com"],
        "weixin": ["mp.weixin.qq.com", "weixin.qq.com"],
    }
    # Instagram: 帖子/Reels 可能是纯图片（yt-dlp 只有图片无视频格式，_ig_download
    # video 路径会 No video formats 失败）→ is_image=True 让前端走 download_image
    # （HTML og:image 无登录直链可用，实测 PC 200 提取成功）。
    if "instagram.com" in url_lower:
        if "/p/" in url_lower or "/tv/" in url_lower:
            return _safe_json({"platform": "instagram", "is_image": True})
        return _safe_json({"platform": "instagram", "is_image": is_image_url(url)})
    # Pixiv: 作品 URL 非图片直链但内容多为图片 → is_image=True 让前端走
    # download_image，再由其分流进 _px_download（与 Instagram 同款处理）
    if "pixiv.net" in url_lower or "pximg.net" in url_lower:
        if _px_extract_id(url):
            return _safe_json({"platform": "pixiv", "is_image": True})
        return _safe_json({"platform": "pixiv", "is_image": is_image_url(url)})
    # 微博：status 页 URL 非图片直链但内容多为图文/视频 → is_image=True 让前端走
    # download_image，再由其分流进 _wb_download（与 Instagram / Pixiv 同款）。
    if "weibo.com" in url_lower or "weibo.cn" in url_lower:
        if _wb_extract_id(url):
            return _safe_json({"platform": "weibo", "is_image": True})
        return _safe_json({"platform": "weibo", "is_image": is_image_url(url)})
    # sinaimg.cn / weibocdn.com 直链：独立域名（不含 "weibo.com" 子串，必须单独
    # 列出，同 pximg.net 坑），直链形态即放行（下载走 _wb_download 直链分支带
    # Referer，防 403）
    if "sinaimg.cn" in url_lower or "weibocdn.com" in url_lower:
        return _safe_json({"platform": "weibo", "is_image": is_image_url(url)})
    # 贴吧：/p/{tid} 与图片直链 → is_image=True（前端走 download_image 分流，
    # 多文件统一 files 数组返回）；tb-video.bdstatic.com 视频直链 → is_image=False
    # （走 download_video）。tiebapic/imgsrc/tb-video 非 tieba.baidu.com 子串，
    # 必须单独列出（同 pximg.net 坑）。
    if "tieba.baidu.com" in url_lower or "tiebapic.baidu.com" in url_lower \
            or "imgsrc.baidu.com" in url_lower:
        if _tb_extract_id(url) or _tb_is_direct_media(url) == "image":
            return _safe_json({"platform": "tieba", "is_image": True})
        return _safe_json({"platform": "tieba", "is_image": is_image_url(url)})
    if "tb-video.bdstatic.com" in url_lower:
        return _safe_json({"platform": "tieba", "is_image": is_image_url(url)})
    for platform, domains in platforms.items():
        for domain in domains:
            if domain in url_lower:
                return _safe_json({"platform": platform, "is_image": is_image_url(url)})
    return _safe_json({"platform": "unknown", "is_image": is_image_url(url)})


def is_douyin_handle(text):
    """供 Kotlin 判定输入是否「抖音纯文本口令」（纯本地，无网络，毫秒级）"""
    try:
        import dy_note
        return "1" if dy_note.looks_like_douyin_handle(text) else "0"
    except Exception:
        return "0"


def douyin_candidates(text):
    """供 Kotlin 取抖音口令候选列表（JSON 数组串；含搜索+逐条探测，约 20s，须在 IO 线程）"""
    try:
        import dy_note
        return json.dumps(dy_note.list_candidates(text), ensure_ascii=False)
    except Exception as e:
        _douyin_log("douyin_candidates: " + type(e).__name__ + ": " + str(e)[:120])
        return "[]"
