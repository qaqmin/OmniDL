"""微信图文/实况管线单测 (ai.1.0.36)"""
import os, sys, json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "standalone-android", "app", "src", "main", "python"))
import downloader


def test_detect_platform_weixin():
    for u in ("https://mp.weixin.qq.com/s/D3R5Ilef2u7mUoJBoAaStw",
              "https://weixin.qq.com/sph/A0Dph8ziyl"):
        r = json.loads(downloader.detect_platform(u))
        assert r["platform"] == "weixin", r
    print("PASS detect_platform weixin")


SAMPLE_PIC = """
picture_page_info_list: [
                    {
                          cdn_url: 'https://mmbiz.qpic.cn/mmbiz_jpg/AAA/0?wx_fmt=jpeg',
                                      width: '2560' * 1,
                                      height: '2602' * 1,
                          live_photo: {
                                 format_info: [
                                  ],
                              },
                          show_watermark: true,
                  watermark_info: {                                    cdn_url: 'http://mmbiz.qpic.cn/mmbiz_jpg/WATERMARK/0?wx_fmt=jpeg',
                          },
                  original_info: {                                    show_original: true,
                                  cdn_url: 'http://320.wxapp.tc.qq.com/320/20304/stodownload?m=abc\\x26amp;filekey=xyz\\x26amp;dis_t=123',
                                                  file_size: '19366651' * 1,
                              },
                    },
                    {
                          cdn_url: 'https://mmbiz.qpic.cn/mmbiz_jpg/BBB/0?wx_fmt=jpeg',
                                      width: '1080' * 1,
                                      height: '1440' * 1,
                          live_photo: {
                                 format_info: [
                                    {
                                          format_id: '0' * 1,
                                                              url: 'https://bcvideo.qpic.cn/d88adda1_live_40fbec60d310c001_0bc3duagy.f0.mp4?dis_k=8d9e\\x26amp;dis_t=1789816068',
                                                              file_size: '820544',
                                                              duration: '2369' * 1,
                                                              width: '1080' * 1,
                                                              height: '1440' * 1,
                                      },
                                    {
                                          format_id: '10002' * 1,
                                                              url: 'https://bcvideo.qpic.cn/d88adda1_live_40fbec60d310c001_0bc3duagy.f10002.mp4?dis_k=a',
                                                              file_size: '705251',
                                                              duration: '2000' * 1,
                                                              width: '1080' * 1,
                                                              height: '1440' * 1,
                                      },
                                  ],
                              },
                          show_watermark: true,
                  watermark_info: {                                    cdn_url: 'http://mmbiz.qpic.cn/mmbiz_jpg/WATERMARK2/0?wx_fmt=jpeg',
                          },
                  original_info: {                                    show_original: true,
                                  cdn_url: 'http://320.wxapp.tc.qq.com/320/20304/stodownload?m=def\\x26amp;filekey=uvw\\x26amp;dis_t=456',
                                                  file_size: '11043982' * 1,
                              },
                    },
                  ]
title: '看起来很现充，其实就是个破玩二刺螈的',
"""


def test_parse_picture_list_static():
    pics, title, _ = downloader._wx_parse_picture_list(SAMPLE_PIC)
    assert len(pics) == 2, pics
    assert "stodownload?m=abc&filekey=xyz&dis_t=123" == pics[0]["original_url"].split("/")[-1].split("?")[0] + "?" + pics[0]["original_url"].split("?")[1], pics[0]["original_url"]
    assert "\\x26amp;" not in pics[0]["original_url"]
    assert pics[0]["original_size"] == 19366651
    assert pics[0]["live_mp4"] == ""  # 无实况
    print("PASS parse static original (unescape + no watermark)")


def test_parse_picture_list_live():
    pics, title, _ = downloader._wx_parse_picture_list(SAMPLE_PIC)
    p = pics[1]
    assert p["live_mp4"], p
    assert "f0.mp4" in p["live_mp4"], p["live_mp4"]  # format_id 0 = 原画
    assert p["live_size"] == 820544
    assert p["live_duration"] == 2369
    assert "\\x26amp;" not in p["live_mp4"]
    assert title == "看起来很现充，其实就是个破玩二刺螈的"
    print("PASS parse live_photo best format (f0)")


def test_unescape():
    u = downloader._wx_unescape("http://x/stodownload?a=1\\x26amp;b=2\\x26amp;c=3")
    assert u == "http://x/stodownload?a=1&b=2&c=3", u
    print("PASS _wx_unescape double escaping")


def test_analyze_weixin():
    r = json.loads(downloader.analyze_url("https://mp.weixin.qq.com/s/D3R5Ilef2u7mUoJBoAaStw"))
    assert r["success"] is True, r
    assert r["ext"] == "jpg", r
    print("PASS analyze_url weixin 放行 (no yt-dlp)")


def test_download_real_links(tmp_dir=None):
    """PC E2E: 真实测试链接 A(纯图片)+B(实况)"""
    dl_dir = tmp_dir or os.path.join(os.path.dirname(__file__), "_wx_e2e")
    os.makedirs(dl_dir, exist_ok=True)
    for name, url, expect_min_files in [
        ("A", "https://mp.weixin.qq.com/s/D3R5Ilef2u7mUoJBoAaStw", 7),
        ("B", "https://mp.weixin.qq.com/s/_cyb8b_Im1QkOjX6BiYjmA", 2),
    ]:
        r = json.loads(downloader._wx_download(url, dl_dir, None))
        assert r and r["success"], r
        files = r["files"]
        assert len(files) >= expect_min_files, (name, len(files), r)
        for f in files:
            head = open(f, "rb").read(12)
            if f.endswith(".mp4"):
                assert b"ftyp" in head, (f, head)
            else:
                assert head.startswith(b"\xff\xd8"), (f, head)
        total = r["size_mb"]
        print(f"PASS E2E {name}: {len(files)} files, {total}MB -> {files[0]}")


def test_symbols_and_custom_proxy_passthrough():
    import requests
    import omnidl.platforms.weixin as wx
    from omnidl.runtime import set_custom_proxy

    assert callable(wx._requests_download_retry)
    wx_src = open(wx.__file__, encoding="utf-8").read()
    assert "proxies={}" not in wx_src

    seen = []

    class _FakeResp:
        text = "<html>no picture list</html>"

        def raise_for_status(self):
            return None

    def _fake_get(url, *args, **kwargs):
        seen.append(kwargs.get("proxies"))
        return _FakeResp()

    orig_get = requests.get
    try:
        requests.get = _fake_get
        set_custom_proxy("socks5://127.0.0.1:1080")
        downloader._wx_download("https://mp.weixin.qq.com/s/test", ".", None)
        assert seen[-1] == {"http": "socks5://127.0.0.1:1080", "https": "socks5://127.0.0.1:1080"}

        set_custom_proxy("")
        downloader._wx_download("https://mp.weixin.qq.com/s/test", ".", None)
        assert seen[-1] == {"http": None, "https": None}
    finally:
        requests.get = orig_get
        set_custom_proxy("")
    print("PASS symbols & proxy passthrough weixin")


if __name__ == "__main__":
    test_detect_platform_weixin()
    test_unescape()
    test_parse_picture_list_static()
    test_parse_picture_list_live()
    test_analyze_weixin()
    test_symbols_and_custom_proxy_passthrough()
    if os.environ.get("OMNIDL_SKIP_E2E") == "1":
        print("== unit tests OK (E2E skipped via OMNIDL_SKIP_E2E=1) ==")
    else:
        print("== unit tests OK, running real-link E2E ==")
        test_download_real_links()
        print("== ALL PASS ==")
