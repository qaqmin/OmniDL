<!-- OmniDL - Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL> -->
# 微博（Weibo）平台接入架构设计

> 项目：universal-downloader（OmniDL） · 仓库 `qaqmin/OmniDL` · 模块 `standalone-android`（`com.min0777.universaldownloader`）
> 现状：`detect_platform`（downloader.py L4322）域名表已挂 `"weibo": ["weibo.com", "weibo.cn"]`（L4333），但**无专管线**，图文/视频全靠 yt-dlp 兜底；访客身份下 `WeiboIE` 高频失败。
> 形态基准：**Instagram 段（downloader.py L2436–2727）** 与 **Pixiv 段（L2730–3048）** —— 多图逐张下载 + 魔数校验 + 双域 cookie fallback + 形态放行。
> 本文档为**架构设计，不含实现**。
>
> **实测声明**：本文所有接口、防盗链、字段结构结论均为 **PC 端 `requests` 对微博线上接口的真实请求结果**（访客身份，2026-09-22），非文档推测。凡未实测者一律标注「未实测」。

---

## 1. 接口选型：m.weibo.cn vs weibo.com ★核心决策

### 1.1 实测对照表（真实请求结果）

| 端点 | 请求条件 | 实测结果 | 可用性判定 |
|---|---|---|---|
| **`GET https://m.weibo.cn/statuses/show?id={wid}`** | 仅需 `Referer: https://m.weibo.cn/` + 移动 UA，**无任何 cookie** | **200 + `{"ok":1,"data":{...完整 mblog...}}`**（9009 B） | ✅ **A 线主路径** |
| 同上，**去掉 Referer** | — | 200 但返回 **HTML**（Sina Visitor System / SSO 页，9666 B） | ⚠️ Referer 缺失即静默降级成网页（**不是 403，容易被当成成功**） |
| `GET https://m.weibo.cn/statuses/extend?id={wid}` | 同主路径头 | 200 + `{"ok":1,"data":{"ok":1,"longTextContent":"<HTML>"}}` | ✅ 长文正文（仅文本补充，不影响下载） |
| `GET https://m.weibo.cn/api/statuses/show?id={wid}` | 同主路径头 | 200 + `{"ok":0,"msg":"无数据"}`（35 B） | ❌ **错误端点**（多 `/api` 前缀），勿用 |
| `GET https://m.weibo.cn/api/config` | 无 cookie | 200 + `{"data":{"login":false,"st":...,"user_token":"","loginUrl":...}}` | ✅ 登录态探测（无需 webview 即可知是否已登录） |
| `GET https://m.weibo.cn/api/container/getIndex?...` | 访客 + 完整头（uid 主页 / 热搜 / 搜索 / 分类流，四种 containerid 全试） | **HTTP 432，响应体 0 字节** | ❌ **访客身份不可用**（微博风控码），**不得作为主路径** |
| `GET https://m.weibo.cn/api/comments/show?id={wid}` | 访客 | 200 + `{"ok":0,"msg":"暂无数据"}` | ⚠️ 端点通但访客取不到数据（需登录） |
| `GET https://weibo.com/ajax/statuses/show?id={wid}` | **无 cookie** + Referer | 200 但返回 **HTML（Sina Visitor System 拦截页，9714 B）** | ❌ 访客不可用 |
| 同上 | **无 Referer** | **403 `{"error":"Forbidden"}`** | ❌ |
| 同上 | **已跑访客 cookie 链**（`SUB/SUBP/SVB/SRT/SRF`）+ Referer | 200 + **裸 mblog JSON（19738 B，无 `{"ok":1}` 外壳）** | ⚠️ 可用但需先做访客 cookie 链，作 B 线 |
| `GET https://weibo.com/ajax/statuses/mymblog?uid=...` | 访客 cookie | 200 但返回 **Visitor System HTML** | ❌ 用户时间线需登录 |
| `GET https://weibo.com/ajax/side/hotSearch` | 访客 cookie | 200 + `{"ok":1,...}` | ⚠️ 可用（本项目暂不需要） |
| `GET https://weibo.com/ajax/profile/info?uid=...` | 访客 cookie | 200 + `{"ok":1,"data":{"user":{...}}}` | ⚠️ 用户信息可用 |
| `GET https://m.weibo.cn/api/statuses/repostTimeline?id={wid}` | 访客 | 200 + `{"ok":-100,"url":".../signin..."}` | ❌ 需登录（本项目不需要） |
| `GET https://m.weibo.cn/detail/{wid}` | 访客 | 200 但为 **JS 壳页（9606 B，无 `render_data`）** | ❌ 不可用于抓取（服务端不渲染） |
| `GET https://m.weibo.cn/` | 访客 | 200，仅下发 `WEIBOCN_FROM` | — 站点本身可访 |

### 1.2 结论：**采用 `m.weibo.cn/statuses/show?id={wid}` 为 A 线主路径**

**理由（决定性）**：

1. **零 cookie、零登录即可拿到完整 mblog**（图文 + 视频直链全量字段）——这是本项目 13 个平台里**成本最低**的一条主路径（对比 Pixiv 需 `PHPSESSID` 才有完整能力、Instagram 必须登录 cookie）。
2. **weibo.com PC ajax 被 Sina Visitor System 统一拦在门外**（无 cookie 返回 HTML 拦截页、无 Referer 直接 403），即使补上访客 cookie 链才能用（B 线），**架构成本更高、收益不增**。
3. **`container/getIndex` 实测 432 风控**（0 字节响应）——所以「用户主页批量抓取 / 搜索 / 转发列表」这类**不属于本需求**的能力，一律不做依赖。
4. 与 Instagram / Pixiv 管线同构：`_wb_download` 可**逐段复刻** `_ig_download`（L2580）/ `_px_download`（L2916）的「cookie/头准备 → API 取元数据 → 逐项直链下载 → 魔数校验 → 逐项进度 → `_safe_json` 返回契约」结构。

