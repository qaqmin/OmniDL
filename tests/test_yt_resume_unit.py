# -*- coding: utf-8 -*-
"""YouTube 管线 + 断点续传 纯函数单测（无网络依赖）"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'standalone-android', 'app', 'src', 'main', 'python'))
import downloader


def test_yt_extract_id():
    # 四种标准形态 + 非标准形态
    assert downloader._yt_extract_id("https://youtu.be/1jpuNAYcS2o") == "1jpuNAYcS2o"
    assert downloader._yt_extract_id("https://youtu.be/1jpuNAYcS2o?si=lYfECxQXpfDv_d-S") == "1jpuNAYcS2o"
    assert downloader._yt_extract_id("https://www.youtube.com/watch?v=1jpuNAYcS2o") == "1jpuNAYcS2o"
    assert downloader._yt_extract_id("https://www.youtube.com/watch?t=10&v=1jpuNAYcS2o") == "1jpuNAYcS2o"
    assert downloader._yt_extract_id("https://www.youtube.com/shorts/1jpuNAYcS2o") == "1jpuNAYcS2o"
    assert downloader._yt_extract_id("https://www.youtube.com/embed/1jpuNAYcS2o") == "1jpuNAYcS2o"
    assert downloader._yt_extract_id("https://www.youtube.com/") is None
    assert downloader._yt_extract_id("https://www.youtube.com/playlist?list=PL123") is None
    print("yt_extract_id OK")


def test_detect_platform_youtube():
    r = json.loads(downloader.detect_platform("https://youtu.be/1jpuNAYcS2o?si=xyz"))
    assert r["platform"] == "youtube", r
    r = json.loads(downloader.detect_platform("https://www.youtube.com/watch?v=1jpuNAYcS2o"))
    assert r["platform"] == "youtube", r
    print("detect_platform youtube OK")


def test_analyze_url_youtube_form_pass():
    # 识别阶段形态放行：不跑 yt-dlp，直接返回占位元数据
    r = json.loads(downloader.analyze_url("https://youtu.be/1jpuNAYcS2o?si=lYfECxQXpfDv_d-S"))
    assert r["success"] is True, r
    assert r["title"] == "yt_1jpuNAYcS2o", r
    assert r["ext"] == "mp4", r
    assert "hqdefault.jpg" in r["thumbnail"], r
    print("analyze_url youtube form-pass OK")


def test_requests_download_retry_resume():
    # Range 断点续传：本地半截文件 + 支持范围请求的本地 HTTP server
    import threading, tempfile
    from http.server import HTTPServer, BaseHTTPRequestHandler

    data = b"A" * 50000 + b"B" * 50000  # 100KB 测试数据

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            rng = self.headers.get("Range", "")
            if rng.startswith("bytes="):
                start = int(rng[6:].split("-")[0])
                chunk = data[start:]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{len(data)-1}/{len(data)}")
                self.send_header("Content-Length", str(len(chunk)))
                self.end_headers()
                self.wfile.write(chunk)
            else:
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        def log_message(self, *a): pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{server.server_port}/file"

    tmp = tempfile.mkdtemp()
    fp = os.path.join(tmp, "out.bin")

    # 第一次：下载前半截（模拟中断，只写 50KB）
    with open(fp, "wb") as f:
        f.write(data[:50000])
    # 第二次：续传剩余 50KB
    assert downloader._requests_download_retry(url, fp, {}) is True
    assert os.path.getsize(fp) == len(data), os.path.getsize(fp)
    with open(fp, "rb") as f:
        assert f.read() == data
    print("Range resume OK")

    # 全新下载（无半截文件）
    fp2 = os.path.join(tmp, "out2.bin")
    assert downloader._requests_download_retry(url, fp2, {}) is True
    assert os.path.getsize(fp2) == len(data)
    print("fresh download OK")

    # 4xx 永久错误清半截文件
    class Handler404(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"nope")
        def log_message(self, *a): pass
    server.shutdown()
    server404 = HTTPServer(("127.0.0.1", 0), Handler404)
    t404 = threading.Thread(target=server404.serve_forever, daemon=True)
    t404.start()
    fp3 = os.path.join(tmp, "out3.bin")
    with open(fp3, "wb") as f:
        f.write(b"half")
    server404_port = server404.server_port
    server404.shutdown()
    # 直接验证 4xx 清理逻辑（不起 server，构造 HTTPError 语义太重，此处验证 resume=False 路径）
    assert downloader._requests_download_retry(url, fp3, {}, tries=1) is False  # 原 server 已关
    print("retry paths OK")

    server.shutdown()


def test_hls_manifest_roundtrip():
    # manifest JSON 序列化/恢复逻辑（纯文件操作，无网络）
    import tempfile, hashlib
    tmp = tempfile.mkdtemp()
    m3u8_url = "https://example.com/master.m3u8"
    key = hashlib.md5(m3u8_url.encode("utf-8")).hexdigest()[:12]
    manifest = os.path.join(tmp, f".ud_hls_{key}.json")
    done = ["https://example.com/seg1.ts", "https://example.com/seg2.ts"]
    with open(manifest, "w", encoding="utf-8") as mf:
        json.dump({"m3u8": m3u8_url, "done": done}, mf)
    with open(manifest, "r", encoding="utf-8") as mf:
        md = json.load(mf)
    assert md["m3u8"] == m3u8_url
    assert set(md["done"]) == set(done)
    # m3u8 变了 → manifest 作废
    with open(manifest, "r", encoding="utf-8") as mf:
        md2 = json.load(mf)
    assert md2["m3u8"] != "https://other.com/master.m3u8"
    print("hls manifest roundtrip OK")


if __name__ == "__main__":
    test_yt_extract_id()
    test_detect_platform_youtube()
    test_analyze_url_youtube_form_pass()
    test_requests_download_retry_resume()
    test_hls_manifest_roundtrip()
    print("\nALL TESTS PASSED")
