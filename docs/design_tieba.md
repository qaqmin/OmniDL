<!-- OmniDL - Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL> -->
# 贴吧（tieba.baidu.com）接入设计

> 状态：**已实现并交付**（落地记录见 §8；实现提交 `81f5552` / `accc251` / `5362f47` / `681c5c8`）
> 目标：在 OmniDL 中支持「贴吧帖子图文/视频批量下载」——单贴全部楼层、全部图片、楼中楼、分页、视频帖。
> 本文所有结论均来自**实测**（纯 Python requests，本机 Windows，2026-09-23 抓测），未实测的项已显式标注「未验证」。

---

## 1. 路线取舍：客户端 JSON 协议（推荐）vs 重写 protobuf vs web 爬取

### 1.1 实测证据

| 路线 | 实测结果 | 结论 |
|---|---|---|
| **A. 客户端 JSON 协议**<br>`https://c.tieba.baidu.com/c/f/pb/page`（FormUrlEncoded + sign） | `error_code=0`，直接返回 `post_list / thread / page / forum`，含 `content[].{type,src,origin_src,cdn_src,big_cdn_src,link,bsize,pic_id}`、`sub_post_list`。**无 cookie、无登录、无 BDUSS 即可用**（`BDUSS=""`）。签名自算即被服务端接受：去掉 `sign` → `error_code=110001` | ✅ 采用 |
| B. 客户端 protobuf 协议<br>`https://tiebac.baidu.com/c/f/pb/page?cmd=302001&format=protobuf`（`x_bd_data_type: protobuf`，multipart `data=file`） | 未实测；TiebaLite 侧需 Wire 生成的 ~20 个 message（`PbPageRequestData`/`PbPageResponseData`/`Post`/`PbContent`/`SubPostList`/`ThreadInfo`/`Page`/`CommonRequest`…） | ❌ 不采用 |
| C. web / 移动网页爬取<br>`tieba.baidu.com/f?kw=`、`/p/{tid}`、`/mo/q/m` | **全部 403「百度安全验证」**（实测 5 组组合：桌面 UA / 移动 UA / 客户端 UA / 带 BAIDUID cookie） | ❌ 不可行 |
| D. 视频播放页 `mo/q/movideo/page` | 200 但是 JS 壳，HTML 内**无任何 mp4 直链**（实测 `mp4 候选: 0`） | ❌ 不可行 |

### 1.2 工作量对比

| | A（JSON 协议） | B（protobuf 重写） |
|---|---|---|
| Python 侧新增依赖 | 无（`requests` + `hashlib` 已有） | `protobuf` runtime（进 Chaquopy pip） |
| 需重写的结构 | 直接读 JSON 字段 | 需重定义所需 message 子集并逐字段核对 wire 字段号；`PbPageRequestData` 一个就 87 个字段 |
| 代码量估算 | 单函数族 ~450–600 行（含签名/分页/图片/视频/楼中楼） | ~1200+ 行 + 字段号核对风险 |
| 字段能力 | 图片/视频/楼中楼/分页/楼层/作者**全覆盖**（实测） | 同 A（多出的是 UI 卡片类字段，与本项目无关） |
| 结论 | **选 A** | 无收益，不做 |

> 说明：TiebaLite 用 protobuf 是它作为完整客户端需要 UI 卡片/推荐流字段；OmniDL 只取「媒体 URL + 楼层结构」，JSON 协议字段完全够用。

### 1.3 签名与门槛

签名算法（TiebaLite `SortAndSignInterceptor.kt`，`appSecret = "tiebaclient!!!"`，已实测复现）：

```python
def _tb_sign(params: dict) -> str:
    raw = "".join(f"{k}={params[k]}" for k in sorted(params))   # 排序后直接拼接，无分隔符
    return hashlib.md5((raw + "tiebaclient!!!").encode()).hexdigest()
```

公共参数（键名以 TiebaLite `HttpConstant.kt` / `ProtobufRequest.kt` 为准，实测最小可用集合）：

```
BDUSS="" _client_id=wappc_<ms>_<rand> _client_type=2 _os_version=33 model=<任意>
net_type=1 _phone_imei="" timestamp=<ms> active_timestamp=<s> android_id=<b64>
baiduid=<32个0> brand=google cmode=1 cuid=<16位> cuid_galaxy2=<16位> cuid_gid=""
c3_aid="A00-" event_day=YYYYMMDD extra="" first_install_time=<ms> framework_ver=3340042
from=tieba is_teenager=0 last_update_time=<ms> mac=02:00:00:00:00:00 sample_id=1
sdk_ver=2.34.0 start_scheme="" start_type=1 swan_game_ver=1038000
_client_version=12.25.1.0 oaid=""
```

