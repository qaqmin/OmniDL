# -*- coding: utf-8 -*-
"""91porna 管线纯函数单测（合成数据，不联网）。随实现一起提交。"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "standalone-android" / "app" / "src" / "main" / "python"))
import downloader  # noqa: E402


# 合成 packer（Dean Edwards packer 输出形态）
def _make_packer(payload_js, radix=62, count=5, keys="|||||var|if|detail_play|u|t"):
    """合成一个最小 packer 结构片段（仅测解包逻辑，不含真实 eval 壳）"""
    # 真实结构: ...}('PAYLOAD',radix,count,'KEYS'.split('|'),0,{}))
    return "}('" + payload_js + "'," + str(radix) + "," + str(count) + ",'" + keys + ".split('|'),0,{}))"


def test_porna_detect_platform():
    assert json.loads(downloader.detect_platform("https://91porna.com/comic/index/detail?video_key=123"))["platform"] == "porna"
    assert json.loads(downloader.detect_platform("https://91porna.com/"))["platform"] == "porna"
    assert json.loads(downloader.detect_platform("https://bilibili.com/x"))["platform"] == "bilibili"
    print("porna detect_platform OK")


def test_porna_unpack():
    # keys: 0..4 空, 5=var, 6=if, 7=detail_play, 8=u, 9=t
    keys = "|||||var|if|detail_play|u|t"
    # radix=62: e(5)='5', e(6)='6', e(7)='7', e(8)='8', e(9)='9'
    payload = "5 7 = 8;"  # var detail_play = u;
    packed = _make_packer(payload, radix=62, count=10, keys=keys)
    out = downloader._porna_unpack(packed)
    assert out is not None, "unpack failed"
    assert "detail_play" in out, f"detail_play not in: {out}"
    assert "var" in out, f"var not in: {out}"
    print("porna_unpack OK:", out)


def test_porna_unpack_radix62_multichar():
    # radix=62 时大索引生成多字符 token：e(36)='a'... e(61)='Z'
    # keys 长度 64：0..62 空, 63='detail_play'
    keys = "|" * 63 + "detail_play"
    # e(63) = e(1)+e(1) = '11'
    payload = "11;"  # detail_play;
    packed = _make_packer(payload, radix=62, count=64, keys=keys)
    out = downloader._porna_unpack(packed)
    assert out is not None
    assert "detail_play" in out, f"multi-char token failed: {out}"
    print("porna_unpack radix62 multichar OK:", out)


def test_porna_unpack_not_packer():
    assert downloader._porna_unpack("plain js, no packer") is None
    assert downloader._porna_unpack("") is None
    print("porna_unpack non-packer OK")


def test_porna_extract_m3u8():
    # 第二层 detail_play 响应形态：_dx_hevc_url + packer（合成 m3u8 直链）
    keys = "|||||var|if|https://x.example/v.m3u8?auth=1|url"
    payload = "5 7 = 8;"
    play_html = '_dx_hevc_url="";' + _make_packer(payload, radix=62, count=10, keys=keys)
    m3u8 = downloader._porna_extract_m3u8(play_html)
    assert m3u8 == "https://x.example/v.m3u8?auth=1", f"got: {m3u8}"
    print("porna_extract_m3u8 OK:", m3u8)


def test_porna_parse_m3u8():
    text = (
        "#EXTM3U\n#EXT-X-VERSION:3\n"
        '#EXT-X-KEY:METHOD=AES-128,URI="https://k.example/crypt.key?auth=1",IV=0xd16c3e4d8aef7b1e2742cc2525d76659\n'
        "#EXTINF:5.000,\nhttps://s.example/seg0.ts?auth=1\n"
        "#EXTINF:5.067,\n/relative/seg1.ts?auth=1\n"
    )
    segs, key_url, iv = downloader._porna_parse_m3u8(text, "https://v.example/list.m3u8")
    assert len(segs) == 2, f"segs: {segs}"
    assert segs[0] == "https://s.example/seg0.ts?auth=1"
    assert segs[1] == "https://v.example/relative/seg1.ts?auth=1"  # urljoin 相对路径
    assert key_url == "https://k.example/crypt.key?auth=1"
    assert iv == "d16c3e4d8aef7b1e2742cc2525d76659"
    print("porna_parse_m3u8 OK")


def test_porna_aes_decrypt():
    # pycryptodome 加密→解密回环
    try:
        from Crypto.Cipher import AES
    except ImportError:
        print("pycryptodome missing, skip")
        return
    key = b"0123456789abcdef"
    iv = b"fedcba9876543210"
    plain = b"A" * 100
    pad = 16 - (len(plain) % 16)
    padded = plain + bytes([pad]) * pad
    enc = AES.new(key, AES.MODE_CBC, iv).encrypt(padded)
    dec = downloader._porna_aes_decrypt(enc, key, iv)
    assert dec == plain, f"roundtrip failed: {dec[:20]}"
    print("porna_aes_decrypt roundtrip OK")


def test_porna_extract_u_param():
    # 第一层 packer 解包后 u 为 hex 长串（合成）
    u_hex = "ab" * 64  # 128 hex chars
    keys = "|||||var|if|detail_play|" + u_hex + "|t"
    payload = "5 7 = 8;"
    packed = _make_packer(payload, radix=62, count=12, keys=keys)
    out = downloader._porna_unpack(packed)
    assert out and u_hex in out, "u hex not in unpacked"
    print("porna_extract_u_param OK")


if __name__ == "__main__":
    test_porna_detect_platform()
    test_porna_unpack()
    test_porna_unpack_radix62_multichar()
    test_porna_unpack_not_packer()
    test_porna_extract_m3u8()
    test_porna_parse_m3u8()
    test_porna_aes_decrypt()
    test_porna_extract_u_param()
    print("=== 91porna 全部纯函数单测通过 ===")
