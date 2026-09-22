# -*- coding: utf-8 -*-
"""微博管线纯函数单测（无网络依赖，参照 Pixiv test_px_unit 风格）"""
import sys, os, json, types, tempfile, shutil, hashlib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'standalone-android', 'app', 'src', 'main', 'python'))
import downloader

WID = "5343913961064173"   # 视频帖实测真值（设计 §3.4）
BID = "RiqoY4sQ5"
WID2 = "4420534131695178"  # 9 图帖实测真值
BID2 = "I8Cbz76ZA"


def test_bid2mid():
    # 实测真值（双向验证依据：API 同响应内 data.bid 与 data.id 同帖）
    assert downloader._wb_bid2mid(BID) == WID, downloader._wb_bid2mid(BID)
    assert downloader._wb_bid2mid(BID2) == WID2, downloader._wb_bid2mid(BID2)
    # 纯数字 tail 直取
    assert downloader._wb_extract_id(f"https://weibo.com/2803301701/{WID}") == WID
    print("bid2mid OK")


def test_mid2bid_roundtrip():
    assert downloader._wb_mid2bid(WID) == BID, downloader._wb_mid2bid(WID)
    assert downloader._wb_mid2bid(WID2) == BID2
    # 回环不变式（设计 §8.2 规定方向）：mid → bid → mid 恒等
    # （bid → mid → bid 不保证：任意 9 位 bid 的 4 字符组值可溢出 7 位十进制
    #   （62⁴ > 10⁷），真实 bid 不受影响；mid 的 zfill 保证组宽恒 ≤7 位）
    for mid in (WID, WID2, "5343913961064173", "4420534131695178",
                "4000000000000000", "1234567890123456", "9999999999999999"):
        assert downloader._wb_bid2mid(downloader._wb_mid2bid(mid)) == mid, mid
    # 7/8/9 位 bid 边界：bid2mid 不抛异常且输出纯数字
    for bid in ("aaaaaaa", "aaaaaaaa", "aaaaaaaaa"):
        out = downloader._wb_bid2mid(bid)
        assert out.isdigit(), (bid, out)
    print("mid2bid roundtrip OK")


def test_extract_id_forms():
    # 五形态 → 同一 wid
    assert downloader._wb_extract_id(f"https://weibo.com/2803301701/{BID}") == WID
    assert downloader._wb_extract_id(f"https://weibo.com/2803301701/{WID}") == WID
    assert downloader._wb_extract_id(f"https://m.weibo.cn/status/{WID}") == WID
    assert downloader._wb_extract_id(f"https://m.weibo.cn/detail/{WID}") == WID
    assert downloader._wb_extract_id(f"https://weibo.cn/2803301701/{BID}") == WID
    # 带追踪参数不误判
    assert downloader._wb_extract_id(f"https://weibo.com/2803301701/{BID}?refer_flag=xx") == WID
    # 非单帖形态 → None（用户主页/子页；bid 段 9-20 位限制排除 profile/home 等短段）
    assert downloader._wb_extract_id("https://weibo.com/2803301701/profile") is None
    assert downloader._wb_extract_id("https://weibo.com/u/2803301701") is None
    assert downloader._wb_extract_id("https://weibo.com") is None
    # t.cn 短链：打桩 302 展开后递归判定（不发真实网络）
    orig = downloader._wb_expand_short
    downloader._wb_expand_short = lambda url, max_hops=2: f"https://weibo.com/2803301701/{BID}"
    try:
        assert downloader._wb_extract_id("https://t.cn/RiqoY4sQ5") == WID
    finally:
        downloader._wb_expand_short = orig
    print("extract_id forms OK")


def test_orig_url():
    # mw2000 → large；host/pid/扩展名不变（设计 §3.1 实测规则）
    pic = {"large": {"url": "https://wx3.sinaimg.cn/mw2000/0033ImPzly1ibgybdcne4j62yo1z4hdv02.jpg"}}
    assert downloader._wb_orig_url(pic) == \
        "https://wx3.sinaimg.cn/large/0033ImPzly1ibgybdcne4j62yo1z4hdv02.jpg"
    # gif 扩展名保留
    pic_gif = {"large": {"url": "https://wx1.sinaimg.cn/mw2000/abc123.gif"}}
    assert downloader._wb_orig_url(pic_gif) == "https://wx1.sinaimg.cn/large/abc123.gif"
    # 幂等：已是 large 原样返回
    pic_large = {"large": {"url": "https://wx3.sinaimg.cn/large/abc.jpg"}}
    assert downloader._wb_orig_url(pic_large) == "https://wx3.sinaimg.cn/large/abc.jpg"
    # 无 large 键 → 退化用 url 键；结构异常 → None
    assert downloader._wb_orig_url({"url": "https://wx2.sinaimg.cn/orj360/x.jpg"}) == \
        "https://wx2.sinaimg.cn/large/x.jpg"
    assert downloader._wb_orig_url(None) is None
    assert downloader._wb_orig_url({}) is None
    print("orig_url OK")