- **SToken / BDUSS 非必需**：公开贴全部接口实测可用（`BDUSS=""`）。
- **登录只影响受限内容**（私密吧 / 权限贴 / 部分楼中楼可见性）——列为 Phase 2 可选。
- **封堵风险：中低**。风险面在「频率」而非「鉴权」：web 层有 403 风控，API 层目前无验证码/滑块。缓解见 §5 R4。

---

## 2. 帖子图文批量下载设计

### 2.1 接口清单（实测可用）

| 用途 | 接口 | 关键参数 | 实测 |
|---|---|---|---|
| 帖子楼层分页 | `/c/f/pb/page` | `kz={tid} pn={页} rn=30 lz={0/1} with_floor=1 floor_rn=N` | ✅ 77 页长贴逐页无重复；`lz=1` = 只看楼主 |
| 楼中楼（完整） | `/c/f/pb/floor` | `kz={tid} pid={楼} pn={页} rn=30` | ✅ pn=1 返 28、pn=2 返 22 |
| 整贴图片清单 | `/c/f/pb/picpage` | `forum_id kw tid pic_id pic_index next not_see_lz=1` | ✅ `not_see_lz=1` 时 `pic_amount` 与逐页扫描一致 |
| 吧内帖子列表 | `/c/f/frs/page` | `kw={吧名} pn rn=20 sort_type=0` | ✅（Phase 2 用，本期不接） |

### 2.2 分页规则（含坑）

- 终止条件：`page.has_more == 0` **或** 本页 post id 与已收集集合**无新增**，再兜一个最大页数上限（建议 50）。
- **服务端 page 元数据不可信**：实测同一贴 `rn=30` 有时下发 20 条、有时 30 条；`page_size` 与 `post_list` 实际条数不一致。**必须以实际返回条数 + id 去重为准**，不能按 `total_page` 死循环。
- `rn` 上限实测被夹到 20–30，传 50/100 无效。
- 错误码：`350008` = 该贴已被删除；`4` = 贴子不存在/可能已删除；`110001` = 签名错误（自检信号）。

### 2.3 图片字段优先级与「静默假图」红线（最高优先级）

同一张图 API 会下发多个变体：

| 字段 | 含义 | 实测 |
|---|---|---|
| `origin_src` | 原图（`tiebapic.baidu.com/forum/pic/item/<hash>.jpg?tbpicau=<日期>_<hash>`） | ✅ 200 image/jpeg，1.51 MB（= `origin_size`） |
| `big_cdn_src` | 960 宽 | ✅ 200 |
| `cdn_src` | 720 宽 | ✅ 200 |
| `src` | 缩略 | ✅ 200 |

**两条实测红线**：

1. **`?tbpicau=` token 必须保留**。去掉 query 后再取同一 URL → **200 + image/jpeg，但只有 4262 字节的占位图**（md5 与原图不同）。
2. **不能改写 host 为 `imgsrc.baidu.com`**。把 `tiebapic.baidu.com` 换成 `imgsrc.baidu.com` → **200 + 3802 字节，两张不同原图返回同一 md5 的占位图**。

→ 因此：

- 图片 URL **原样使用**（含 query），不改 host、不去参数；
- **仅验魔数不够**（占位图是合法 JPEG，魔数 `FF D8 FF E0` 完全通过）；
- 必须叠加尺寸校验：`响应字节数 >= origin_size * 0.9`（缺 `origin_size` 时用 `picpage` 的 `img.original.size` 对照，再兜一个下限阈值，如 `< 8 KB 判失败`）；
- 校验失败**报错不落盘**（对齐 Pixiv/微博「假图」教训）。

字段取值优先级：`origin_src` → `big_cdn_src` → `cdn_src` → `src`。

### 2.4 楼中楼

- 内联（省请求）：`with_floor=1 & floor_rn=N`。**默认 `floor_rn` 为 0 时一条内联楼中楼都不给**（实测内联数 0）；`floor_rn=10` → 实测 114 条内联。
- 完整列表：`/c/f/pb/floor`，`page` 元数据**不可信**——实测某层 `total_page=1` 但 `pn=2` 仍返回 22 条；另一层 `sub_post_number=53`，pn1=28 + pn2=22（差 3 条，疑似被删/隐藏）。
- **翻页策略：翻到返回空列表为止**，同样加页数上限与 id 去重。
- 楼中楼 `content` 与主楼同构（同 `type` 语义），图片字段同样走 §2.3 优先级与校验。

