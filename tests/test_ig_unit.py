# -*- coding: utf-8 -*-
"""Instagram 管线纯函数单测（无网络依赖，Chairman 直审 B 线补齐）"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'standalone-android', 'app', 'src', 'main', 'python'))
import downloader


def test_extract_id_forms():
    # 六形态：p / reel / reels / tv / username前缀 / 非帖透传
    assert downloader._ig_extract_id("https://www.instagram.com/p/DS7GO9ckupb/") == "DS7GO9ckupb"
    assert downloader._ig_extract_id("https://www.instagram.com/reel/C2RJxC9pGlY/?stkn=x") == "C2RJxC9pGlY"
    assert downloader._ig_extract_id("https://www.instagram.com/reels/CxYz/") == "CxYz"
    assert downloader._ig_extract_id("https://www.instagram.com/tv/CxYz/") == "CxYz"
    assert downloader._ig_extract_id("https://www.instagram.com/someuser/p/CxYzAb/") == "CxYzAb"
    assert downloader._ig_extract_id("https://www.instagram.com/explore/") is None
    print("extract_id forms OK")


def test_normalize():
    # /reels/ 统一 /reel/ + 去追踪参数；p 透传归一
    n = downloader.normalize_url("https://www.instagram.com/reels/CxYz/?igsh=abc&utm_source=x")
    assert n == "https://www.instagram.com/reel/CxYz/", n
    n2 = downloader.normalize_url("https://www.instagram.com/p/DS7GO9ckupb/?img_index=4")
    assert n2 == "https://www.instagram.com/p/DS7GO9ckupb/", n2
    # 非 IG 链接不受影响
    assert downloader.normalize_url("https://www.youtube.com/watch?v=abc") == "https://www.youtube.com/watch?v=abc"
    print("normalize OK")


def test_detect_routing():
    r = json.loads(downloader.detect_platform("https://www.instagram.com/p/DS7GO9ckupb/"))
    assert r["platform"] == "instagram", r
    # t.co/x.com 不被误命中
    r2 = json.loads(downloader.detect_platform("https://x.com/user/status/123"))
    assert r2["platform"] != "instagram", r2
    print("detect routing OK")


def test_analyze_passthrough():
    # 形态放行：识别阶段不跑 yt-dlp，直接回占位元数据（防识别死锁）
    a = json.loads(downloader.analyze_url("https://www.instagram.com/p/DS7GO9ckupb/"))
    assert a.get("success") and a["title"].startswith("ig_"), a
    a2 = json.loads(downloader.analyze_url("https://www.instagram.com/reel/C2RJxC9pGlY/?stkn=ZW1nZGozbGZ6Z2xv"))
    assert a2.get("success") and a2["title"].startswith("ig_"), a2
    print("analyze passthrough OK")


def test_no_polling_config():
    # 风控收紧：retries=2 不轮询（源码赋值式断言）
    src = open(os.path.join(os.path.dirname(__file__), '..', 'standalone-android', 'app', 'src', 'main', 'python', 'downloader.py'), encoding='utf-8').read()
    assert 'opts["retries"] = 2' in src
    assert 'opts["fragment_retries"] = 2' in src
    # cookie 双保险
    assert '_ig_cookie_header()' in src
    assert '_cookies_file("www.instagram.com")' in src
    print("no-polling config OK")


if __name__ == "__main__":
    _fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for _fn in _fns:
        _fn()
    print("ALL PASS")