def test_pick_video_url():
    # 清晰度实测序：720p > hd > ld > stream_url_hd > stream_url（设计 §3.2）
    assert downloader._wb_pick_video_url({"urls": {
        "mp4_hd_mp4": "u_hd", "mp4_720p_mp4": "u_720", "mp4_ld_mp4": "u_ld"}}) == "u_720"
    assert downloader._wb_pick_video_url({"urls": {"mp4_hd_mp4": "u_hd"}}) == "u_hd"
    assert downloader._wb_pick_video_url({"urls": {"mp4_ld_mp4": "u_ld"}}) == "u_ld"
    assert downloader._wb_pick_video_url({"media_info": {"stream_url_hd": "u_shd"}}) == "u_shd"
    assert downloader._wb_pick_video_url({"media_info": {"stream_url": "u_s"}}) == "u_s"
    # 游客受限帖（无 urls）→ None（R9）
    assert downloader._wb_pick_video_url({"page_title": "x"}) is None
    assert downloader._wb_pick_video_url(None) is None
    assert downloader._wb_pick_video_url({}) is None
    print("pick_video_url OK")


def test_normalize():
    # tracking 参数剥离（bid/mid 形态保留）
    n = downloader.normalize_url(f"https://weibo.com/2803301701/{BID}?refer_flag=1&wm=333")
    assert n == f"https://weibo.com/2803301701/{BID}", n
    # m.weibo.cn/status/{wid} → detail/{wid} 归一
    n2 = downloader.normalize_url(f"https://m.weibo.cn/status/{WID}?from=feed")
    assert n2 == f"https://m.weibo.cn/detail/{WID}", n2
    # t.cn 透传（normalize 纯函数不发请求）
    n3 = downloader.normalize_url("https://t.cn/RiqoY4sQ5")
    assert n3 == "https://t.cn/RiqoY4sQ5", n3
    # 非微博链接不受影响
    assert downloader.normalize_url("https://www.youtube.com/watch?v=abc") == \
        "https://www.youtube.com/watch?v=abc"
    print("normalize OK")


def test_detect_routing():
    # status 页 → platform=weibo + is_image=True（走 download_image 分流）
    r = json.loads(downloader.detect_platform(f"https://weibo.com/2803301701/{BID}"))
    assert r["platform"] == "weibo" and r["is_image"] is True, r
    r2 = json.loads(downloader.detect_platform(f"https://m.weibo.cn/detail/{WID}"))
    assert r2["platform"] == "weibo" and r2["is_image"] is True, r2
    # sinaimg.cn 直链独立命中（非 weibo.com 子串，域名表单独注册）
    r3 = json.loads(downloader.detect_platform("https://wx3.sinaimg.cn/large/abc123.jpg"))
    assert r3["platform"] == "weibo" and r3["is_image"] is True, r3
    # weibocdn 视频直链 → weibo + is_image=False（走 download_video 分流）
    r4 = json.loads(downloader.detect_platform("https://f.video.weibocdn.com/o0/xyz.mp4?label=mp4_720p"))
    assert r4["platform"] == "weibo" and r4["is_image"] is False, r4
    print("detect routing OK")


def test_analyze_passthrough():
    # 形态放行：识别阶段不调微博 API / 不触网（防识别死锁 R4）
    saved_show, saved_expand = downloader._wb_api_show, downloader._wb_expand_short

    def _boom(*a, **k):
        raise AssertionError("analyze_url must not call weibo API/network")

    downloader._wb_api_show = _boom
    downloader._wb_expand_short = _boom
    try:
        a = json.loads(downloader.analyze_url(f"https://m.weibo.cn/detail/{WID}"))
        assert a.get("success") and a["title"] == f"wb_{WID}", a
        a2 = json.loads(downloader.analyze_url(f"https://weibo.com/2803301701/{BID}"))
        assert a2.get("success") and a2["title"] == f"wb_{WID}", a2
        # sinaimg 直链放行
        a3 = json.loads(downloader.analyze_url("https://wx3.sinaimg.cn/large/abc.jpg"))
        assert a3.get("success") and a3["ext"] == "jpg", a3
    finally:
        downloader._wb_api_show, downloader._wb_expand_short = saved_show, saved_expand
    print("analyze passthrough OK")


# t.cn fall-through 用例的 yt-dlp 真桩（函数包装：analyze 尾段可选调用）
_REAL_YTDLP = downloader._analyze_ytdlp


