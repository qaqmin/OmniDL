# -*- coding: utf-8 -*-
"""Pixiv 管线纯函数单测（无网络依赖，参照 Instagram 风格 a530de4）"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'standalone-android', 'app', 'src', 'main', 'python'))
import downloader


def test_extract_id_forms():
    # 五形态：artworks / en 前缀 / 旧 member_illust / 非作品透传
    assert downloader._px_extract_id("https://www.pixiv.net/artworks/123456789") == "123456789"
    assert downloader._px_extract_id("https://www.pixiv.net/en/artworks/123456789") == "123456789"
    assert downloader._px_extract_id("https://www.pixiv.net/ja/artworks/123456789") == "123456789"
    assert downloader._px_extract_id("https://www.pixiv.net/member_illust.php?mode=medium&illust_id=123456789") == "123456789"
    assert downloader._px_extract_id("https://www.pixiv.net/users/123") is None
    print("extract_id forms OK")


def test_normalize():
    # /en/artworks/ 去语言前缀 + 旧格式归一 + 透传
    n = downloader.normalize_url("https://www.pixiv.net/en/artworks/123456789?utm_source=x")
    assert n == "https://www.pixiv.net/artworks/123456789", n
    n2 = downloader.normalize_url("https://www.pixiv.net/member_illust.php?mode=medium&illust_id=123456789")
    assert n2 == "https://www.pixiv.net/artworks/123456789", n2
    n3 = downloader.normalize_url("https://www.pixiv.net/artworks/123456789")
    assert n3 == "https://www.pixiv.net/artworks/123456789", n3
    # 主页/搜索透传
    n4 = downloader.normalize_url("https://www.pixiv.net/tags/%E6%9D%B1%E6%96%B9")
    assert "/tags/" in n4, n4
    # 非 pixiv 链接不受影响
    assert downloader.normalize_url("https://www.youtube.com/watch?v=abc") == "https://www.youtube.com/watch?v=abc"
    print("normalize OK")


def test_detect_routing():
    # 作品 URL → pixiv + is_image=True（走 download_image 分流）
    r = json.loads(downloader.detect_platform("https://www.pixiv.net/artworks/123456789"))
    assert r["platform"] == "pixiv" and r["is_image"] is True, r
    # pximg.net 直链独立命中（非 pixiv.net 子串）
    r2 = json.loads(downloader.detect_platform("https://i.pximg.net/img-original/img/2024/01/01/00/00/00/123456789_p0.jpg"))
    assert r2["platform"] == "pixiv", r2
    print("detect routing OK")


def test_analyze_passthrough():
    # 形态放行：识别阶段不调 pixiv API（防识别死锁）
    a = json.loads(downloader.analyze_url("https://www.pixiv.net/artworks/123456789"))
    assert a.get("success") and a["title"] == "px_123456789", a
    a2 = json.loads(downloader.analyze_url("https://www.pixiv.net/en/artworks/987654321"))
    assert a2.get("success") and a2["title"] == "px_987654321", a2
    print("analyze passthrough OK")


def test_no_polling_config():
    # 风控约束 + Referer 防盗链（源码赋值式断言）
    src = open(os.path.join(os.path.dirname(__file__), '..', 'standalone-android', 'app', 'src', 'main', 'python', 'downloader.py'), encoding='utf-8').read()
    # 全链路 Referer（pximg.net 403 坑）：_px_api 显式 + _px_fetch_bytes 默认参数
    assert '"Referer": "https://www.pixiv.net/"' in src
    assert 'referer="https://www.pixiv.net/"' in src
    # 逐张间隔
    assert "_time.sleep(0.5)" in src
    # 域名表含 pximg.net（非 pixiv.net 子串，需单独注册）
    assert '"pixiv": ["pixiv.net", "pximg.net", "pixiv.me"]' in src
    # ugoira 契约
    assert '"needs_ugoira": True' in src
    assert '"ugoira_list"' in src
    print("no-polling config OK")


if __name__ == "__main__":
    test_extract_id_forms()
    test_normalize()
    test_detect_routing()
    test_analyze_passthrough()
    test_no_polling_config()
    print("ALL PASS")
