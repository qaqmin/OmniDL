"""微信视频号管线单测 (ai.1.0.37)：识别放行 + 视频挑选 + cookie 门禁"""
import os, sys, json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "standalone-android", "app", "src", "main", "python"))
import downloader


def test_detect_platform_sph():
    r = json.loads(downloader.detect_platform("https://weixin.qq.com/sph/A0Dph8ziyl"))
    assert r["platform"] == "weixin", r
    print("PASS detect_platform sph")


def test_ysx_extract_id():
    assert downloader._ysx_extract_id("https://weixin.qq.com/sph/A0Dph8ziyl") == "A0Dph8ziyl"
    assert downloader._ysx_extract_id("https://channels.weixin.qq.com/finder-preview/pages/sph?id=Xy9abc_-1") is None
    # 非视频号链接
    assert downloader._ysx_extract_id("https://mp.weixin.qq.com/s/D3R5Ilef2u7mUoJBoAaStw") is None
    print("PASS _ysx_extract_id")


def test_ysx_analyze_pass():
    """识别阶段：sph 形态放行（不跑 yt-dlp，analyze 门禁死锁的坑不踩）"""
    r = json.loads(downloader._ysx_analyze("https://weixin.qq.com/sph/A0Dph8ziyl"))
    assert r["success"] is True, r
    assert r["ext"] == "mp4", r
    # 非视频号形态返回 None（让位图文管线）
    assert downloader._ysx_analyze("https://mp.weixin.qq.com/s/abc") is None
    print("PASS _ysx_analyze")


def test_ysx_pick_video_h264_first():
    """h264 优先，h265 勿选（MediaMuxer 不支持）；顶层 videoUrl 兜底"""
    fi = {
        "h264VideoInfo": {"videoUrl": "https://finder.video.qq.com/h264.mp4"},
        "h265VideoInfo": {"videoUrl": "https://finder.video.qq.com/h265.mp4"},
        "videoUrl": "https://finder.video.qq.com/top.mp4",
    }
    assert downloader._ysx_pick_video_url(fi).endswith("h264.mp4")
    fi2 = {"h265VideoInfo": {"videoUrl": "https://x/h265.mp4"},
           "videoUrl": "https://x/top.mp4"}
    assert downloader._ysx_pick_video_url(fi2).endswith("top.mp4")
    assert downloader._ysx_pick_video_url({}) is None
    print("PASS _ysx_pick_video_url")


def test_ysx_download_no_cookie_aborts():
    """无元宝 cookie → 早退返回 None（前端提示登录元宝），不发网络请求"""
    orig = downloader._get_cookies
    try:
        downloader._get_cookies = lambda domain: ""
        r = downloader._ysx_download("https://weixin.qq.com/sph/A0Dph8ziyl",
                                     os.path.join(os.path.dirname(__file__), "_tmp"))
        assert r is None
        # cookie 无 hy_token 同样早退
        downloader._get_cookies = lambda domain: "foo=bar; baz=qux"
        r = downloader._ysx_download("https://weixin.qq.com/sph/A0Dph8ziyl", "_tmp")
        assert r is None
    finally:
        downloader._get_cookies = orig
    print("PASS _ysx_download no-cookie abort")


def test_wx_article_regression():
    """旧单测回归：图文管线判定不受 sph 分流影响"""
    assert downloader._wx_is_image_article("https://mp.weixin.qq.com/s/D3R5Ilef2u7mUoJBoAaStw")
    assert not downloader._wx_is_image_article("https://weixin.qq.com/sph/A0Dph8ziyl")
    print("PASS _wx_is_image_article sph 不误入图文管线")


if __name__ == "__main__":
    test_detect_platform_sph()
    test_ysx_extract_id()
    test_ysx_analyze_pass()
    test_ysx_pick_video_h264_first()
    test_ysx_download_no_cookie_aborts()
    test_wx_article_regression()
    print("ALL PASS")
