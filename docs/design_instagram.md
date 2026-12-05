<!-- OmniDL - Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL> -->
# Instagram 平台接入架构设计（A 线：单账号 + yt-dlp 管线）

> 项目：universal-downloader（OmniDL） · 仓库 `qaqmin/OmniDL`
> 范围：① Instagram 图片 + 视频原生下载（单帖 / Reels）② instagram.com WebView 登录入口
> 形态基准：既有 YouTube 特化层（`_yt_download` + `_yt_cookie_header` + 四 when 表登录接线）
> 本文件为**架构设计**，不含实现。

---

## 0. 已确认的既有形态（代码核实）

### Python 侧：`standalone-android/app/src/main/python/downloader.py`

| 函数 | 行号 | 现有形态 | Instagram 需要 |
|---|---|---|---|
| `_get_cookies(domain)` | 54–60 | → `MyApp.getCookiesSafe(domain)` → `cm.getCookie("https://$domain")` | 复用（注意域） |
| `_cookies_file(domain)` | 1495–1512 | 写 Netscape cookie 文件（domain 字段=入参） | 复用（**domain 必须精确匹配请求 host**，见 §3.2） |
| `_yt_cookie_header()` | 2321–2326 | `_get_cookies("youtube.com")` → 空则 `m.youtube.com`（**双域 fallback**） | **同款新建 `_ig_cookie_header()`** |
| `_yt_download(...)` | 2329–2405 | 专管线模板：log → opts → cookie 注入 → format 链 → retries → `YoutubeDL.extract_info` → `_pick_newest_by_template` → `_safe_json`；异常 `return None` 作降级信号 | **同款新建 `_ig_download(...)`** |
| `_ytdlp_base_opts()` | 2500–2509 | quiet/no_warnings/UA | 复用 |
| `normalize_url(url)` | 1517–1558 | 各平台 URL 改写 | **加 Instagram 分支** |
| `analyze_url(url)` | 2514–2702 | 平台「**形态放行**」：识别阶段不跑 yt-dlp，只确认链接形态即返回 `success:True` | **加 Instagram 分支** |
| `download_video(url, cb)` | 2800–… | 平台路由 `if/elif` 链：YouTube→`_yt_download` 失败降级通用 | **加 Instagram 分支** |
| `detect_platform(url)` | 3494–3523 | 平台域名表 | ✅ **已含 `"instagram": ["instagram.com"]`**，无需改 |
| `download_image(url)` | 3424–3462 | 图片直链；微信整页链接**前置分流**到 `_wx_download` | **加 Instagram 前置分流**（见 §2.5） |
| `_wx_download` | 1726–1808 | 多文件返回范本：`files: [...]` + `filename: "wx_xxx (N文件)"` + `size_mb` 汇总 | **多图返回参考** |

### Kotlin 侧

| 位置 | 现有 | Instagram 需要 |
|---|---|---|
| `MyApp.kt:23–36` `getCookiesSafe(domain)` | `cm.getCookie("https://$domain")`，主线程 + 2s latch | 复用（域参数注意） |
| `MainActivity.kt:221–225` | 5 个 `binding.btnLoginXxx.setOnClickListener { openLogin("xxx") }` | **加 1 行** |
| `MainActivity.kt:228–233` `openLogin(platform)` | `Intent(LoginActivity).putExtra("platform", platform)` | 复用，无需改 |
| `LoginActivity.kt:129–148` `getLoginUrl` | when 表① | **加分支** |
| `LoginActivity.kt:150–159` `getMainUrl` | when 表②（主域导航确保 cookie 记录） | **加分支** |
| `LoginActivity.kt:161–166` `getPlatformUA` | when 表③（桌面 UA 组） | **加分支** |
| `LoginActivity.kt:168–177` `getPlatformTitle` | when 表④ | **加分支** |
| `activity_main.xml:125–193` | 5 个登录按钮 TextView（B站/小红书/抖音/元宝/YouTube） | **加 btnLoginInstagram** |

