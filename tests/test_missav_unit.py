# -*- coding: utf-8 -*-
"""missav 管线纯函数单测（合成数据，不联网）。随实现一起提交。"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "standalone-android" / "app" / "src" / "main" / "python"))
import downloader  # noqa: E402

# 合成 packer（missav 简单版 packer 形态，radix=16）
_SYNTH_PACKER = ("}('f=\\'8://7.6/5-4-3-2-1/e.0\\';',16,16,"
                 "'m3u8|2af5e42cb069|9dfc|4c47|a663|05a27dc7|com|surrit|https|video|"
                 "1080p|source1280|720p|source842|playlist|source'.split('|'),0,{}))")


def test_missav_detect_platform():
    assert json.loads(downloader.detect_platform("https://missav.ws/cn/fc2-ppv-4817186"))["platform"] == "missav"
    assert json.loads(downloader.detect_platform("https://missav.ai/x"))["platform"] == "missav"
    assert json.loads(downloader.detect_platform("https://91porna.com/comic/index/detail?video_key=1"))["platform"] == "porna"
    print("missav detect_platform OK")


def test_missav_unpack():
    out = downloader._missav_unpack(_SYNTH_PACKER)
    assert out is not None, "unpack failed"
    assert "https://surrit.com/05a27dc7-a663-4c47-9dfc-2af5e42cb069/playlist.m3u8" in out, f"got: {out}"
    print("missav_unpack OK:", out[:80])


def test_missav_unpack_not_packer():
    assert downloader._missav_unpack("plain js") is None
    assert downloader._missav_unpack("") is None
    print("missav_unpack non-packer OK")


def test_missav_extract_m3u8_prefers_1080p():
    # 合成详情页：1080p/720p/playlist 三条 m3u8（radix=16 索引直接映射）
    inner = ("d=\\\\'8://6/5-4-3-2-1/e.0\\\\';f=\\\\'8://6/5-4-3-2-1/9/2.0\\\\';b=\\\\'8://6/5-4-3-2-1/g/2.0\\\\';")
    keys = "m3u8|uuid|1080p|4c47|a663|05a27dc7|com|surrit|https|video|10|source1280|720p|source842|playlist|source"
    packed = "}('" + inner + "',16,16,'" + keys + ".split('|'),0,{}))"
    m3u8 = downloader._missav_extract_m3u8("eval(function(p,a,c,k,e,d){});" + packed)
    assert m3u8 and "1080p" in m3u8, f"prefer 1080p failed: {m3u8}"
    print("missav_extract_m3u8 1080p prefer OK:", m3u8)


def test_missav_parse_m3u8():
    text = (
        "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-PLAYLIST-TYPE:VOD\n"
        "#EXTINF:4.000000,\nvideo0.jpeg\n"
        "#EXTINF:4.000000,\n/rel/video1.jpeg\n"
    )
    segs = downloader._missav_parse_m3u8(text, "https://s.example/1080p/list.m3u8")
    assert segs[0] == "https://s.example/1080p/video0.jpeg"
    assert segs[1] == "https://s.example/rel/video1.jpeg"
    print("missav_parse_m3u8 OK (伪 .jpeg 分片 urljoin)")


if __name__ == "__main__":
    test_missav_detect_platform()
    test_missav_unpack()
    test_missav_unpack_not_packer()
    test_missav_extract_m3u8_prefers_1080p()
    test_missav_parse_m3u8()
    print("=== missav 全部纯函数单测通过 ===")