def test_analyze_tcn_release():
    # P1-1：t.cn 短链 analyze 放行（漏列即识别死锁 R4 同型）。打桩计数证明走的是
    # 本分支（而非 yt-dlp fall-through 假绿）
    saved_show, saved_expand = downloader._wb_api_show, downloader._wb_expand_short
    calls = {"expand": 0, "show": 0}

    def _boom(*a, **k):
        raise AssertionError("analyze_url must not call weibo API/network")

    def fake_expand(url, max_hops=2):
        calls["expand"] += 1
        return f"https://weibo.com/2803301701/{BID}"

    downloader._wb_api_show = _boom
    downloader._wb_expand_short = fake_expand
    downloader._analyze_ytdlp = _boom
    try:
        a = json.loads(downloader.analyze_url("https://t.cn/RiqoY4sQ5"))
        assert a.get("success") and a["title"] == f"wb_{WID}", a
        assert calls["expand"] == 1, calls  # 打桩计数：确实走了 t.cn 放行分支
        # 展开失败（落点原样）→ fall through yt-dlp，不伪造放行。
        # yt-dlp 顶部打桩：fall-through 硬失败绝不触网
        downloader._wb_expand_short = lambda url, max_hops=2: url
        downloader._analyze_ytdlp = _boom
        a2 = json.loads(downloader.analyze_url("https://t.cn/RiqoY4sQ5"))
        assert not a2.get("success"), a2
    finally:
        downloader._wb_api_show = saved_show
        downloader._wb_expand_short = saved_expand
        downloader._analyze_ytdlp = _REAL_YTDLP
    print("analyze t.cn release OK")


def test_fetch_oversize_cap():
    # P2-1b：_wb_fetch_bytes 内存上限——Content-Length 预检拒绝 + 累计超限拒绝
    class _Resp:
        def __init__(self, content=None, status=200, headers=None, chunks=None):
            self.content = content or b""
            self.status_code = status
            self.text = ""
            self.headers = headers or {}
            self._chunks = chunks or []

        def iter_content(self, n):
            return iter(self._chunks)

        def close(self):
            pass

    class _Req:
        def __init__(self, resp):
            self.resp = resp
            self.calls = []

        def get(self, url, **k):
            self.calls.append(k)
            return self.resp

    big = 9 * 1024 * 1024
    fake = _Req(_Resp(headers={"content-length": str(big)}))
    real_requests = sys.modules.get("requests")
    try:
        sys.modules["requests"] = types.SimpleNamespace(get=fake.get)
        assert downloader._wb_fetch_bytes("https://wx3.sinaimg.cn/large/a.jpg") is None
        assert "过大" in downloader._wb_last_error, downloader._wb_last_error
        # 签名流式路径（Content-Length 缺失/为 0）累计超限同样拒绝
        fake2 = _Req(_Resp(chunks=[b"\xff\xd8" + b"y" * (6 * 1024 * 1024)] * 2))
        sys.modules["requests"] = types.SimpleNamespace(get=fake2.get)
        assert downloader._wb_fetch_bytes("https://wx3.sinaimg.cn/large/a.jpg") is None
        assert "上限" in downloader._wb_last_error, downloader._wb_last_error
        # 上限内正常放行（stream=True 调用签名校验）
        fake3 = _Req(_Resp(chunks=[b"\xff\xd8" + b"y" * 4096]))
        sys.modules["requests"] = types.SimpleNamespace(get=fake3.get)
        assert downloader._wb_fetch_bytes("https://wx3.sinaimg.cn/large/a.jpg") is not None
        assert fake3.calls and fake3.calls[0].get("stream") is True
    finally:
        if real_requests is not None:
            sys.modules["requests"] = real_requests
    print("fetch oversize cap OK")


