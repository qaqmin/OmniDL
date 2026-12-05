<p align="center">
  <a href="README.md">English</a> | <a href="README.zh-CN.md">简体中文</a> | <a href="README.ja.md">日本語</a> | <b>한국어</b>
</p>

# <p align="center">OmniDL</p>
<p align="center"><strong>Android 100% 로컬 미디어 다운로더 | 링크 붙여넣기 · 자동 인식 · 1000+ 사이트 영상/이미지 다운로드 | 서버 없음 · 광고 없음 | Kotlin · Python · yt-dlp · FFmpegKit</strong></p>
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

## 🌐 자매 프로젝트 · TiebaLite

> 같은 메인테이너가 제작한 광고 없는 비공식 Baidu Tieba Android 클라이언트 **[TiebaLite](https://github.com/qaqmin/TiebaLite)** 도 함께 확인해 보세요.

---

## ✨ 주요 기능

| 기능 | 설명 |
|------|------|
| 🧠 **스마트 링크 감지** | `yt-dlp` 및 전용 파서로 1000+ 사이트 지원 — 링크 공유 또는 붙여넣기로 즉시 다운로드 |
| 🎥 **Bilibili 4K 지원** | 4K 무료 공개 영상 3840×2160 다운로드 및 프리미엄 계정 전체 4K 지원 |
| 🔊 **무손실 오디오/비디오 병합** | 내장 FFmpegKit(FFmpeg 6.0) `-c copy` 무손실 병합 및 MediaMuxer 폴백 |
| 📱 **100% 로컬 실행** | 외부 중계 서버·추적·광고 없이 기기 내부에서만 동작 |
| 🐍 **Python-on-Android** | Chaquopy 16으로 Python 3.12와 `yt-dlp`를 APK 내부에서 직접 실행 |
| 📸 **주요 플랫폼 전용 파이프라인** | YouTube / X / TikTok / Instagram / Pixiv(우구이라 MP4 변환) / Xiaohongshu / Douyin / Weibo / WeChat / Tieba 지원 |
| 📂 **갤러리 즉시 연동** | Android MediaStore로 Downloads 폴더에 저장되어 갤러리에 바로 표시 |
| 📦 **원탭 설치** | [GitHub Releases](https://github.com/qaqmin/OmniDL/releases/latest)에서 서명된 APK 다운로드 |

---

## 🆕 최신 릴리스 — `ai.1.0.46`

- 앱 UI·로그·빌드 문서를 영문화하고 4개 국어 README(EN / 简体中文 / 日本語 / 한국어)를 정리했습니다.
- 앱 내 About, 업데이트 확인 채널 및 코드 수준 저작권 표기를 `qaqmin`(`https://github.com/qaqmin/OmniDL`)으로 통합했습니다.
- OmniDL 전용 릴리스 서명 키(`omnidl_qaqmin`)를 적용하여 향후 버전에서 덮어쓰기 업데이트를 지원합니다.
- 실기기 에뮬레이터 프록시 탐색 차단, `allowBackup="false"`, Kotlin 컴파일 경고 0건 달성 및 GitHub Actions CI를 추가했습니다.

📋 [전체 버전 기록 (CHANGELOG.md)](CHANGELOG.md)

## 🛠️ 빌드 방법

```bash
cd standalone-android
echo "sdk.dir=$ANDROID_HOME" > local.properties
export PYTHON_PATH=$(which python3.12)
./gradlew assembleDebug
```

---

## ☕ 자율 후원

본 프로젝트는 여가 시간에 열정으로 개발되고 있습니다. 도움이 되셨다면 **Star** 또는 자율 후원으로 응원해 주세요(수수료가 낮은 **BNB Smart Chain / BEP-20** 권장).

<p align="center">
    <img src="docs/images/sponsor_qr.png" alt="Sponsor QR (Binance · BEP-20)" width="360">
</p>

<p align="center"><i>Binance Wallet QR · USDT · BNB Smart Chain / BEP-20</i></p>

---

## ⚠️ 면책 조항

1. 본 소프트웨어는 **비공식** 미디어 다운로드 도구이며, 각 플랫폼 공식과는 아무런 관련이 없습니다.
2. 본 소프트웨어 및 소스코드는 **학습 및 개인 백업 목적으로만 사용되며, 상업적 사용은 엄격히 금지**됩니다.
3. 콘텐츠 제작자의 권리를 존중하며 다운로드한 콘텐츠를 상업적으로 배포하지 마십시오.
4. 본 소프트웨어 사용으로 발생하는 모든 결과는 사용자 본인이 책임집니다.

---

<p align="center">
    <sub>Original Author &amp; Maintainer: <a href="https://github.com/qaqmin">qaqmin</a> | Repository: <a href="https://github.com/qaqmin/OmniDL">github.com/qaqmin/OmniDL</a> | License: AGPL v3.0</sub>
</p>
