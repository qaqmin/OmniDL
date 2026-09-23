# -*- coding: utf-8 -*-
"""贴吧管线纯函数单测（无网络依赖，参照微博/微博 wb 单测风格）"""
import sys, os, json, types, tempfile, shutil
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'standalone-android', 'app', 'src', 'main', 'python'))
import downloader

TID = "11038970108"  # 实测样本贴（壁纸 沙发纹身女，11 页 311 楼）


def test_sign():
    # 固定参数 → 固定 md5（算法口径锚点：排序 k=v 拼接 + secret，无分隔符）
    assert downloader._tb_sign({"b": "2", "a": "1", "kz": TID}) == \
        "ea514ba8d6ab909d9a53cda598342c91"
    # 与服务端口径一致：去 sign → 110001（该用例由 harness 真网验证）
    print("sign OK")


def test_common_params():
    p = downloader._tb_common_params({"kz": TID, "pn": "1"})
    # 公共参数齐全 + extra 覆盖 + sign 存在
    for k in ("_client_id", "_client_type", "timestamp", "cuid", "_client_version"):
        assert k in p, k
    assert p["kz"] == TID and p["pn"] == "1"
    assert len(p["sign"]) == 32
    # 签名自洽：去掉 sign 后按算法重算必须等于携带值
    body = {k: v for k, v in p.items() if k != "sign"}
    assert downloader._tb_sign(body) == p["sign"]
    print("common_params OK")


def test_extract_id():
    assert downloader._tb_extract_id(f"https://tieba.baidu.com/p/{TID}") == TID
    assert downloader._tb_extract_id(f"https://tieba.baidu.com/p/{TID}?pn=2&see_lz=1") == TID
    assert downloader._tb_extract_id(f"https://tieba.baidu.com/f?kz={TID}&fr=search") == TID
    assert downloader._tb_extract_id(f"https://tieba.baidu.com/mo/q/m?kz={TID}") == TID
    # 非单贴形态 → None
    assert downloader._tb_extract_id("https://tieba.baidu.com/f?kw=壁纸") is None
    assert downloader._tb_extract_id("https://tieba.baidu.com/") is None
    assert downloader._tb_extract_id("https://www.baidu.com/s?wd=x") is None
    print("extract_id OK")


def test_direct_media():
    assert downloader._tb_is_direct_media(
        "https://tiebapic.baidu.com/forum/pic/item/abc.jpg?tbpicau=2026-10-04-05_hash") == "image"
    assert downloader._tb_is_direct_media(
        "https://imgsrc.baidu.com/forum/pic/item/abc.jpg") == "image"
    assert downloader._tb_is_direct_media(
        "http://tb-video.bdstatic.com/tieba-smallvideo-transcode-crf/42290979_f765_0.mp4?vt=1&tbau=2026-09-24_hash") == "video"
    assert downloader._tb_is_direct_media("https://tieba.baidu.com/p/123") is None
    print("direct_media OK")


def test_pick_fields():
    # 图片字段优先级 origin_src > big_cdn_src > cdn_src > src（设计 §2.3）
    item = {"src": "s.jpg", "cdn_src": "c.jpg", "big_cdn_src": "b.jpg",
            "origin_src": "o.jpg", "origin_size": 1000}
    u, esz = downloader._tb_pick_image_url(item)
    assert u == "o.jpg" and esz == 1000
    u2, _ = downloader._tb_pick_image_url({"src": "s.jpg"})
    assert u2 == "s.jpg"
    assert downloader._tb_pick_image_url({}) == (None, 0)
    # 视频只有 link 可下（vhsrc 不取）
    assert downloader._tb_pick_video_url({"link": "l.mp4?tbau=x", "vhsrc": "v.mp4"}) == "l.mp4?tbau=x"
    assert downloader._tb_pick_video_url({}) is None
    print("pick_fields OK")


def test_ext_from_magic():
    assert downloader._tb_ext_from_magic(b"\xff\xd8" + b"x" * 16) == "jpg"
    assert downloader._tb_ext_from_magic(b"\x89PNG\r\n\x1a\n" + b"x" * 16) == "png"
    assert downloader._tb_ext_from_magic(b"GIF89a" + b"x" * 16) == "gif"
    assert downloader._tb_ext_from_magic(b"RIFFxxxxWEBP" + b"x" * 16) == "webp"
    print("ext_from_magic OK")


def test_normalize():
    # /f?kz= → /p/{tid} 归一
    n = downloader.normalize_url(f"https://tieba.baidu.com/f?kz={TID}&fr=search")
    assert n == f"https://tieba.baidu.com/p/{TID}", n
    # /p/{tid} 剥追踪参数，保留 pn/pid
    n2 = downloader.normalize_url(f"https://tieba.baidu.com/p/{TID}?pn=2&fr=share&pid=999")
    assert n2 == f"https://tieba.baidu.com/p/{TID}?pn=2&pid=999", n2
    # 无参数干净形态
    n3 = downloader.normalize_url(f"https://tieba.baidu.com/p/{TID}")
    assert n3 == f"https://tieba.baidu.com/p/{TID}", n3
    # 直链透传：query 里的 token 不许剥（红线）
    d = "https://tiebapic.baidu.com/forum/pic/item/abc.jpg?tbpicau=2026-10-04-05_hash"
    assert downloader.normalize_url(d) == d
    # 非贴吧不受影响
    assert downloader.normalize_url("https://www.youtube.com/watch?v=abc") == \
        "https://www.youtube.com/watch?v=abc"
    print("normalize OK")


