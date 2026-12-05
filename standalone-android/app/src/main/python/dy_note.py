# OmniDL - Local Android Media Downloader
# Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
# Licensed under GNU AGPL v3.0
__author__ = "qaqmin"
__repo__ = "https://github.com/qaqmin/OmniDL"

# -*- coding: utf-8 -*-
"""抖音图文 / 实况照片专管线（独立模块，供 downloader.download_image 调用）。

抖音作品两类：视频（video.play_addr）与图文（aweme_type 68 / images[]）。
分享页同构：iesdouyin.com/share/{note|video}/{aweme_id}/，_ROUTER_DATA 内 loaderData
的 key 是字面量 "note_(id)/page" / "video_(id)/page"（占位符，不含真 id）。item 两种：
  A 老形态 item.images[]
  B 新形态 item.image_post_info.images[]
带 video 轨的图 = 实况照片。本模块按原图档直下图片 + 实况轨 mp4，并合成 Motion Photo
（JPEG + APP1 XMP MicroVideo + 尾挂 MP4，Google 规范）；分离的 _live.mp4 同时保留，
厂商相册不认动态照片时动态内容也不会丢。
"""
import json
import os
import re
import struct

UA_PAGE = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36")
UA_PLAY = "com.ss.android.ugc.aweme/110101"
REFERER = "https://www.douyin.com/"

# ---- 分享口令解析 ----
# 极速版分享口令没有短链也没有作品 ID：形如
#   "2.05 :4pm 09/09 j@P.Kj Ljc:/ 文案 #话题 ... 复制此链接，打开抖音极速版搜索"
# 服务端无免签名解析接口 → 抽出文案关键词交 App 内 WebView 搜索（带登录态）拿 aweme_id。
_URL_RE = re.compile(r"https?://[^\s\u3000]+")
_HANDLE_HEAD_RE = re.compile(r"^\s*[0-9]+(?:\.[0-9]+)?\s+.*?[:\uff1a]/\s*")
_HANDLE_TAIL_RE = re.compile(r"(?:\u590d\u5236\u6b64\u94fe\u63a5|\u6253\u5f00\u6296\u97f3|\u76f4\u63a5\u89c2\u770b|\u957f\u6309\u590d\u5236).*$")
_HANDLE_CACHE = {}
_IDS_CACHE = {}


def extract_url(text):
    """从任意分享文本里抽第一个 http(s) 链接（口令/文案混排也能提）"""
    m = _URL_RE.search(text or "")
    if not m:
        return ""
    return m.group(0).rstrip("\uff0c\u3002\uff01\uff1f,.;)")


def looks_like_douyin_handle(text):
    """判断是否「无链接的抖音口令文本」"""
    t = (text or "").strip()
    if not t or extract_url(t):
        return False
    return ("\u6296\u97f3" in t) or ("\u590d\u5236\u6b64\u94fe\u63a5" in t) or ("#" in t) or ("\uff03" in t)


def keyword_from_handle(text):
    """口令文本 → 搜索关键词（正文首段 + 前两个话题词，去口令头/日期/重复段）"""
    raw = text or ""
    tags = []
    for m in re.finditer(r"[#\uff03]\s*([^#\uff03\s]{1,14})", raw):
        t = m.group(1).strip()
        if t and t not in tags:
            tags.append(t)
    t = _URL_RE.sub(" ", raw)
    t = _HANDLE_TAIL_RE.sub(" ", t)
    t = _HANDLE_HEAD_RE.sub(" ", t)
    # 前导日期/时钟残留（"07/23 :9pm"、"09/09 2.05"）：从第一个汉字处切
    m = re.search(r"[\u4e00-\u9fff]", t)
    if m:
        t = t[m.start():]
    t = re.sub(r"^(?:复制|打开)\s*", " ", t)
    t = re.sub(r"[\u590d\u5236\u6253\u5f00]\u6296\u97f3[\uff0c,]?", " ", t)
    t = re.sub(r"[#\uff03]+", " ", t)
    t = re.sub(r"\s*[-\u2014\u2013|]\s*\u6296\u97f3\s*$", " ", t)
    t = re.sub(r"[\-\u2014\u2013|]+", " ", t)
    # 抖音分享格式：正文段 + 双空格 + 重复正文 → 只取第一段
    parts = re.split(r"\s{2,}", t.strip())
    base = parts[0] if parts else t
    # 话题词只带 1 个：带满 3 个会把地名类话题(南昌)抬成主导词，召回跑偏(实测候选从 9 条掉到 4 条且全是旅游视频)
    kw = (base.strip() + " " + " ".join(tags[:1])).strip()
    kw = re.sub(r"\s+", " ", kw)
    return kw[:60]


