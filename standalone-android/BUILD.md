# Standalone Android Build Guide

> Official Repository: https://github.com/qaqmin/OmniDL  
> Author: qaqmin

## Prerequisites

- **JDK 17** (`JAVA_HOME` pointing to JDK 17)
- **Android SDK** with `platforms;android-34` and `build-tools`
- **Python 3.12** (Chaquopy 16 supports up to Python 3.12)

## Debug Build

```bash
cd standalone-android
export PYTHON_PATH=$(which python3.12)
./gradlew testDebugUnitTest assembleDebug
```

Output APK: `standalone-android/app/build/outputs/apk/debug/app-debug.apk`

## Signed Release Build

Keystores and passwords are never committed to Git. Provide signing credentials via `signing/keystore.properties` (gitignored) or environment variables:

```properties
UD_KEYSTORE=/path/to/omnidl_release.jks
UD_STORE_PASSWORD=your_store_password
UD_KEY_ALIAS=omnidl_qaqmin
UD_KEY_PASSWORD=your_key_password
```

Then run:

```bash
./gradlew assembleRelease
```

Output APK: `standalone-android/app/build/outputs/apk/release/app-release.apk`