def test_detect_routing():
    # 单贴 → tieba + is_image=True（走 download_image 分流，多文件 files 数组）
    r = json.loads(downloader.detect_platform(f"https://tieba.baidu.com/p/{TID}"))
    assert r["platform"] == "tieba" and r["is_image"] is True, r
    # tiebapic 直链独立命中（非 tieba.baidu.com 子串，域名表单独注册）
    r2 = json.loads(downloader.detect_platform(
        "https://tiebapic.baidu.com/forum/pic/item/abc.jpg?tbpicau=x"))
    assert r2["platform"] == "tieba" and r2["is_image"] is True, r2
    # tb-video 视频直链 → is_image=False（走 download_video 分流）
    r3 = json.loads(downloader.detect_platform(
        "http://tb-video.bdstatic.com/tieba-smallvideo-transcode-crf/x.mp4?tbau=y"))
    assert r3["platform"] == "tieba" and r3["is_image"] is False, r3
    print("detect routing OK")


def test_analyze_passthrough():
    # 形态放行：识别阶段不调贴吧 API / 不跑 yt-dlp（防识别死锁）
    saved_api = downloader._tb_api

    def _boom(*a, **k):
        raise AssertionError("analyze_url must not call tieba API")

    downloader._tb_api = _boom
    try:
        a = json.loads(downloader.analyze_url(f"https://tieba.baidu.com/p/{TID}"))
        assert a.get("success") and a["title"] == f"tieba_{TID}", a
        a2 = json.loads(downloader.analyze_url(
            "https://tiebapic.baidu.com/forum/pic/item/abc.jpg?tbpicau=x"))
        assert a2.get("success") and a2["ext"] == "jpg", a2
    finally:
        downloader._tb_api = saved_api
    # 吧列表：明确不支持（不静默失败）
    a3 = json.loads(downloader.analyze_url("https://tieba.baidu.com/f?kw=壁纸"))
    assert a3.get("success") is False and "不支持" in a3.get("error", ""), a3
    print("analyze passthrough OK")


def test_fetch_bytes_size_gate():
    # 三态桩测试：魔数放行/占位图尺寸门拒绝/origin_size 门拒绝/HTML 拒绝
    class _Resp:
        def __init__(self, content, status=200):
            self.content = content
            self.status_code = status

    real_requests = sys.modules.get("requests")
    try:
        # ① 无 expected_size：8KB 下限（占位图 4262B 实测被拦）
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"\xff\xd8" + b"y" * 4200))
        assert downloader._tb_fetch_bytes("https://tiebapic.baidu.com/a.jpg") is None
        assert "占位图" in downloader._tb_last_error
        # ② 无 expected_size：>8KB 放行
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"\xff\xd8" + b"y" * 9000))
        assert downloader._tb_fetch_bytes("https://tiebapic.baidu.com/a.jpg") is not None
        # ③ 带 expected_size：origin_size*0.9 门（1512454B 原图 vs 4262B 占位图，实测比例）
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"\xff\xd8" + b"y" * 4262))
        assert downloader._tb_fetch_bytes("https://tiebapic.baidu.com/a.jpg",
                                          expected_size=1512454) is None
        assert "占位图" in downloader._tb_last_error
        # ④ 带 expected_size：足量放行
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"\xff\xd8" + b"y" * 1500000))
        assert downloader._tb_fetch_bytes("https://tiebapic.baidu.com/a.jpg",
                                          expected_size=1512454) is not None
        # ⑤ HTML 拒绝
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"<html>.baidu security</html>"))
        assert downloader._tb_fetch_bytes("https://tiebapic.baidu.com/a.jpg") is None
    finally:
        if real_requests is not None:
            sys.modules["requests"] = real_requests
    print("fetch_bytes size gate OK")


def test_collect_posts_termination():
    # 行为级：分页终止只认「无新增 id」，has_more/total_page 不可信也要正确终止
    # （PC 实测：pn=1 谎报 has_more=0、total_page 随 rn 漂移）
    saved_api, saved_sleep = downloader._tb_api, None
    pages = [
        {"error_code": 0, "post_list": [{"id": i} for i in range(1, 31)],
         "page": {"has_more": 0, "total_page": 32}},   # 谎报 has_more=0 —— 不得终止
        {"error_code": 0, "post_list": [{"id": i} for i in range(31, 41)],
         "page": {"has_more": 1, "total_page": 2}},
        {"error_code": 0, "post_list": [{"id": 35}], "page": {"has_more": 1}},  # 全重复 → 终止
    ]
    calls = {"n": 0}

    def fake_api(path, extra, allow_retry=True):
        i = calls["n"]
        calls["n"] += 1
        return pages[i] if i < len(pages) else None

    import time as _t
    real_sleep = _t.sleep
    _t.sleep = lambda s: None
    try:
        downloader._tb_api = fake_api
        posts = downloader._tb_collect_posts("u", TID)
        assert posts is not None and len(posts) == 40, len(posts) if posts else None
        assert calls["n"] == 3, calls  # 第 3 页全重复 → 无新增终止，不再请求
    finally:
        downloader._tb_api = saved_api
        _t.sleep = real_sleep
    print("collect_posts termination OK (behavioral)")


