<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <b>日本語</b> | <a href="README.ko.md">한국어</a>
</p>

# <p align="center">OmniDL</p>
<p align="center"><strong>Android ローカル完結型メディアダウンローダー | リンク貼付・自動判定・1000+ サイトの動画/画像保存 | サーバー不要・広告なし | Kotlin · Python · yt-dlp · FFmpegKit</strong></p>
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

## 🌐 姉妹プロジェクト · TiebaLite

> 同一メンテナーによる広告なしの非公式 Baidu Tieba Android クライアント **[TiebaLite](https://github.com/qaqmin/TiebaLite)** も公開中です。

---

## ✨ 主な特徴

| 機能 | 説明 |
|------|------|
| 🧠 **スマートURL解析** | `yt-dlp` と独自パーサーで 1000+ サイトに対応。共有または貼り付けだけで保存可能 |
| 🎥 **Bilibili 4K 対応** | 4K 無料開放動画の 3840×2160 取得や、大会員アカウントでの全サイト 4K 保存に対応 |
| 🔊 **ロスレス音声/映像結合** | 内蔵 FFmpegKit（FFmpeg 6.0）による `-c copy` 無劣化結合と MediaMuxer フォールバック |
| 📱 **完全ローカル実行** | 外部中継サーバー・テレメトリ・広告なし。すべて端末内で完結 |
| 🐍 **Python-on-Android** | Chaquopy 16 により Python 3.12 と `yt-dlp` を APK 内に組み込み実行 |
| 📸 **主要SNS独自パイプライン** | YouTube / X / TikTok / Instagram / Pixiv（うごイラ MP4 化）/ Xiaohongshu / Douyin / Weibo / WeChat / Tieba 対応 |
| 📂 **ギャラリー連携** | Android MediaStore 経由で Downloads に保存し、ギャラリーへ即反映 |
| 📦 **APK ダウンロード** | [GitHub Releases](https://github.com/qaqmin/OmniDL/releases/latest) から署名済み APK を入手可能 |

---

## 🆕 最新リリース — `ai.1.0.47`

- UI・ログ・ビルドドキュメントを英語化し、4言語 README（EN / 简体中文 / 日本語 / 한국어）を整備。
- アプリ内「About」・アップデート確認先・ソースコード著作権情報を `qaqmin`（`https://github.com/qaqmin/OmniDL`）へ統一。
- OmniDL 専用リリース署名鍵（`omnidl_qaqmin`）を導入し、以降のバージョンで上書きアップデートに対応。
- 実機でのエミュレータプロキシ誤探测修正、`allowBackup="false"`、Kotlin コンパイル警告ゼロ化、GitHub Actions CI を追加。

📋 [全バージョン履歴 (CHANGELOG.md)](CHANGELOG.md)

## 🛠️ ビルド方法

```bash
cd standalone-android
echo "sdk.dir=$ANDROID_HOME" > local.properties
export PYTHON_PATH=$(which python3.12)
./gradlew assembleDebug
```

---

## ☕ 任意スポンサー

本プロジェクトは趣味と情熱で開発しています。役に立った場合は **Star** や任意のサポートをいただけると励みになります（手数料の低い **BNB Smart Chain / BEP-20** を推奨）。

<p align="center">
    <img src="docs/images/sponsor_qr.png" alt="Sponsor QR (Binance · BEP-20)" width="360">
</p>

<p align="center"><i>Binance Wallet QR · USDT · BNB Smart Chain / BEP-20</i></p>

---

## ⚠️ 免責事項

1. 本ソフトウェアは**非公式**のメディアダウンロードツールであり、各プラットフォーム公式とは一切関係がありません。
2. 本ソフトウェアおよびソースコードは**学習・個人バックアップ目的のみ**とし、商業利用は厳禁です。
3. コンテンツ制作者の権利を尊重し、ダウンロードした内容を商用配布しないでください。
4. 本ソフトウェアの使用により生じた一切の結果は、使用者自身が責任を負います。

---

<p align="center">
    <sub>Original Author &amp; Maintainer: <a href="https://github.com/qaqmin">qaqmin</a> | Repository: <a href="https://github.com/qaqmin/OmniDL">github.com/qaqmin/OmniDL</a> | License: AGPL v3.0</sub>
</p>
