# Changelog — OmniDL

> Official Repository: https://github.com/qaqmin/OmniDL  
> Author: qaqmin

## 📋 Version History

> Continuous rapid iteration from `v0.8.0` to `ai.1.0.45` — every milestone along the road preserved below.

**Prologue · Foundation (2026-06)**

| Version | Highlights |
|---|---|
| v0.8.0 | 🚀 Initial release — Chaquopy + yt-dlp embedded on Android, 1000+ sites supported |
| v0.9.1~0.9.11 | 🏗️ Three pipeline architecture iterations: edith API → `__INITIAL_STATE__` → yt-dlp + Cookie bridge |
| v1.0.0~1.0.3 | 📕 Xiaohongshu production pipeline — Triple-Pass URL normalization + batch image download + 3-tier fallback + `xsec_token` |

**Phase 1 · Relaunch & Branding (2026-09-02)**

| Version | Highlights |
|---|---|
| v1.0.4 (`ai.1.0.4`) | 🧬 **2026 Pipeline Overhaul** — `new Map()` balanced-bracket parser, camelCase dual-format compatibility, `.note` unwrapping, `xsec_token` end-to-end, `xhslink.cn` shortlinks, `EF4~EF7` bitrate selection, plus PC test harness (`tests/xhs_harness.py`) |
| ai.1.0.5~1.0.7 | 🧭 **About Center** — Permanent About entry (repo link, version info, update check) |
| ai.1.0.8 | 🌐 **Dual-Channel Update Check** — Automatic fallback from `api.github.com` to `releases/latest` redirect |
| Signing | 🔏 **Dedicated Signing Line** — Stable release keystore for seamless in-place upgrades |

**Phase 2 · Bilibili Audio Engine (2026-09-03)**

| Version | Highlights |
|---|---|
| ai.1.0.9 | 🔊 **Dual-Stream Architecture** — Bilibili DASH split downloads + Kotlin↔Python progress callbacks |
| ai.1.0.10 | 🎯 **Format Fallback** — Video-only safe fallback when no muxer is available |
| ai.1.0.11 | ⚙️ **MediaMuxer Remux** — On-device lossless dual-track muxing with zero external dependencies |
| ai.1.0.12 | 🧬 **Codec Pinning** — Prefer H.264 (`avc1`) to avoid MediaMuxer AV1/HEVC issues |
| ai.1.0.13 | 🔧 **Track Hardening** — Early `selectTrack` + 4 MB frame buffer |
| ai.1.0.14 | 🚀 **Bundled FFmpegKit (FFmpeg 6.0)** — Lossless `-c copy` muxing across fragmented fMP4 streams |

**Phase 3 · Muxing Pipeline Hardening (2026-09-03)**

| Version | Highlights |
|---|---|
| ai.1.0.15~1.0.17 | 🔬 **Diagnostics** — Engine load fix + `OmniDL-Merge` session log capture |
| ai.1.0.18 | 🧯 **Same-Name Conflict Fix** — Append `_merged` suffix so ffmpeg never rejects in-place edits |
| ai.1.0.19 | 📂 **Direct Gallery Save** — Write merged outputs through MediaStore to Downloads / Gallery |
| ai.1.0.20 | 🖥️ **PTS Rebuild** — `-fflags +genpts -avoid_negative_ts make_zero` fixes green-screen B-frame streams |

**Phase 4 · 4K Quality Pipeline (2026-09-04)**

| Version | Highlights |
|---|---|
| **ai.1.0.21** | 🎬 **Bilibili 4K Engine** — Requests `qn=120` + `fourk` when signed in, verifies server-delivered `id==120` streams (on-device verified: 349.6 MB · 3840×2160 · 12.6 Mbps with AAC audio), auto-fallbacks to highest permitted stream; `[bili4k]` telemetry & backoff retry; gRPC bridge reserved |

**Phase 5 · Multi-Platform Expansion (2026-09-05 ~ 10-27)**