def search_ids(keyword, limit=30):
    """调 Kotlin DouyinSearchResolver 搜索，返回候选 aweme_id 列表（逗号串解析）"""
    if not keyword:
        return []
    try:
        from com.min0777.universaldownloader import DouyinSearchResolver
        raw = DouyinSearchResolver.search(keyword)
        DouyinSearchResolver.cleanup()
    except Exception as e:
        log("search resolver unavailable: " + type(e).__name__ + ": " + str(e)[:100])
        return []
    ids = [x for x in str(raw or "").split(",") if x.strip().isdigit()]
    log("search candidates: " + str(ids[:limit]))
    return ids[:limit]


def resolve_input(text):
    """口令/文本 → 抖音 canonical URL（优先短链；纯口令取搜索候选第一个）。

    候选列表按原文记忆化，analyze/download 多次调用不会重复搜索。
    """
    t = (text or "").strip()
    u = extract_url(t)
    if u:
        return u
    if not t:
        return ""
    if t in _HANDLE_CACHE:
        return _HANDLE_CACHE[t]
    kw = keyword_from_handle(t)
    ids = search_ids(kw) if kw else []
    url = ""
    if ids:
        url = "https://www.iesdouyin.com/share/note/" + str(ids[0]) + "/"
        _HANDLE_CACHE[t] = url
    else:
        log("handle search empty (not logged in / captcha / no match)")
    return url


def raw_search_keyword(text):
    """整段口令原文（仅去掉链接与尾部署召）—— 抖音搜索对完整口令串的召回
    往往比清洗后的短关键词更准（口令头里的随机码是它的识别锚点）。"""
    t = _URL_RE.sub(" ", text or "")
    t = _HANDLE_TAIL_RE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()[:120]


def candidate_ids(text):
    """口令文本 → 候选 aweme_id 列表（记忆化）。

    两路检索：① 整段口令原文；② 清洗后的短关键词。合并去重，扩大召回面。
    """
    t = (text or "").strip()
    if t in _IDS_CACHE:
        return _IDS_CACHE[t]
    ids = []
    for kw in (raw_search_keyword(t), keyword_from_handle(t)):
        if not kw:
            continue
        for x in search_ids(kw):
            if x not in ids:
                ids.append(x)
    _IDS_CACHE[t] = ids
    log("merged candidates: " + str(len(ids)))
    return ids


def _overlap(a, b):
    """粗略相似度：a 的二字组命中 b 的比例（0~1）"""
    a = re.sub(r"\s+", "", a or "")
    b = re.sub(r"\s+", "", b or "")
    if len(a) < 2 or not b:
        return 0.0
    grams = [a[i:i + 2] for i in range(len(a) - 1)]
    if not grams:
        return 0.0
    hit = sum(1 for g in grams if g in b)
    return hit / float(len(grams))




def log(msg):
    try:
        print("[dy_note] " + str(msg), flush=True)
    except Exception:
        pass


def shortlink_resolve(url, timeout=15):
    """v.douyin.com 短链 302 展开（纯 302，无风控），返回落点 URL"""
    try:
        import requests
        r = requests.get(url, headers={"User-Agent": UA_PAGE}, allow_redirects=True, timeout=timeout)
        return r.url or url
    except Exception as e:
        log("shortlink fail: " + type(e).__name__)
        return url


def fetch_ttwid(timeout=15):
    """ttwid 免签名领取（share 页 _ROUTER_DATA 的钥匙），失败返回空串"""
    try:
        import requests
        r = requests.post(
            "https://ttwid.bytedance.com/ttwid/union/register/",
            json={"region": "cn", "aid": 1768, "needFid": False,
                  "service": "www.iesdouyin.com",
                  "migrate_info": {"ticket": "", "source": "node"},
                  "cbUrlProtocol": "https", "union": True},
            timeout=timeout,
        )
        try:
            return r.cookies.get("ttwid") or ""
        except Exception:
            return ""
    except Exception as e:
        log("ttwid fail: " + type(e).__name__)
        return ""


