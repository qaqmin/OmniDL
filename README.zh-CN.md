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

## 🆕 最新版本 — `ai.1.0.44`

- **全面英文化与四语文档**：应用界面、日志、构建文档全面英文化，同步上线四语 README（EN / 简体中文 / 日本語 / 한국어）。
- **出处标识与更新通道升级**：应用内关于页、检查更新通道与代码级防盗标记全面切换至 `qaqmin`（`https://github.com/qaqmin/OmniDL`）。
- **独立专用发布签名**：启用全新 OmniDL 专用签名密钥 `omnidl_qaqmin`，后续版本永久支持平滑覆盖安装。
- **稳定性与 CI 加固**：真机屏蔽 `10.0.2.2:6789` 模拟器代理探测、收窄裸 `except:`、开启 `allowBackup="false"`、清除全部 Kotlin 编译告警并上线 GitHub Actions CI。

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