### 2.5 图片完整性交叉校验

`picpage` + `not_see_lz=1` 一次给出全贴图片清单（`pic_amount` + `pic_list[]`，含 `post_id`/`user_name`/`index`/`img.original.{url,size,format}`）。

- 实测：某 11 页贴 → 逐页扫描 4 张唯一图，`picpage(not_see_lz=1).pic_amount = 4` **一致**；而 `not_see_lz=0` 只给 2 张（**语义是「只看楼主视角」，取全贴必须传 1**）。
- 用途：**交叉校验**（两者数量不一致时以逐页扫描为准并记日志告警），不单独作为唯一真值源。

### 2.6 产物命名与返回契约（对齐现有管线）

- 临时文件：`tieba_{tid}_{p?pn=}_{楼层}_{序号}.{ext}`，目录 `get_download_dir()`。
- 返回（与 `_wb_download` / `_wx_download` 同构）：

```python
_safe_json({
    "success": True,
    "files": files,                       # 多图/图+视频混合
    "filename": f"tieba_{tid} ({len(files)}文件)" if len(files) > 1 else os.path.basename(files[0]),
    "path": files[0],
    "needs_remux": False,
    "size_mb": round(total / 1048576, 2),
    "title": f"tieba_{tid}",
    "platform": "tieba",
})
```

- 进度回调：**每张图/每个视频落盘后** `progress_callback(pct, "saved " + 文件名)`——这是 Kotlin 侧 `downloadImage` 看门狗（stall 180s / hard 1800s）的心跳来源，长贴必须逐张回调，否则被误杀。

---

## 3. 视频帖处理（百度 CDN 流）

实测 `content type=5` 结构：

```json
{
  "type": 5, "e_type": 15, "during_time": 23, "width": 1920, "height": 1080,
  "origin_size": 42290979, "count": 250,
  "link": "http://tb-video.bdstatic.com/tieba-smallvideo-transcode-crf/42290979_f765…_0.mp4?vt=1&pt=0&ver=12.25.1.0&cr=2&cd=0&sid=&ft=8&tbau=2026-09-24_78cd…&ptid=11038584477",
  "src": "http://tiebapic.baidu.com/forum/w%3D960…/xxx.jpg?tbpicau=…",
  "text": "http://tieba.baidu.com/mo/q/movideo/page?thumbnail=…&video=…&product=tieba-movideo&thread_id=…"
}
```

| 尝试 | 实测结果 |
|---|---|
| `link`（**完整带 query**） | ✅ 200 `video/mp4`，6 178 874 B（h264，可直接播） |
| `link` 去掉 query | ❌ 401 |
| `vhsrc`（原片 `tb-video.bdstatic.com/tieba-movideo/<hash>.mp4`，来自 frs `media`） | ❌ 401（**拼上 tbau/ptid 也仍 401**） |
| 播放页 `vsrc`（`mo/q/movideo/page`） | 200 但 JS 壳，无 mp4 直链 |

**结论**：

- 视频**只有 API 下发的 `link`（转码版）可下**，原片拿不到 → 明确不承诺原画，README 写清；
- `tbau=<当天日期>_<hash>` 是**日期绑定 token** → **必须现取现用**：解析后立即下载，不缓存 URL、不跨会话复用；
- 下载走 `requests`（带客户端 UA 即可），单文件完整 mp4 → `needs_remux=False`；
- 混合贴（同贴既有图又有视频）统一由 `_tb_download` 收集进同一个 `files` 数组。

---

## 4. 与现有管线融合点（文件 / 行号）

`standalone-android/app/src/main/python/downloader.py`（5075 行）