| Version | Highlights |
|---|---|
| ai.1.0.22 | 🐍 **Python 3.12 Runtime** — Chaquopy upgrade + yt-dlp baseline |
| ai.1.0.23 | 🍉 **Xigua Pipeline** — YouTube fixes + universal dual-stream engine |
| ai.1.0.24 | 📸 **Douyin WebView Pipeline** — Stable extraction under strict anti-bot gating |
| ai.1.0.25~1.0.27 | 📕 **Xiaohongshu Video Fixes** — Routing fix, double-extension fix, login refactor |
| ai.1.0.28~1.0.29 | 🔗 **Douyin Shortlink Resolution** — Direct `video_id` extraction bypassing WebView challenges |
| ai.1.0.30~1.0.31 | 🎬 **91porna Pipeline** — Dual-layer packer + AES-128 HLS |
| ai.1.0.32 | 🎥 **missav Pipeline** — Surrit HLS + TS→MP4 remux (935 segments / 3.0 GB verified) |
| ai.1.0.33 | ⚡ **avbebe Fast-Path** — Archives direct pass-through, 1080p verified |
| ai.1.0.34 | 🐦 **TikTok Downloads** |
| ai.1.0.35 | 𝕏 **X (Twitter) Downloads** |
| ai.1.0.36 | 💬 **WeChat Articles & Live Photos** |
| ai.1.0.37 | 📺 **WeChat Channels Pipeline** — Yuanbao cookie two-hop resolution + direct H.264 download |
| ai.1.0.38 | ▶️ **YouTube Dedicated Pipeline** — Highest-bitrate H.264+M4A, HTTP Range resume, HLS segment resume |
| ai.1.0.40~1.0.41 | 🧵 **Weibo & Baidu Tieba** — Full thread/reply/image/video batch downloads |
| ai.1.0.42 | 🧪 **Douyin Photo Matrix + PC Test Harness** |
| ai.1.0.43 | 📸 **Douyin Photo / Slides Full Batch** — 36 watermark-free images verified, shortlink type detection, share-text candidate picker |

**Phase 6 · Global Release, Signing & Architecture (2026-12)**

| Version | Highlights |
|---|---|
| ai.1.0.44 | 🌍 **English Localization & 4-Language Docs** — English UI & docs, `EN / 简体中文 / 日本語 / 한국어` READMEs, `qaqmin` provenance (`BuildConfig`, Manifest, AES-CTR `SignatureMark`, `AboutBox`), dedicated `omnidl_qaqmin` release signing key, emulator-only proxy gate, `allowBackup="false"`, 0 Kotlin warnings, GitHub Actions CI |
| ai.1.0.45 | 🚀 **Foreground Download Service, Native i18n & Slim ABI Splits** — Added `DownloadService` foreground notification progress (prevents background kills), native Android `values/` + `values-zh/` auto-switching i18n, Gradle ABI split APKs (`arm64-v8a` slim APK + `universal` APK), restored full Version History & `CHANGELOG.md` |
| ai.1.0.46 | 🎵 **Download Queue, Audio-Only Mode & Modular Core** — Added FIFO multi-task download queue (keep detecting & queueing links while downloading), one-tap **Audio Only (M4A)** toggle, and modular `omnidl/` Python package (`provenance.py`, `audio.py`) |
| ai.1.0.47 | 🔄 **Codeberg Mirror, 3-Channel Updates & Python Modularization** — Added official Codeberg mirror (`codeberg.org/min09577/OmniDL`) with 3-channel update fallback in `AboutBox`, extracted `omnidl/runtime.py` and `omnidl/platforms/weixin.py` out of `downloader.py`, and added `AboutBoxTest` |
| **ai.1.0.48** | ⚡ **Quick Share Auto-Download & Quality Cap Selector** — Added translucent `QuickShareActivity` (Share → `OmniDL (Quick Download)` queues downloads in one tap) and Quality selector (`Best / 1080p / 720p / 480p`) alongside Audio-Only mode |