> B 线（访客 cookie 链 + `weibo.com/ajax/statuses/show`）与 yt-dlp `WeiboIE` 同为**已知备选**，仅在 A 线端点发生破坏性变更时启用（见 §6）。

---

## 2. 现有形态基准（代码核实）

| 位置 | 现有实现 | 微博复用方式 |
|---|---|---|
| `_get_cookies(domain)` L62 | → `MyApp.getCookiesSafe` → `cm.getCookie("https://$domain")` | 复用（**域 = `weibo.com`**） |
| `_ig_cookie_header` L2456 / `_px_cookie_header` L2756 | 双域 fallback | **同款 `_wb_cookie_header`**（`weibo.com` → `m.weibo.cn` → `weibo.cn` 三域探测） |
| `_ig_media_info_download` L2465–2577 | 多图模板：头准备 → API → 逐项直链 → 魔数校验 → 逐项 `progress_callback` → `sleep(0.5)` → `files` | **微博图文多图逐段对齐** |
| `_px_fetch_bytes` L2806 | 带 Referer 二进制下载 + 魔数校验（JPEG/PNG/WEBP/ZIP/MP4） | **同款 `_wb_fetch_bytes`**（Referer 换 `https://m.weibo.cn/`） |
| `_ig_download` L2580 / `_px_download` L2916 | 专管线：cookie → API 主路径 → 产物收集 → `_safe_json{files,needs_remux,...}`；异常 `return None` | **同款结构 `_wb_download`** |
| `_cookies_file` L1503 | Netscape cookie 文件（供 yt-dlp `cookiefile`） | 复用（`weibo.com`） |
| `_pick_newest_by_template` L3408 | 按前缀 + mtime 收集产物 | `UD_wb_` 前缀 |
| `_has_ffmpeg` L3394 | Chaquopy 无系统 ffmpeg | 微博**不需要**（无分轨、无 HLS、无压缩包）→ 无需 Kotlin 侧合成 |
| `normalize_url` L1525 | 各平台形态归一（Pixiv 分支 L1574–1582） | **加微博分支**（§4） |
| `analyze_url` L3160 | 平台前置「形态放行」（IG L3251 / Pixiv L3262–3287） | **加微博形态放行**（§5） |
| `detect_platform` L4322 | 域名表 L4324–4347 + 前置特判 L4348–4360 | **加微博前置特判 + 域名表补 `sinaimg.cn` / `weibocdn.com`** |
| `download_image` L4160 | 前置分流：微信 L4167 → Pixiv L4174 → Instagram L4190 | **加微博前置分流** |
| `download_video` L3489 | if/elif 链：YouTube L3509 → IG L3525 → Pixiv L3542 → B站 L3561 → … | **加微博 elif 分支** |
| `LoginActivity.kt` 四 when 表 L187/L215/L230/L239 | `weibo` 已在 `getLoginUrl`（L195）/`getPlatformTitle`（L243） | ⚠️ **`getMainUrl` 缺 weibo 分支**（§7.1 隐患） |
| `MainActivity.kt` L389–393 | `is_image=true → downloadImage`，否则 `downloadVideo` | 微博 status 页 → `is_image=true` |
| `MainActivity.kt` L424–497 | 产物链：ugoira / remux / 单文件 / 多图（`multiName` L573） | **零改动**（微博无新 `needs_*` 契约） |

---

## 3. 关键数据：实测字段结构

### 3.1 图文多图：`data.pics[]` 与「原图 URL 规律」★

实测样例（微博 `id=5343913961064173` 的视频帖、`id=4420534131695178` 的 9 图帖）：

```
data.pic_num = 9
data.pic_ids = ["a716fd45ly1g7c4evb8hsj20u01c6dq5", ...]      # 与 pics[].pid 同源
data.pics[i] = {
    "pid":  "0033ImPzly1ibgybdcne4j62yo1z4hdv02",
    "size": "large",
    "geo":  {"width": 405, "height": 270, "croped": false},   # 缩略图尺寸（注意：不是原图尺寸）
    "url":  "<缩略图 URL>",
    "large": {"size": "large", "url": "https://wx3.sinaimg.cn/mw2000/<pid>.jpg",
              "geo": {"width": 2048, "height": 1365, "croped": false}}   # ← 真图尺寸在这里
}
```

**关键实测结论 ①**：`pics[].large.url` 里的 size 段是 **`mw2000`（≈2000px 压缩版）**，**不是原图**。

**关键实测结论 ②**：同一 `pid` 换成不同 size 段的实测字节数（CDN 对 `wx1..wx4.sinaimg.cn` 同一路径均可用）：

| size 段 | 实测 Content-Length | 说明 |
|---|---|---|
| `thumbnail` | 4,948 B | 裁切缩略 |
| `square` | 3,444 B | 方图 |
| `small` | 11,489 B | |
| `orj360` | 25,111 B | API 缩略用 |
| `orj480` | 41,006 B | |
| `bmiddle` | 55,156 B | |
| `mw690` | 165,321 B | |
| `mw2000` | 1,117,621 B | **= `pics[].large.url` 给的档位** |
| **`large`** | **3,641,057 B** | **真原图** |
| **`original`** | **3,641,057 B** | **真原图（与 `large` 字节完全一致，互为别名）** |

→ **原图规则（纯字符串重写，无需额外请求）**：
把 `pics[].large.url` 的 size 段（`mw2000`）替换为 **`large`**，host（`wx1..wx4.sinaimg.cn`）、`pid`、扩展名（`.jpg`/`.gif`）**保持不变**。
（`large` 与 `original` 实测等价，取 `large` 为规范值；gif 帖的 pid 尾部即 `.gif`，替换 size 段后扩展名不变 —— **gif 未单独实测，列为开放项**。）