---

## 1. 总体设计

### 1.1 A 线定义（用户钦定）
- **单账号**：只支持一个 Instagram 账号的登录态（`CookieManager` 天然单账号），不做账号切换/多账号池。
- **yt-dlp 管线**：下载走 yt-dlp 的 `InstagramIE`（不逆向 GraphQL/私有 API），cookie 由 WebView 登录入口提供。

### 1.2 数据流

```
用户粘贴 instagram.com/p/{code}/ 或 /reel/{code}/
        │
        ▼
detect_platform  →  {"platform":"instagram", "is_image": <直链判定>}   [已就绪]
        │
        ▼
normalize_url    →  去追踪参数 / 统一路径形态                        [新增分支]
        │
        ▼
analyze_url      →  形态放行：_ig_extract_id() 命中即 success:True    [新增分支]
        │            （标题 ig_{code}；绝不跑 yt-dlp —— 见 §2.2 死锁说明）
        ▼
MainActivity: btnDownload enable
        │
        ▼
download_video   →  if "instagram.com" in domain:
        │              _ig_download(url, dl_dir, cb, opts)  ← 专管线
        │              失败 → 降级通用 yt-dlp（best/...）
        ▼
_ig_download     →  cookie 注入（header + cookiefile 双保险）
                     → YoutubeDL.extract_info(download=True)
                     → 产物收集（图片多文件 / 视频单文件）
                     → _safe_json{success, files[], needs_remux, ...}
```

### 1.3 与 YouTube 特化层的形态对齐（逐项）

| 维度 | YouTube | Instagram（本设计） |
|---|---|---|
| 专管线函数 | `_yt_download` | `_ig_download` |
| cookie 取用 | `_yt_cookie_header()` 双域 | `_ig_cookie_header()` 双域 |
| cookie 注入 | `opts["http_headers"]["Cookie"]` | header **+** `opts["cookiefile"]`（双保险） |
| 输出模板 | `UD_yt_%(id)s.%(ext)s` | `UD_ig_%(id)s.%(ext)s` |
| 产物查找 | `_pick_newest_by_template(dl_dir,"UD_yt_",...)` | `_pick_newest_by_template(dl_dir,"UD_ig_",...)` |
| 失败信号 | `return None` → 上层降级 | 同款 |
| 识别策略 | 形态放行（`_yt_extract_id`） | 形态放行（`_ig_extract_id`） |
| 重试 | `retries=10`（YouTube 宽松） | **`retries=2`**（Instagram 风控严，见 §4） |

---

## 2. downloader.py 改动清单（四处同批 + 两处配套）

### 2.1 `detect_platform`（3494–3523）—— 已就绪，零改动
`"instagram": ["instagram.com"]` 已在表内。**唯一注意**：`"x"/"twitter"` 在前、`"instagram"` 在后，无子串冲突（`instagram.com` 不含 `x.com` 子串；`"t.co"` 也不会误命中）。

### 2.2 `analyze_url`（2514–2702）—— 新增「形态放行」分支

**插入位置**：建议在 TikTok 分支（2581–2599）之后、抖音/西瓜分支（2604）之前，保持平台分组连续。

**形态**（严格对齐 YouTube 分支 2549–2561）：
```python
# Instagram 特殊处理：识别阶段不跑 yt-dlp（InstagramIE 强依赖登录 cookie，
# 未登录必失败 → btnDownload 永不 enable → 下载阶段专管线死锁不可达）。
# 识别只确认 /p/ /reel/ /reels/ /tv/ 形态即放行，真实解析留给 _ig_download。
if "instagram.com" in domain:
    code = _ig_extract_id(url)
    if code:
        return _safe_json({
            "success": True,
            "title": f"ig_{code}"[:200],
            "duration": 0, "uploader": "", "thumbnail": "",
            "formats_count": 1, "ext": "mp4",
        })
    # 非帖子形态（主页/探索/话题）fall through yt-dlp
```

