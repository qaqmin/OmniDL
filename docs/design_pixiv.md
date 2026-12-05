<!-- OmniDL - Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL> -->
# Pixiv 平台接入架构设计

> 项目：universal-downloader（OmniDL） · 仓库 `qaqmin/OmniDL` · 模块 `standalone-android`（`com.min0777.universaldownloader`）
> 现状：已支持 B站 / 小红书 / 抖音 / 元宝 / YouTube / Instagram / Twitter / 微博 / TikTok / 微信图文 / 91porna / missav / avbebe 等
> 形态基准：**Instagram 段（downloader.py 2416–2707）** 为最新、最完整的平台模板（含多图 API 管线）
> 本文件为**架构设计**，不含实现。

---

## 1. 接口选型：Web API vs AppAPI ★核心决策

### 1.1 对比

| 维度 | **Web API**（`www.pixiv.net/ajax/...`） | **AppAPI**（`app-api.pixiv.net`） |
|---|---|---|
| 认证方式 | `PHPSESSID` cookie（WebView 登录**天然获得**） | OAuth 2.0 Bearer（`refresh_token` 需**长期持久化 + 定期刷新**） |
| 与现有架构契合度 | **零阻抗** —— 直接复用现有 cookie 链路（`LoginActivity` WebView → `CookieManager` → `_get_cookies(domain)` → 注入） | **新增架构面** —— 需新增 token 存储、refresh 调度、失效重登流程；现有 13 个平台**无一**走 token |
| 端点覆盖 | `/ajax/illust/{id}`（详情）、`/ajax/illust/{id}/pages`（多图）、`/ajax/illust/{id}/ugoira_meta`（动图） | `/v1/illust/detail`、`/v1/ugoira/metadata` |
| 返回结构 | `{"error":false,"message":"","body":{...}}` | 官方 app 结构，字段更聚合 |
| 稳定性 | 多年稳定（pixiv 前端自身依赖，非官方文档） | 官方 app 接口；但依赖公开 client_id/secret 常量，可能被轮换 |
| 附加成本 | 无 | 曾需 `X-Client-Time`/`X-Client-Hash` 头（部分端点），且 R-18 有额外策略 |

### 1.2 结论：**采用 Web API**

**理由（决定性）**：
1. **架构对齐是决定性因素** —— 现有全平台统一走「WebView 登录 → cookie → Python 注入」，Web API 用 `PHPSESSID` 完全落到这条链路上，**零新增架构面**；AppAPI 需要引入 OAuth token 生命周期管理（存储/刷新/失效），这是项目中**不存在的新范式**，风险与工作量都远超收益。
2. **端点覆盖充分** —— `/ajax/illust/{id}` + `/pages` + `/ugoira_meta` 三端点即可覆盖单图 / 多图 / ugoira 全部目标场景。
3. **与 Instagram 管线同构** —— Instagram 的 `_ig_media_info_download`（2445–2557）已证明「cookie + 页面/API 取 ID + 逐项直链下载 + 魔数校验」这条链路在本项目里跑得通，Pixiv 可**逐段复刻**。

> AppAPI 作为**已知备选**记录：若未来 Web API 端点发生破坏性变更且难以跟进，再评估迁移（迁移成本 = 新增 token 管理层）。

---

## 2. 现有形态基准（代码核实）