**关键实测结论 ③**：`pics[]` 覆盖的图片数 == `pic_num`（9 图帖实测 9 条）；**超过 9 图（微博最多 18 图）的 `pics` 长度未实测，列为开放项**（管线按 `len(pics)` 遍历，天然不受影响）。

### 3.2 视频：`data.page_info` 结构（实测）

```
data.page_info = {
    "type": "video", "object_type": 11,
    "page_title": "...", "page_url": "...", "page_pic": "...",
    "media_info": {
        "duration": 119.188,
        "stream_url":    "https://f.video.weibocdn.com/o0/....mp4?label=mp4_hd&template=540x720...",
        "stream_url_hd": "https://f.video.weibocdn.com/o0/....mp4?label=mp4_hd&template=540x720..."
    },
    "urls": {
        "mp4_720p_mp4": "https://f.video.weibocdn.com/o0/....mp4?label=mp4_720p&template=720x960...",
        "mp4_hd_mp4":   "https://f.video.weibocdn.com/o0/....mp4?label=mp4_hd&template=540x720...",
        "mp4_ld_mp4":   "https://f.video.weibocdn.com/o0/....mp4?label=mp4_ld..."
    }
}
```

**实测下载结果**（真实 GET + 首块魔数）：

| 直链字段 | 无 Referer | `Referer: https://m.weibo.cn/` |
|---|---|---|
| `page_info.urls.mp4_720p_mp4` | **403** `text/html`（150 B） | **200** `video/mp4`，22,374,871 B，魔数 `ftyp` ✅ |
| `page_info.media_info.stream_url_hd` | （同上 403） | **200** `video/mp4`，14,077,770 B，魔数 `ftyp` ✅ |

**清晰度顺序（实测字节数 + `template` 参数推断）**：`mp4_720p_mp4`（720x960，最大）> `mp4_hd_mp4`（540x720）> `mp4_ld_mp4` > `media_info.stream_url_hd` / `stream_url`。

**关键实测结论 ④**：视频直链 **`Expires=1790084242` 带时效**（签名 URL）→ **必须即取即下，严禁缓存/复用 URL**。
**关键实测结论 ⑤**：`ps=...` / `KID=unistore,video` 等签名参数与访客身份绑定关系**未实测**，故直链一律**同一次会话内立即下载**。

### 3.3 防盗链：`sinaimg.cn` / `weibocdn.com` 强制 Referer ★

**实测矩阵**（同一 URL 三组请求头对照）：

| 资源 | 无 Referer | `Referer: https://weibo.com/` | `Referer: https://m.weibo.cn/` |
|---|---|---|---|
| `wx3.sinaimg.cn/{size}/{pid}.jpg`（10 个 size 全试） | **403**（150 B HTML） | **200** `\xff\xd8`（JPEG） | **200** `\xff\xd8` |
| `f.video.weibocdn.com/....mp4` | **403** | （未单独测） | **200** `ftyp` |

→ **结论**：`sinaimg.cn` 与 `weibocdn.com` **与 `i.pximg.net` 属同一类防盗链**：无 Referer 一律 403。**全链路（图片 + 视频）必须带 `Referer: https://m.weibo.cn/`**（项目设计 Pixiv 时踩过的坑 L2734–2735 完全同型）。

### 3.4 短链与 ID 形态

**短链 `t.cn`（实测）**：`GET https://t.cn/{code}` → **302 + `Location`** 头即目标（实测两条短链分别落到 `page.star.weibo.com/...` 与 `photo.weibo.com/...` 等不同落点）。**纯 302、无需登录/无风控**，与 `_ixigua_shortlink_resolve`（L1192）/`_tiktok_shortlink_resolve` 同型。

**bid ↔ mid 算法（实测双向验证）**：`weibo.com/{uid}/{bid}` 走 base62 短 ID，`m.weibo.cn/status/{mid}` 走 16 位十进制 mid。算法为**从右往左每 4 字符一组**（非整串 base62）：

```python
_ALPHA = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"

def _wb_bid2mid(bid):        # "RiqoY4sQ5" → "5343913961064173"   【实测真值】
    out, i = "", len(bid)
    while i > 0:
        seg = bid[max(0, i - 4): i]
        n = 0
        for c in seg:
            n = n * 62 + _ALPHA.index(c)
        out = (str(n).zfill(7) if len(seg) == 4 else str(n)) + out
        i -= 4
    return out

def _wb_mid2bid(mid):        # "5343913961064173" → "RiqoY4sQ5"   【实测真值】
    out, i = "", len(str(mid))
    m = str(mid)
    while i > 0:
        seg = m[max(0, i - 7): i]
        n, s = int(seg), ""
        while n > 0:
            s = _ALPHA[n % 62] + s
            n //= 62
        out = (s.zfill(4) if len(seg) == 7 else s) + out
        i -= 7
    return out
```

验证依据：A 线 API 返回的 `data.bid == "RiqoY4sQ5"` 与 `data.id/mid == "5343913961064173"` 为**同一条微博**（同一次响应内同时返回），双向转换均通过。
（*易踩坑：整串 base62 / 从左分组 的两种常见错误写法在本例中分别得到 `11636914339868717` 与 `12702212143168445`，均与真值不符 —— 必须用上面的「右起 4 字符分组 + 左补零到 7 位」版本。*）

---

## 4. 数据流与管线设计

### 4.1 数据流

