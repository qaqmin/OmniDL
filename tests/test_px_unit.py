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


def test_fetch_bytes_magic():
    # 三态桩测试：zip（allow_zip 放行/拒绝）/jpeg/HTML 假产物
    import types
    import downloader

    class _Resp:
        def __init__(self, content): self.content = content; self.status_code = 200
    real_requests = sys.modules.get("requests")

    def run(content, **kw):
        fake = types.SimpleNamespace(get=lambda *a, **k: _Resp(content))
        sys.modules["requests"] = fake
        try:
            return downloader._px_fetch_bytes("https://i.pximg.net/x", **kw)
        finally:
            if real_requests is not None: sys.modules["requests"] = real_requests

    jpeg = b"\xff\xd8\xff" + b"x" * 2048
    zipp = b"PK\x03\x04" + b"x" * 2048
    html = b"<html>" + b"x" * 2048
    assert run(jpeg) is not None                       # jpeg 放行
    assert run(zipp) is None                           # zip 不进图片白名单
    assert run(zipp, allow_zip=True) is not None       # ugoira 显式放行
    assert run(html) is None                           # HTML 假产物拒绝
    print("fetch_bytes magic OK")


def test_ugoira_list():
    # ugoira 清单端到端：造 zip（3 帧 + 各自 delay）→ 走 _px_ugoira 的解压+清单段
    # （_px_api/_px_fetch_bytes 打桩：meta 假响应 + zip 假字节）
    import types, zipfile, io, json as _json
    import downloader

    tmp = os.path.join(os.path.dirname(__file__), "_px_ugoira_tmp")
    os.makedirs(tmp, exist_ok=True)
    frames = [{"file": "000000.jpg", "delay": 100},
              {"file": "000001.jpg", "delay": 50},
              {"file": "000002.jpg", "delay": 200}]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for fr in frames:
            zf.writestr(fr["file"], b"\xff\xd8\xff" + b"x" * 2048)
    zip_bytes = buf.getvalue()
    meta = {"error": False, "body": {"originalSrc": "https://i.pximg.net/z.zip", "frames": frames}}

    real_requests = sys.modules.get("requests")
    real_api = downloader._px_api
    real_fetch = downloader._px_fetch_bytes
    sys.modules["requests"] = types.SimpleNamespace(get=lambda *a, **k: types.SimpleNamespace(
        status_code=200, content=b"", json=lambda: meta))
    downloader._px_api = lambda path: meta["body"]
    downloader._px_fetch_bytes = lambda url, **kw: zip_bytes
    try:
        r = json.loads(downloader._px_ugoira("999", tmp))
    finally:
        if real_requests is not None: sys.modules["requests"] = real_requests
        downloader._px_api = real_api
        downloader._px_fetch_bytes = real_fetch

    assert r["success"] and r["needs_ugoira"] is True, r
    assert r["ugoira_frames"] == 3, r
    assert isinstance(r.get("size_mb"), float) and r["size_mb"] > 0, r  # P0-1: size_mb 缺键=Kotlin 崩溃面
    lst = open(r["ugoira_list"], encoding="utf-8").read().splitlines()
    # 每帧 file+duration 对 + 末尾重复最后一帧（concat demuxer 末帧时长保真）
    assert lst[0] == "file '" + os.path.join(tmp, "UD_px_999_ugoira", "000000.jpg") + "'", lst[0]
    assert lst[1] == "duration 0.100", lst[1]
    assert lst[3] == "duration 0.050", lst[3]
    assert lst[5] == "duration 0.200", lst[5]
    assert lst[6] == "file '" + os.path.join(tmp, "UD_px_999_ugoira", "000002.jpg") + "'", lst[6]
    print("ugoira list OK")


def test_pximg_direct_forms():
    # P2-3: pximg 直链形态（原图/缩略）——无 illust id，detect 独立命中 pixiv +
    # analyze 形态放行（下载走 _px_download 直链分支带 size_mb/filename 契约）
    forms = [
        "https://i.pximg.net/img-original/img/2024/01/01/12/00/00/123456789_p0.jpg",
        "https://i.pximg.net/c/250x250_80_a2/img-master/img/2024/01/01/12/00/00/123456789_p0_square1200.jpg",
    ]
    for u in forms:
        r = json.loads(downloader.detect_platform(u))
        assert r["platform"] == "pixiv", (u, r)
        a = json.loads(downloader.analyze_url(u))
        assert a.get("success") and a["title"].startswith("px_123456789"), (u, a)
    # extract_id 对直链仍返回 None（直链走 _px_download 直链分支）
    assert downloader._px_extract_id(forms[0]) is None
    # P2-4: ugoira zip 不放行（_px_fetch_bytes 直链分支不带 allow_zip 必拒 zip，
    # 放行会 enable 前端按钮却下载失败——zip 只属于动图作品流 _px_ugoira）
    zip_url = "https://i.pximg.net/img-zip-ugoira/2024/01/01/12/00/00/123456789_ugoira600x600.zip"
    r = json.loads(downloader.detect_platform(zip_url))
    assert r["platform"] == "pixiv", r
    a = json.loads(downloader.analyze_url(zip_url))
    assert a.get("success") is not True, a  # 不伪造成可下载图片
    print("pximg direct forms OK")


def test_image_guard():
    # Tester E2E 返工：①通用图片提取器 HTML 当图存修复（content-type 拒 + 魔数校验）
    # ②download_image pixiv 分支失败短路（不透传通用提取器）③403 友好文案
    src = open(os.path.join(os.path.dirname(__file__), '..', 'standalone-android', 'app', 'src', 'main', 'python', 'downloader.py'), encoding='utf-8').read()
    # ① content-type 拒 + 下载后魔数校验
    assert '"该链接返回的是网页而非图片，无法直接下载"' in src
    assert '"下载内容不是有效图片，已取消保存"' in src
    assert 'ok_magic = (head[:2] == b"' in src
    # ② pixiv 失败短路
    assert 'download_image: _px_download failed, stop fallback' in src
    # ③ _px_last_error 友好文案链
    assert '_px_last_error' in src
    assert '_px_last_error = f"403' in src
    print("image guard OK")


if __name__ == "__main__":
    test_extract_id_forms()
    test_normalize()
    test_detect_routing()
    test_analyze_passthrough()
    test_no_polling_config()
    test_fetch_bytes_magic()
    test_ugoira_list()
    test_pximg_direct_forms()
    test_image_guard()
    print("ALL PASS")