def test_direct_video_streaming():
    # P1-2：weibocdn .mp4 直链 → _requests_download_retry 流式（Referer+心跳），
    # 不再全量内存下载；fetch_bytes 禁用于 mp4 直链路径
    tmp = tempfile.mkdtemp(prefix="wb_ut2_")
    saved_fetch = downloader._wb_fetch_bytes
    saved_retry = downloader._requests_download_retry
    got = {"fetch": 0, "retry": 0, "cb": 0}
    try:
        def _boom_fetch(*a, **k):
            got["fetch"] += 1
            raise AssertionError("direct mp4 must not use _wb_fetch_bytes")

        def fake_retry(url, filepath, headers, tries=3, progress_cb=None, resume=True):
            got["retry"] += 1
            got["url"] = url
            got["referer"] = headers.get("Referer")
            with open(filepath, "wb") as f:
                f.write(b"\x00\x00\x00\x18ftypmp42" + b"x" * 204800)
            progress_cb(102400, 204800)  # 模拟心跳
            progress_cb(204800, 204800)
            return True

        downloader._wb_fetch_bytes = _boom_fetch
        downloader._requests_download_retry = fake_retry
        _u = "https://f.video.weibocdn.com/o0/xyz.mp4?Expires=1&ssig=abc"
        r = json.loads(downloader._wb_download(_u, tmp))
        _direct_name = "UD_wb_" + hashlib.md5(_u.encode()).hexdigest()[:10] + ".mp4"
        assert r["success"] and r["filename"] == _direct_name, r
        assert got["retry"] == 1 and got["fetch"] == 0, got
        assert got["referer"] == "https://m.weibo.cn/", got
        assert downloader._wb_last_error == "", downloader._wb_last_error  # 成功清零

        # 下载器失败 → error JSON 带 fallback 归因，不落 None
        downloader._requests_download_retry = lambda *a, **k: False
        r2 = json.loads(downloader._wb_download(_u, tmp))
        assert r2["success"] is False and "微博直链下载失败" in r2["error"], r2

        # 下载成功但响应是 HTML 假产物（魔数不符）→ 删 .part + 归因 + 不进 files，
        # 既有成品名文件不被触碰（子场景①已合法产生成品文件，此处断言其原样不动）
        _pre_size = os.path.getsize(os.path.join(tmp, _direct_name))

        def fake_bad(url, filepath, headers, tries=3, progress_cb=None, resume=True):
            assert filepath.endswith(".part"), f"必须走 .part 中转: {filepath}"
            with open(filepath, "wb") as f:
                f.write(b"<html>Sina Visitor System</html>" + b"z" * 204800)
            return True

        downloader._requests_download_retry = fake_bad
        r3 = json.loads(downloader._wb_download(_u, tmp))
        assert r3["success"] is False and "MP4" in r3["error"], r3
        assert not os.path.exists(os.path.join(tmp, _direct_name + ".part")), \
            "bad .part must be removed"
        assert os.path.getsize(os.path.join(tmp, _direct_name)) == _pre_size, \
            "假产物不得改写既有成品文件"
    finally:
        downloader._wb_fetch_bytes = saved_fetch
        downloader._requests_download_retry = saved_retry
        shutil.rmtree(tmp, ignore_errors=True)
    print("direct video streaming OK")