**为什么必须形态放行**（不是风格问题，是死锁问题）：与 2601–2602 行注释记录的抖音/西瓜同款机制 —— 识别阶段 yt-dlp 失败 → `analyze` 返回 `success:false` → `btnDownload` 永不 enable → 用户无法触发下载 → 专管线永远不可达。

### 2.3 `normalize_url`（1517–1558）—— 新增 Instagram 改写分支

**插入位置**：建议紧邻 X 分支（1552–1556）之后，`return url` 之前。

**改写规则**：
```python
# Instagram: 去追踪参数（igsh/utm_*），统一路径形态
if "instagram.com" in netloc:
    m = re.search(r'instagram\.com/(?:[^/]+/)?(p|reel|reels|tv)/([A-Za-z0-9_-]+)', url)
    if m:
        kind = "reel" if m.group(1) in ("reel", "reels") else m.group(1)
        return f"https://www.instagram.com/{kind}/{m.group(2)}/"
    return url   # 主页/探索/stories 等透传
```
- 去掉 `?igsh=...&utm_source=...` 等分享追踪串（不影响 yt-dlp 提取，但减少 URL 变体、便于日志比对）。
- `/reels/{code}/` → `/reel/{code}/` 统一（yt-dlp 两者皆认，统一便于产物命名与排障）。
- **不动** `/stories/`（A 线不支持快照，透传即可，由 yt-dlp 自然报错降级）。

### 2.4 `download_video`（2800–…）—— 新增 Instagram 路由分支

**插入位置**：建议在 YouTube 分支（2820–2834）之后，作为第二个平台分支（或紧随 X 分支，按现有分组顺序任选，但需与 §2.2 的 analyze 分支顺序保持一致的可读性）。

**形态**（严格对齐 YouTube 分支 2820–2834 的「专管线优先 + 降级通用」）：
```python
elif "instagram.com" in domain:
    # Instagram 专管线（A 线：单账号 + yt-dlp + WebView 登录 cookie）。
    # 主路径 _ig_download；失败降级通用 yt-dlp（无 cookie 的公开帖可能可下）。
    # 风控约束：低重试、友好提示，不做高频重试（见 §4）。
    ig = _ig_download(url, dl_dir, progress_callback, opts)
    if ig:
        return ig
    # 降级：通用 yt-dlp（h264 优先，兼容 MediaMuxer）
    if has_ff:
        opts["format"] = "best[ext=mp4]/best"
    else:
        return _two_pass_streams(
            url, dl_dir,
            "bestvideo[vcodec^=avc1][ext=mp4]/bestvideo[vcodec^=avc1]/bestvideo[ext=mp4]/bestvideo",
            "bestaudio[ext=m4a]/bestaudio",
            opts, progress_callback)
```
- **降级失败后的友好提示**：由 `_ig_download` 内部在 `return None` 前 `_ig_log` 明确原因（未登录 / 风控 / 私有帖），上层 MainActivity 现有的通用失败提示可复用；若需精确文案，见 §5 任务书 T3.3。

### 2.5 `download_image`（3424–3462）—— 新增 Instagram 前置分流（**配套第 5 处**）

**为什么需要**：Instagram 帖子 URL（`/p/{code}/`）**不是图片直链**，`is_image_url()` 返回 `False`，正常不会走 `download_image`。但：
- 用户可能直接粘贴 `scontent-*.cdninstagram.com/*.jpg` 直链 → 现有逻辑已能处理 ✅
- 若 `analyze` 路径的 `is_image` 判定或分享入口走到图片分支，需要能正确分流到专管线

**形态**（对齐微信的前置分流 3430–3434）：
```python
# Instagram 帖子/Reels 链接：走 _ig_download（图片/carousel/视频统一处理）
if "instagram.com" in url:
    ig = _ig_download(url, dl_dir, None, _ytdlp_base_opts())
    if ig:
        return ig
```