| 位置 | 现有实现 | Pixiv 复用方式 |
|---|---|---|
| `_get_cookies(domain)` 54 | → `MyApp.getCookiesSafe` → `cm.getCookie("https://$domain")` | 复用（**注意域**） |
| `_ig_cookie_header` 2436 | 双域 fallback（`instagram.com` → `www.instagram.com`） | **同款 `_px_cookie_header`** |
| `_ig_media_info_download` 2445–2557 | 多图模板：cookie 检查 → headers（UA/Cookie/Referer/X-IG-App-ID）→ 抽 ID → API → 遍历 carousel 逐项下载 → **魔数校验**（JPEG/PNG/WEBP/MP4）→ 进度回调 → `sleep(0.5)` → 返回 `files` | **Pixiv 多图逐段对齐** |
| `_ig_download` 2560–2707 | 专管线：cookie 注入双保险 → yt-dlp / API 主路径 → 产物收集 → `_safe_json{files,needs_remux,...}`；异常 `return None` | 同款结构 |
| `_pick_newest_by_template` 3036 | 按前缀 + mtime 收集产物 | `UD_px_` 前缀 |
| `_has_ffmpeg` 3022 | Chaquopy **无**系统 ffmpeg | ugoira 合成**不能**在 Python 侧做 |
| `MediaMerger.remux / remuxSingleTs` | Kotlin 侧 FFmpegKit（`ffmpeg-kit-main-16k.aar`）执行任意 ffmpeg 命令 | **新增 `assembleUgoira`** |
| `MainActivity:391–433` | `needs_remux` 分支：size≥2 → `remux`；size==1 且 `.ts` → `remuxSingleTs` | **新增 ugoira 分支（第 4 分支）** |
| `detect_platform` 3885–3919 | 域名表 + **平台前置特判**（Instagram 3911–3914：`/p/` `/tv/` → `is_image:True`） | **加 Pixiv 特判** |
| `download_image` 3770 / 3908 附近 | 前置分流（微信 → `_wx_download`；Instagram → `_ig_download`） | **加 Pixiv 分流** |
| `LoginActivity` 四 when 表 129/150/161/168 | getLoginUrl / getMainUrl / getPlatformUA / getPlatformTitle | **各加分支** |
| `MainActivity:221–225` + `activity_main.xml:125–193` | 7 个登录按钮接线 | **加 btnLoginPixiv** |

---

## 3. 总体架构

### 3.1 数据流

```
用户粘贴 pixiv.net/artworks/{id}（或 /en/artworks/{id}、member_illust.php?illust_id=）
        │
        ▼
detect_platform  →  {"platform":"pixiv", "is_image": True}       [新增前置特判]
        │              （pixiv 作品 URL 非图片直链，但内容多为图片 →
        │                置 is_image=True 让前端走 download_image，
        │                再由 download_image 分流进 _px_download；
        │                与 Instagram 3911–3914 同款处理）
        ▼
normalize_url    →  去语言前缀 / 旧格式归一 / 去追踪参数          [新增分支]
        │
        ▼
analyze_url      →  形态放行：_px_extract_id 命中即 success:True   [新增分支]
        │              （绝不在识别阶段调 pixiv API —— 无 cookie 必失败 → 死锁）
        ▼
download_image / download_video → 分流 _px_download              [两处前置分流]
        │
        ▼
_px_download
    ├─ cookie 检查（无 cookie 走公开兜底，失败给友好提示）
    ├─ GET /ajax/illust/{id}                → illustType / pageCount / title / userName
    ├─ illustType == 2（ugoira）→ _px_ugoira(...)
    │     ├─ /ajax/illust/{id}/ugoira_meta → originalSrc(zip) + frames[{file,delay}]
    │     ├─ 下载 zip（Referer）→ zipfile 解压到 dl_dir/UD_px_{id}_ugoira/
    │     ├─ 生成 concat list（每帧 file + duration=delay/1000）
    │     └─ return {needs_ugoira:true, ugoira_list:<path>, files:[帧...]}
    ├─ pageCount == 1 → /ajax/illust/{id} 的 urls.original 单张下载
    └─ pageCount > 1  → /ajax/illust/{id}/pages 逐张下载
          （命名 UD_px_{id}_p{n}.{ext}；魔数校验；逐张 progress；sleep(0.5)）
        │
        ▼
Kotlin MainActivity
    ├─ needs_ugoira → MediaMerger.assembleUgoira(list, out) → saveToMediaStore   [新增分支]
    └─ 多图 → 现有落盘链（`multiName(filename, n)`）
```

### 3.2 新增函数清单（Python 侧，新建「Pixiv 专属管线」段）

建议置于 Instagram 段（2416–2707）之后，与现有「按平台分段 + 段首注释块」风格一致。

