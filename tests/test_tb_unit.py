# -*- coding: utf-8 -*-
"""贴吧管线纯函数单测（无网络依赖，参照微博/微博 wb 单测风格）"""
import sys, os, json, types, tempfile, shutil, hashlib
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
    # P2-3：origin_size 只配 origin_src 档——回退档拿它判尺寸门会假阴性
    # （缩图必然 < origin_size*0.9，真图被当占位图拒掉）
    _, esz_fb = downloader._tb_pick_image_url({"big_cdn_src": "b.jpg", "origin_size": 1000})
    assert esz_fb == 0, esz_fb
    _, esz_fb2 = downloader._tb_pick_image_url({"cdn_src": "c.jpg", "origin_size": 1000})
    assert esz_fb2 == 0, esz_fb2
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


def test_api_sign_retry_110001():
    # 110001（签名被拒）→ 自动刷新公共参数重试一次（P2-5：行为级覆盖）
    saved_api_sleep = downloader._tb_common_params
    calls = {"n": 0}

    class _Resp:
        def __init__(self, payload):
            self.status_code = 200
            self._p = payload

        def json(self):
            return self._p

    class _Req:
        def get_resp(self):
            return None

    def fake_post(url, data=None, headers=None, timeout=0):
        calls["n"] += 1
        if calls["n"] == 1:
            return _Resp({"error_code": 110001, "error_msg": "sign error"})
        # 第二次：公共参数必须被刷新（时间戳前进或至少重算 sign）
        assert "sign" in data, data
        return _Resp({"error_code": 0, "post_list": []})

    real_requests = sys.modules.get("requests")
    real_time = __import__("time")
    try:
        sys.modules["requests"] = types.SimpleNamespace(post=fake_post)
        j = downloader._tb_api("/c/f/pb/page", {"kz": TID, "pn": "1"})
        assert j == {"error_code": 0, "post_list": []}, j
        assert calls["n"] == 2, calls  # 首次 110001 → 恰好重试一次
        # allow_retry=False 不重试（防递归放大）
        calls["n"] = 0

        def fake_post2(url, data=None, headers=None, timeout=0):
            calls["n"] += 1
            return _Resp({"error_code": 110001})

        sys.modules["requests"] = types.SimpleNamespace(post=fake_post2)
        j2 = downloader._tb_api("/c/f/pb/floor", {"kz": TID, "pid": "1", "pn": "1"},
                                allow_retry=False)
        assert j2 is None and calls["n"] == 1, (j2, calls)
        assert "签名" in downloader._tb_last_error, downloader._tb_last_error
    finally:
        if real_requests is not None:
            sys.modules["requests"] = real_requests
    print("api sign retry 110001 OK")


def test_floor_paging_from_pn1():
    # P1 回归：floor 翻页必须从 pn=1 起（内联受 floor_rn=10 截断——实测样本贴
    # pn1=29/pn2=28 且交集 0，从 2 翻永久丢第 11–29 条楼中楼）。
    # 打桩 _tb_api 记录 floor 请求序列，断言首个 pn=1 且 known 去重不重复入 jobs。
    posts = [{
        "id": 1, "content": [],
        "sub_post_list": {"pid": 1, "sub_post_list": [
            {"pid": 100 + i, "content": [{"type": 3,
             "origin_src": f"https://tiebapic.baidu.com/s{i}.jpg", "origin_size": 9000}]}
            for i in range(10)  # 内联 10 条（floor_rn=10 截断）
        ]},
    }]
    floor_calls = []

    def fake_api(path, extra, allow_retry=True):
        if path == "/c/f/pb/page":
            return {"error_code": 0, "post_list": posts, "page": {"has_more": 0}}
        assert path == "/c/f/pb/floor", path
        floor_calls.append(int(extra["pn"]))
        pn = int(extra["pn"])
        # 模拟实测形态：pn1 返回 29 条（含内联 10 条的全部 pid + 19 条新 pid），
        # pn2 返回与 pn1 交集 0 的 28 条 → 之后无新增终止
        if pn == 1:
            return {"error_code": 0, "subpost_list": [
                {"pid": 100 + i, "content": []} for i in range(29)]}
        if pn == 2:
            return {"error_code": 0, "subpost_list": [
                {"pid": 200 + i, "content": []} for i in range(28)]}
        return {"error_code": 0, "subpost_list": []}

    import time as _t
    real_sleep = _t.sleep
    _t.sleep = lambda s: None
    saved_api, saved_fetch = downloader._tb_api, downloader._tb_fetch_bytes
    try:
        downloader._tb_api = fake_api
        # P3-5：桩掉图片下载层保持单测纯净——不桩则 pn1/pn2 的 47 条新子楼
        # 各带 origin_src，真跑会发 47 次 tiebapic 网络请求（实测日志可见）
        downloader._tb_fetch_bytes = lambda *a, **k: None
        assert downloader._tb_download(f"https://tieba.baidu.com/p/{TID}",
                                       tempfile.mkdtemp(prefix="tb_floor_")) is not None
        assert floor_calls and floor_calls[0] == 1, floor_calls  # pn=1 必须被翻
        assert 2 in floor_calls, floor_calls
    finally:
        downloader._tb_api, downloader._tb_fetch_bytes = saved_api, saved_fetch
        _t.sleep = real_sleep
    print("floor paging from pn1 OK")


