# -*- coding: utf-8 -*-
"""TikTok 管线纯函数单测（无网络依赖）"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'standalone-android', 'app', 'src', 'main', 'python'))
import downloader


def test_detect_platform_tiktok():
    for u in ("https://vt.tiktok.com/ZSqWB3yRL/", "https://www.tiktok.com/@user/video/7667900912655977745"):
        r = json.loads(downloader.detect_platform(u))
        assert r["platform"] == "tiktok", f"detect failed for {u}: {r}"
    # 抖音不被误判为 tiktok
    r = json.loads(downloader.detect_platform("https://www.douyin.com/video/123"))
    assert r["platform"] == "douyin", r
    print("detect_platform OK")


def test_shortlink_parse():
    # 长链 id 提取正则（与 analyze/download 一致）
    page = "https://www.tiktok.com/@fairy_irh/video/7667900912655977745?_r=1&_t=ZS-x"
    m = __import__("re").search(r"/video/(\d{10,})", page)
    assert m and m.group(1) == "7667900912655977745"
    mu = __import__("re").search(r"@([\w.\-]+)/video/", page)
    assert mu and mu.group(1) == "fairy_irh"
    print("shortlink parse OK")


def test_download_format_expr():
    # format 表达式锁 h264（bytevc1=h265 MediaMuxer 不支持）；yt-dlp 降级路径为赋值式 opts["format"]
    import re
    src = open(downloader.__file__, encoding="utf-8").read()
    assert 'opts["format"] = "best[vcodec^=h264][acodec!=none]/download"' in src
    assert '"format": "download/best[vcodec^=avc1]' not in src
    print("download format expr OK")


def test_tiktok_symbols_and_proxy_passthrough():
    import requests
    import omnidl.platforms.tiktok as tk
    from omnidl.runtime import set_custom_proxy

    for sym in ("_TIKTOK_UA", "_tiktok_log", "_tiktok_shortlink_resolve", "_tiktok_find_video", "_tiktok_download"):
        assert hasattr(downloader, sym), f"missing downloader.{sym}"
        assert hasattr(tk, sym), f"missing tiktok.{sym}"

    node = downloader._tiktok_find_video({"a": [{"playAddr": "https://example.com/v.mp4"}]})
    assert node == {"playAddr": "https://example.com/v.mp4"}

    dl_src = open(downloader.__file__, encoding="utf-8").read()
    tk_src = open(tk.__file__, encoding="utf-8").read()
    assert "proxies={}" not in tk_src
    assert "proxies={}" not in dl_src

    seen = []

    class _FakeResp:
        status_code = 200
        headers = {}

        def close(self):
            return None

    def _fake_get(url, *args, **kwargs):
        seen.append(kwargs.get("proxies"))
        return _FakeResp()

    orig_get = requests.get
    try:
        requests.get = _fake_get
        set_custom_proxy("http://127.0.0.1:7890")
        downloader._tiktok_shortlink_resolve("https://vt.tiktok.com/ZSqWB3yRL/")
        assert seen[-1] == {"http": "http://127.0.0.1:7890", "https": "http://127.0.0.1:7890"}

        set_custom_proxy("")
        downloader._tiktok_shortlink_resolve("https://vt.tiktok.com/ZSqWB3yRL/")
        assert seen[-1] == {"http": None, "https": None}
    finally:
        requests.get = orig_get
        set_custom_proxy("")
    print("tiktok symbols & proxy passthrough OK")


if __name__ == "__main__":
    test_detect_platform_tiktok()
    test_shortlink_parse()
    test_download_format_expr()
    test_tiktok_symbols_and_proxy_passthrough()
    print("ALL TIKTOK TESTS PASS")
