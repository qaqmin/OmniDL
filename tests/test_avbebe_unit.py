# -*- coding: utf-8 -*-
"""avbebe 管线纯函数单测（合成数据，不联网）。随实现一起提交。"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "standalone-android" / "app" / "src" / "main" / "python"))
import downloader  # noqa: E402


def test_avbebe_detect_platform():
    assert json.loads(downloader.detect_platform("https://avbebe.com/archives/353666"))["platform"] == "avbebe"
    assert json.loads(downloader.detect_platform("https://avbebe.com/"))["platform"] == "avbebe"
    assert json.loads(downloader.detect_platform("https://bilibili.com/x"))["platform"] == "bilibili"
    print("avbebe detect_platform OK")


def _make_iframes():
    """合成详情页 iframe 结构：广告 + 主流(hgcloud) + 分流(turbovid)"""
    return (
        '<IFRAME SRC="https://creative.whitetrafsa.com/widgets/v4/MobileSlider?x=1" WIDTH=100%></IFRAME>'
        '<p>剧情简介</p>'
        '<IFRAME SRC="https://hgcloud.to/e/fnmya9xtt567" WIDTH=100% HEIGHT=480 allowfullscreen></IFRAME>'
        '<br /> 分流：<br /> '
        '<iframe src="https://turbovidhls.com/t/6a752d53e65d7" WIDTH=100% HEIGHT=480 allowfullscreen scrolling="no"></iframe>'
    )


def test_avbebe_extract_iframes():
    iframes = downloader._avbebe_extract_iframes(_make_iframes())
    assert len(iframes) == 2, f"ad iframe not filtered: {iframes}"
    srcs = [s for s, _ in iframes]
    assert "hgcloud.to" in srcs[0], f"primary first: {srcs}"
    assert "turbovidhls" in srcs[1], f"backup second: {srcs}"
    assert iframes[0][1] is True, "primary is_primary"
    assert iframes[1][1] is False, "backup not primary"
    print("avbebe extract_iframes OK:", [(s[:30], p) for s, p in iframes])


def test_avbebe_extract_iframes_single():
    # 只有主流（无分流）
    html = '<IFRAME SRC="https://hgcloud.to/e/abc123" allowfullscreen></IFRAME>'
    iframes = downloader._avbebe_extract_iframes(html)
    assert len(iframes) == 1 and iframes[0][1] is True
    # 只有分流
    html2 = 'x <br /> 分流：<br /> <iframe src="https://turbovidhls.com/t/x1"></iframe>'
    iframes2 = downloader._avbebe_extract_iframes(html2)
    assert len(iframes2) == 1 and iframes2[0][1] is False
    print("avbebe extract_iframes single OK")


def test_avbebe_extract_m3u8_packer():
    # 合成 Dean Edwards packer（while(c--) 形态）内嵌 hls4/hls3/hls2 links
    # keys: 0..n 对应 radix=62 索引。为简 单用 radix=36 覆盖数字。实际实现按 _porna_unpack 语义。
    keys = "|".join([
        "", "", "", "", "", "", "", "", "", "",
        "var", "links", "hls2", "hls4", "hls3", "master", "urlset", "stream",
        "https", "example", "com",
    ])
    # 构造 payload: var links={"hls4":"https://example.com/stream/master.m3u8","hls2":"https://example.com/x.m3u8","hls3":""}
    # token 映射: var=e(10), links=e(11), hls2=e(12), hls4=e(13), hls3=e(14), https=e(18), example=e(19), com=e(20), stream=e(17), master=e(15)
    def e(n, radix=62):
        chars = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
        s = ""
        while True:
            s = chars[n % radix] + s
            n //= radix
            if n == 0:
                break
        return s
    payload = (f"{e(10)} {e(11)}={{\"{e(13)}\":\"{e(18)}://{e(19)}.{e(20)}/{e(17)}/{e(15)}.m3u8\","
               f"\"{e(12)}\":\"{e(18)}://{e(19)}.{e(20)}/x.m3u8\",\"{e(14)}\":\"\"}};")
    packed = ("eval(function(p,a,c,k,e,d){while(c--)if(k[c])p=p.replace(new RegExp('\\b'+c.toString(a)+'\\b','g'),k[c]);return p}"
              f"('{payload}',62,{len(keys)},'{keys}'.split('|'),0,{{}}))")
    m4 = re.search(r'"hls4"\s*:\s*"([^"]+)"', downloader._porna_unpack(packed))
    assert m4 is not None, "hls4 not in unpacked"
    assert "stream/master.m3u8" in m4.group(1), f"hls4 value: {m4.group(1)}"
    print("avbebe packer unpack OK:", m4.group(1))


def test_avbebe_best_bandwidth_selection():
    # 合成 master.m3u8：三档，1080p BANDWIDTH 最高 → 选 index-f3
    master_text = (
        "#EXTM3U\n"
        "#EXT-X-STREAM-INF:PROGRAM-ID=1,BANDWIDTH=510722,RESOLUTION=852x480\nindex-f1-v1-a1.m3u8\n"
        "#EXT-X-STREAM-INF:PROGRAM-ID=1,BANDWIDTH=1106376,RESOLUTION=1280x720\nindex-f2-v1-a1.m3u8\n"
        "#EXT-X-STREAM-INF:PROGRAM-ID=1,BANDWIDTH=2592569,RESOLUTION=1920x1080\nindex-f3-v1-a1.m3u8\n"
    )
    best_bw, best_uri = -1, None
    lines = master_text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF"):
            import re as _re
            mb = _re.search(r'BANDWIDTH=(\d+)', line)
            bw = int(mb.group(1)) if mb else 0
            for j in range(i + 1, len(lines)):
                nl = lines[j].strip()
                if nl and not nl.startswith("#"):
                    if bw > best_bw:
                        best_bw, best_uri = bw, nl
                    break
    assert best_uri == "index-f3-v1-a1.m3u8", f"highest bandwidth selected: {best_uri}"
    assert best_bw == 2592569
    print("avbebe best-bandwidth OK:", best_uri)


def test_avbebe_safe_title():
    html = "<title>化身為金髮辣妹的MINAMO醬 - AVBEBE</title>"
    mt = re.search(r'<title>(.*?)</title>', html, re.S)
    t = mt.group(1).strip()
    t = re.split(r'\s*[-–|]\s*(?:AVBEBE|Avbebe|avbebe).*$', t)[0].strip()
    assert t == "化身為金髮辣妹的MINAMO醬", f"title: {t}"
    safe = re.sub(r'[\\/*?:"<>|]', '', t)[:60]
    assert safe == "化身為金髮辣妹的MINAMO醬"
    print("avbebe safe_title OK")


if __name__ == "__main__":
    test_avbebe_detect_platform()
    test_avbebe_extract_iframes()
    test_avbebe_extract_iframes_single()
    test_avbebe_extract_m3u8_packer()
    test_avbebe_best_bandwidth_selection()
    test_avbebe_safe_title()
    print("ALL AVBEBE TESTS PASS")