### 2.6 新增 `_ig_extract_id` / `_ig_log` / `_ig_cookie_header` / `_ig_download`

**放置位置**：新建「Instagram 专属管线」段，建议置于 YouTube 段（2303–2405）之后、TikTok 段（2408）之前，或 X 段（2057）之后 —— 与现有「按平台分段 + 段首注释块」风格一致。

**`_ig_extract_id(url)`**（对齐 `_yt_extract_id` 2312–2318）：
```python
def _ig_extract_id(url):
    """instagram.com/(p|reel|reels|tv)/{shortcode} → shortcode；否则 None
    兼容 /{username}/p/{code}/ 前缀形态"""
    m = re.search(r'instagram\.com/(?:[^/?#]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)', url)
    return m.group(1) if m else None
```

**`_ig_log(msg)`**（对齐 `_yt_log` 2305–2309）：
```python
def _ig_log(msg):
    try:
        print(f"[instagram] {msg}", flush=True)
    except Exception:
        pass
```

**`_ig_cookie_header()`**（对齐 `_yt_cookie_header` 2321–2326，**双域 fallback**）：
```python
def _ig_cookie_header():
    """Instagram 登录 cookie（WebView 登录入口捕获）。
    双域尝试：cookie 可能记在 .instagram.com 或 www.instagram.com。"""
    ck = _get_cookies("instagram.com")
    if not ck:
        ck = _get_cookies("www.instagram.com")
    return ck or ""
```

**`_ig_download(url, dl_dir, progress_callback=None, base_opts=None)`**（结构对齐 `_yt_download` 2329–2405）：
1. `_ig_log(f"enter: ...")`
2. `opts = dict(base_opts or {})`；`outtmpl = UD_ig_%(id)s.%(ext)s`
3. **cookie 注入（双保险）**：
   - `ck = _ig_cookie_header()` → 有则 `opts["http_headers"] = {**opts.get("http_headers", {}), "Cookie": ck}`（对齐 2356–2359）
   - **并**设 `opts["cookiefile"] = _cookies_file("www.instagram.com")`（若生成成功）—— yt-dlp 的 `InstagramIE` 走 `_get_cookies()` 路径，cookiefile 更稳
4. `has_ff` → `ffmpeg_location`（对齐 2361–2363）
5. **format 策略**：
   - 视频帖/Reels：`"best[ext=mp4]/best"`（Instagram 通常单文件 mp4，无需分轨；无 ffmpeg 也直接可用 → `needs_remux=False`）
   - **图片帖/carousel**：yt-dlp 的 Instagram 提取器会返回多个 entry（图片 URL）。用 `extract_info` + 遍历 `entries`，或依赖 `download=True` 自动落盘
6. **风控约束**（对齐 2368–2372 但**收紧**）：`retries=2`、`fragment_retries=2`、`continuedl=True`；**不设** `sleep_interval`（单次下载无需），**不做**循环重试
7. `with YoutubeDL(opts) as ydl: ydl.extract_info(url, download=True)`
8. **产物收集**：
   - 视频：`_pick_newest_by_template(dl_dir, "UD_ig_", ("mp4","mkv","webm","m4a"))` → `files=[f]`
   - 图片多文件：按 `UD_ig_` 前缀 + `min_mtime` 收集本轮新增的 `jpg/jpeg/png/webp`（参考 `_wx_download` 1762–1791 的 jobs 收集与魔数校验：jpg 校验 `\xff\xd8`、mp4 校验 `ftyp`）
9. 返回（多文件结构对齐 `_wx_download` 1798–1805）：
   ```python
   _safe_json({
       "success": True,
       "files": files,
       "filename": f"ig_{code} ({len(files)}文件)" if len(files) > 1 else os.path.basename(files[0]),
       "path": files[0],
       "needs_remux": False,     # Instagram 单文件 mp4 / 纯图片
       "size_mb": round(total / (1024*1024), 2),
       "title": ...,
       "platform": "instagram",
   })
   ```
