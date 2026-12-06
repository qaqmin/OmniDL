# Building OmniDL APK

> Official Repository: https://github.com/qaqmin/OmniDL  
> Author: qaqmin

The active standalone Android project lives in [`standalone-android/`](standalone-android/).

## Prerequisites

- JDK 17
- Android SDK (`compileSdk 34`)
- Python 3.12 (required by Chaquopy 16; point `PYTHON_PATH` to the executable)

## Build Commands

```bash
cd standalone-android
echo "sdk.dir=$ANDROID_HOME" > local.properties
export PYTHON_PATH=$(which python3.12)
./gradlew assembleDebug
```

For signed release builds, see [`standalone-android/BUILD.md`](standalone-android/BUILD.md).
