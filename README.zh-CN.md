<p align="center">
  <a href="README.md">English</a> | <b>简体中文</b> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a>
</p>

# <p align="center">OmniDL · 全能下载器</p>
<p align="center"><strong>Android 纯本地全网媒体下载引擎 | 粘贴任意链接 · 自动识别 · 1000+ 站点视频/图片下载 | 纯离线运行 · 零服务器 · 零广告 | Kotlin · Python · yt-dlp · FFmpegKit</strong></p>
<p align="center">
    <a href="https://github.com/qaqmin/OmniDL/releases/latest">
        <img alt="Latest Release" src="https://img.shields.io/github/v/release/qaqmin/OmniDL?style=flat&color=blue">
    </a>
    <a href="https://github.com/qaqmin/OmniDL/actions/workflows/ci.yml">
        <img alt="CI Status" src="https://img.shields.io/github/actions/workflow/status/qaqmin/OmniDL/ci.yml?label=CI">
    </a>
    <a href="https://github.com/qaqmin/OmniDL/blob/main/LICENSE">
        <img alt="License" src="https://img.shields.io/badge/License-AGPL%203.0-green.svg">
    </a>
    <img alt="API" src="https://img.shields.io/badge/API-26%2B-brightgreen">
    <img alt="yt-dlp" src="https://img.shields.io/badge/yt--dlp-1000%2B%20sites-orange">
</p>

---

## 🌐 姊妹项目 · 贴吧 Lite (TiebaLite)