10. 异常 → `_ig_log(f"failed: {type(e).__name__}: {str(e)[:160]}")` + **友好原因分类**（§4.2）+ `return None`

---

## 3. 登录入口接线

### 3.1 `LoginActivity.kt` 四 when 表配方（4 处）

**① `getLoginUrl`（129–148）** —— 加在 YouTube 分支（146）之后：
```kotlin
// Instagram：独立登录域名（无弹窗注入需求）。登录后 cookie 记在
// .instagram.com / www.instagram.com 域（下载时 _ig_cookie_header 取）。
// getMainUrl 导航确保记录。
"instagram" -> "https://www.instagram.com/accounts/login/"
```

**② `getMainUrl`（150–159）** —— 加在 YouTube 分支（157）之后：
```kotlin
// Instagram cookie 域（sessionid/ds_user_id 等），主域导航确保记录
"instagram" -> "https://www.instagram.com/"
```

**③ `getPlatformUA`（161–166）** —— 把 `"instagram"` 并入桌面 UA 组（164 行）：
```kotlin
// Instagram 也用桌面UA：移动UA会被跳转 App 推广页/引导下载
"xiaohongshu", "douyin", "yuanbao", "youtube", "instagram" -> "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ... Chrome/125.0.0.0 Safari/537.36"
```
> **注意**：Instagram 桌面版登录页在移动 UA 下会被重定向到「打开 App」引导页 —— 与 YouTube/小红书同款坑，必须桌面 UA。

**④ `getPlatformTitle`（168–177）** —— 加在 YouTube 分支（175）之后：
```kotlin
"instagram" -> "登录 Instagram（可选，登录后可下载需登录的帖子）"
```

### 3.2 `btnLoginInstagram` 接线清单（四处同批）

| # | 文件 | 位置 | 改动 |
|---|---|---|---|
| ① | `res/layout/activity_main.xml` | 181–193（`btnLoginYoutube` 块之后） | 复制整块，`android:id="@+id/btnLoginInstagram"`、`android:text="Instagram"`、`android:textColor="#E4405F"`（Instagram 品牌色） |
| ② | `MainActivity.kt` | 225（`btnLoginYoutube` 行之后） | `binding.btnLoginInstagram.setOnClickListener { openLogin("instagram") }` |
| ③ | `LoginActivity.kt` | `getLoginUrl` when 表 | `"instagram" -> ...`（见 §3.1①） |
| ④ | `LoginActivity.kt` | `getMainUrl` / `getPlatformUA` / `getPlatformTitle` | `"instagram"` 分支（见 §3.1②③④） |

> `MyApp.getCookiesSafe`（MyApp.kt:23–36）与 `openLogin`（MainActivity:228–233）为**平台无关通用实现，零改动**。

---

## 4. cookie 注入点与风控约束

### 4.1 cookie 链路（三层）

```
LoginActivity WebView 登录 www.instagram.com
    → CookieManager（setAcceptCookie / setAcceptThirdPartyCookies 已开，LoginActivity:65–68）
    → btnDone 先 loadUrl(getMainUrl) 再 cm.flush()  ← 确保 cookie 落库（LoginActivity:41–49）
    → Python: _get_cookies("instagram.com") / ("www.instagram.com") 双域 fallback
    → _ig_cookie_header()
    → 注入 yt-dlp：http_headers["Cookie"]  +  cookiefile（双保险）
```

### 4.2 ⚠️ Netscape cookiefile 的 domain 精确匹配坑（**必须按此实现**）

`_cookies_file(domain)`（1495–1512）写入的格式为：
```
{domain}\tFALSE\t/\tFALSE\t0\t{name}\t{value}
```
Netscape 规则：**domain 字段不以 `.` 开头时按精确 host 匹配**。

