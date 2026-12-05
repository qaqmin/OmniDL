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

## 🆕 Latest Release — `ai.1.0.44`

- **English Localization & 4-Language Docs**: Full English UI, logs, and build docs; 4-language README suite (`EN / 简体中文 / 日本語 / 한국어`).
- **Authorship & Update Channel**: Updated in-app About dialog, update checker, and embedded provenance to `qaqmin` (`https://github.com/qaqmin/OmniDL`).
- **Dedicated Release Signing Key**: Signed with OmniDL's dedicated `omnidl_qaqmin` release keystore (future releases support seamless in-place upgrades).
- **Stability & CI**: Gated emulator proxy probing behind `_is_android_emulator()`, narrowed bare `except:` blocks, set `allowBackup="false"`, cleared all Kotlin compiler warnings to 0, and added GitHub Actions CI.

## 🎬 Bilibili Quality Matrix

| Video Type | Anonymous | Free Account | Premium (大会员) |
|---|---|---|---|
| **4K Limited-Free** | 480P | **✅ True 4K (3840×2160)** | ✅ True 4K |
| **4K Exclusive** | 480P | 1080P (server-side limit) | **✅ True 4K** |
| **1080P High-Bitrate / 60fps** | 480P | ✅ **Auto-max** | ✅ |
| **HDR / Dolby Vision** | — | — | ✅ |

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