def test_direct_video_residual_real_layer():
    # P2-2：直链 mp4 残留场景，走「真 _requests_download_retry」（requests 模块级
    # 打桩，不桩函数本身——旧用例把该函数整体桩掉，恰好绕过 bug 所在层）。
    # 覆盖三点：① 失败删残留（不留下半截文件）；② 文件名带 URL 指纹（不同直链
    # 残留互不污染）；③ 真层下载成功落盘 + 魔数校验通过。
    tmp = tempfile.mkdtemp(prefix="wb_ut3_")
    real_requests = sys.modules.get("requests")
    url = "https://f.video.weibocdn.com/o0/res.mp4?Expires=9&ssig=x"
    direct_name = "UD_wb_" + hashlib.md5(url.encode()).hexdigest()[:10] + ".mp4"
    vpath = os.path.join(tmp, direct_name)

    class _Resp:
        def __init__(self, status=200, headers=None, chunks=None, boom=False):
            self.status_code = status
            self.headers = headers or {}
            self._chunks = chunks or []
            self._boom = boom
            self.closed = False

        def raise_for_status(self):
            pass

        def iter_content(self, n):
            if self._boom:
                # 模拟中途断流：吐 1 块后抛连接异常（半截文件来源）。
                # 生成器必须收敛在内层函数——本函数体一旦含 yield 即整体生成器化，
                # 非 boom 分支的 return iter(...) 会被当作 StopIteration.value 吞掉。
                def _gen():
                    yield self._chunks[0]
                    raise ConnectionError("ConnectionResetError(10054)")
                return _gen()
            return iter(list(self._chunks))

        def close(self):
            self.closed = True

    class _Req:
        def __init__(self, resp):
            self.resp = resp
            self.calls = []

        def get(self, url, **k):
            self.calls.append(k)
            if isinstance(self.resp, list):
                return self.resp.pop(0)
            return self.resp

    try:
        # 场景①：盘上已有上次失败残留（.part 半截垃圾），本次请求直接断流失败 ×3
        # → _wb_download 返回 error，且 .part 残留被删（不再留半截垃圾）。
        with open(vpath + ".part", "wb") as f:
            f.write(b"OLD-GARBAGE-LEFTOVER" * 100)
        fake = _Req(_Resp(chunks=[b"\x00\x00\x00\x18ftyp" + b"a" * 65536], boom=True))
        sys.modules["requests"] = types.SimpleNamespace(get=fake.get)
        r = json.loads(downloader._wb_download(url, tmp))
        assert r["success"] is False and "微博直链下载失败" in r["error"], r
        assert not os.path.exists(vpath + ".part"), ".part 残留失败后必须删除"
        assert len(fake.calls) == 3, len(fake.calls)  # 内部重试 3 次都发生

        # 场景②：不同 URL 的指纹名不同 → 旧残留（另一 URL 的半截文件）不会被
        # 本 URL 的 resume 当基底（旧实现固定名 UD_wb_direct.mp4 会串档）。
        url_b = "https://f.video.weibocdn.com/o0/other.mp4?Expires=8"
        name_b = "UD_wb_" + hashlib.md5(url_b.encode()).hexdigest()[:10] + ".mp4"
        assert name_b != direct_name, "不同 URL 必须得到不同指纹名"
        with open(os.path.join(tmp, name_b), "wb") as f:
            f.write(b"OTHER-URL-LEFTOVER")
        # 下载 url 成功（200 全量），产物不得混入 other 的残留字节
        ok_resp = _Resp(chunks=[b"\x00\x00\x00\x18ftypmp42" + b"v" * 204800])
        fake2 = _Req(ok_resp)
        sys.modules["requests"] = types.SimpleNamespace(get=fake2.get)
        r2 = json.loads(downloader._wb_download(url, tmp))
        assert r2["success"] and r2["filename"] == direct_name, r2
        with open(vpath, "rb") as f:
            body = f.read()
        assert body[:4] == b"\x00\x00\x00\x18" and body[4:8] == b"ftyp", "文件头损坏"
        assert b"OTHER-URL-LEFTOVER" not in body and b"OLD-GARBAGE" not in body, \
            "产物混入了他 URL 残留字节（resume 串档）"
        assert fake2.calls[0].get("headers", {}).get("Referer") == "https://m.weibo.cn/", \
            "直链必须带 Referer 防盗链"

        # 场景③：同 URL 断点续传仍工作（206 响应），保证指纹名没把正常续传砍掉。
        # .part 残留长度必须与 Content-Range 起点一致（真层有起点校验，对不上会弃用续传）
        with open(vpath + ".part", "wb") as f:
            f.write(b"\x00\x00\x00\x18ftypmp42" + b"v" * (102400 - 12))  # 恰 102400B（头 12B）
        r206 = _Resp(status=206, headers={"Content-Range": "bytes 102400-204799/204808"},
                     chunks=[b"v" * 102408])
        fake3 = _Req(r206)
        sys.modules["requests"] = types.SimpleNamespace(get=fake3.get)
        r3 = json.loads(downloader._wb_download(url, tmp))
        assert r3["success"], r3
        assert os.path.getsize(vpath) == 204808, os.path.getsize(vpath)
        assert fake3.calls[0].get("headers", {}).get("Range") == "bytes=102400-", \
            "同 URL 残留仍应走 Range 续传（正常能力不回退）"
        print("direct video residual real-layer OK")
    finally:
        if real_requests is not None:
            sys.modules["requests"] = real_requests
        shutil.rmtree(tmp, ignore_errors=True)


def test_direct_video_keep_existing_file():
    # P1 回归（Reviewer 真层探针复现的同型场景）：同指纹名下用户已有完整视频 +
    # 本次请求连接层失败（requests.get 抛异常，一个字节都没写）→ 返回 error，
    # 既有完整文件必须原样保留（.part + os.replace 方案下成品名文件只在
    # 成功转正时被触碰，连接层失败绝不可能误删）。
    tmp = tempfile.mkdtemp(prefix="wb_ut4_")
    real_requests = sys.modules.get("requests")
    url = "https://f.video.weibocdn.com/o0/keep.mp4?Expires=7&ssig=k"
    direct_name = "UD_wb_" + hashlib.md5(url.encode()).hexdigest()[:10] + ".mp4"
    vpath = os.path.join(tmp, direct_name)
    full_body = b"\x00\x00\x00\x18ftypmp42" + b"k" * 300000  # 模拟既有完整 mp4
    try:
        with open(vpath, "wb") as f:
            f.write(full_body)

        class _Req:
            def __init__(self):
                self.calls = 0

            def get(self, url, **k):
                self.calls += 1
                raise ConnectionError("ConnectionResetError(10054)")  # 连接层直接失败

        fake = _Req()
        sys.modules["requests"] = types.SimpleNamespace(get=fake.get)
        r = json.loads(downloader._wb_download(url, tmp))
        assert r["success"] is False and "微博直链下载失败" in r["error"], r
        assert fake.calls == 3, fake.calls  # 3 次重试全部发生
        with open(vpath, "rb") as f:
            assert f.read() == full_body, "既有完整文件被误删/被改写（P1 回归）"
        assert not os.path.exists(vpath + ".part"), "失败后 .part 不应残留"
        print("direct video keep existing file OK")
    finally:
        if real_requests is not None:
            sys.modules["requests"] = real_requests
        shutil.rmtree(tmp, ignore_errors=True)


