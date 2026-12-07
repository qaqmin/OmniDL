<p align="center">
  <b>English</b> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.ja.md">日本語</a> | <a href="README.ko.md">한국어</a>
</p>

# <p align="center">OmniDL</p>
<p align="center"><strong>Universal Local Media Downloader for Android | Paste Any Link · Auto-Detect · 1000+ Sites Video &amp; Image Downloads | 100% On-Device · Zero Server · No Ads | Kotlin · Python · yt-dlp · FFmpegKit</strong></p>
<p align="center">
    <a href="https://github.com/qaqmin/OmniDL/releases/latest">
        <img alt="Latest Release" src="https://img.shields.io/github/v/release/qaqmin/OmniDL?style=flat&color=blue">
    </a>
    <a href="https://github.com/qaqmin/OmniDL/actions/workflows/ci.yml">
        <img alt="CI Status" src="https://github.com/qaqmin/OmniDL/actions/workflows/ci.yml/badge.svg">
    </a>
    <a href="https://github.com/qaqmin/OmniDL/blob/main/LICENSE">
        <img alt="License" src="https://img.shields.io/badge/License-AGPL%203.0-green.svg">
    </a>
    <img alt="API" src="https://img.shields.io/badge/API-26%2B-brightgreen">
    <img alt="yt-dlp" src="https://img.shields.io/badge/yt--dlp-1000%2B%20sites-orange">
</p>

---

## 🌐 Sister Project · TiebaLite

