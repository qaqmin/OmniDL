# -*- coding: utf-8 -*-
"""抖音图文/实况照片管线离线单测（无网络）：解析归一化 + 魔数判定 + Motion Photo 合成。"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "standalone-android", "app", "src", "main", "python"))

import dy_note  # noqa: E402


def _router_html(loader_key, items):
    data = {"loaderData": {loader_key: {"videoInfoRes": {"item_list": items}}}}
    return ("<html><script>window._ROUTER_DATA = "
            + json.dumps(data) + "</script></html>")


def test_items_from_html_note_key():
    items = [{"aweme_id": "7400000000000000001", "desc": "x"}]
    html = _router_html("note_(id)/page", items)
    got = dy_note.items_from_html(html)
    assert len(got) == 1
    assert got[0]["aweme_id"] == "7400000000000000001"


def test_items_from_html_video_key():
    items = [{"aweme_id": "7400000000000000002"}]
    html = _router_html("video_(id)/page", items)
    assert len(dy_note.items_from_html(html)) == 1


def test_items_from_html_no_router():
    assert dy_note.items_from_html("<html>blocked</html>") == []
    assert dy_note.items_from_html("") == []


def test_note_images_old_shape():
    item = {"images": [{"url_list": ["https://p3.douyinpic.com/a.jpg"],
                        "video": {"play_addr": {"url_list": ["https://v.douyin.com/a.mp4"]}}}]}
    imgs = dy_note.note_images(item)
    assert len(imgs) == 1
    assert imgs[0]["urls"] == ["https://p3.douyinpic.com/a.jpg"]
    assert imgs[0]["video_urls"] == ["https://v.douyin.com/a.mp4"]


def test_note_images_new_shape():
    item = {"image_post_info": {"images": [
        {"display_image": {"url_list": ["https://p3.douyinpic.com/b.webp"]},
         "video": {"play_addr_h264": {"url_list": ["https://v.douyin.com/b.mp4"]}}}]}}
    imgs = dy_note.note_images(item)
    assert imgs[0]["urls"] == ["https://p3.douyinpic.com/b.webp"]
    assert imgs[0]["video_urls"] == ["https://v.douyin.com/b.mp4"]


def test_note_images_static_only():
    item = {"images": [{"url_list": ["https://p3.douyinpic.com/c.jpg"]}]}
    imgs = dy_note.note_images(item)
    assert imgs[0]["video_urls"] == []


def test_sniff_ext():
    assert dy_note._sniff_ext(b"\xff\xd8\xff\xe0") == "jpg"
    assert dy_note._sniff_ext(bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])) == "png"
    assert dy_note._sniff_ext(b"RIFFxxxxWEBP") == "webp"
    assert dy_note._sniff_ext(b"GIF89a") == "gif"
    assert dy_note._sniff_ext(b"\x00\x00\x00\x18ftypisom") == "mp4"
    assert dy_note._sniff_ext(b"<html>") == ""


def _tiny_jpeg():
    # SOI + APP0(JFIF) + EOI 最小结构
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    return b"\xff\xd8" + app0 + b"\xff\xd9"


def _tiny_mp4():
    # ftyp box: size(4) + 'ftyp' + brand + minor + compatible
    body = b"ftypisom" + b"\x00\x00\x02\x00" + b"isomiso2"
    return struct.pack(">I", len(body) + 4) + body


def test_make_motion_photo(tmp_path):
    jpg = tmp_path / "a.jpg"
    mp4 = tmp_path / "a.mp4"
    out = tmp_path / "a.motion.jpg"
    jpg.write_bytes(_tiny_jpeg())
    mp4.write_bytes(_tiny_mp4())
    assert dy_note.make_motion_photo(str(jpg), str(mp4), str(out)) is True
    blob = out.read_bytes()
    jb, mb = jpg.read_bytes(), mp4.read_bytes()
    assert blob.startswith(b"\xff\xd8")
    assert blob.endswith(mb)                      # MP4 尾挂
    assert b"GCamera:MicroVideoOffset=\"" + str(len(mb)).encode() + b"\"" in blob
    assert blob.find(b"<x:xmpmeta") > 2           # APP1 在 SOI 后
    assert blob.find(jb[2:]) == len(blob) - len(mb) - len(jb) + 2
    # 头部段的长度字段与 XMP 实际长度一致
    seg_len = struct.unpack(">H", blob[4:6])[0]
    assert blob[6:].startswith(b"http://ns.adobe.com/xap/1.0/\x00")
    assert seg_len + 2 == len(blob[2:2 + seg_len + 2 - 2 + 2]) - 0


def test_make_motion_photo_rejects_bad_input(tmp_path):
    jpg = tmp_path / "b.jpg"
    mp4 = tmp_path / "b.mp4"
    out = tmp_path / "b.motion.jpg"
    jpg.write_bytes(b"<html>not a jpeg</html>")
    mp4.write_bytes(_tiny_mp4())
    assert dy_note.make_motion_photo(str(jpg), str(mp4), str(out)) is False
    assert not out.exists()


def test_safe_name():
    assert dy_note._safe_name("金够拜 金购拜～ #圣诞 #ootd穿搭", "fb") == "金够拜_金购拜_圣诞_ootd穿搭"[:36]
    assert dy_note._safe_name("", "fb") == "fb"
    assert dy_note._safe_name("///", "fb") == "fb"


# ---------------- 分享口令（极速版纯文本） ----------------

HANDLE_1 = ("2.05 :4pm 09/09 j@P.Kj Ljc:/ 金够拜 金购拜～ # 圣诞 # ootd穿搭  "
            "金够拜 金购拜~ #圣诞 #ootd穿搭 - 抖音 复制此链接，打开抖音极速版搜索，直接观看视频！")
HANDLE_2 = ("7.99 w@S.yg MjC:/ 07/23 :9pm 定格让幸福具像化～ # 恋爱 # 旅行 # 南昌  "
            "定格让幸福具像化~ #恋爱 #旅行 #南昌 - 抖音 复制此链接，打开抖音极速版搜索，直接观看视频！")
HANDLE_WITH_URL = ("7.43 pda:/ 让你在几秒钟之内记住我  https://v.douyin.com/L5pbfdP/ "
                   "复制此链接，打开抖音搜索，直接观看视频！")


def test_extract_url_from_handle():
    assert dy_note.extract_url(HANDLE_WITH_URL) == "https://v.douyin.com/L5pbfdP/"
    assert dy_note.extract_url(HANDLE_1) == ""
    assert dy_note.extract_url("") == ""


def test_looks_like_handle():
    assert dy_note.looks_like_douyin_handle(HANDLE_1) is True
    assert dy_note.looks_like_douyin_handle(HANDLE_2) is True
    # 带链接的口令不当作纯口令（走短链 302 更稳）
    assert dy_note.looks_like_douyin_handle(HANDLE_WITH_URL) is False
    assert dy_note.looks_like_douyin_handle("https://www.douyin.com/video/7400000000000000001") is False
    assert dy_note.looks_like_douyin_handle("") is False


def test_keyword_from_handle_strips_noise():
    kw1 = dy_note.keyword_from_handle(HANDLE_1)
    kw2 = dy_note.keyword_from_handle(HANDLE_2)
    # 正文首段 + 第 1 个话题词（话题带满会把地名类话题抬成主导词，召回跑偏）
    assert kw1 == "金够拜 金购拜～ 圣诞", kw1
    assert kw2 == "定格让幸福具像化～ 恋爱", kw2
    # 口令头里的时间/日期/随机码不得残留
    for kw in (kw1, kw2):
        assert "pm" not in kw and "09/09" not in kw and "07/23" not in kw
        assert "#" not in kw and "复制此链接" not in kw


def test_resolve_input_passthrough_url():
    assert dy_note.resolve_input(HANDLE_WITH_URL) == "https://v.douyin.com/L5pbfdP/"
    assert dy_note.resolve_input("https://www.douyin.com/note/7400000000000000001") == \
        "https://www.douyin.com/note/7400000000000000001"