def test_main_video_part_isolation():
    # P2-1/P2-2 回归（主路径 wid 级 .part）：真层 _requests_download_retry
    # （requests 模块级打桩），覆盖三场景：
    # ① 既有完整 UD_wb_{wid}.mp4 + 连接层失败×3 → 字节级保留 + .part 不残留；
    # ② 崩溃孤儿 .part（旧 rendition / 旧式裸 .part 名）不得被新 rendition
    #    的续传当基底（拼接损坏却判 success 的病灶）；
    # ③ 同 URL 崩溃残留（指纹名 .part）仍正常 Range 续传（attempt 2/3 与
    #    崩溃续传能力不回退）。
    tmp = tempfile.mkdtemp(prefix="wb_ut5_")
    real_requests = sys.modules.get("requests")
    saved_show = downloader._wb_api_show
    wid = WID
    vpath = os.path.join(tmp, f"UD_wb_{wid}.mp4")
    url_a = "https://f.video.weibocdn.com/o0/A.mp4?Expires=1&ssig=a"
    url_b = "https://f.video.weibocdn.com/o0/B.mp4?Expires=2&ssig=b"
    part_a = "{}.{}.part".format(
        vpath, hashlib.md5(url_a.encode()).hexdigest()[:8])
    part_b = "{}.{}.part".format(
        vpath, hashlib.md5(url_b.encode()).hexdigest()[:8])
    full_body = b"\x00\x00\x00\x18ftypmp42" + b"k" * 300000

    class _Resp:
        def __init__(self, status=200, headers=None, chunks=None):
            self.status_code = status
            self.headers = headers or {}
            self._chunks = chunks or []

        def raise_for_status(self):
            pass

        def iter_content(self, n):
            return iter(list(self._chunks))

        def close(self):
            pass

    class _Req:
        def __init__(self, resp=None):
            self.resp = resp
            self.calls = []

        def get(self, url, **k):
            self.calls.append(k)
            if self.resp is None:
                raise ConnectionError("ConnectionResetError(10054)")
            return self.resp

    class _Boom406:
        def get(self, url, **k):
            raise ConnectionError("ConnectionResetError(10054)")

    def _show_with(url):
        def fake_show(w):
            return {"text": "视频帖", "page_info": {"type": "video",
                    "urls": {"mp4_720p_mp4": url}}}
        return fake_show

    try:
        downloader._wb_api_show = _show_with(url_a)

        # ① 既有完整成品 + 连接层失败×3 → 保留成品，.part 不残留
        with open(vpath, "wb") as f:
            f.write(full_body)
        sys.modules["requests"] = types.SimpleNamespace(get=_Boom406().get)
        r = json.loads(downloader._wb_download(
            f"https://m.weibo.cn/detail/{wid}", tmp))
        assert r["success"] is False and "视频下载失败" in r["error"], r
        with open(vpath, "rb") as f:
            assert f.read() == full_body, "主路径既有完整文件被误删/改写（P1 同型回归）"
        assert not os.path.exists(part_a), "失败后 .part 不应残留"

        # ② 换 rendition（url_b）隔离：预置 url_a 的崩溃孤儿 .part（A 段垃圾）
        #    + 旧式裸 .part（修复前的 wid 级命名），新下载 200 全量 B 段
        #    → 产物只能是纯 B 段，孤儿一律不被续传复用。
        with open(part_a, "wb") as f:
            f.write(b"A-SEGMENT-GARBAGE" * 6400)  # 102400B，对齐常见续传起点
        with open(vpath + ".part", "wb") as f:
            f.write(b"BARE-PART-GARBAGE" * 6400)
        downloader._wb_api_show = _show_with(url_b)
        fake_b = _Req(_Resp(chunks=[b"\x00\x00\x00\x18ftypmp42" + b"b" * 204800]))
        sys.modules["requests"] = types.SimpleNamespace(get=fake_b.get)
        r2 = json.loads(downloader._wb_download(
            f"https://m.weibo.cn/detail/{wid}", tmp))
        assert r2["success"] and r2["filename"] == f"UD_wb_{wid}.mp4", r2
        with open(vpath, "rb") as f:
            body = f.read()
        assert b"A-SEGMENT-GARBAGE" not in body and b"BARE-PART-GARBAGE" not in body, \
            "孤儿 .part 被续传当基底（跨 rendition 拼接损坏）"
        assert body[12:] == b"b" * 204800, "产物应为纯 B 段"
        assert os.path.exists(part_a) and os.path.exists(vpath + ".part"), \
            "不同 rendition 的孤儿 .part 不应被触碰"

        # ③ 同 URL 崩溃残留（url_b 指纹 .part，恰 102400B 对齐起点）仍走 206 续传
        with open(part_b, "wb") as f:
            f.write(b"\x00\x00\x00\x18ftypmp42" + b"b" * (102400 - 12))
        os.remove(vpath)  # 清掉②产物，验证 .part 残留单独可续传
        r206 = _Resp(status=206, headers={"Content-Range": "bytes 102400-204799/204808"},
                     chunks=[b"b" * 102408])
        fake_c = _Req(r206)
        sys.modules["requests"] = types.SimpleNamespace(get=fake_c.get)
        r3 = json.loads(downloader._wb_download(
            f"https://m.weibo.cn/detail/{wid}", tmp))
        assert r3["success"], r3
        assert os.path.getsize(vpath) == 204808, os.path.getsize(vpath)
        assert fake_c.calls[0].get("headers", {}).get("Range") == "bytes=102400-", \
            "同 URL 指纹 .part 残留仍应走 Range 续传（不回退）"
        print("main video part isolation OK")
    finally:
        downloader._wb_api_show = saved_show
        if real_requests is not None:
            sys.modules["requests"] = real_requests
        shutil.rmtree(tmp, ignore_errors=True)