def items_from_html(html):
    """从 share 页 HTML 提 _ROUTER_DATA 内所有 item_list（note/video 两种 key 都收）"""
    if not html or "_ROUTER_DATA" not in html:
        return []
    m = re.search(r"window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*</script>", html, re.S)
    if not m:
        return []
    try:
        router = json.loads(m.group(1))
    except Exception:
        log("router json parse fail")
        return []
    out = []
    for _k, v in (router.get("loaderData") or {}).items():
        if not isinstance(v, dict):
            continue
        items = ((v.get("videoInfoRes") or {}).get("item_list")) or []
        if isinstance(items, list):
            out.extend([x for x in items if isinstance(x, dict)])
    return out


def note_images(item):
    """归一化图文条目 → [{urls, video_urls}]，兼容老 images[] 与新 image_post_info"""
    imgs = item.get("images") or []
    if not imgs:
        imgs = ((item.get("image_post_info") or {}).get("images")) or []
    out = []
    for im in imgs:
        if not isinstance(im, dict):
            continue
        urls = [u for u in (im.get("url_list") or [])
                if isinstance(u, str) and u.startswith("http")]
        if not urls:
            disp = im.get("display_image") or {}
            urls = [u for u in (disp.get("url_list") or [])
                    if isinstance(u, str) and u.startswith("http")]
        if not urls:
            owm = im.get("owner_watermark_image") or {}
            urls = [u for u in (owm.get("url_list") or [])
                    if isinstance(u, str) and u.startswith("http")]
        vurls = []
        v = im.get("video") or {}
        for k in ("play_addr", "play_addr_h264", "play_addr_265"):
            addr = v.get(k) or {}
            vurls += [u for u in (addr.get("url_list") or [])
                      if isinstance(u, str) and u.startswith("http")]
        out.append({"urls": urls, "video_urls": vurls})
    return out


def _extract_id(page_url):
    m = (re.search(r"/share/(?:slides|note|video)/(\d{15,})", page_url)
         or re.search(r"/(?:slides|video|note)/(\d{15,})", page_url))
    return m.group(1) if m else None


def _probe_direct(url, timeout=12):
    """按 URL 直接探测作品形态（短链先 302 展开；不走口令解析）"""
    import requests
    page_url = shortlink_resolve(url)
    vid = _extract_id(page_url)
    if not vid:
        # 兜底：WebView 渲染（仅 App 内可用；PC/测试环境会 ImportError）
        try:
            from com.min0777.universaldownloader import DouyinWebViewResolver
            target = page_url if "iesdouyin.com/share" in page_url else url
            vid = DouyinWebViewResolver.resolve(target)
            DouyinWebViewResolver.cleanup()
        except Exception:
            vid = None
    if not vid:
        log("no aweme_id")
        return None
    ttwid = fetch_ttwid()
    headers = {"User-Agent": UA_PAGE}
    if ttwid:
        headers["Cookie"] = "ttwid=" + ttwid
    item = None
    for kind in ("slides", "note", "video"):
        try:
            r = requests.get("https://www.iesdouyin.com/share/" + kind + "/" + str(vid) + "/",
                             headers=headers, timeout=timeout)
        except Exception as e:
            log(kind + " page fail: " + type(e).__name__)
            continue
        items = items_from_html(r.text)
        if not items:
            continue
        pick = next((x for x in items if str(x.get("aweme_id")) == str(vid)), items[0])
        if note_images(pick):
            item = pick
            break
        if item is None:
            item = pick
    if not item:
        log("router item empty (ttwid rejected?)")
        return None
    imgs = note_images(item)
    return {
        "vid": str(vid),
        "title": (item.get("desc") or "").strip(),
        "kind": "note" if imgs else "video",
        "images": imgs,
        "author": ((item.get("author") or {}).get("nickname") or ""),
    }


def _sniff_ext(head):
    """按首块魔数判真实类型（抖音 CDN 的 content-type 不可信）"""
    if head[:3] == bytes([0xFF, 0xD8, 0xFF]):
        return "jpg"
    if head[:8] == bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"GIF8":
        return "gif"
    if head[4:8] == b"ftyp":
        return "mp4"
    if head[4:8] in (b"heic", b"mif1", b"heix"):
        return "heic"
    return ""


def _http_download(url, filepath, headers, tries=2):
    """流式下载到 filepath，成功返回 True"""
    import requests
    for _ in range(tries):
        try:
            with requests.get(url, headers=headers, stream=True, timeout=30) as r:
                r.raise_for_status()
                with open(filepath, "wb") as f:
                    for chunk in r.iter_content(65536):
                        if chunk:
                            f.write(chunk)
            return os.path.getsize(filepath) > 0
        except Exception as e:
            log("http fail: " + type(e).__name__ + " " + str(e)[:80])
            try:
                if os.path.exists(filepath):
                    os.remove(filepath)
            except Exception:
                pass
    return False


