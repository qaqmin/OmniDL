# 📱 构建 Android APK

当前主构建线是 **`standalone-android/`**：Kotlin UI + Chaquopy 内嵌 Python，
yt-dlp 与全部解析管线直接在设备上运行，**纯本地、零服务器**。

> ⚠️ 仓库根目录的 `android/` 与 `app.py` 属于早期「PC Flask 后端 + Capacitor 壳」方案，
> 仅作历史归档保留，不再维护，请勿作为构建入口。

---

## 📋 前置要求

- **JDK 17+**
- **Android SDK**（compileSdk 34，build-tools 34.0.0）
- **Python 3.12**（Chaquopy 构建期需要；系统 Python 3.13 不受支持）
- Android Studio（推荐）

### 环境变量

```bash
# Windows
set ANDROID_HOME=C:\Users\你的用户名\AppData\Local\Android\Sdk
set PYTHON_PATH=C:\path\to\python3.12.exe

# Mac / Linux
export ANDROID_HOME=$HOME/Android/Sdk
export PYTHON_PATH=$(which python3.12)
```

---

## 🚀 构建步骤

```bash
cd standalone-android
echo "sdk.dir=$ANDROID_HOME" > local.properties   # Windows: sdk.dir=C\:\\...\\Sdk

# Debug（默认 debug 签名，可直接安装）
./gradlew assembleDebug

# Release（需自备 keystore，见下节）
./gradlew assembleRelease
```

产物位置：

- `standalone-android/app/build/outputs/apk/debug/app-debug.apk`
- `standalone-android/app/build/outputs/apk/release/app-release.apk`

也可以直接用 Android Studio 打开 `standalone-android/`，Build → Build APK(s)。

---

## 🔏 签名配置

**仓库不包含任何签名密钥与口令。** keystore 与 `keystore.properties` 均已 gitignore。

使用自有 keystore：

1. 将 keystore 放到 `signing/app_sign.jks`
2. 创建 `signing/keystore.properties`：

```properties
UD_STORE_PASSWORD=你的口令
UD_KEY_ALIAS=universaldownloader
UD_KEY_PASSWORD=你的口令
```

也可用同名环境变量注入（`UD_KEYSTORE` 可指定 keystore 路径）：

```bash
export UD_KEYSTORE=/path/to/app_sign.jks
export UD_STORE_PASSWORD=...
export UD_KEY_PASSWORD=...
```

未配置签名时自动回退 debug 签名，`assembleDebug` 可直接出包。

首次生成密钥：

```bash
keytool -genkey -v -keystore signing/app_sign.jks -alias universaldownloader \
        -keyalg RSA -keysize 2048 -validity 10000
```

---

## 🔧 故障排除

| 现象 | 处理 |
|---|---|
| `SDK location not found` | 确认 `standalone-android/local.properties` 里的 `sdk.dir` |
| Chaquopy 报 Python 版本不支持 | 安装 Python 3.12 并设置 `PYTHON_PATH` |
| `gradlew: Permission denied` | `chmod +x standalone-android/gradlew` |
| 构建卡在 pip install | 检查网络；Chaquopy 构建期需拉取 yt-dlp / requests / certifi |

---

## ⚠️ 注意事项

1. 首次安装需允许「安装未知来源应用」。
2. Debug APK 使用调试签名，不能覆盖安装 Release 签名版本。
3. 自行构建的 Release 与官方发布签名不同，切换时需先卸载。