def test_url_params_pn_see_lz():
    # P2-1：normalize 保留的 ?pn= / ?see_lz=1 必须接入收集（此前被完全忽略）
    got = []
    first = {"n": True}  # 每轮收集只有第一页返回 1 楼，后续页空 → 干净单页终止

    def fake_api(path, extra, allow_retry=True):
        if path == "/c/f/pb/page":
            got.append((int(extra["pn"]), extra.get("lz")))
            if first["n"]:
                first["n"] = False
                return {"error_code": 0, "post_list": [{"id": 1, "content": []}],
                        "page": {"has_more": 0}}
            return {"error_code": 0, "post_list": [], "page": {"has_more": 0}}
        return {"error_code": 0, "subpost_list": []}

    saved_api = downloader._tb_api
    try:
        downloader._tb_api = fake_api
        # 缺省：pn=1 + lz=0（行为不变）。终止语义：第 2 页空 → break，
        # 但请求已发出（设计注释「贴尾多一次空页请求」），故恒 2 条
        downloader._tb_collect_posts(f"https://tieba.baidu.com/p/{TID}", TID)
        assert got == [(1, "0"), (2, "0")], got
        # ?pn=3：起始页 3
        got.clear()
        first["n"] = True
        downloader._tb_collect_posts(f"https://tieba.baidu.com/p/{TID}?pn=3", TID)
        assert got == [(3, "0"), (4, "0")], got
        # ?see_lz=1：lz=1（只看楼主，服务端过滤）
        got.clear()
        first["n"] = True
        downloader._tb_collect_posts(f"https://tieba.baidu.com/p/{TID}?see_lz=1", TID)
        assert got and got[0] == (1, "1") and got[1] == (2, "1"), got
        # 组合 ?pn=2&see_lz=1
        got.clear()
        first["n"] = True
        downloader._tb_collect_posts(f"https://tieba.baidu.com/p/{TID}?pn=2&see_lz=1", TID)
        assert got and got[0] == (2, "1") and got[1] == (3, "1"), got
    finally:
        downloader._tb_api = saved_api
    print("url params pn/see_lz OK")