> **刷贴吧想要无广告的第三方客户端？**
>
> 同一位维护者打造的 **[TiebaLite](https://github.com/qaqmin/TiebaLite)** —— 全量一键签到覆盖 3000+ 吧、草稿回溯、Android 5.0 → 16 全世代兼容，Compose · Kotlin · 零广告。
>
> **[→ 前往 TiebaLite 仓库](https://github.com/qaqmin/TiebaLite)**

---

> ### 👤 维护者近况
> 当你发现本仓库没有更新版本或修复 Bug 时，维护者大概率正在 **旅行、跑外卖、打游戏、写小说**，
> 或是在 **美 / 韩 / 日 股市与外汇市场** 间辗转腾挪，亦或是在领取失业金——生活的剧本从不单一。
>
> 但请放心：**每一枚被提交的 Bug，都会被逐一排查、逐一修复。**
>
> - 📱 **测试设备**：三星 Galaxy S 系列旗舰 + Z Fold 系列（港版系统）
> - 🚀 **规划中**：后续有望纳入 OPPO / vivo / 小米 真机覆盖
> - 🐉 **鸿蒙现状**：暂未持有鸿蒙真机，鸿蒙端 Bug 短期内较难定位修复，欢迎自行提交 PR

---

## ✨ 核心特性

| 特性 | 说明 |
|------|------|
| 🧠 **智能链接解析** | 基于 `yt-dlp` 与自研解析管线，覆盖 1000+ 站点，粘贴或系统分享即下 |
| 🎥 **B站 4K 下载** | 4K 限免视频自动直下真 4K（3840×2160），大会员账号全站 4K 自动解锁 |
| 🔊 **无损音视频拼装** | 内置 FFmpegKit（FFmpeg 6.0）端内 `-c copy` 无损合并，MediaMuxer 兜底 + PTS 重建 |
| 📱 **纯本地运行** | 全部解析与下载均在手机本地执行，无中转服务器、无埋点、无账号体系 |
| 🐍 **Python-on-Android** | Chaquopy 16 内嵌 Python 3.12 与 `yt-dlp` 直接在端内运行 |
| 📕 **小红书 2026 管线** | 图文/视频双管线、`xsec_token`、`xhslink.cn` 短链与 WB_DFT 高清原图 |
| 📸 **抖音图文 / 轮播** | note 与 slides 作品无水印原图全量下载；纯口令支持候选列表点选 |
| 💬 **微信 / 微博 / 贴吧 / Pixiv** | 支持微信图文实况与视频号、微博/贴吧整贴批量下载、Pixiv 动图合成 MP4 |
| 📂 **系统相册直达** | 通过 Android MediaStore 写入 Downloads 目录，系统相册即时可见 |
| 🚫 **零广告** | 无横幅、无推广、无追踪 |
| 📦 **一键安装** | 前往 [GitHub Releases](https://github.com/qaqmin/OmniDL/releases/latest) 直接下载签名 APK |

---

## 🆕 最新版本 — `v2.4.0`

- **真后台 `DownloadService` 引擎（`v2.4.0`）**：将队列消费、`PythonBridge` 下载、FFmpegKit 合并与 MediaStore 落盘完整迁移至前台 `DownloadService`，下载不再受 `MainActivity` 生命周期限制，下载过程中不再禁用下载按钮，随时可继续入队新链接。
- **持久化队列、取消与失败重试（`v2.4.0`）**：队列状态持久化保存、重启自动恢复，接入 `StateFlow` 实时刷新进度与日志，支持进度区与通知栏一键取消，点击队列徽章可打开队列管理弹窗（重试失败项 / 取消当前任务 / 清理已完成）。
- **独立 `SettingsActivity` 设置页（`v2.4.0`）**：点击顶部齿轮按钮进入独立设置页，支持默认仅音频与画质上限、**仅 Wi-Fi 下载**、自定义 `Downloads/` 子目录、HTTP/SOCKS5 代理、Netscape `cookies.txt` 导入，以及 `yt-dlp` 热更新、清理缓存与关于入口。
- **500 条历史记录与 `release.yml` 修复（`v2.4.0`）**：历史记录上限由 100 条提升至 500 条，并修复 `.github/workflows/release.yml` 自动发版流程。

### 🔄 Obtainium 自动更新配置指南

1. 安装 [Obtainium](https://github.com/ImranR98/Obtainium)，点击 **添加应用（Add App）**。
2. 在 **应用来源 URL** 填入 `https://github.com/qaqmin/OmniDL`。
3. *（可选）* 如需自动匹配 `arm64-v8a` 精简包，可在 **APK 正则过滤** 中填入 `arm64-v8a.*\.apk$`，点击 **添加** 即可自动追踪 GitHub Release 更新。

## 📋 版本迭代记录 / Version History

> 持续高频迭代：2026-09-02 复工以来 3 天内发布 **17 个版本**，从画质管线到引擎架构完成了一次全面跃迁。

**序章 · 项目奠基（2026-06）**

| 版本 | 亮点 |
|---|---|
| v0.8.0 | 🚀 首发版本 — Chaquopy + yt-dlp Android 端内集成，1000+ 站点解析引擎上线 |
| v0.9.1~0.9.11 | 🏗️ 三次管线架构演进：edith API → `__INITIAL_STATE__` → yt-dlp + Cookie 桥 |
| v1.0.0~1.0.3 | 📕 小红书生产管线成型 — Triple-Pass URL 规范化 + 图文批量下载 + 三策略降级 + `xsec_token` |

**第一阶段 · 复工与品牌重塑（2026-09-02）**

| 版本 | 亮点 |
|---|---|
| v1.0.4 | 🧬 **2026 管线重构** — 应对小红书年度级前端改版：`new Map()` 括号配平解析器、全量字段 camelCase 双格式兼容、`.note` 结构解包、`xsec_token` 全链路贯通、`xhslink.cn` 新短域接入、`EF4~EF7` 清晰度分组码率选优直连；同步交付 **PC 秒级测试台**（`tests/xhs_harness.py`），将「改码→CI→装机→手测」的分钟级循环压缩至秒级 |
| 1.0.5~1.0.7 | 🧭 **信息架构重构** — 新增 ⚙ 关于中心（仓库主页直连 / 版本信息 / 更新通道），设置式常驻入口，版本号规范呈现 |
| 1.0.8 | 🌐 **检查更新双通道** — `api.github.com` 受限环境自动切换 `releases/latest` 重定向通道，国内网络可达性大幅提升 |
| 签名体系 | 🔏 **固定签名发布线** — 独立 keystore 全版本签名，自 1.0.4-b62 起永久支持覆盖安装 |

**第二阶段 · B站音频引擎攻坚（2026-09-03）**

| 版本 | 亮点 |
|---|---|
| 1.0.9 | 🔊 **双轨架构奠基** — B站 DASH 双流分下 + Kotlin↔Python 进度回调贯通 |
| 1.0.10 | 🎯 **格式链修正** — 无 ffmpeg 环境纯视频流策略（规避无合并器中断） |
| 1.0.11 | ⚙️ **系统级拼装** — 端内 MediaMuxer 无损 remux 双轨，无需外部依赖 |
| 1.0.12 | 🧬 **编码适配** — 视频轨锁定 H.264（avc1），规避 MediaMuxer 对 AV1/HEVC 的兼容缺陷 |
| 1.0.13 | 🔧 **轨道时序硬化** — selectTrack 前置 + 4MB 大帧缓冲 |
| 1.0.14 | 🚀 **FFmpegKit 引擎内置** — FFmpeg 6.0 端内无损 `-c copy` 拼装，分片 fMP4 格式通吃，**B站视频有声正式落地** |

**第三阶段 · 拼装链路全面强化（2026-09-03）**

| 版本 | 亮点 |
|---|---|
| 1.0.15~1.0.17 | 🔬 **诊断体系** — 引擎装载链路修复 + `OmniDL-Merge` 会话日志捕获（含 ffmpeg 原始错误尾部） |
| 1.0.18 | 🧯 **同名冲突** — 修复拼装输出与输入流同名导致的 ffmpeg 原地编辑拒绝 |
| 1.0.19 | 📂 **落盘直达** — 合并产物 MediaStore 补落盘，文件直达系统 Download/相册 |
| 1.0.20 | 🖥️ **PTS 重建** — `-fflags +genpts -avoid_negative_ts make_zero` 修复 B 帧密集流时间戳缺失引发的绿屏 |

**第四阶段 · 4K 高画质管线（2026-09-04）**

| 版本 | 亮点 |
|---|---|
| **1.0.21** | 🎬 **B站 4K 引擎** — 全新 B站专用高画质管线：登录态自动请求 4K 源（`qn=120` + `fourk`），严格校验服务端实际下发流（`id==120` 逐条筛验），**4K 限免视频完整 4K 直下**（真机实测：349.6MB · 3840×2160 · 12.6Mbps · 完整时长含 AAC 音轨）；未获 4K 自动降级 yt-dlp 管线取账号内顶格画质，**所见即所得，永不虚标**；附带 `[bili4k]` 全链路可观测、流下载退避重试、产物模板匹配检测；gRPC 高画质桥接层架构预留 |
| — | 📌 画质与账号权限的完整对照见上方 [B站画质下载说明](#-b站画质下载说明--bilibili-quality-guide) |

**第五阶段 · 多站点纵深与全平台覆盖（2026-09-05 ~ 10-27）**

| 版本 | 亮点 |
|---|---|
| 1.0.22 | 🐍 **Python 3.12 运行时** — Chaquopy 升级 + yt-dlp 2026.8.19 基线 |
| 1.0.23 | 🍉 **西瓜视频专管线** — YouTube 修复 + 通用双流引擎 |
| 1.0.24 | 📸 **抖音 WebView 专管线** — 识别门禁放行，风控环境稳定出片 |
| 1.0.25~1.0.27 | 📕 **小红书视频识别修复** — 路由修正 + 双后缀修复 + 登录重构 |
| 1.0.28~1.0.29 | 🔗 **抖音短链落点直提** — 平台误判修正，video_id 绕开 WebView 风控 |
| 1.0.30~1.0.31 | 🎬 **91porna 专管线** — 双层 packer + AES-128 HLS |
| 1.0.32 | 🎥 **missav 专管线** — surrit HLS + TS→MP4 自动封装（935 段 3.0GB 实测） |
| 1.0.33 | ⚡ **avbebe 快速放行** — archives 形态直通，1080p 全链路验收 |
| 1.0.34 | 🐦 **TikTok 下载** |
| 1.0.35 | 𝕏 **X (Twitter) 下载** |
| 1.0.36 | 💬 **微信图文 + 实况下载** |
| 1.0.37 | 📺 **视频号专管线** — 元宝 cookie 两跳代理解析，h264 直链直下 |
| 1.0.38 | ▶️ **YouTube 专属管线** — 最高码率 h264+m4a、Range 断点续传、HLS 分片续传 |
| 1.0.40~1.0.41 | 🧵 **微博 / 贴吧平台接入** — 整贴楼层/楼中楼/图片/视频批量 |
| 1.0.42 | 🧪 **抖音图文特性表 + PC 测试台** |
| **1.0.43** | 📸 **抖音图文 / slides 全量** — 36 图单帖 4.5MB 全量落盘、短链落点判形态、纯口令候选点选 |
**第六阶段 · 国际化、专用签名与架构演进（2026-12）**

| 版本 | 亮点 |
|---|---|
| v2.0.0 | 🚀 **2.0 架构全面重构与正式版** — 启用规范 SemVer 版本号（`v2.0.0`）、全新 `omnidl_qaqmin` 专用发布签名、Android 原生中英自适应 + 四国语言 README、代码级 `qaqmin` 出处与加密校验、`DownloadService` 前台下载服务、FIFO 多任务队列、`QuickShareActivity` 一键分享直下、仅音频 (M4A) + 画质上限选择、47 MB `arm64-v8a` 精简包、Codeberg 镜像 + 三通道更新检查、`omnidl/` 模块化 Python 内核、0 Kotlin 告警与 GitHub Actions CI |
| v2.1.0 | 🧹 **剪贴板智能提示、缓存清理、X 平台模块化与自动发版 CI** — 新增切回应用时剪贴板链接轻提示直下、关于页一键清理临时缓存、从 `downloader.py` 拆出 `omnidl/platforms/twitter.py`、根目录旧原型归档至 `legacy/`，并新增打 tag 自动发版流水线 `.github/workflows/release.yml` |
| v2.2.0 | 🔥 **应用内一键热更新 `yt-dlp`** — 在关于页新增 **Update yt-dlp**（`omnidl/updater.py`），直接从 PyPI 拉取最新纯 Python 版 `yt-dlp`、校验官方 SHA-256 并原子热替换加载，海外站点改版无需重装 APK |
| v2.3.0 | 🌐 **多行批量入队与自定义代理（HTTP/SOCKS5）** — 支持输入框一次粘贴多行链接一键整批加入队列下载、新增可持久化自定义代理设置（`🌐 代理`），并补充 Obtainium 自动更新指南 |
| v2.3.1 | 🛠️ **Android 客户端修复与 Cookie 隐私加固** — 修复 `QuickShareActivity` 自动下载与 `singleTask` `onNewIntent` 丢弃分享链接问题、补全纯音频 MIME 映射（`.m4a`/`.mp3`/`.opus`/`.ogg`/`.flac`/`.wav`/`.aac`）、Cookie 备份迁移至应用私有目录 `filesDir/cookie_backup` 并补齐 `pixiv` 还原，同步更新文档与版本号 |
| **v2.4.0** | ⚙️ **真后台下载引擎与独立设置页** — 下载队列与执行引擎迁入前台 `DownloadService`、持久化队列 + 进度区/通知栏取消 + 失败重试弹窗、新增独立 `SettingsActivity`（仅 Wi-Fi 下载、自定义 `Downloads/` 子目录、Netscape `cookies.txt` 导入、默认下载偏好）、历史记录扩容至 500 条并修复 `.github/workflows/release.yml` |

[⬇️ 最新 Release](https://github.com/qaqmin/OmniDL/releases/latest) — **APK 下载点这里 / Download APK here**

---

---

## 🛠️ 构建与签名

```bash
cd standalone-android
echo "sdk.dir=$ANDROID_HOME" > local.properties
export PYTHON_PATH=$(which python3.12)
./gradlew assembleDebug
```

密钥与口令绝不入库，可通过 `signing/keystore.properties` 或环境变量（`UD_KEYSTORE` / `UD_STORE_PASSWORD` / `UD_KEY_ALIAS` / `UD_KEY_PASSWORD`）注入正式签名。

---

## ☕ 随缘赞助

这个项目是利用业余时间用爱发电写出来的。如果恰好帮到了你，欢迎随缘投喂，或者直接点个 **Star** 支持一下！

> **Tip:** 建议使用 **BNB Smart Chain (BEP-20)** 网络以降低转账手续费。

<p align="center">
    <img src="docs/images/sponsor_qr.png" alt="Sponsor QR (Binance · BEP-20)" width="360">
</p>

<p align="center"><i>币安收款二维码 · USDT · BNB Smart Chain / BEP-20</i></p>

---

## ⚠️ 免责声明

1. 本软件为**非官方**媒体下载工具，与各内容平台官方无任何关联。
2. 本软件及源码**仅供学习交流与个人备份使用，严禁用于商业用途**。
3. 请尊重内容创作者权益，切勿将下载内容用于商业传播。
4. 使用本软件产生的一切后果由使用者自行承担。

---

<p align="center">
    <sub>Original Author &amp; Maintainer: <a href="https://github.com/qaqmin">qaqmin</a> | Repository: <a href="https://github.com/qaqmin/OmniDL">github.com/qaqmin/OmniDL</a> | License: AGPL v3.0</sub>
</p>