def test_fetch_stream_break():
    # P2-2：_wb_fetch_bytes 读流中途断流 → 返回 None + 中文归因（异常不逃逸）。
    # 旧实现 iter_content 在 try 外，断流异常直接抛给调用方：图文帖整帖中断、
    # 直链图片分支把英文异常暴露给上层。
    class _Resp:
        def __init__(self, chunks):
            self.status_code = 200
            self.headers = {"content-length": str(sum(map(len, chunks)))}
            self._chunks = chunks
            self.closed = False

        def iter_content(self, n):
            # 吐第一块后连接断掉（模拟中途断流）
            yield self._chunks[0]
            raise ConnectionError("ConnectionResetError(10054)")

        def close(self):
            self.closed = True

    real_requests = sys.modules.get("requests")
    try:
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp([b"\xff\xd8" + b"y" * 4096]))
        out = downloader._wb_fetch_bytes("https://wx3.sinaimg.cn/large/break.jpg")
        assert out is None, "断流必须返回 None 而非异常逃逸"
        assert "中断" in downloader._wb_last_error, downloader._wb_last_error
    finally:
        if real_requests is not None:
            sys.modules["requests"] = real_requests
    print("fetch stream break OK")


def test_download_contract():
    # 行为级：桩掉 API/网络层，走真 _wb_download，断言返回契约
    tmp = tempfile.mkdtemp(prefix="wb_ut_")
    saved = {}
    try:
        saved["_wb_api_show"] = downloader._wb_api_show
        saved["_wb_fetch_bytes"] = downloader._wb_fetch_bytes
        saved["_requests_download_retry"] = downloader._requests_download_retry

        # 图文帖：验证 size 段改写生效（fetch 收到的是 large 而非 mw2000）
        got = {}

        def fake_show(wid):
            return {"text": "测试文案 <a href='#'>#话题#</a>", "pic_num": 1,
                    "pics": [{"pid": "abc", "large": {"url": "https://wx3.sinaimg.cn/mw2000/abc.jpg"}}]}

        def fake_fetch(url, referer=downloader._WB_REFERER):
            got["url"] = url
            got["referer"] = referer
            return b"\xff\xd8" + b"x" * 2048

        downloader._wb_api_show = fake_show
        downloader._wb_fetch_bytes = fake_fetch
        r = json.loads(downloader._wb_download(f"https://weibo.com/2803301701/{BID}", tmp))
        assert r["success"] and len(r["files"]) == 1, r
        assert os.path.basename(r["files"][0]) == f"UD_wb_{WID}_p0.jpg", r
        assert got["url"].endswith("/large/abc.jpg"), got  # 原图改写生效
        assert got["referer"] == "https://m.weibo.cn/"     # Referer 防盗链生效
        assert r["needs_remux"] is False and r["platform"] == "weibo", r
        assert r["title"].startswith("测试文案"), r

        # 视频帖：视频直链走流式下载，契约 needs_remux=False
        def fake_show_v(wid):
            return {"text": "视频帖", "page_info": {"type": "video",
                    "urls": {"mp4_720p_mp4": "https://f.video.weibocdn.com/v.mp4?Expires=1"}}}

        def fake_retry(url, filepath, headers, tries=3, progress_cb=None, resume=True):
            got["v_url"] = url
            got["v_referer"] = headers.get("Referer")
            with open(filepath, "wb") as f:
                f.write(b"\x00\x00\x00\x18ftypmp42" + b"x" * 204800)
            return True

        downloader._wb_api_show = fake_show_v
        downloader._requests_download_retry = fake_retry
        r2 = json.loads(downloader._wb_download(f"https://m.weibo.cn/detail/{WID}", tmp))
        assert r2["success"] and len(r2["files"]) == 1, r2
        assert os.path.basename(r2["files"][0]) == f"UD_wb_{WID}.mp4", r2
        assert got["v_url"].startswith("https://f.video.weibocdn.com/"), got
        assert got["v_referer"] == "https://m.weibo.cn/", got
        assert r2["needs_remux"] is False, r2

        # 失败路径：API 失败 → success=false error JSON（短路不透传），带真实归因
        def fake_show_fail(wid):
            downloader._wb_last_error = "微博不存在或已删除"
            return None

        downloader._wb_api_show = fake_show_fail
        r3 = json.loads(downloader._wb_download(f"https://m.weibo.cn/detail/{WID}", tmp))
        assert r3["success"] is False and "微博" in r3["error"], r3

        # 非单帖形态 → None 交上层降级链
        downloader._wb_last_error = ""
        assert downloader._wb_download("https://weibo.com", tmp) is None
        print("download contract OK (behavioral)")
    finally:
        for k, v in saved.items():
            setattr(downloader, k, v)
        shutil.rmtree(tmp, ignore_errors=True)