def test_subpost_dict_wrapper():
    # sub_post_list 的 dict 包裹结构（PC 实测 {sub_post_list:[…], pid}）必须被解包
    posts = [{
        "id": 1,
        "content": [],
        "sub_post_list": {"pid": 1, "sub_post_list": [
            {"pid": 101, "content": [{"type": 3, "origin_src": "https://tiebapic.baidu.com/x.jpg",
                                       "origin_size": 9000}]},
        ]},
    }]
    items = list(downloader._tb_iter_content_images(posts))
    assert len(items) == 1 and items[0][2] == "image", items
    assert items[0][0] == "p1-s101", items  # 楼层标签带子楼 pid
    print("subpost dict wrapper OK")


def test_download_contract():
    # 行为级：桩掉 API/网络层走真 _tb_download，断言 files 契约与尺寸门执行
    tmp = tempfile.mkdtemp(prefix="tb_ut_")
    try:
        saved_api = downloader._tb_api
        saved_fetch = downloader._tb_fetch_bytes
        saved_retry = downloader._requests_download_retry

        def fake_api(path, extra, allow_retry=True):
            return {"error_code": 0,
                    "post_list": [{"id": 1, "content": [
                        {"type": 3, "origin_src": "https://tiebapic.baidu.com/a.jpg",
                         "origin_size": 100000},
                        {"type": 3, "src": "https://tiebapic.baidu.com/small.jpg"},
                    ]}],
                    "page": {"has_more": 0}}

        got = []

        def fake_fetch(url, expected_size=0, min_bytes=8192):
            got.append((url, expected_size))
            return b"\xff\xd8" + b"z" * 90000

        downloader._tb_api = fake_api
        downloader._tb_fetch_bytes = fake_fetch
        r = json.loads(downloader._tb_download(f"https://tieba.baidu.com/p/{TID}", tmp))
        assert r["success"] and len(r["files"]) == 2, r
        assert r["filename"] == f"tieba_{TID} (2文件)", r
        # 优先级 origin_src 且 expected_size 透传；第二张无 origin_size → 0（8KB 下限兜底）
        assert got[0] == ("https://tiebapic.baidu.com/a.jpg", 100000), got
        assert got[1] == ("https://tiebapic.baidu.com/small.jpg", 0), got
        assert os.path.basename(r["files"][0]) == f"UD_tieba_{TID}_001.jpg", r
        assert r["needs_remux"] is False and r["platform"] == "tieba", r

        # 失败路径：API error → success=false error JSON 短路
        def fake_api_fail(path, extra, allow_retry=True):
            downloader._tb_last_error = "该贴已被删除"
            return None

        downloader._tb_api = fake_api_fail
        r2 = json.loads(downloader._tb_download(f"https://tieba.baidu.com/p/{TID}", tmp))
        assert r2["success"] is False and "已被删除" in r2["error"], r2

        # 非单贴非直链 → None 交上层
        assert downloader._tb_download("https://tieba.baidu.com/f?kw=x", tmp) is None
        print("download contract OK (behavioral)")
    finally:
        for attr, val in (("_tb_api", saved_api), ("_tb_fetch_bytes", saved_fetch),
                          ("_requests_download_retry", saved_retry)):
            setattr(downloader, attr, val)
        shutil.rmtree(tmp, ignore_errors=True)


def test_no_polling_config():
    # 源码赋值式断言（仅限静态事实）
    src = open(os.path.join(os.path.dirname(__file__), '..', 'standalone-android',
                            'app', 'src', 'main', 'python', 'downloader.py'),
               encoding='utf-8').read()
    # secret 与签名口径
    assert '_TB_SECRET = "tiebaclient!!!"' in src
    # 直链 query 不可剥（token 红线的静态声明）
    assert "禁止剥 query" in src
    # 域名表：tiebapic/imgsrc/tb-video 非 tieba.baidu.com 子串，需单独注册
    assert '"tieba": ["tieba.baidu.com", "tiebac.baidu.com", "tiebapic.baidu.com",' in src
    # 频率收紧：逐张/逐页 0.3s
    assert src.count("_time.sleep(0.3)") >= 2 or "_time2.sleep(0.3)" in src
    print("no-polling config OK")


if __name__ == "__main__":
    test_sign()
    test_common_params()
    test_extract_id()
    test_direct_media()
    test_pick_fields()
    test_ext_from_magic()
    test_normalize()
    test_detect_routing()
    test_analyze_passthrough()
    test_fetch_bytes_size_gate()
    test_collect_posts_termination()
    test_subpost_dict_wrapper()
    test_download_contract()
    test_no_polling_config()
    print("=== 全部贴吧纯函数单测通过 ===")
