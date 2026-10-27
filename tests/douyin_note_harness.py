# -*- coding: utf-8 -*-
"""抖音图文/实况照片 PC 测试台：不装 APK 直接跑 dy_note 真实管线。

用法:
    python tests/douyin_note_harness.py probe <分享链接>
    python tests/douyin_note_harness.py dl    <分享链接> [输出目录]

probe 只探测形态（kind/title/图片数/实况条数），dl 真下载并按文件清单打印
落地路径、大小、魔数（验 Motion Photo 是否为 JPEG 头 + 尾挂 MP4）。
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                "standalone-android", "app", "src", "main", "python"))

import dy_note  # noqa: E402


def _magic(path):
    with open(path, "rb") as f:
        head = f.read(12)
    tail = b""
    if os.path.getsize(path) > 8:
        with open(path, "rb") as f:
            f.seek(-8, os.SEEK_END)
            tail = f.read(8)
    return head, tail


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    mode, url = sys.argv[1], sys.argv[2]
    if mode == "probe":
        info = dy_note.probe(url)
        if not info:
            print("probe: FAILED (no item)")
            return 1
        slim = {k: v for k, v in info.items() if k != "images"}
        slim["images_count"] = len(info.get("images") or [])
        slim["live_count"] = sum(1 for i in info["images"] if i.get("video_urls"))
        slim["sample_image"] = (info["images"][0]["urls"][:1] if info.get("images") else [])
        print(json.dumps(slim, ensure_ascii=False, indent=2))
        return 0
    if mode == "dl":
        out = sys.argv[3] if len(sys.argv) > 3 else tempfile.mkdtemp(prefix="dy_note_")
        os.makedirs(out, exist_ok=True)
        res = dy_note.download_note(url, out)
        if not res:
            print("download: FAILED")
            return 1
        print("files:", len(res.get("files") or []))
        for p in res.get("files") or []:
            head, tail = _magic(p)
            print("  {:<58} {:>9}B  head={} tail={}".format(
                os.path.basename(p), os.path.getsize(p), head[:4].hex(), tail.hex()))
        print(json.dumps({k: v for k, v in res.items() if k != "files"},
                         ensure_ascii=False, indent=2))
        print("outdir:", out)
        return 0
    print("unknown mode:", mode)
    return 2


if __name__ == "__main__":
    sys.exit(main())