def test_fetch_bytes_magic():
    # 三态桩测试：jpeg 放行 / HTML 假产物拒绝（R5）/ 过小拒绝
    class _Resp:
        def __init__(self, content, status=200, headers=None):
            self.content = content
            self.status_code = status
            self.text = ""
            self.headers = headers or {}

        def iter_content(self, n):
            return iter([self.content])

        def close(self):
            pass

    real_requests = sys.modules.get("requests")
    try:
        # 512B：过下限断言，且低于旧 1024B 阈值（证明阈值已降至 256B，P3-3）
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"\xff\xd8" + b"y" * 512))
        assert downloader._wb_fetch_bytes("https://wx3.sinaimg.cn/large/a.jpg") is not None

        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"<html>Sina Visitor System</html>"))
        assert downloader._wb_fetch_bytes("https://wx3.sinaimg.cn/large/a.jpg") is None

        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"\xff\xd8tiny"))
        assert downloader._wb_fetch_bytes("https://wx3.sinaimg.cn/large/a.jpg") is None

        # 阈值边界：255B 拒 / 256B 收（P3-3）
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"\xff\xd8" + b"y" * 253))
        assert downloader._wb_fetch_bytes("https://wx3.sinaimg.cn/large/a.jpg") is None
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"\xff\xd8" + b"y" * 254))
        assert downloader._wb_fetch_bytes("https://wx3.sinaimg.cn/large/a.jpg") is not None

        # 403 → _wb_last_error 带真实状态码归因
        sys.modules["requests"] = types.SimpleNamespace(
            get=lambda *a, **k: _Resp(b"x", status=403))
        assert downloader._wb_fetch_bytes("https://wx3.sinaimg.cn/large/a.jpg") is None
        assert "403" in downloader._wb_last_error, downloader._wb_last_error
    finally:
        if real_requests is not None:
            sys.modules["requests"] = real_requests
    print("fetch_bytes magic OK")


def test_no_polling_config():
    # 风控约束 + Referer 防盗链 + 域名表（源码赋值式断言，仅限静态事实）
    src = open(os.path.join(os.path.dirname(__file__), '..', 'standalone-android',
                            'app', 'src', 'main', 'python', 'downloader.py'),
               encoding='utf-8').read()
    # Referer 常量 + 全链路使用（sinaimg/weibocdn 无 Referer 一律 403，§3.3）
    assert '_WB_REFERER = "https://m.weibo.cn/"' in src
    assert '"Referer": _WB_REFERER' in src
    assert 'referer=_WB_REFERER' in src
    # 逐张间隔（风控收紧）
    assert "_time.sleep(0.5)" in src
    # 域名表：sinaimg.cn / weibocdn.com 非 weibo.com 子串，需单独注册（R3）
    assert '"weibo": ["weibo.com", "weibo.cn", "t.cn", "sinaimg.cn", "weibocdn.com", "sina.cn"]' in src
    # 主路径只打 1 次 show：_wb_api_show 函数体内无轮询重试（R1）
    seg = src[src.find("def _wb_api_show"):src.find("def _wb_api_longtext")]
    assert "for attempt" not in seg and "while " not in seg and "range(3" not in seg, seg
    print("no-polling config OK")


if __name__ == "__main__":
    test_bid2mid()
    test_mid2bid_roundtrip()
    test_extract_id_forms()
    test_orig_url()
    test_pick_video_url()
    test_normalize()
    test_detect_routing()
    test_analyze_passthrough()
    test_analyze_tcn_release()
    test_fetch_oversize_cap()
    test_direct_video_streaming()
    test_direct_video_residual_real_layer()
    test_direct_video_keep_existing_file()
    test_main_video_part_isolation()
    test_fetch_stream_break()
    test_download_contract()
    test_fetch_bytes_magic()
    test_no_polling_config()
    print("=== 全部微博纯函数单测通过 ===")
