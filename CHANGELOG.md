# Changelog — OmniDL

> Official Repository: https://github.com/qaqmin/OmniDL  
> Author: qaqmin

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
| v2.3.1 | 🛠️ **Android Bug Fixes & Cookie Privacy Hardening** — Fixed `QuickShareActivity` auto-download (`EXTRA_AUTO_DOWNLOAD` moved to `handleSharedIntent`) and `singleTask` `onNewIntent` handling, completed Audio-Only MIME mappings (`.m4a`/`.mp3`/`.opus`/`.ogg`/`.flac`/`.wav`/`.aac`) in `saveToMediaStore` and `openFile`, migrated cookie backups to app-private `filesDir/cookie_backup` with `pixiv` restore support, and bumped Android version to `2.3.1` (`versionCode 68`) |
| **v2.4.0** | ⚙️ **True Background Download Engine & Dedicated Settings** — Moved queue execution, downloading, muxing, and MediaStore saving into foreground `DownloadService`, added persistent queue with cancel/retry & notification-tray cancel, added `SettingsActivity` (Wi-Fi Only downloads, custom `Downloads/` subdirectory, Netscape `cookies.txt` import, persisted defaults), raised download history to 500 items, fixed `.github/workflows/release.yml`, and bumped Android version to `2.4.0` (`versionCode 69`) |