```
用户粘贴 weibo.com/{uid}/{bid}  |  weibo.com/{uid}/{mid}  |  m.weibo.cn/status|detail/{wid}
        |  weibo.cn/{uid}/{bid}  |  t.cn/{code}  |  wx*.sinaimg.cn/...  |  f.video.weibocdn.com/...
        ▼
normalize_url   →  形态归一（**纯字符串，不做网络请求**）              [新增分支 §4.2]
        ▼
detect_platform →  {"platform":"weibo", "is_image":True}              [新增前置特判 §4.3]
        ▼            （status 页非图片直链但内容可能含图/视频/混合 →
        │             置 is_image=True 让前端走 download_image，
        │             再由其分流进 _wb_download；与 IG L4351 / Pixiv L4357 同款）
        ▼
analyze_url     →  形态放行：_wb_extract_id 命中即 success:True        [新增分支 §4.4]
        ▼            （**绝不在识别阶段调微博 API** —— 防死锁，项目通用范式）
        ▼
download_image / download_video → 分流 _wb_download                   [两处前置分流]
        ▼
_wb_download（微博专属管线，§5）
    ├─ 0) t.cn 短链 302 展开（_wb_expand_short）
    ├─ 1) 解析 wid（bid→mid / 数字直取 / m.weibo.cn 路径段）
    ├─ 2) GET m.weibo.cn/statuses/show?id={wid}   ← 主路径（无 cookie）
    │      └─ 响应非 `{` 开头 = 被 Visitor System 拦 → 失败分类日志 → None
    ├─ 3) isLongText → GET m.weibo.cn/statuses/extend?id={wid}（仅补文案）
    ├─ 4) 图片：pics[] → size 段重写为 large → _wb_fetch_bytes（Referer）→
    │      UD_wb_{wid}_p{i}.{ext}；魔数校验；逐张 progress；sleep(0.5)
    ├─ 5) 视频：page_info.urls（720p > hd > ld）> media_info.stream_url_hd
    │      → _wb_fetch_bytes（Referer）→ UD_wb_{wid}.mp4；魔数 ftyp 校验
    └─ 6) 混合帖：图片与视频**都下**；产物合并 files[]
        ▼
Kotlin MainActivity（**零改动**）
    ├─ 多文件 → multiName() 逐张落盘（L489–496）
    └─ 单文件 → path 直落（L487–488）→ saveToMediaStore 按**真实扩展名**定 MIME
        （mp4 → video/*，jpg → image/jpeg；与 IG carousel 视频走同一条已验证路径）
```

### 4.2 `normalize_url` 归一规则（L1525，新增分支）

```python
if "weibo.com" in netloc or "weibo.cn" in netloc:
    # ① m.weibo.cn/status/{wid}、/detail/{wid} → 规范形态（wid 直取）
    # ② weibo.com/{uid}/{bid} / weibo.cn/{uid}/{bid} → 原样保留（bid 由管线内 _wb_bid2mid 转换）
    # ③ 去 tracking 参数（?refer_flag=...&wm=...&from=...&s_trans=...）
    # ④ t.cn **不在此展开**（需网络跳转）→ 透传，由 _wb_download 第 0 步处理
    return url
```

> **设计约束**：`normalize_url` 是纯函数（现有 13 平台分支无一发网络请求），**t.cn 展开必须留在管线内**（对比：西瓜/抖音短链同款处理，见 L1552–1558 注释）。

### 4.3 `detect_platform` 前置特判（L4322，新增）

```python
# 微博：status 页 URL 非图片直链但内容多为图文/视频 → is_image=True 让前端走
# download_image，再由其分流进 _wb_download（与 Instagram L4351 / Pixiv L4357 同款）。
if "weibo.com" in url_lower or "weibo.cn" in url_lower:
    if _wb_extract_id(url):
        return _safe_json({"platform": "weibo", "is_image": True})
    return _safe_json({"platform": "weibo", "is_image": is_image_url(url)})
# sinaimg.cn / weibocdn.com 直链：独立域名（**不含 "weibo.com" 子串**，必须单独列出），
# 直链形态即放行（下载走 _wb_download 直链分支带 Referer，防 403）
if "sinaimg.cn" in url_lower or "weibocdn.com" in url_lower:
    return _safe_json({"platform": "weibo", "is_image": is_image_url(url)})
```

**域名表**（L4333）改为：`"weibo": ["weibo.com", "weibo.cn", "t.cn", "sinaimg.cn", "weibocdn.com", "sina.cn"]`
> ⚠️ `sinaimg.cn` / `weibocdn.com` **不是 `weibo.com` 的子串**，与 Pixiv 的 `pximg.net` 坑（设计 §4.2）完全同型：漏注册 → 直链走通用路径 → 无 Referer → **403**。

### 4.4 `analyze_url` 形态放行（L3160 末尾，新增）

```python
# 微博：识别阶段不跑 yt-dlp/不调微博 API（WeiboIE 访客高频失败 →
# btnDownload 永不 enable → 下载阶段专管线死锁不可达）。识别只确认链接形态即放行。
if "weibo.com" in domain or "weibo.cn" in domain:
    wid = _wb_extract_id(url)          # 可能触发 1 次 t.cn 302 展开（纯 302，无风控）
    if wid:
        return _safe_json({"success": True, "title": f"wb_{wid}"[:200],
                           "duration": 0, "uploader": "", "thumbnail": "",
                           "formats_count": 1, "ext": "mp4"})
    # 非单帖形态（用户主页/话题/搜索）fall through yt-dlp → 失败由上层友好提示
if "sinaimg.cn" in domain or "weibocdn.com" in domain:
    # 直链形态放行（图片/视频直链，下载走 _wb_download 直链分支带 Referer）
    return _safe_json({... "title": f"wb_{末段}"[:200] ...})
```

---

## 5. 新增函数清单（Python 侧）

建议置于 **Pixiv 段末尾（L3048）与 TikTok 段（L3051）之间**，与现有「按平台分段 + 段首注释块」风格一致。

| 函数 | 职责 | 形态基准 |
|---|---|---|
| `_wb_log(msg)` | `print(f"[weibo] {msg}", flush=True)` → logcat（tag `python.stdout`） | `_px_log` L2739 |
| `_wb_bid2mid(bid)` / `_wb_mid2bid(mid)` | §3.4 实测算法（右起 4 字符分组） | 新增（**纯函数，单测覆盖**） |
| `_wb_extract_id(url)` | `m.weibo.cn/(status\|detail)/{wid}`、`weibo.com/{uid}/{bid或wid}`、`weibo.cn/{uid}/{bid}`、`t.cn/{code}` → wid/mid；否则 None | `_px_extract_id` L2746 |
| `_wb_expand_short(url)` | t.cn → `302 Location`（`allow_redirects=False`，取 `Location` 头，最多 2 跳） | `_ixigua_shortlink_resolve` L1192 |
| `_wb_orig_url(pic)` | `pics[i].large.url` 的 size 段 → `large`（host/pid/扩展名不变） | 新增（**纯函数，单测覆盖**） |
| `_wb_cookie_header()` | 三域 fallback：`weibo.com` → `m.weibo.cn` → `weibo.cn`（登录用户用） | `_ig_cookie_header` L2456 |
| `_wb_visitor_cookies()` | 访客 cookie 链（**B 线/可选**）：`passport.weibo.com/visitor/genvisitor` → `visitor?a=incarnate` → `SUB/SUBP/SVB/SRT/SRF` | 新增（已实测通） |
| `_wb_api_show(wid)` | `GET https://m.weibo.cn/statuses/show?id={wid}`，头 = 移动 UA + `Referer: https://m.weibo.cn/` + `X-Requested-With` + `MWeibo-Pwa: 1`；**响应不以 `{` 开头即判失败**（防 Visitor System HTML 假成功）；`ok!=1` 按 `errno` 分类 | 新增（`_px_api` L2765 同型） |
| `_wb_api_longtext(wid)` | `/statuses/extend?id=` → `data.longTextContent`（仅文案） | 新增 |
| `_wb_fetch_bytes(url, referer="https://m.weibo.cn/")` | 带 Referer 二进制下载 + **魔数校验**（JPEG/PNG/GIF/WEBP/`ftyp`）+ 大小下限 | `_px_fetch_bytes` L2806 |
| `_wb_pick_video_url(page_info)` | 取清晰度优先级最高的直链（§3.2） | 新增（**纯函数，单测覆盖**） |
| `_wb_download(url, dl_dir, progress_callback=None, base_opts=None)` | 主入口：短链展开 → wid → API → 图片/视频/混合分流 → `_safe_json`；失败 `return None` | `_ig_download` L2580 |

### 5.1 Python 返回契约（对齐 `_ig_download` / `_px_download`）

```python
_safe_json({
    "success": True,
    "files": files,                      # 绝对路径列表（图文 N 张 / 视频 1 个 / 混合 N+1）
    "filename": f"wb_{wid} ({len(files)}文件)" if len(files) > 1 else os.path.basename(files[0]),
    "path": files[0],
    "needs_remux": False,                # 微博单文件 mp4，无分轨/HLS → 无 remux 需求
    "size_mb": round(total / (1024 * 1024), 2),
    "platform": "weibo",
    "title": (mblog 文本首行 or 昵称)[:80],
})
```

> **不需要新增 `needs_*` 契约** → **Kotlin 产物链（L424–497）与 `MediaMerger` 零改动**（这是微博比 Pixiv 便宜的地方）。

---

## 6. cookie 策略与登录入口

### 6.1 访客身份能拿到什么（**实测**）

| 能力 | 访客（零 cookie） | 依据 |
|---|---|---|
| 单条微博详情（图文 + 视频直链 + 长文标记） | ✅ **可** | `/statuses/show` 实测 200 + `ok:1` |
| 图片原图 / 视频 720p 直链下载 | ✅ 可（须带 Referer） | §3.3 实测 |
| 长文正文 | ✅ 可 | `/statuses/extend` 实测 |
| 用户主页 / 搜索 / 分类流（`container/getIndex`） | ❌ **HTTP 432** | §1.1 实测 |
| 转发列表（`repostTimeline`） | ❌ `ok:-100` 需登录 | §1.1 实测 |
| PC 端 ajax（`weibo.com/ajax/statuses/show`） | ⚠️ 需先跑访客 cookie 链（§5 `_wb_visitor_cookies`） | §1.1 实测 |

→ **本期需求（单帖图文/视频下载）100% 可在访客身份完成**。

### 6.2 登录后多出什么

- `container/getIndex` 类端点（用户主页批量、搜索）——**本期不用**；
- 更高速率配额（访客身份在高频请求下会撞 432，见 §8 风险 R1）；
- **会员/受限内容**（部分帖 `visible.type != 0`、付费/仅粉丝可见 —— 未实测，列为开放项）。

### 6.3 是否需要 WebView 登录入口：**需要，但为「可选加固」**

**复用既有 LoginActivity 模式**（抖音/元宝/Pixiv/IG 同款：WebView 登录页 → `CookieManager` 存域 → Python `_get_cookies(domain)` 取）：

| 位置 | 现状 | 需要做什么 |
|---|---|---|
| `LoginActivity.getLoginUrl` L195 | ✅ 已有 `"weibo" -> "https://weibo.com/login.php"` | 不动 |
| `LoginActivity.getPlatformTitle` L243 | ✅ 已有 `"weibo" -> "登录 微博"` | 不动 |
| **`LoginActivity.getMainUrl` L215–228** | ❌ **无 `"weibo"` 分支 → 落到 `else` = `https://www.bilibili.com/`（L227）** | **必须补 `"weibo" -> "https://weibo.com/"`** |
| `LoginActivity.getPlatformUA` L230–237 | `weibo` 走移动 UA | 需实测决定（§7.1） |
| `activity_main.xml` L200–238 / `MainActivity.kt` L221–229 | ❌ **无微博登录按钮** | 新增 `btnLoginWeibo` + 绑定 |

> ⚠️ **既有隐患（Chairman 需知）**：`getMainUrl` 缺 `weibo` 分支时，若用户从任何入口打开微博登录页并在其中走「登录成功 → 302 回 weibo.com」，代码会在登录完成后**把 WebView 导航到 bilibili.com**，导致 `.weibo.com` 域的 cookie 落库不完整。**修这个分支本身就是本次 Kotlin 侧的必要改动**（不是可选项）。

### 6.4 cookie 在 Python 侧的使用方式

- 下载主路径（`/statuses/show`）**不需要 cookie**；`_wb_cookie_header()` 仅在：
  ① 登录用户场景下**加固**请求（附带 `SUB`，降低 432 概率）；
  ② `download_video` 的 yt-dlp 降级分支（`cookiefile`，域必须精确 `weibo.com` —— 同 IG L2655 的「域必须精确匹配请求 host」坑）；
  ③ 访客 cookie 链（`_wb_visitor_cookies`）解锁 B 线 PC 端点。

---

## 7. Kotlin 侧改动点清单（**四处**）

| # | 文件 | 位置 | 改动 | 备注 |
|---|---|---|---|---|
| ① | `res/layout/activity_main.xml` | L237（`btnLoginPixiv` 块）之后、L238 `</LinearLayout>` 之前 | 复制相邻块：`@+id/btnLoginWeibo`、`android:text="微博"`、`textColor="#E6162D"`（微博品牌红） | 纯复制，尺寸/背景沿用 `@drawable/bg_login_btn` |
| ② | `MainActivity.kt` | L228 之后 | `binding.btnLoginWeibo.setOnClickListener { openLogin("weibo") }` | `openLogin`（L231）为平台无关通用实现，零改动 |
| ③ | `LoginActivity.kt` | `getMainUrl` L215–228 | 新增 `"weibo" -> "https://weibo.com/"` | **修既有缺口**（§6.3）：不修则登录后跳 bilibili、cookie 不落域 |
| ④ | `LoginActivity.kt` | `getPlatformUA` L230–237 | 把 `"weibo"` 并入桌面 UA 组（或保持移动 UA，**实测定**） | 登录页 `weibo.com/login.php` 桌面版含扫码/账号密码完整形态；下载侧 UA 由 Python 内固定，与此无关 |

**明确不需要改的**：
- `MainActivity.kt` 产物链 L424–497（无新 `needs_*` 契约，多图走既有 `multiName` L573、单文件走 `path`）；
- `MediaMerger.kt`（微博无合成需求）；
- `PythonBridge.kt`（`analyzeUrl` L62 / `downloadVideo` L73 / `downloadImage` L117 / `detectPlatform` L169 签名全部复用）。

---

## 8. 测试方案

### 8.1 PC 测试台 `tests/wb_harness.py`（参照 `tests/xhs_harness.py` L1–52 结构）

把「改代码 → push → CI 构建 → 装 APK → 手测」压成「改代码 → 回车」。

```
python tests/wb_harness.py probe    <url>   # 只走识别+解析，打印 wid/图片数/视频直链
python tests/wb_harness.py download <url>   # 走完整 _wb_download，落 downloads/
python tests/wb_harness.py regress          # 跑 tests/wb_urls.txt 回归清单
python tests/wb_harness.py bid <bid>        # bid↔mid 互转（离线，验证 §3.4）
```

- 复用 `xhs_harness.load_module()` 的 `importlib.util.spec_from_file_location` 机制（**保证测的就是仓库里那份 downloader.py**）；
- `inject_cookies(mod)` 覆写 `mod._get_cookies`：`tests/cookies_wb.txt` 存在则注入（登录态加固），不存在则**空跑访客模式**（主路径本就不需要 cookie，这点与小红书 harness 不同）；
- 输出目录 `downloads/`，清单 `tests/wb_urls.txt`（图文 9 图 / 单图 / 视频 / 混合 / 长文 / 短链 t.cn / bid 形态 / sinaimg 直链 / 已删除帖 各一条）。

### 8.2 纯函数单测 `tests/test_wb_unit.py`（**无网络依赖**）

| 用例 | 断言 |
|---|---|
| `_wb_bid2mid` | `"RiqoY4sQ5" → "5343913961064173"`（**实测真值**）；`"I8Cbz76ZA" → "4420534131695178"`；边界：7/8/9 位 bid、纯数字 mid |
| `_wb_mid2bid` | 反向回环：`_wb_bid2mid(_wb_mid2bid(x)) == x`；`"5343913961064173" → "RiqoY4sQ5"` |
| `_wb_extract_id` | `weibo.com/2803301701/RiqoY4sQ5`、`weibo.com/2803301701/5343913961064173`、`m.weibo.cn/status/{wid}`、`m.weibo.cn/detail/{wid}`、`weibo.cn/{uid}/{bid}` → 同一 wid；用户主页/话题 → `None` |
| `_wb_orig_url` | `mw2000` → `large`；host `wx3` 保留；`.gif` 扩展名保留；已是 `large` 则幂等 |
| `_wb_pick_video_url` | 优先级 `mp4_720p_mp4 > mp4_hd_mp4 > mp4_ld_mp4 > media_info.stream_url_hd > stream_url`；`page_info=None` → `None` |
| `normalize_url` | 去 tracking 参数；`t.cn` 透传（**不发网络请求**）；非微博链接不受影响 |
| `detect_platform` | status URL → `platform=weibo, is_image=True`；`wx3.sinaimg.cn/...jpg` → `platform=weibo`；`f.video.weibocdn.com/...mp4` → `platform=weibo` |
| `analyze_url` | 形态放行 `success=True`（不触网）；**打桩验证不调微博 API** |
| 源码赋值式断言 | `'Referer": "https://m.weibo.cn/"'` 存在（防盗链）、`"_time.sleep(0.5)"` 存在（逐张间隔）、无轮询重试 | 

> 参照 `tests/test_px_unit.py` L53–60 的「源码断言」风格（Pixiv 单测已证明该手法在本项目可行）。

### 8.3 模拟器 E2E（ADB `127.0.0.1:7555`）

| 步骤 | 验证点 |
|---|---|
| **E1 图文多图** | 9 图帖 → 出 9 张，命名 `wb_{wid} (9文件)_N.jpg`；**逐张原图字节数应为 MB 级**（证明 size 段重写生效，非 1.1 MB 的 `mw2000` 档） |
| **E2 单图** | 1 图帖 → 1 张，文件名 = basename |
| **E3 视频** | 视频帖 → `UD_wb_{wid}.mp4`，`ffprobe`/播放器可见画面；**确认 403 未发生**（Referer 生效） |
| **E4 混合帖** | 图文+视频 → N+1 文件全部落盘，`saveToMediaStore` 按真实扩展名分 MIME |
| **E5 短链** | `t.cn/xxx` → 302 展开 → 正常下载 |
| **E6 bid 形态** | `weibo.com/{uid}/{bid}` → 转换正确（日志打印 wid），与同帖 mid 链接结果一致 |
| **E7 直链** | 粘贴 `wx3.sinaimg.cn/large/xxx.jpg` / `f.video.weibocdn.com/xxx.mp4` → 直链分支带 Referer 下载成功 |
| **E8 长文** | `isLongText=true` 帖 → 正文完整，无 `...全文` 截断 |
| **E9 登录入口** | 点「微博」→ 登录页加载 → 登录 → `adb logcat \| grep python.stdout` 确认 `_wb_cookie_header` 能取到 `SUB`；**重点验证 ③ 修好后不再跳 bilibili** |
| **E10 失败路径** | 已删除帖（如 `id=5000000000000000`）→ 友好提示「微博不存在」，日志分类正确，无死锁、无 HTML 假产物 |
| **E11 回归** | B站 / 小红书 / 抖音 / YouTube / X / TikTok / IG / Pixiv / 微信图文 各跑一次：重点核对 `detect_platform` 前置特判顺序、`download_image` 分流顺序、`download_video` if/elif 链 |

---

## 9. 风险清单与降级策略

| # | 风险 | 等级 | 处置 |
|---|---|---|---|
| **R1** | **访客高频请求撞 HTTP 432**（`container/getIndex` 实测 432、0 字节；主路径 `/statuses/show` 实测未触发但同属一个 WAF） | **高** | ① 主路径**只打 1 次 show**（+ 必要时 1 次 extend）；② 逐张 `sleep(0.5)`；③ **不做任何外层轮询重试**（对齐 IG L2667–2670 收紧策略）；④ 432/非 JSON → 立即 `return None` 交降级链 + 分类日志；⑤ 可选加固：登录 cookie / 访客 cookie 链 |
| **R2** | **`sinaimg.cn` / `weibocdn.com` 无 Referer → 403** | **高** | §3.3：全链路（图片 + 视频 + 直链分支）统一带 `Referer: https://m.weibo.cn/`；单测源码断言 |
| **R3** | **域名表漏 `sinaimg.cn` / `weibocdn.com`**（非 `weibo.com` 子串）→ 直链走通用路径 403 | **高** | §4.3 单独注册 + `download_image` 分流（同 Pixiv `pximg.net` 坑，设计 §4.2） |
| **R4** | **识别阶段死锁**（无 cookie 调微博 API 必失败 → `btnDownload` 永不 enable） | **高** | §4.4 形态放行（YouTube L3195 / TikTok L3227 / IG L3251 / Pixiv L3265 同范式） |
| **R5** | **Visitor System 拦截页伪装成 200**（无 Referer 实测返回 200 + HTML）→ 被当成成功、把 HTML 存成 `.jpg` | **高** | `_wb_api_show` 首字符判 `{`；`_wb_fetch_bytes` 魔数校验；**下载侧透传禁止**（§9.1） |
| **R6** | **`getMainUrl` 缺 weibo 分支** → 登录后跳 bilibili，cookie 不落域（**既有隐患**） | **高** | §7.1 ③ 必修 |
| **R7** | 接口改版：`/statuses/show` 字段/端点变更（非官方文档） | 中 | `_wb_api_show` 统一入口 + `ok`/`errno` 校验 + `[weibo]` 日志可观测；B 线（visitor cookie + PC ajax）/ yt-dlp 为备案 |
| **R8** | 视频直链**带 `Expires` 签名** → 过期即 403 | 中 | 即取即下（同会话内）；视频不并发、不跨任务缓存 URL |
| **R9** | **403 与游客视频**（部分帖视频对访客不下发 `urls`，只有 `page_info.page_url` 外链） | 中 | `_wb_pick_video_url` 返回 `None` → 判「无直链」→ 降级 yt-dlp；日志分类「需登录/无直链」 |
| **R10** | 混合帖 / 多于 9 图 / GIF 原图 / 仅粉丝可见帖 未实测 | 中 | 管线按 `pics` 长度与扩展名自适应；列为开放项（§10），E4 实机补验 |
| **R11** | 长文本 `longTextContent` 是 HTML | 低 | 仅用于 title/文案；不参与落盘 |
| **R12** | t.cn 短链被复用成非微博落地页（实测有落到 `page.star.weibo.com` 等） | 低 | 展开后仍用 `_wb_extract_id` 校验落地页形态；不匹配 → 友好提示，不硬下 |
| **R13** | 微博 PC 域 cookie 未落（WebView 只登了 `m.weibo.cn`） | 低 | `_wb_cookie_header` 三域 fallback（`weibo.com` → `m.weibo.cn` → `weibo.cn`） |

### 9.1 yt-dlp 兜底边界（明确划定）

| 入口 | 降级策略 | 理由 |
|---|---|---|
| `download_video` 微博分支 | `_wb_download` 成功 → 收；`None` → **降级通用 yt-dlp**（`WeiboIE` 支持 `weibo.com/{uid}/{bid}` 与 `m.weibo.cn/detail/*`，PC 环境可用） | 与 IG L3525 / Pixiv L3542 完全同构 |
| `download_image` 微博分支 | `_wb_download` 成功 → 收；失败 → **短路，不透传通用图片提取**（同 Pixiv L4178–4184 的教训：status 页 HTML 是 JS 壳，`extract_images_from_page` L4293 会把 HTML/无效 og:image 存成假图） | 微博 status 页实测**无服务端渲染**（`m.weibo.cn/detail` 9606 B JS 壳，无 `render_data`）→ 透传必产假产物 |
| 直链（`sinaimg.cn` / `weibocdn.com`） | 失败 → 短路（必须带 Referer，通用路径做不到） | §3.3 |

---

## 10. 实施步骤（Coder）

### 批 1 · Python 侧（`downloader.py` 单文件）
- **T1.1** 新建「微博专属管线」段，插在 Pixiv 段末尾（L3048）与 TikTok 段（L3051）之间：`_wb_log` / `_wb_bid2mid` / `_wb_mid2bid` / `_wb_extract_id` / `_wb_expand_short` / `_wb_orig_url` / `_wb_cookie_header` / `_wb_visitor_cookies` / `_wb_api_show` / `_wb_api_longtext` / `_wb_fetch_bytes` / `_wb_pick_video_url` / `_wb_download`（§5）。
- **T1.2** `normalize_url`（L1525）加微博归一分支（§4.2）。
- **T1.3** `analyze_url`（L3160，末尾 L3287 之后）加微博形态放行（§4.4）。
- **T1.4** `detect_platform`（L4322）域名表补 `t.cn`/`sinaimg.cn`/`weibocdn.com`/`sina.cn`（L4333）+ 微博前置特判（§4.3）。
- **T1.5** `download_video`（L3489）在 Pixiv 分支（L3542–3559）之后加 `elif "weibo.com" in domain or "weibo.cn" in domain or "t.cn" in domain:` → `_wb_download` 失败再降级通用 yt-dlp。
- **T1.6** `download_image`（L4160）在 Pixiv 分支（L4174–4184）之后加微博前置分流（含 `sinaimg.cn`/`weibocdn.com` 直链），失败**短路**（§9.1）。
- **T1.7** `tests/test_wb_unit.py` 纯函数单测（§8.2）；`tests/wb_harness.py` + `tests/wb_urls.txt`（§8.1）。

### 批 2 · Kotlin 侧（四处，§7）
- **T2.1** `activity_main.xml` 新增 `btnLoginWeibo`（L237/238 之间）。
- **T2.2** `MainActivity.kt` L228 后绑定 `openLogin("weibo")`。
- **T2.3** `LoginActivity.kt getMainUrl` 补 `"weibo" -> "https://weibo.com/"`（**既有隐患修复**）。
- **T2.4** `LoginActivity.kt getPlatformUA` 按 E9 实测结果决定 weibo 是否并桌面 UA 组。

### 批 3 · 端到端验收（模拟器 ADB `127.0.0.1:7555`）
- **T3.1–T3.11** 执行 §8.3 的 E1–E11（图文多图 / 单图 / 视频 / 混合 / 短链 / bid / 直链 / 长文 / 登录 / 失败路径 / 全平台回归）。

---

## 11. 开放项（实施前/后确认，均不阻塞开工）

1. **GIF 帖原图**：size 段重写为 `large` 后 gif 是否正确返回（pid 尾即 `.gif`）——E1 扩展一条 gif 样例实测。
2. **超过 9 图的 `pics` 长度**（微博最多 18 图）——取一条 18 图帖确认 `pics` 是否全量。
3. **访客 cookie 链是否纳入首发**（`_wb_visitor_cookies`）：主路径零 cookie 已够用，B 线可后置；仅当 R1 的 432 在真机高发时启用。
4. **`getPlatformUA` 的 weibo 取值**（桌面 vs 移动）——E9 实测登录页渲染与登录成功率后定。
5. **仅粉丝可见 / 付费 / 部分可见帖**（`visible.type != 0`）的访客行为 —— 影响文案，不影响管线结构。
6. **微博直播 / 多视频帖**（`page_info.type` 非 `video`）是否覆盖 —— 建议不覆盖，降级 yt-dlp。

---

**结论**：接口选型确定为 **`m.weibo.cn/statuses/show?id={wid}`**（实测零 cookie 可得完整 mblog；weibo.com PC ajax 被 Sina Visitor System 拦截、`container/getIndex` 实测 432，均不作主路径）；图片原图规则为 **`pics[].large.url` 的 size 段 `mw2000` → `large`**（实测 1.12 MB → 3.64 MB，`large` 与 `original` 等价）；视频取 **`page_info.urls.mp4_720p_mp4`**（实测 22.4 MB / `ftyp`）；**`sinaimg.cn` 与 `weibocdn.com` 无 Referer 一律 403**（实测矩阵），必须同 `i.pximg.net` 一样全链路带 Referer。核心风险集中在 **432 风控**、**防盗链 Referer**、**域名表漏注册**、**识别死锁**、**Visitor System 拦截页伪装 200** 五项，均已给出明确处置。Kotlin 侧仅四处改动，且其中一处（`getMainUrl` 缺 weibo 分支）是**既有隐患的修复**；产物链与 `MediaMerger` **零改动**。

**方案已经可以进入实施阶段**（开放项 1–6 均为可后置确认项，不阻塞批 1 / 批 2 开工）。