| 函数 | 职责 | 形态基准 |
|---|---|---|
| `_px_log(msg)` | `print(f"[pixiv] {msg}", flush=True)` → logcat（tag `python.stdout`） | `_ig_log` 2422 |
| `_px_extract_id(url)` | `/artworks/{id}`、`/en/artworks/{id}`、`member_illust.php?...illust_id={id}` → illust id；否则 None | `_ig_extract_id` 2429 |
| `_px_cookie_header()` | 双域 fallback：`_get_cookies("pixiv.net")` → 空则 `_get_cookies("www.pixiv.net")` | `_ig_cookie_header` 2436 |
| `_px_api(path)` | 统一 getter：UA + `Cookie` + **`Referer: https://www.pixiv.net/`** + `X-Requested-With: XMLHttpRequest`；解析 `{"error":false,"body":...}`，`error==true` 记日志返回 None | 新增（`_ig_media_info_download` 的 headers 部分 2464–2472） |
| `_px_fetch_bytes(url, referer=...)` | 带 Referer 的二进制下载 + **魔数校验**（JPEG `\xff\xd8` / PNG `\x89PNG` / WEBP `RIFF` / mp4 `ftyp`） | `_ig_media_info_download` 2535–2547 |
| `_px_download(url, dl_dir, cb, base_opts)` | 主入口：cookie → 详情 → 分流（ugoira / 单图 / 多图）→ `_safe_json` | `_ig_download` 2560 |
| `_px_ugoira(illust_id, dl_dir, cb)` | ugoira 链（§4.3） | 新增 |

### 3.3 Python 返回契约

```python
# 多图 / 单图（对齐 _ig_download 的返回形态）
_safe_json({
    "success": True,
    "files": files,                      # 绝对路径列表
    "filename": f"px_{illust_id} ({len(files)}图)" if len(files) > 1 else os.path.basename(files[0]),
    "path": files[0],
    "needs_remux": False,
    "size_mb": round(total / (1024*1024), 2),
    "platform": "pixiv",
    "title": work_title,
})

# ugoira（新增 needs_ugoira 契约）
_safe_json({
    "success": True,
    "files": frames,                     # 解压出的帧文件（合成失败时保底可见）
    "filename": f"px_{illust_id}_ugoira",
    "path": frames[0],
    "needs_ugoira": True,                # ← Kotlin 新分支开关
    "ugoira_list": list_file_path,       # concat demuxer 清单（含 per-frame duration）
    "ugoira_frames": len(frames),
    "platform": "pixiv",
})
```

---

## 4. 关键设计点

### 4.1 ⚠️ 防盗链：`i.pximg.net` 强制 Referer（**本平台第一大坑**）

pixiv 图片 CDN `i.pximg.net` **强校验 `Referer: https://www.pixiv.net/`，缺失即 403**（业界最著名的图片防盗链之一）。

**落地点**：
- `_px_api` 请求 `www.pixiv.net/ajax/...` 时带 Referer（pixiv 自身 AJAX 也校验来源）；
- `_px_fetch_bytes` 下载 `i.pximg.net/**` 时**必须**带 `Referer: https://www.pixiv.net/` + 桌面 UA；
- **ugoira zip**（`i.pximg.net/img-zip-ugoira/...`）同样需要 Referer。

### 4.2 ⚠️ 域名表必须含 `pximg.net`（独立于 `pixiv.net`）

`i.pximg.net` **不含 `pixiv.net` 子串**（是 `pximg.net`）。若只注册 `pixiv.net`：
- 用户粘贴图片直链 `https://i.pximg.net/img-original/img/.../123_p0.jpg` → `detect_platform` 匹配不到 pixiv → 走通用 `download_image` → **不带 Referer → 403**。

**故域名表加**：`"pixiv": ["pixiv.net", "pximg.net", "pixiv.me"]`，并在 `download_image` 里把 `pximg.net` 直链一并分流到 `_px_download`（由其内部对直链走「带 Referer 的 `_px_fetch_bytes`」路径）。

> 注意 `pximg.net` 不是 `pixiv.net` 的子串，二者需**分别列出**。

### 4.3 ugoira（动图）合成链 —— 跨 Python/Kotlin 的新增面

**ugoira 本质**：pixiv 的动图是「**zip 包**（多张 jpg/png 帧）+ 每帧独立延迟（ms）」的封装，需下载 zip → 解压 → 按帧延迟合成视频/GIF。

**为什么必须跨语言**：`_has_ffmpeg()`（3022）确认 **Chaquopy 内无系统 ffmpeg**，而项目已有 Android 侧 `FFmpegKit`（`ffmpeg-kit-main-16k.aar`，`MediaMerger` 已在用）。故：

