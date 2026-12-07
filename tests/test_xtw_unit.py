# -*- coding: utf-8 -*-
"""X (Twitter) 管线纯函数单测（无网络依赖）"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'standalone-android', 'app', 'src', 'main', 'python'))
import downloader


def test_detect_platform_x():
    for u in ("https://x.com/eeplz14/status/2101181816409661552",
              "https://twitter.com/nasa/status/2100953558015250850"):
        r = json.loads(downloader.detect_platform(u))
        assert r["platform"] == "x", f"detect failed for {u}: {r}"
    print("detect_platform OK")


def test_tweet_extract():
    # 长链 id/user 提取（x.com 与 twitter.com 双域）
    assert downloader._xtw_extract("https://x.com/eeplz14/status/2101181816409661552") == ("eeplz14", "2101181816409661552")
    assert downloader._xtw_extract("https://twitter.com/nasa/status/2100953558015250850") == ("nasa", "2100953558015250850")
    assert downloader._xtw_extract("https://x.com/i/status/2101181816409661552") is None  # /i/ 非用户路径
    assert downloader._xtw_extract("https://x.com/eeplz14") is None
    print("tweet extract OK")


def test_normalize_twitter_domain():
    r = downloader.normalize_url("https://twitter.com/nasa/status/2100953558015250850")
    assert r == "https://x.com/nasa/status/2100953558015250850", r
    print("normalize twitter→x OK")


def test_pick_best_video():
    # 锁 h264 mp4 最高码率；bytevc1(h265) 勿选
    tweet = {"media": {"videos": [{"formats": [
        {"url": "u480", "container": "mp4", "codec": "h264", "bitrate": 256000},
        {"url": "uh265", "container": "mp4", "codec": "h265", "bitrate": 999000},
        {"url": "u720", "container": "mp4", "codec": "h264", "bitrate": 2176000},
        {"url": "m3u8", "container": "m3u8", "codec": "", "bitrate": 0},
    ]}]}}
    assert downloader._xtw_pick_best_video(tweet) == "u720"
    # 空 formats → 兜底 videos[].url
    tweet2 = {"media": {"videos": [{"url": "https://video.twimg.com/x.mp4?tag=29"}]}}
    assert downloader._xtw_pick_best_video(tweet2) == "https://video.twimg.com/x.mp4?tag=29"
    print("pick best video OK")


def test_wiring():
    # download_video 路由含 x.com/twitter.com 分支
    src = open(downloader.__file__, encoding="utf-8").read()
    assert 'elif "x.com" in domain or "twitter.com" in domain:' in src
    assert "_xtw_download(url, dl_dir, progress_callback)" in src
    print("wiring OK")


def test_symbols_and_custom_proxy_passthrough():
    import requests
    import omnidl.platforms.twitter as tw
    from omnidl.runtime import set_custom_proxy

    assert callable(tw._requests_download_retry)
    tw_src = open(tw.__file__, encoding="utf-8").read()
    assert "proxies={}" not in tw_src

    seen = []

    class _FakeResp:
        status_code = 200

        def json(self):
            return {"tweet": {"id": "1", "text": "ok", "media": {}}}

    def _fake_get(url, *args, **kwargs):
        seen.append(kwargs.get("proxies"))
        return _FakeResp()

    orig_get = requests.get
    try:
        requests.get = _fake_get
        set_custom_proxy("http://127.0.0.1:7890")
        assert tw._xtw_fetch_tweet("nasa", "2100953558015250850") is not None
        assert seen[-1] == {"http": "http://127.0.0.1:7890", "https": "http://127.0.0.1:7890"}

        set_custom_proxy("")
        assert tw._xtw_fetch_tweet("nasa", "2100953558015250850") is not None
        assert seen[-1] == {"http": None, "https": None}
    finally:
        requests.get = orig_get
        set_custom_proxy("")
    print("symbols & proxy passthrough OK")


if __name__ == "__main__":
    test_detect_platform_x()
    test_tweet_extract()
    test_normalize_twitter_domain()
    test_pick_best_video()
    test_wiring()
    test_symbols_and_custom_proxy_passthrough()
    print("ALL X (TWITTER) TESTS PASS")
