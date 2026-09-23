#!/usr/bin/env python3
"""
贴吧管线 PC 测试台 — 不经 Android 构建直接测 downloader.py
（参照 tests/xhs_harness.py / wb_harness.py 结构）

用法:
  python tests/tb_harness.py probe <url>      # 只走识别+解析，打印 tid/楼层数/媒体清单
  python tests/tb_harness.py download <url>   # 走完整 _tb_download，落 downloads/
  python tests/tb_harness.py regress          # 跑 tests/tb_urls.txt 回归清单
  python tests/tb_harness.py sign             # 签名自检（去 sign → 110001）

Cookies: 不需要——贴吧客户端 JSON 协议零 cookie 可用（设计 §1.3 实测）。
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DL_PATH = ROOT / "standalone-android" / "app" / "src" / "main" / "python" / "downloader.py"
URLS_FILE = Path(__file__).resolve().parent / "tb_urls.txt"
OUT_DIR = ROOT / "downloads"


def load_module():
    py_dir = str(DL_PATH.parent)
    if py_dir not in sys.path:
        sys.path.insert(0, py_dir)
    spec = importlib.util.spec_from_file_location("downloader", DL_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def short(url, n=60):
    return url if len(url) <= n else url[:n - 3] + "..."


def cmd_probe(url):
    mod = load_module()
    print(f"[probe] {short(url)}")
    norm = mod.normalize_url(url)
    print(f"  normalize: {short(norm)}")
    det = json.loads(mod.detect_platform(url))
    print(f"  detect: platform={det.get('platform')} is_image={det.get('is_image')}")
    ana = json.loads(mod.analyze_url(url))
    print(f"  analyze: success={ana.get('success')} title={ana.get('title') or ana.get('error')}")
    tid = mod._tb_extract_id(url)
    if not tid:
        print("  （非单贴形态，probe 结束）")
        return
    posts = mod._tb_collect_posts(url, tid)
    if posts is None:
        print(f"  collect failed: {mod._tb_last_error}")
        return
    jobs_img = jobs_vid = 0
    for _, item, kind in mod._tb_iter_content_images(posts):
        if kind == "image" and mod._tb_pick_image_url(item)[0]:
            jobs_img += 1
        elif kind == "video" and mod._tb_pick_video_url(item):
            jobs_vid += 1
    print(f"  posts: {len(posts)} | media: img={jobs_img} video={jobs_vid}")


def cmd_download(url):
    mod = load_module()
    OUT_DIR.mkdir(exist_ok=True)
    print(f"[download] {short(url)}")
    r = json.loads(mod._tb_download(url, str(OUT_DIR)))
    if not r or not r.get("success"):
        print(f"  ✗ failed: {(r or {}).get('error') or mod._tb_last_error or 'None (非单贴形态)'}")
        return
    small = [f for f in r["files"] if Path(f).stat().st_size < 8192]
    for f in r["files"]:
        print(f"  ✓ {Path(f).name} ({Path(f).stat().st_size}B)")
    print(f"  filename={r['filename']} size_mb={r['size_mb']}")
    print(f"  占位图检查: {'✗ 发现 <8KB 文件!' if small else '✓ 无（尺寸门生效）'}")


def cmd_regress():
    if not URLS_FILE.exists():
        print(f"回归清单不存在: {URLS_FILE}")
        return
    urls = [l.strip() for l in URLS_FILE.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.strip().startswith("#")]
    print(f"回归清单 {len(urls)} 条")
    for u in urls:
        try:
            print(f"\n--- {short(u)} ---")
            cmd_download(u)
        except Exception as e:
            print(f"  ✗ exception: {type(e).__name__}: {str(e)[:120]}")


def cmd_sign():
    mod = load_module()
    j_ok = mod._tb_api("/c/f/pb/page", {"kz": "11038970108", "pn": "1", "rn": "5",
                                        "lz": "0", "with_floor": "1", "floor_rn": "0", "r": "1"})
    print(f"  with sign: error_code={j_ok.get('error_code') if j_ok else 'None'}")
    j_no = mod._tb_api("/c/f/pb/page", {"kz": "11038970108"}, allow_retry=False) \
        if False else None
    # 手动去 sign 打一次（自检 110001）
    import requests, time
    p = mod._tb_common_params({"kz": "11038970108", "pn": "1", "rn": "5"})
    p.pop("sign")
    r = requests.post("https://c.tieba.baidu.com/c/f/pb/page", data=p,
                      headers={"User-Agent": mod._TB_UA}, timeout=20)
    print(f"  no sign  : error_code={r.json().get('error_code')} (expect 110001)")


def main():
    args = sys.argv[1:]
    if len(args) >= 2 and args[0] in ("probe", "download"):
        (cmd_probe if args[0] == "probe" else cmd_download)(args[1])
    elif len(args) == 1 and args[0] == "regress":
        cmd_regress()
    elif len(args) == 1 and args[0] == "sign":
        cmd_sign()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
