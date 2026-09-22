#!/usr/bin/env python3
"""
微博管线 PC 测试台 — 不经 Android 构建直接测 downloader.py

把「改代码 → push → CI 构建 → 装APK → 手测」的分钟级循环
变成「改代码 → 回车」的秒级循环（参照 tests/xhs_harness.py）。

用法:
  python tests/wb_harness.py probe <url>      # 只走识别+解析，打印 wid/图片数/视频直链
  python tests/wb_harness.py download <url>   # 走完整 _wb_download，落 downloads/
  python tests/wb_harness.py regress          # 跑 tests/wb_urls.txt 回归清单
  python tests/wb_harness.py bid <bid>        # bid↔mid 互转（离线，验证设计 §3.4）

Cookies（可选）:
  浏览器登录 weibo.com → F12 → Network → 任意请求 → 复制 Cookie 请求头
  原始串粘贴到 tests/cookies_wb.txt（格式: "SUB=xxx; SUBP=yyy; ..."）
  无 cookie 也能跑：主路径 m.weibo.cn/statuses/show 零 cookie 可用（设计 §6.1），
  cookie 仅作 432 风控加固。
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DL_PATH = ROOT / "standalone-android" / "app" / "src" / "main" / "python" / "downloader.py"
URLS_FILE = Path(__file__).resolve().parent / "wb_urls.txt"
COOKIE_FILE = Path(__file__).resolve().parent / "cookies_wb.txt"
OUT_DIR = ROOT / "downloads"


def load_module():
    """直接加载 Android 端 downloader.py，保证测的就是仓库里的代码"""
    py_dir = str(DL_PATH.parent)
    if py_dir not in sys.path:
        sys.path.insert(0, py_dir)  # 让 downloader 能 import 同目录的 parse_state
    spec = importlib.util.spec_from_file_location("downloader", DL_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    inject_cookies(mod)
    return mod


def inject_cookies(mod):
    """cookies_wb.txt 存在则注入（登录态加固）；不存在则空跑访客模式
    （主路径本就不需要 cookie，这点与小红书 harness 不同，设计 §8.1）"""
    if not COOKIE_FILE.exists():
        print("[cookies] 匿名模式 — 主路径零 cookie 可用，无需注入")
        return
    raw = "\n".join(l for l in COOKIE_FILE.read_text(encoding="utf-8").splitlines()
                    if l.strip() and not l.strip().startswith("#")).strip()
    if raw:
        mod._get_cookies = lambda domain: raw
        print(f"[cookies] 已注入 ({len(raw)} chars)")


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
    print(f"  analyze: success={ana.get('success')} title={ana.get('title')}")
    wid = mod._wb_extract_id(url)
    print(f"  wid: {wid}")
    if not wid:
        print("  （非单帖形态或直链，probe 结束）")
        return
    mblog = mod._wb_api_show(wid)
    if not mblog:
        print(f"  api_show failed: {mod._wb_last_error}")
        return
    text = (mblog.get("text") or "").replace("\n", " ")[:60]
    print(f"  text: {text}")
    print(f"  pic_num: {mblog.get('pic_num')} (pics: {len(mblog.get('pics') or [])})")
    vurl = mod._wb_pick_video_url(mblog.get("page_info"))
    print(f"  video_url: {short(vurl, 90) if vurl else None}")
    for i, pic in enumerate((mblog.get("pics") or [])[:3]):
        print(f"  pic[{i}] orig: {short(mod._wb_orig_url(pic), 90)}")


def cmd_download(url):
    mod = load_module()
    OUT_DIR.mkdir(exist_ok=True)
    print(f"[download] {short(url)}")
    r = json.loads(mod._wb_download(url, str(OUT_DIR)))
    if not r or not r.get("success"):
        print(f"  ✗ failed: {(r or {}).get('error') or mod._wb_last_error or 'None (非单帖形态)'}")
        return
    for f in r["files"]:
        print(f"  ✓ {f} ({Path(f).stat().st_size}B)")
    print(f"  filename={r['filename']} size_mb={r['size_mb']} title={r.get('title')}")


def cmd_regress():
    if not URLS_FILE.exists():
        print(f"回归清单不存在: {URLS_FILE}")
        return
    urls = [l.strip() for l in URLS_FILE.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.strip().startswith("#")]
    print(f"回归清单 {len(urls)} 条")
    ok = 0
    for u in urls:
        try:
            print(f"\n--- {short(u)} ---")
            cmd_probe(u)
            cmd_download(u)
            ok += 1
        except Exception as e:
            print(f"  ✗ exception: {type(e).__name__}: {str(e)[:120]}")
    print(f"\n[regress] {ok}/{len(urls)} processed (含预期失败样例，逐条核对输出)")


def cmd_bid(bid):
    mod = load_module()
    mid = mod._wb_bid2mid(bid)
    back = mod._wb_mid2bid(mid)
    print(f"  bid: {bid}")
    print(f"  mid: {mid}")
    print(f"  roundtrip: {back} {'✓' if back == bid else '✗ MISMATCH'}")


def main():
    args = sys.argv[1:]
    if len(args) >= 2:
        cmd = args[0]
        if cmd == "probe":
            cmd_probe(args[1])
        elif cmd == "download":
            cmd_download(args[1])
        elif cmd == "bid":
            cmd_bid(args[1])
        else:
            print(__doc__)
    elif len(args) == 1 and args[0] == "regress":
        cmd_regress()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