| # | 位置 | 改动 |
|---|---|---|
| 1 | `detect_platform`（5021–5075），在 platforms 字典匹配之前加显式分支（照 5066–5070 微博/`sinaimg` 写法） | 域名表新增 `"tieba": ["tieba.baidu.com", "tiebac.baidu.com", "tiebapic.baidu.com", "imgsrc.baidu.com", "tb-video.bdstatic.com"]`。**`tiebapic.baidu.com` / `tb-video.bdstatic.com` 不是 `tieba.baidu.com` 的子串，必须单独列**（同 `pximg.net` 坑）。`/p/{tid}` 与图片直链 → `is_image=True`（前端走 `download_image`）；`tb-video.bdstatic.com/*.mp4` → `is_image=False`（走 `download_video`） |
| 2 | `normalize_url`（1525–1601） | 新增 tieba 分支：`/f?kz={tid}` → `/p/{tid}`；`/p/{tid}` 去 `share/fr/sfc/client_type/...` 追踪参数，**保留 `pn`（用户指定页=单页模式）与 `pid`（定位楼层）**；`tiebapic/imgsrc/tb-video` 直链**原样透传，禁止去 query**（token 在 query 里） |
| 3 | `analyze_url`（3784–4033） | 加「形态放行」分支（**不跑 yt-dlp**：yt-dlp 无 Tieba extractor，跑了必失败 → `btnDownload` 永不 enable → 专管线死锁，同 Instagram/Pixiv 范式）：能提出 `tid` → `success:True, title=f"tieba_{tid}", ext="mp4"`；直链形态同样放行；`/f?kw=`（吧列表）→ `success:False` + 明确文案「暂不支持吧内列表，请粘贴帖子链接」，**不静默失败** |
| 4 | `download_image`（4843–4989） | 在微信分支附近加 tieba 前置分流 → `_tb_download(url, dl_dir, progress_callback)`；**失败短路**返回友好 error（照 4861–4883 微博/Pixiv 写法），**绝不透传通用 `extract_images_from_page`**（会把 HTML/占位图当图存） |
| 5 | `download_video`（4152 起） | 加 `elif "tieba.baidu.com" in domain or "tiebapic.baidu.com" in domain or "tb-video.bdstatic.com" in domain:` → `_tb_download(...)`；无 yt-dlp 兜底（降级路径必失败，直接返回专管线结果或错误） |
| 6 | `is_image_url`（1611） | 无需改：`tiebapic/imgsrc` 的 `.jpg/.png/.webp/.gif` 已判 True；`tb-video` 的 `.mp4` 判 False（正确） |
| 7 | 新增函数族 | `_tb_sign()`、`_tb_api(path, params)`（统一加公共参数+签名+UA+错误码映射）、`_tb_extract_id(url)`、`_tb_cookie_header()`（Phase 2）、`_tb_download(url, dl_dir, progress_callback)` |
| 8 | Kotlin 侧 | **无需改动**即可落地：多文件走既有 `files` 数组（`MainActivity.kt:418–420`）+ `multiName()`（492–495）；视频 `needs_remux=False` 单文件直落。仅 Phase 2 登录入口需要动 Kotlin（见 §4.1） |

### 4.1 Phase 2（可选）：登录入口接线（受限吧/权限贴）

照现有四处接线范式：`res/layout/activity_main.xml` 加 `btnLoginTieba` → `MainActivity.kt:222–229` 加 `openLogin("tieba")` → `LoginActivity.kt` 四张 when 表（`getLoginUrl`/`getMainUrl`/`getPlatformUA`/`getPlatformTitle`）各加分支（登录页 `https://tieba.baidu.com/`，**必须并入桌面 UA 组**，否则跳「打开 App」引导页）→ Python 侧 `_tb_cookie_header()` 双域尝试 `tieba.baidu.com` → `baidu.com`，把 `BDUSS`/`STOKEN` 同时作为**表单参数**与 `Cookie` 头发送。注意 `_cookies_file()` 的**精确 host 匹配**坑（传裸域会导致 cookie 静默失效）。

---

## 5. 风险清单

| ID | 风险 | 级别 | 缓解 |
|---|---|---|---|
| R1 | **占位图静默假图**：token 丢失/改 host → 200 + 合法 JPEG 占位图（3.8–4.2 KB），仅验魔数抓不到 | 高 | 保留完整 query、不改 host；`响应大小 ≥ origin_size*0.9`（或与 `picpage.img.original.size` 对照）+ 绝对下限阈值；失败报错不落盘 |
| R2 | **token 时效**：`tbpicau`（图）/`tbau`（视频）日期绑定 | 高 | 同一响应内立即下载；不缓存 URL、不跨任务复用；401/异常 → 重新请求元数据再取一次 |