**Python 侧**（`_px_ugoira`）：
1. `GET /ajax/illust/{id}/ugoira_meta` → `body.originalSrc`（zip URL）+ `body.frames`（`[{file:"000000.jpg", delay:100}, ...]`）
2. 下载 zip（**带 Referer**）到 `dl_dir`
3. `zipfile` 解压到 `dl_dir/UD_px_{id}_ugoira/`（`zipfile` 是 Python 标准库，Chaquopy 可用）
4. **生成 concat demuxer 清单**（保真每帧延迟）：
   ```
   file '/abs/path/000000.jpg'
   duration 0.100
   file '/abs/path/000001.jpg'
   duration 0.100
   ...
   file '/abs/path/0000NN.jpg'      ← 末尾重复最后一帧（concat demuxer 要求，否则末帧时长被丢弃）
   ```
5. 返回 §3.3 的 ugoira 契约（`needs_ugoira: true` + `ugoira_list` + `files`）

**Kotlin 侧**（`MediaMerger.assembleUgoira(listPath, outPath, onProgress)`）：
```kotlin
// 主路径：concat demuxer（保真 per-frame duration）
FFmpegKit.execute(
  "-y -f concat -safe 0 -i \"$listPath\" " +
  "-c:v libx264 -pix_fmt yuv420p -movflags +faststart -r 30 \"$outPath\""
)
// 降级：固定帧率（丢弃精确延迟）
" -framerate 10 -i \"$dir/%06d.jpg\" -c:v libx264 -pix_fmt yuv420p ..."
```
- 输出 `.mp4`（与项目现有产物一致，`saveToMediaStore` 可直接落 Download/）；
- **GIF 备选**：`-loop 0` 出 gif，但体积大、项目现有 MediaStore 链路以视频为主 → **A 线出 mp4**，GIF 列为开放项。
- **失败兜底**：断言合成失败时**保留解压帧**（`files` 已返回），日志提示「动图合成失败，已保留 N 张帧图」——不让用户零产出。

**MainActivity 接入点**（391–433 之间新增第 4 分支）：
```
if (needs_ugoira && ugoira_list 非空) → MediaMerger.assembleUgoira(list, out) → saveToMediaStore
else if (needs_remux && size>=2) ... （现有 B站）
else if (needs_remux && size==1 && .ts) ... （现有 HLS）
else → 现有落盘链
```

### 4.4 `normalize_url` 归一规则

```python
if "pixiv.net" in netloc:
    # /en/artworks/{id}、/{lang}/artworks/{id} → 去语言前缀
    m = re.search(r'pixiv\.net/(?:[a-z]{2}/)?artworks/(\d+)', url)
    if m:
        return f"https://www.pixiv.net/artworks/{m.group(1)}"
    # 旧格式 member_illust.php?mode=medium&illust_id={id} → artworks
    qs = parse_qs(parsed.query)
    iid = qs.get("illust_id", [None])[0]
    if iid and iid.isdigit():
        return f"https://www.pixiv.net/artworks/{iid}"
    return url   # 主页/搜索/tag 等透传
```
去 `?utm_*`/分享追踪串同 Instagram 做法。

### 4.5 `analyze_url` 形态放行（必须，非风格问题）

```python
# Pixiv：识别阶段不调 pixiv API（无 cookie 必失败 → btnDownload 永不 enable
# → 下载阶段专管线死锁不可达）。识别只确认 /artworks/{id} 形态即放行。
if "pixiv.net" in domain:
    iid = _px_extract_id(url)
    if iid:
        return _safe_json({
            "success": True, "title": f"px_{iid}"[:200], "duration": 0,
            "uploader": "", "thumbnail": "", "formats_count": 1, "ext": "mp4",
        })
```
> 这与 `youtube`（2549–2561）、`instagram`（2903）、抖音/西瓜（2601–2602）的既有结论完全一致，是本项目的通用范式。

### 4.6 风控约束（对齐 Instagram 已落地的收紧策略）

| 约束 | 实现 |
|---|---|
| 逐张间隔 | 多图逐张 `sleep(0.5)`（对齐 `_ig_media_info_download` 2556） |
| 不高频重试 | 单次失败即 `return None`，**不做外层轮询重试** |
| 降级链 | ① cookie 主路径 → ② 无 cookie 公开作品兜底 → ③ 友好提示 |
| 失败分类日志 | 需登录（`error:true` + 登录相关）/ 作品不存在（404）/ R-18 未登录 / 网络 |

---

## 5. 登录入口接线

### 5.1 `LoginActivity.kt` 四 when 表