- 现有 B站：`_get_domain(url)` 返回 `www.bilibili.com` → `_cookies_file("www.bilibili.com")` → 行首 `www.bilibili.com` → **精确匹配请求 host** ✅
- 若 Instagram 误用 `_cookies_file("instagram.com")` → 行首 `instagram.com` → **不匹配 `www.instagram.com` 的请求** → yt-dlp 拿不到 cookie（静默失败，极难排查）

**结论**：Instagram 的 cookiefile **必须**用 `_cookies_file("www.instagram.com")`；`_ig_cookie_header()` 的双域 fallback 用于覆盖 cookie 可能记在 `instagram.com` 域的情况。两处不可混用同一个域参数。

### 4.3 风控约束（用户硬要求：降级链友好提示、不高频重试）

| 约束 | 实现 |
|---|---|
| **不高频重试** | `retries=2` / `fragment_retries=2`（对比 YouTube 的 10）。Instagram 对高频请求会 429 / 要求 challenge，重试越多越糟 |
| **不自动轮询** | 不做「失败后自动重试 N 次」的外层循环；一次失败即 `return None` 交给上层降级链 |
| **降级链** | ① `_ig_download`（带 cookie）→ ② 通用 yt-dlp（无 cookie，公开帖兜底）→ ③ 友好失败提示 |
| **友好提示** | `_ig_download` 在 `return None` 前按异常分类 `_ig_log` 并保留可读原因（见下） |

**失败原因分类（供上层文案）**：
| 现象 | 判定 | 用户提示方向 |
|---|---|---|
| 未登录 / login required / rate-limit | 异常串含 `login` / `rate` / `429` / `challenge` | 「Instagram 需要登录：请点顶部 **Instagram** 按钮登录后重试」 |
| 私有帖 / not available | 含 `not available` / `private` | 「该帖子为私有或已删除，无法下载」 |
| 网络/SSL | 含 `SSL` / `timeout` / `Connection` | 「网络异常，请稍后重试」 |
| 其他 | 兜底 | 「Instagram 解析失败（已记录日志）」 |

> 实现上最小化：`_ig_download` 内用 `_ig_log` 打出分类原因（logcat tag `python.stdout`，现有 `_bili_log`/`_yt_log` 同机制）；上层若需精确 Toast 文案，见任务书 T3.3（可选）。

---

## 5. 实施任务书（Coder）

### 批 1 · Python 侧（downloader.py，单文件）
- **T1.1** 新增段「Instagram 专属管线」（建议置于 YouTube 段 2303–2405 之后），含段首注释块（说明 A 线定义、cookie 双域、风控收紧理由）与四个函数：`_ig_log` / `_ig_extract_id` / `_ig_cookie_header` / `_ig_download`。**结构逐项对齐 `_yt_download` 2329–2405**（见 §2.6）。
- **T1.2** `normalize_url` 加 Instagram 改写分支（§2.3）。
- **T1.3** `analyze_url` 加 Instagram 形态放行分支（§2.2，插在 TikTok 2599 之后）。
- **T1.4** `download_video` 加 Instagram 路由分支（§2.4）。
- **T1.5** `download_image` 加 Instagram 前置分流（§2.5）。
- **T1.6** `detect_platform` **不动**（已就绪），但需**核对** `instagram.com` 不被 `"x"/"twitter"` 的 `t.co` 等条目提前命中。

### 批 2 · Kotlin 登录接线
- **T2.1** `activity_main.xml` 加 `btnLoginInstagram`（复制 btnLoginYoutube 块，`#E4405F`）。
- **T2.2** `MainActivity.kt:225` 后加 `binding.btnLoginInstagram.setOnClickListener { openLogin("instagram") }`。
- **T2.3** `LoginActivity.kt` 四 when 表各加 `"instagram"` 分支（§3.1①–④；UA 组并入桌面 UA）。