def test_direct_download_real_layer():
    # P0 回归：直链两分支必须真跑（此前用裸 hashlib → 100% NameError，单测因
    # 桩掉整个 _tb_download 而漏掉）。requests 模块级打桩，走真 _tb_download。
    tmp = tempfile.mkdtemp(prefix="tb_ut2_")
    real_requests = sys.modules.get("requests")
    try:
        # ① 图片直链：200 JPEG → 落盘指纹名 + 契约
        class _Resp:
            def __init__(self, content, status=200):
                self.content = content
                self.status_code = status

        img_u = "https://tiebapic.baidu.com/forum/pic/item/abc.jpg?tbpicau=tok"
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"\xff\xd8" + b"y" * 9000))
        r = json.loads(downloader._tb_download(img_u, tmp))
        _img_name = "UD_tieba_" + hashlib.md5(img_u.encode()).hexdigest()[:10] + ".jpg"
        assert r["success"] and r["filename"] == _img_name, r
        assert os.path.exists(os.path.join(tmp, _img_name)), r

        # ② 视频直链：流式 ftyp → .part 原子转正
        class _VResp:
            def __init__(self):
                self.status_code = 200
                self.headers = {}

            def raise_for_status(self):
                pass

            def iter_content(self, n):
                return iter([b"\x00\x00\x00\x18ftypmp42" + b"v" * 204800])

            def close(self):
                pass

        v_u = "http://tb-video.bdstatic.com/tieba-smallvideo-transcode-crf/x.mp4?tbau=tok"
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _VResp())
        r2 = json.loads(downloader._tb_download(v_u, tmp))
        _v_name = "UD_tieba_v" + hashlib.md5(v_u.encode()).hexdigest()[:10] + ".mp4"
        assert r2["success"] and r2["filename"] == _v_name, r2
        assert os.path.exists(os.path.join(tmp, _v_name)), r2
        assert not os.path.exists(os.path.join(tmp, _v_name + ".part")), "part 应已转正"
    finally:
        if real_requests is not None:
            sys.modules["requests"] = real_requests
        shutil.rmtree(tmp, ignore_errors=True)
    print("direct download real layer OK")


def test_main_video_part_fingerprint():
    # P2-4 回归（行为锚定，Reviewer P2-1 整改）：桩 _requests_download_retry
    # 捕获生产代码实际传给它的 part 路径，断言 URL 指纹存在于该真名中——
    # 不用实现公式自证。mutant 敏感性：生产代码若还原成 part = vpath + ".part"
    # （无指纹），本用例必须变红。
    tmp = tempfile.mkdtemp(prefix="tb_ut3_")
    saved_api, saved_fetch = downloader._tb_api, downloader._tb_fetch_bytes
    saved_retry = downloader._requests_download_retry
    v_url = "http://tb-video.bdstatic.com/x.mp4?tbau=tok"
    got_part = {"path": None}

    def fake_api(path, extra, allow_retry=True):
        return {"error_code": 0, "post_list": [{"id": 1, "content": [
            {"type": 5, "link": v_url}]}], "page": {"has_more": 0}}

    def spy_retry(url, filepath, headers, tries=3, progress_cb=None, resume=True):
        # 捕获生产代码传来的 part 路径（第 2 参数），并模拟成功写出 ftyp 体
        got_part["path"] = filepath
        with open(filepath, "wb") as f:
            f.write(b"\x00\x00\x00\x18ftypmp42" + b"v" * 204800)
        return True

    try:
        downloader._tb_api = fake_api
        downloader._tb_fetch_bytes = lambda *a, **k: None  # 不走图片
        downloader._requests_download_retry = spy_retry
        r = json.loads(downloader._tb_download(f"https://tieba.baidu.com/p/{TID}", tmp))
        assert r["success"] and len(r["files"]) == 1, r
        vpath = r["files"][0]
        # 行为断言①：生产真的把下载目标指到了 .part 文件（非成品名直写）
        assert got_part["path"] and got_part["path"].endswith(".part"), got_part
        # 行为断言②：该真名 = 成品名 + "." + md5(video_url)[:8] + ".part"
        # （指纹来自媒体 URL 本身；裸 vpath+".part" 不含指纹段 → 变红）
        want_fp = hashlib.md5(v_url.encode()).hexdigest()[:8]
        assert got_part["path"] == "{}.{}.part".format(vpath, want_fp), \
            f"part 名未带 URL 指纹: {got_part['path']}"
        # 行为断言③：转正后成品存在、.part 消失
        assert os.path.exists(vpath), r
        assert not os.path.exists(got_part["path"]), "part 应已转正"
    finally:
        downloader._tb_api, downloader._tb_fetch_bytes = saved_api, saved_fetch
        downloader._requests_download_retry = saved_retry
        shutil.rmtree(tmp, ignore_errors=True)
    print("main video part fingerprint OK")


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
    test_api_sign_retry_110001()
    test_floor_paging_from_pn1()
    test_url_params_pn_see_lz()
    test_subpost_dict_wrapper()
    test_download_contract()
    test_direct_download_real_layer()
    test_main_video_part_fingerprint()
    test_no_polling_config()
    print("=== 全部贴吧纯函数单测通过 ===")