| 表 | 行 | 新增分支 |
|---|---|---|
| `getLoginUrl` | 129–148 | `"pixiv" -> "https://accounts.pixiv.net/login.php"` |
| `getMainUrl` | 150–159 | `"pixiv" -> "https://www.pixiv.net/"`（主域导航确保 cookie 落库） |
| `getPlatformUA` | 161–166 | 并入桌面 UA 组（`"xiaohongshu","douyin","yuanbao","youtube","instagram","pixiv"`） |
| `getPlatformTitle` | 168–177 | `"pixiv" -> "登录 Pixiv（可选，登录后可下载 R-18 / 需登录作品）"` |

### 5.2 btnLoginPixiv 接线（四处同批）

| # | 文件 | 位置 | 改动 |
|---|---|---|---|
| ① | `res/layout/activity_main.xml` | 登录按钮区末尾（Instagram 之后） | 复制相邻块：`@+id/btnLoginPixiv`、`android:text="Pixiv"`、`android:textColor="#0096FA"`（Pixiv 品牌蓝） |
| ② | `MainActivity.kt` | 221–225 登录按钮组末尾 | `binding.btnLoginPixiv.setOnClickListener { openLogin("pixiv") }` |
| ③ | `LoginActivity.kt` | `getLoginUrl` / `getMainUrl` | 见 §5.1 |
| ④ | `LoginActivity.kt` | `getPlatformUA` / `getPlatformTitle` | 见 §5.1 |

> `MyApp.getCookiesSafe`、`openLogin` 为平台无关通用实现，**零改动**。

### 5.3 ⚠️ 登录风险评估（需实机验证，不可假设）

pixiv 登录页（`accounts.pixiv.net/login.php`）含 **reCAPTCHA / 人机验证**。WebView 内的 reCAPTCHA 通过率受 Google 对 WebView 的风控影响，**与抖音/元宝的「网页内登录弹窗」场景不同**。

**缓解与兜底**：
- 用**桌面 UA**（对齐 Instagram/YouTube）—— 桌面渲染更完整，降低被识别为嵌入浏览器；
- 保留 `setAcceptThirdPartyCookies(true)`（`LoginActivity:67` 已开）—— reCAPTCHA 是跨域 iframe，**必须**开；
- **若 WebView 内 reCAPTCHA 不可用**：兜底方案为「引导用户从已登录的浏览器导出 `PHPSESSID` 粘贴到 App」（需新增一个输入入口）—— **列为开放项**，先按 WebView 方案实施并实测。

---

## 6. 实施步骤（Coder）

### 批 1 · Python 侧（`downloader.py` 单文件）
- **T1.1** 新建「Pixiv 专属管线」段（置于 Instagram 段 2707 之后）：`_px_log` / `_px_extract_id` / `_px_cookie_header` / `_px_api` / `_px_fetch_bytes` / `_px_ugoira` / `_px_download`（§3.2–§3.3）。
- **T1.2** `normalize_url` 加 Pixiv 归一分支（§4.4）。
- **T1.3** `analyze_url` 加 Pixiv 形态放行分支（§4.5）。
- **T1.4** `detect_platform` 域名表加 `"pixiv": ["pixiv.net", "pximg.net", "pixiv.me"]` + **Pixiv 前置特判**（作品 URL → `is_image: True`，对齐 Instagram 3911–3914）。
- **T1.5** `download_video` 加 `elif "pixiv.net" in domain:` 路由（专管线优先、失败降级）。
- **T1.6** `download_image` 加 Pixiv 前置分流（覆盖 `pixiv.net` 作品链接 **与** `pximg.net` 直链）。
- **T1.7** 纯函数单测（参照 `a530de4` Instagram 单测风格，无网络依赖）：`_px_extract_id` 各形态、`normalize_url` 归一、直链识别。

### 批 2 · Kotlin 侧
- **T2.1** `MediaMerger.assembleUgoira(listPath, outPath, onProgress)`：FFmpegKit concat 主路径 + 固定帧率降级（§4.3），返回 `String?`（与 `remux` 同契约）。
- **T2.2** `MainActivity` 产物链新增 ugoira 分支（§4.3 接入点，插在现有 `needs_remux` 分支之前）。
- **T2.3** 登录接线四处同批（§5.1–§5.2）。