> **实现期补充实测（coder，2026-09-23）**：视频 token 形态由**服务端转码态**决定——同一视频贴（11038584477），设计采样日 API 下发 `transcode-crf + ?tbau=` link（可下），次日起同一贴全部参数变体（base/back/alt_type/with_voice、`_client_version=22.10.1.0`）均只下发 `movideo` 裸路径（无 token，401）。token 不在客户端侧、无法构造，仅「当天转码完成」的视频帖可下。实现按本行策略收口：link 原样使用 + 401 明确文案不落盘。**Tester 验证口径：需采样当天发布的视频贴（link 带 `?tbau=`）**。
| R3 | **服务端元数据不可信**：`page_size`/`total_page` 与实际不符，`floor` 的 `total_page=1` 但 pn=2 还有数据 | 中高 | 终止条件 = 空列表 或 id 无新增；最大页数上限；全局 id/URL 去重 |
| R4 | **频率风控**：web 层已见 403「百度安全验证」 | 中 | 串行下载 + 0.3–0.5s 间隔；单任务请求数上限；重试 ≤2 次指数退避；不并发轰炸 |
| R5 | **楼中楼带图未实测到样本**（扫 11 层楼中楼 + 12 贴内联未命中）；TiebaLite 曾遇「旧 `client_version` 不下发图片 type=3」 | 中 | Tester 抽样验证；命中不到时按 TiebaLite 经验把 `_client_version` 升到 `22.10.1.0` 重试；或改走 `with_floor` 内联路径 |
| R6 | **视频只有转码版**（原片 `vhsrc` 401） | 中 | 不承诺原画，UI/README 写明；`origin_size` 只作参考 |
| R7 | **大贴体量**：77 页 × 20 楼 = 1540 楼，可能数百张图 | 中 | 逐张 `saved` 心跳回调（防 180s 停滞看门狗误杀）；文件数上限 + 进度显示；支持 `?pn=` 单页模式与 `lz=1` 只看楼主 |
| R8 | **受限/私密内容**需登录，未验证 | 低 | 错误码透传 + 友好文案；Phase 2 再接登录 |
| R9 | **无 yt-dlp 兜底**（yt-dlp 无 Tieba extractor） | 低 | 专管线自兜底；错误路径必须给出明确原因，不 fall-through 到通用提取器 |
| R10 | `imgsrc.baidu.com` 直链（用户从网页复制）与 API 下发的 `tiebapic` 混用 | 低 | 两条域都识别；`imgsrc` 直链按「用户提供直链」处理，尺寸异常时同样拒绝落盘 |

---

## 6. 分步实施计划与验收标准

### Step 1 — 协议层骨架（签名 / 请求 / 路由四处同批）
改动：`_tb_sign`、`_tb_api`、`_tb_extract_id`、`detect_platform`、`normalize_url`、`analyze_url`（形态放行）。
**验收**：
1. 单测（`tests/`）：固定参数集合 → 固定 md5（与 TiebaLite `SortAndSignInterceptor` 口径一致）；`sign` 缺失时服务端 `110001`（自检用例）。
2. 模拟器粘贴 `https://tieba.baidu.com/p/11038970108` → 识别成功、标题 `tieba_11038970108`、日志**无 yt-dlp 调用**、`btnDownload` 可点。
3. `/f?kw=壁纸` → 明确提示不支持，不静默失败。
4. `detect_platform` 对 `tiebapic.baidu.com/...jpg` 返 `is_image=True`；对 `tb-video.bdstatic.com/...mp4` 返 `is_image=False`。

### Step 2 — 帖子图文批量（分页 + 图片 + 楼中楼 + 校验）
改动：`_tb_download` 图片主路径、`download_image` 前置分流、命名与 `files` 返回。
**验收**：
1. 三个样本贴各跑通：① 纯图贴 ② 11 页长贴（311 楼/4 图）③ 带楼中楼贴（某层 53 条楼中楼 → 全量抓取，记录实际条数差异）。
2. 图片张数与 `picpage(not_see_lz=1).pic_amount` **一致**；不一致时日志有告警且以逐页扫描为准。
3. 抽查落盘文件：**无 4 KB 级占位图**；`文件大小 ≥ origin_size*0.9`；魔数正确；`Download/` 下命名形如 `tieba_{tid} (N文件)_1.jpg`。
4. 中途取消/超时：已下载文件保留（`partial_files` 生效），不出现「零产出」。

### Step 3 — 视频帖与混合贴
改动：`type=5` 分支、`download_video` 路由、token 现取现用。
**验收**：
1. 视频贴实机下载出可播放 mp4（h264+aac，非 0 字节，可拖动播放）。
2. 混合贴 `files` 同时含图片与视频，落盘齐全。
3. 负例：人工构造去 query 的视频 URL → 友好报错，**不落盘假文件**。
4. 401/超时 → 自动重新取元数据重试一次，仍失败则明确文案。