def _fetch(urls, base_path, headers, min_bytes=1024):
    """按候选 URL 依次试；验魔数 + 尺寸门后落成 base_path.<ext>"""
    for u in urls:
        tmp = base_path + ".part"
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
            if not _http_download(u, tmp, headers):
                continue
            with open(tmp, "rb") as f:
                head = f.read(12)
            ext = _sniff_ext(head)
            if not ext:
                log("bad magic " + repr(head[:8]) + ", skip")
                os.remove(tmp)
                continue
            if os.path.getsize(tmp) < min_bytes:
                log("too small " + str(os.path.getsize(tmp)) + "B, skip")
                os.remove(tmp)
                continue
            final = base_path + "." + ext
            os.replace(tmp, final)
            return final
        except Exception as e:
            log("fetch " + type(e).__name__ + ": " + str(e)[:80])
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass
    return None


def make_motion_photo(jpg_path, mp4_path, out_path):
    """JPEG + APP1 XMP(MicroVideo) + 尾挂 MP4 → Motion Photo 单文件"""
    try:
        with open(jpg_path, "rb") as f:
            jpg = f.read()
        with open(mp4_path, "rb") as f:
            mp4 = f.read()
        if jpg[:3] != bytes([0xFF, 0xD8, 0xFF]) or mp4[4:8] != b"ftyp":
            log("motion bad input magic")
            return False
        xmp = ('<?xpacket begin="' + chr(0xFEFF) + '" id="W5M0MpCehiHzreSzNTczkc9d"?>'
               '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
               '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
               '<rdf:Description rdf:about="" xmlns:GCamera="http://ns.google.com/photos/1.0/camera/"'
               ' GCamera:MicroVideo="1" GCamera:MicroVideoVersion="1"'
               ' GCamera:MicroVideoOffset="' + str(len(mp4)) + '"'
               ' GCamera:MicroVideoPresentationTimestampUs="1500000"/>'
               '</rdf:RDF></x:xmpmeta><?xpacket end="w"?>')
        payload = b"http://ns.adobe.com/xap/1.0/" + bytes([0]) + xmp.encode("utf-8")
        seg = bytes([0xFF, 0xE1]) + struct.pack(">H", len(payload) + 2) + payload
        with open(out_path, "wb") as f:
            f.write(jpg[:2])
            f.write(seg)
            f.write(jpg[2:])
            f.write(mp4)
        return os.path.getsize(out_path) == len(jpg) + len(seg) + len(mp4)
    except Exception as e:
        log("motion fail: " + type(e).__name__ + ": " + str(e)[:120])
        return False


def _safe_name(title, fallback):
    s = "".join(c if (c.isalnum() or c in "-_") else "_" for c in (title or ""))
    s = re.sub(r"_+", "_", s).strip("_")[:36]
    return s or fallback


def download_note(url, dl_dir, progress_callback=None, cookie=""):
    """抖音图文批量下载（图片 + 实况轨 mp4 + Motion Photo 合成）。

    返回 dict（供调用方 _safe_json 包装）；非图文或无产物返回 None。
    """
    info = probe(url)
    if not info or info.get("kind") != "note":
        log("not a note work")
        return None
    imgs = info.get("images") or []
    vid = info.get("vid") or ""
    title = info.get("title") or ""
    safe = _safe_name(title, "dy_" + vid[-8:])
    headers = {"User-Agent": UA_PAGE, "Referer": REFERER}
    if cookie:
        headers["Cookie"] = cookie
    total_n = len(imgs)
    files = []
    live_n = 0
    for i, im in enumerate(imgs, 1):
        if progress_callback:
            try:
                progress_callback(min(96, int((i - 1) * 96 / max(total_n, 1))), "图片 " + str(i) + "/" + str(total_n))
            except Exception:
                pass
        base = os.path.join(dl_dir, "UD_dy_" + safe + "_" + str(i).zfill(2))
        pic = _fetch(im.get("urls") or [], base, headers)
        if not pic:
            log("image " + str(i) + " failed")
            continue
        files.append(pic)
        if im.get("video_urls"):
            live = _fetch(im["video_urls"], base + "_live", headers, min_bytes=20 * 1024)
            if live:
                files.append(live)
                live_n += 1
                if pic.lower().endswith((".jpg", ".jpeg")) and live.lower().endswith(".mp4"):
                    merged = base + ".motion.jpg"
                    if make_motion_photo(pic, live, merged):
                        try:
                            os.replace(merged, pic)
                            log("motion ok: " + os.path.basename(pic))
                        except Exception:
                            pass
    if not files:
        log("no file saved")
        return None
    total = sum(os.path.getsize(x) for x in files)
    if progress_callback:
        try:
            progress_callback(100, "已保存 " + str(len(files)) + " 个文件")
        except Exception:
            pass
    log("done: " + str(len(files)) + " file(s), " + str(round(total / 1048576, 1)) + "MB, live=" + str(live_n))
    return {
        "success": True,
        "files": files,
        "filename": "dy_" + safe + " (" + str(len(files)) + "文件)",
        "path": files[0],
        "size_mb": round(total / (1024 * 1024), 2),
        "needs_remux": False,
        "title": title or safe,
        "platform": "douyin",
        "note": "抖音图文 " + str(total_n) + " 图 / 实况 " + str(live_n) + " 条（动图已合成 Motion Photo）",
    }