### 批 3 · 端到端验收（模拟器 ADB `127.0.0.1:7555`）
- **T3.1 登录**：点「Pixiv」→ WebView 加载 pixiv 登录页 → **重点验证 reCAPTCHA 是否可过** → btnDone → Toast cookie 非空 → `adb logcat | grep python.stdout` 确认 `_px_log` 能取到 `PHPSESSID`。
- **T3.2 单图**：`/artworks/{id}`（pageCount=1）→ 出 1 张原图，**验证 403 未发生**（Referer 生效）。
- **T3.3 多图**：`/artworks/{id}`（pageCount>1）→ 出 N 张，命名 `px_{id} (N图)`，逐张进度正确。
- **T3.4 ugoira**：`/artworks/{id}`（illustType=2）→ zip 下载 → 解压帧 → **FFmpegKit 合成 mp4** → `saveToMediaStore` 落 Download/；**故意破坏 list 验证失败兜底保留帧**。
- **T3.5 `pximg.net` 直链**：直接粘贴 `i.pximg.net/.../xxx_p0.jpg` → 下载成功（验证域名表与 Referer 分流）。
- **T3.6 未登录降级**：清 cookie → R-18 / 需登录作品 → **友好提示**，日志分类正确，无死锁。
- **T3.7 回归**：YouTube / B站 / 抖音 / 小红书 / X / TikTok / Instagram / 微信图文 各跑一次，重点核对 `detect_platform` 前置特判顺序、`download_image` 分流顺序、`download_video` if/elif 链。

---

## 7. 风险清单

| # | 风险 | 等级 | 处置 |
|---|---|---|---|
| 1 | **`i.pximg.net` 无 Referer → 403** | **高** | §4.1 全链路带 `Referer: https://www.pixiv.net/` |
| 2 | **域名表漏 `pximg.net`**（非 `pixiv.net` 子串）→ 直链走通用路径 403 | **高** | §4.2 单独注册 + 分流 |
| 3 | **WebView 内 reCAPTCHA 不可过**（登录入口失效） | **高** | §5.3 桌面 UA + 第三方 cookie；兜底为手动提供 `PHPSESSID`（开放项） |
| 4 | **识别阶段死锁**（无 cookie 调 API 必失败） | **高** | §4.5 形态放行（项目既有范式） |
| 5 | ugoira 合成需跨语言（Python 无 ffmpeg） | 中 | §4.3 Python 出 concat + Kotlin FFmpegKit 合成；失败保留帧 |
| 6 | concat demuxer 末帧 duration 丢失 | 中 | 清单末尾重复最后一帧（§4.3 已注明） |
| 7 | Web API 端点字段变更（非官方文档） | 中 | `_px_api` 统一入口 + `error` 字段校验 + 日志可观测；AppAPI 为备案（§1.2） |
| 8 | R-18 / 需登录作品未登录时行为 | 中 | 友好提示 + 日志分类（§4.6） |
| 9 | 多图数量多导致耗时/风控 | 低 | 逐张 `sleep(0.5)` + 逐张进度上报 |
| 10 | `/en/`、旧 `member_illust.php` 格式残留 | 低 | §4.4 `normalize_url` 归一 |

---

## 8. 开放项（实施前/后确认）

1. **ugoira 输出格式**：A 线出 **mp4**（走现有 MediaStore 视频链）；是否需要同时出 **GIF**？（GIF 体积大，需另立落盘路径）
2. **reCAPTCHA 兜底**：若 WebView 实测不可过，是否接受「手动粘贴 `PHPSESSID`」的备用入口？
3. **R-18 内容策略**：是否在 UI 上做提示/过滤（项目内已有 91porna/missav/avbebe 等成人平台，策略上无额外限制，仅需确认）。
4. **漫画（illustType=1）多页**：与普通多图同管线处理即可，是否需要额外命名区分（如 `manga` 标记）。

---

**结论**：接口选型确定为 **Web API**（`PHPSESSID` cookie 与现有 13 平台架构零阻抗，AppAPI 的 OAuth token 管理是项目不存在的新范式，收益不抵成本）；覆盖单图 / 多图 / ugoira 三类；核心风险集中在 **pximg 防盗链 Referer**、**域名表须含 `pximg.net`**、**WebView 内 reCAPTCHA** 三项，均已给出明确处置；ugoira 合成沿用项目既有「Python 出中间产物 + Kotlin FFmpegKit 合成」分工，新增 `MediaMerger.assembleUgoira` 与一个产物链分支。

**方案已可进入实施阶段**（开放项均为可后置确认项，不阻塞批 1/批 2 开工）。