### Step 4 — 打磨、频率控制与文档
改动：错误码映射（350008/4/110001）、进度文案、请求间隔、README 平台列表与免责声明。
**验收**：
1. 连续 3 个不同贴零失败，记录请求数与耗时（无 403/无验证码）。
2. 大贴下载期间进度持续刷新（不触发 180s 停滞看门狗）。
3. README（4 语言）平台列表加入贴吧，注明「视频为服务端转码版、原片不可得」与「仅个人备份用途」。

---

## 7. 待验证项（交给 Tester / Reviewer）

1. **楼中楼带图**（R5）：需要样本贴；若 JSON `floor` 不返回图片，按 TiebaLite 经验升 `_client_version=22.10.1.0` 复测。
2. **楼中楼完整性**：`sub_post_number` 与实际可抓条数差异（53 vs 50）是否稳定，是否需第二路径（内联 `with_floor` 合并）。
3. **长贴体量**：77 页贴全量下载的耗时/内存/被限流情况。
4. **受限吧/权限贴**（R8）：登录态下可见性变化。
5. **token 实际有效期**：`tbpicau`/`tbau` 过期后是否 401/占位图（决定重取策略）。

---

## 8. 落地记录（实现对照设计）

实现提交：`81f5552`（feat 平台接入）→ `accc251`（fix 审查修复）→ `5362f47`（test 行为锚定）→ `681c5c8`（docs README）。
代码位置：`standalone-android/app/src/main/python/downloader.py`（`_tb_*` 函数族，约 3696–4530 行；路由接入 4511 / 4840 / 5495 / 5657 行）。
单测与工具：`tests/test_tb_unit.py`（552 行）、`tests/tb_harness.py`（124 行）、`tests/tb_urls.txt`（样本链接清单，含 11 页长贴样本）。

### 8.1 与设计的差异（实现强化项，均属收敛而非偏离）

| 项 | 设计 | 落地实现 | 说明 |
|---|---|---|---|
| 图片尺寸门 | `响应大小 ≥ origin_size*0.9`，缺值时用 picpage 对照 | 同一门 + **回退档不配 `origin_size`**（`_tb_pick_image_url` 只把 `origin_size` 绑给 `origin_src` 档） | 修正设计缺口：回退档（`big_cdn_src`/`cdn_src`）是缩图，拿原图 `origin_size` 判门会**假阴性**（真图被当占位图拒掉）——已由单测 `test_pick_fields` 锚定 |
| 直链（用户复制）场景 | 未细化 | `expected_size` 未知时走 **8 KB 下限 + 魔数门** | 覆盖 `tiebapic/imgsrc` 直链 |
| 分页终止条件 | `has_more==0` 或 id 无新增 | **以「无新增 id」为首要**，空列表兜底，页数封顶 | 实测发现 `pn=1` 会**谎报 `has_more=0`**，`total_page` 随 `rn` 漂移 |
| 楼中楼翻页 | 翻到空列表 | **从 `pn=1` 起翻**（内联 `floor_rn=10` 会截断，不能拿内联条数当全量） | 单测 `test_floor_paging_from_pn1` 打桩断言首个请求 `pn=1` 且已见 id 不重复入队 |
| 视频落盘 | 直接写目标文件 | **`.part` 中转 + `os.replace` 原子转正**（沿用微博返工范式） | 失败不触碰成品名文件，避免残留拼接 |
| 频率控制 | 串行 + 0.3–0.5s | 串行 + 逐张 `sleep(0.3)` | 一致 |
| 签名失效自愈 | 未写 | `110001` → 重签重试（单测 `test_api_sign_retry_110001`） | 新增的健壮性 |

### 8.2 仍未闭环（已登记，非阻塞）

1. **R5 楼中楼带图**：本机抓测扫描（11 层楼中楼 + 12 贴内联）**始终未命中**「楼中楼内含 `type=3` 图片」的活样本；实现按同构 content 处理并已覆盖单测（`test_subpost_dict_wrapper` 带 `origin_size`），但**真机样本级证据仍缺**；若线上遇到「楼中楼图丢」，第一动作是按 TiebaLite 经验把 `_client_version` 由 `12.25.1.0` 升到 `22.10.1.0` 复测（当前代码未内置该回退）。
2. **R2 token 过期行为**：`tbpicau`/`tbau` 过期后是 401 还是 200+占位图，未做时间跨度实测；当前策略是「现取现用 + 失败重取一次」。
3. **R8 受限吧/权限贴**：未验证（Phase 2 登录入口未接线，`_tb_cookie_header` 尚未落地）。