def probe(url, timeout=12):
    """口令/URL → 作品信息 dict（kind/title/images/vid）。

    - 含链接：直接按 URL 探测；
    - 纯口令：WebView 搜索拿候选 aweme_id 列表，逐条探测并按文案相似度取最优
      （搜索结果首页常混广告/带货直播，不能盲取第一条）。
    """
    text = (url or "").strip()
    if not text:
        return None
    u = extract_url(text)
    if u:
        return _probe_direct(u, timeout)
    if not looks_like_douyin_handle(text):
        log("probe: unsupported input")
        return None
    kw = keyword_from_handle(text)
    ids = candidate_ids(text)
    if not ids:
        log("probe: no candidates (search empty)")
        return None
    best_note = None
    best_note_score = -1.0
    best_note_imgs = 0
    best_any = None
    best_any_score = -1.0
    for aid in ids[:10]:
        info = _probe_direct("https://www.iesdouyin.com/share/note/" + str(aid) + "/", timeout)
        if not info:
            continue
        score = _overlap(kw, info.get("title") or "")
        # 图集/实况提权：同等文案下多图作品更可能是目标（单图/视频不占优）
        n_img = len(info.get("images") or [])
        if info.get("kind") == "note":
            score += 0.03 * min(n_img, 9)
        log("cand " + str(aid) + " score=" + str(round(score, 2)) + " kind=" + str(info.get("kind"))
            + " imgs=" + str(n_img) + " title=" + (info.get("title") or "")[:14])
        if score > best_any_score:
            best_any, best_any_score = info, score
        if info.get("kind") == "note":
            # 分数相同看图片数：12 图的作品比 2 图更像"多图文/实况"目标
            if score > best_note_score or (abs(score - best_note_score) < 1e-9 and n_img > best_note_imgs):
                best_note, best_note_score, best_note_imgs = info, score, n_img
    # 图文优先：用户贴口令要的就是图集/实况；同分看图数，图多的更可能是"多图文"
    if best_note is not None:
        log("probe: picked note " + str(best_note.get("vid")) + " imgs=" + str(len(best_note.get("images") or []))
            + " score=" + str(round(best_note_score, 2)) + " title=" + (best_note.get("title") or "")[:20])
        return best_note
    if best_any is not None and best_any_score >= 0.3:
        log("probe: picked(non-note) " + str(best_any.get("vid")) + " score=" + str(round(best_any_score, 2)))
        return best_any
    log("probe: no acceptable candidate")
    return None



def list_candidates(text, limit=10, timeout=10):
    """口令文本 → 候选作品列表（供 App 弹窗点选）。

    返回 [{'aid','title','imgs','kind','author'}]，图文优先、图多优先。
    口令无法精确还原作品，候选点选是唯一不会下错的方式。
    """
    ids = candidate_ids(text)
    if not ids:
        log("list_candidates: no candidates")
        return []
    out = []
    for aid in ids[:limit]:
        info = _probe_direct("https://www.iesdouyin.com/share/note/" + str(aid) + "/", timeout)
        if not info:
            continue
        out.append({
            "aid": info.get("vid") or str(aid),
            "title": (info.get("title") or "").strip(),
            "imgs": len(info.get("images") or []),
            "kind": info.get("kind") or "video",
            "author": info.get("author") or "",
        })
    out.sort(key=lambda x: (0 if x.get("kind") == "note" else 1, -int(x.get("imgs") or 0)))
    log("list_candidates: " + str(len(out)) + " item(s)")
    return out