### 批 3 · 端到端验收（模拟器，ADB 127.0.0.1:7555）
- **T3.1 登录链路**：点「Instagram」→ WebView 加载桌面版登录页（**验证未被跳 App 引导页**）→ 登录 → btnDone → Toast 显示 cookie 非空 → `adb logcat | grep python.stdout` 确认 `_ig_log` 能取到 cookie。
- **T3.2 视频（Reels）**：粘贴 `/reel/{code}/` → analyze 放行（title `ig_{code}`）→ btnDownload enable → 下载出 mp4（`needs_remux=False`）。
- **T3.3 图片（单图 + carousel 多图）**：粘贴 `/p/{code}/` → 下载出 1 张 / N 张 jpg，`filename` 显示 `(N文件)`。
- **T3.4 未登录降级**：清除 Instagram cookie → 粘贴需登录的帖子 → 确认**友好提示**而非卡死；确认日志分类正确。
- **T3.5 风控**：连续触发 2–3 次失败 → 确认**没有**高频重试（日志中 retries 次数符合 `retries=2`），确认无自动轮询。
- **T3.6 回归**：YouTube / B站 / 抖音 / 小红书 / X / TikTok / 微信图文各跑一次，确认四处同批改动未影响既有平台（重点：`analyze_url` 分支顺序、`download_video` if/elif 链、`normalize_url` 改写顺序）。

---

## 6. 风险清单

| # | 风险 | 等级 | 处置 |
|---|---|---|---|
| 1 | **Netscape cookiefile domain 不匹配**（`instagram.com` vs `www.instagram.com`）→ cookie 静默失效 | **高** | §4.2 强制 `_cookies_file("www.instagram.com")`；验收 T3.1 必须确认 cookie 真的被 yt-dlp 用上 |
| 2 | **未登录必失败 → 识别阶段死锁** | **高** | §2.2 形态放行（对齐抖音/西瓜/X 的既有结论） |
| 3 | Instagram 风控（429 / challenge / 需验证码） | 中 | `retries=2` + 不轮询 + 友好提示（§4.3） |
| 4 | yt-dlp 的 InstagramIE 版本相关行为变化（提取器被平台改动影响） | 中 | 依赖 yt-dlp 升级；`_ig_download` 失败即降级通用路径；**不做**自研 GraphQL（A 线约束） |
| 5 | 移动 UA 被跳 App 引导页 | 中 | §3.1③ 桌面 UA |
| 6 | carousel 多图产物收集错漏（yt-dlp 多 entry 落盘时机） | 中 | 参考 `_wx_download` 的 jobs 收集 + 魔数校验 + `min_mtime` 过滤 |
| 7 | `/reels/` 与 `/reel/` 双形态 | 低 | §2.3 统一改写 |
| 8 | stories/主页等非帖子形态 | 低 | 透传，由 yt-dlp 自然报错；A 线不承诺支持 |
| 9 | 单账号约束下用户切换账号 → cookie 串号 | 低 | CookieManager 单账号天然约束；文档说明即可 |

---

## 7. 开放项（实施前确认）

1. **图片帖是否需要单独 UI 入口**：carousel 多图当前走「下载」按钮一次拿全部（对齐微信图文），还是需要预览/选择？本设计按**一次拿全部**（对齐微信形态）。
2. **Reels 音频**：是否需要「仅音频」选项（A 线不做，除非用户提出）。
3. **失败 Toast 精确文案**：是否需要把 §4.3 的四类原因映射到用户可见文案（当前设计仅 `_ig_log` 打日志，Toast 复用通用提示）。

---

**结论**：本设计以「YouTube 特化层形态」为唯一模板，Python 侧 **4 处同批**（detect 已就绪 / normalize / analyze / download_video）+ **1 处配套**（download_image 前置分流）+ 1 个新段（4 个 `_ig_*` 函数）；Kotlin 侧 **4 处接线**（XML 按钮 + MainActivity 监听 + LoginActivity 四 when 表）。核心风险已定位到 **cookiefile domain 精确匹配** 与 **识别阶段死锁** 两项，均有明确处置。