> **Want a clean Android client for Baidu Tieba?**
>
> Built by the same maintainer — **[TiebaLite](https://github.com/qaqmin/TiebaLite)**:
> Unofficial Baidu Tieba Android client with one-tap check-in across 3000+ forums, draft recall, Android 5.0 → 16 compatibility, Compose · Kotlin · zero ads.
>
> **[→ Visit TiebaLite Repository](https://github.com/qaqmin/TiebaLite)**

---

> ### 👤 Maintainer's Corner
> When you notice this repo hasn't shipped a new version or fixed bugs for a while, the maintainer is most likely **traveling, delivering food, gaming, or writing novels**,
> or shuttling between the **US / Korea / Japan stock and forex markets** — or perhaps claiming unemployment benefits. Life's script is never monotonous.
>
> But rest assured: **every reported bug will be investigated and fixed, one by one.**
>
> - 📱 **Test devices**: Samsung Galaxy S-series flagships + Z Fold series (HK ROM)
> - 🚀 **Planned**: OPPO / vivo / Xiaomi real-device coverage down the road
> - 🐉 **HarmonyOS status**: No HarmonyOS device on hand for now, so HarmonyOS-side bugs are hard to reproduce in the short term; PRs from HarmonyOS users are always welcome

---

## ✨ Why OmniDL

| Feature | Description |
|------|------|
| 🧠 **Smart Link Detection** | Powered by yt-dlp with custom parsers covering 1000+ sites — paste or share any link |
| 🎥 **Bilibili 4K Downloads** | Automatically fetches true 4K (3840×2160) on 4K Limited-Free videos and full-site 4K for Premium accounts |
| 🔊 **Lossless Audio/Video Muxing** | Built-in FFmpegKit (FFmpeg 6.0) `-c copy` muxing with MediaMuxer fallback and PTS rebuild |
| 📱 **100% Local & Offline Engine** | Runs entirely on your Android device — no relay server, no tracking, no telemetry |
| 🐍 **Python-on-Android** | Chaquopy 16 embeds Python 3.12 and `yt-dlp` directly inside the APK |
| 📕 **Xiaohongshu 2026 Pipeline** | Dual image/video pipelines, `xsec_token`, `xhslink.cn` shortlinks, and high-res WB_DFT images |
| 📸 **Douyin Photo / Slides Batch** | Downloads watermark-free original images from note & slides posts; share-text candidate picker |
| 💬 **WeChat, Weibo, Tieba & Pixiv** | Dedicated pipelines for WeChat articles/live photos/Channels, Weibo, Tieba threads, and Pixiv ugoira |
| ▶️ **YouTube, TikTok, X, Instagram** | High-bitrate streams, Range/HLS resume, and WebView cookie bridge for login-gated content |
| 📂 **System Gallery Integration** | Writes directly via Android MediaStore to Downloads / Gallery |
| 🚫 **Zero Ads** | No banners, no promotions, no analytics |
| 📦 **One-Tap Install** | Download signed APKs directly from [GitHub Releases](https://github.com/qaqmin/OmniDL/releases/latest) |

---

## 📖 Overview

**OmniDL** (`https://github.com/qaqmin/OmniDL`) is a **100% local** Android media downloader built with Kotlin + Chaquopy (embedded Python 3.12) + `yt-dlp` + FFmpegKit. Every link is parsed, downloaded, and muxed directly on your device without passing through any third-party server.

## 🆕 Latest Release — `v2.4.0`

- **True Background `DownloadService` Engine (`v2.4.0`)**: Moved queue execution, `PythonBridge` downloads, FFmpegKit remuxing, and MediaStore saving out of `MainActivity` into the foreground `DownloadService` so downloads keep running reliably in the background and you can enqueue new links anytime without disabling the Download button.
- **Persistent Queue, Cancel & Retry (`v2.4.0`)**: Added Gson-backed queue persistence across restarts, live `StateFlow` UI updates, one-tap Cancel in both the progress bar and notification tray, and a Queue Management dialog (`Retry Failed`, `Cancel Active`, `Clear Finished`).
- **Dedicated `SettingsActivity` (`v2.4.0`)**: Added a full Settings screen accessible from the gear button with Download Defaults (Audio-Only, Quality Cap, Wi-Fi Only downloads, Custom `Downloads/` subdirectory), Network & Cookies (persisted HTTP/SOCKS5 proxy + Netscape `cookies.txt` import), and Tools (`Update yt-dlp`, `Clear Temporary Cache`, `About OmniDL`).
- **500-Item History & Release CI Fix (`v2.4.0`)**: Raised retained download history from 100 to 500 items via `MediaStoreSaver` and fixed `.github/workflows/release.yml` APK output handling.

### 🔄 Auto-Update via Obtainium

1. Install [Obtainium](https://github.com/ImranR98/Obtainium) and tap **Add App**.
2. Enter `https://github.com/qaqmin/OmniDL` as the **App Source URL**.
3. *(Optional)* Set **Filter APKs by Regular Expression** to `arm64-v8a.*\.apk$` for the slim `arm64-v8a` build, then tap **Add**.

## 🎬 Bilibili Quality Matrix

| Video Type | Anonymous | Free Account | Premium (大会员) |
|---|---|---|---|
| **4K Limited-Free** | 480P | **✅ True 4K (3840×2160)** | ✅ True 4K |
| **4K Exclusive** | 480P | 1080P (server-side limit) | **✅ True 4K** |
| **1080P High-Bitrate / 60fps** | 480P | ✅ **Auto-max** | ✅ |
| **HDR / Dolby Vision** | — | — | ✅ |

## 📋 Version History

> Continuous rapid iteration from `v0.8.0` to `v2.4.0` — every milestone along the road preserved below.

**Prologue · Foundation (2026-06)**

| Version | Highlights |
|---|---|
| v0.8.0 | 🚀 Initial release — Chaquopy + yt-dlp embedded on Android, 1000+ sites supported |
| v0.9.1~0.9.11 | 🏗️ Three pipeline architecture iterations: edith API → `__INITIAL_STATE__` → yt-dlp + Cookie bridge |
| v1.0.0~1.0.3 | 📕 Xiaohongshu production pipeline — Triple-Pass URL normalization + batch image download + 3-tier fallback + `xsec_token` |

**Phase 1 · Relaunch & Branding (2026-09-02)**

| Version | Highlights |
|---|---|
| v1.0.4 | 🧬 **2026 Pipeline Overhaul** — `new Map()` balanced-bracket parser, camelCase dual-format compatibility, `.note` unwrapping, `xsec_token` end-to-end, `xhslink.cn` shortlinks, `EF4~EF7` bitrate selection, plus PC test harness (`tests/xhs_harness.py`) |
| 1.0.5~1.0.7 | 🧭 **About Center** — Permanent About entry (repo link, version info, update check) |
| 1.0.8 | 🌐 **Dual-Channel Update Check** — Automatic fallback from `api.github.com` to `releases/latest` redirect |
| Signing | 🔏 **Dedicated Signing Line** — Stable release keystore for seamless in-place upgrades |

**Phase 2 · Bilibili Audio Engine (2026-09-03)**

| Version | Highlights |
|---|---|
| 1.0.9 | 🔊 **Dual-Stream Architecture** — Bilibili DASH split downloads + Kotlin↔Python progress callbacks |
| 1.0.10 | 🎯 **Format Fallback** — Video-only safe fallback when no muxer is available |
| 1.0.11 | ⚙️ **MediaMuxer Remux** — On-device lossless dual-track muxing with zero external dependencies |
| 1.0.12 | 🧬 **Codec Pinning** — Prefer H.264 (`avc1`) to avoid MediaMuxer AV1/HEVC issues |
| 1.0.13 | 🔧 **Track Hardening** — Early `selectTrack` + 4 MB frame buffer |
| 1.0.14 | 🚀 **Bundled FFmpegKit (FFmpeg 6.0)** — Lossless `-c copy` muxing across fragmented fMP4 streams |

**Phase 3 · Muxing Pipeline Hardening (2026-09-03)**

| Version | Highlights |
|---|---|
| 1.0.15~1.0.17 | 🔬 **Diagnostics** — Engine load fix + `OmniDL-Merge` session log capture |
| 1.0.18 | 🧯 **Same-Name Conflict Fix** — Append `_merged` suffix so ffmpeg never rejects in-place edits |
| 1.0.19 | 📂 **Direct Gallery Save** — Write merged outputs through MediaStore to Downloads / Gallery |
| 1.0.20 | 🖥️ **PTS Rebuild** — `-fflags +genpts -avoid_negative_ts make_zero` fixes green-screen B-frame streams |

**Phase 4 · 4K Quality Pipeline (2026-09-04)**

| Version | Highlights |
|---|---|
| **1.0.21** | 🎬 **Bilibili 4K Engine** — Requests `qn=120` + `fourk` when signed in, verifies server-delivered `id==120` streams (on-device verified: 349.6 MB · 3840×2160 · 12.6 Mbps with AAC audio), auto-fallbacks to highest permitted stream; `[bili4k]` telemetry & backoff retry; gRPC bridge reserved |

**Phase 5 · Multi-Platform Expansion (2026-09-05 ~ 10-27)**

| Version | Highlights |
|---|---|
| 1.0.22 | 🐍 **Python 3.12 Runtime** — Chaquopy upgrade + yt-dlp baseline |
| 1.0.23 | 🍉 **Xigua Pipeline** — YouTube fixes + universal dual-stream engine |
| 1.0.24 | 📸 **Douyin WebView Pipeline** — Stable extraction under strict anti-bot gating |
| 1.0.25~1.0.27 | 📕 **Xiaohongshu Video Fixes** — Routing fix, double-extension fix, login refactor |
| 1.0.28~1.0.29 | 🔗 **Douyin Shortlink Resolution** — Direct `video_id` extraction bypassing WebView challenges |
| 1.0.30~1.0.31 | 🎬 **91porna Pipeline** — Dual-layer packer + AES-128 HLS |
| 1.0.32 | 🎥 **missav Pipeline** — Surrit HLS + TS→MP4 remux (935 segments / 3.0 GB verified) |
| 1.0.33 | ⚡ **avbebe Fast-Path** — Archives direct pass-through, 1080p verified |
| 1.0.34 | 🐦 **TikTok Downloads** |
| 1.0.35 | 𝕏 **X (Twitter) Downloads** |
| 1.0.36 | 💬 **WeChat Articles & Live Photos** |
| 1.0.37 | 📺 **WeChat Channels Pipeline** — Yuanbao cookie two-hop resolution + direct H.264 download |
| 1.0.38 | ▶️ **YouTube Dedicated Pipeline** — Highest-bitrate H.264+M4A, HTTP Range resume, HLS segment resume |
| 1.0.40~1.0.41 | 🧵 **Weibo & Baidu Tieba** — Full thread/reply/image/video batch downloads |
| 1.0.42 | 🧪 **Douyin Photo Matrix + PC Test Harness** |
| 1.0.43 | 📸 **Douyin Photo / Slides Full Batch** — 36 watermark-free images verified, shortlink type detection, share-text candidate picker |

**Phase 6 · Global Release, Signing & Architecture (2026-12)**

| Version | Highlights |
|---|---|
| v2.0.0 | 🚀 **2.0 Architecture Overhaul** — Clean SemVer (`v2.0.0`), dedicated `omnidl_qaqmin` release key, native EN/ZH auto-i18n + 4-language READMEs, `qaqmin` provenance (`SignatureMark`, `BuildConfig`, Manifest), foreground `DownloadService`, FIFO multi-task queue, `QuickShareActivity` one-tap auto-download, Audio-Only (M4A) + Quality Cap selector, 47 MB `arm64-v8a` slim builds, Codeberg mirror + 3-channel update check, modular `omnidl/` Python core, 0 Kotlin warnings & GitHub Actions CI |
| v2.1.0 | 🧹 **Smart Clipboard Prompt, Cache Cleanup, Twitter Module & Auto-Release CI** — Added non-intrusive clipboard link Snackbar on app resume, one-tap temporary cache cleanup in About dialog, extracted `omnidl/platforms/twitter.py`, archived legacy Flask/Capacitor prototypes to `legacy/`, and added tag-triggered `.github/workflows/release.yml` |
| v2.2.0 | 🔥 **In-App `yt-dlp` Hot-Updater** — Added one-tap **Update yt-dlp** in the About dialog (`omnidl/updater.py`) that downloads the latest pure-Python wheel from PyPI, verifies its SHA-256 digest, and atomically hot-reloads `yt-dlp` without reinstalling the APK |
| v2.3.0 | 🌐 **Multi-Line Batch Queue & Custom Proxy (HTTP/SOCKS5)** — Paste multiple links (one per line) to batch-queue all downloads in one tap, added persisted Custom Proxy settings dialog (`🌐 Proxy`), and added Obtainium auto-update guide |
| v2.3.1 | 🛠️ **Android Bug Fixes & Cookie Privacy Hardening** — Fixed `QuickShareActivity` auto-download and `singleTask` `onNewIntent` handling, completed Audio-Only MIME mappings (`.m4a`/`.mp3`/`.opus`/`.ogg`/`.flac`/`.wav`/`.aac`), migrated cookie backups to app-private `filesDir/cookie_backup` with `pixiv` restore support, and synchronized docs/versioning |
| **v2.4.0** | ⚙️ **True Background Download Engine & Settings Screen** — Moved queue execution, downloading, muxing, and MediaStore saving into foreground `DownloadService`, added persistent queue with cancel/retry & notification-tray cancel, added dedicated `SettingsActivity` (Wi-Fi Only downloads, custom `Downloads/` subdirectory, Netscape `cookies.txt` import, persisted defaults), raised download history to 500 items, and fixed `.github/workflows/release.yml` |

---

## 🛠️ Build Instructions

### Prerequisites
- **JDK 17**
- **Android SDK** (`compileSdk 34`)
- **Python 3.12** (required at build time by Chaquopy 16; point `PYTHON_PATH` to it)

### Build Commands
```bash
cd standalone-android
echo "sdk.dir=$ANDROID_HOME" > local.properties
export PYTHON_PATH=$(which python3.12)
./gradlew assembleDebug
```

### Signing Configuration
No signing keys or passwords are stored in this repository (`signing/*.jks` and `signing/keystore.properties` are gitignored). To build a signed release APK, create `signing/keystore.properties` (or pass the same keys as environment variables):

```properties
UD_KEYSTORE=/path/to/omnidl_release.jks
UD_STORE_PASSWORD=***
UD_KEY_ALIAS=omnidl_qaqmin
UD_KEY_PASSWORD=***
```

---

## ☕ Optional Sponsorship

This project is written in spare time, powered purely by passion. If OmniDL saves you time or solves a problem, feel free to tip voluntarily — or simply give the repo a **Star**!

> **Tip:** To keep transfer fees low, **BNB Smart Chain (BEP-20)** is recommended.

<p align="center">
    <img src="docs/images/sponsor_qr.png" alt="Sponsor QR (Binance · BEP-20)" width="360">
</p>

<p align="center"><i>Binance Wallet QR · USDT · BNB Smart Chain / BEP-20</i></p>

---

## ⚠️ Disclaimer

1. This software is an **unofficial** media downloader and is not affiliated with any content platform.
2. This software and source code are **for learning and personal backup purposes only. Commercial use is strictly prohibited**.
3. Please respect content creators' rights and do not redistribute downloaded media commercially.
4. All consequences arising from using this software are borne solely by the user.

---

<p align="center">
    <sub>Original Author &amp; Maintainer: <a href="https://github.com/qaqmin">qaqmin</a> | Repository: <a href="https://github.com/qaqmin/OmniDL">github.com/qaqmin/OmniDL</a> | License: AGPL v3.0</sub>
</p>
