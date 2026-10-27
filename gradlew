#!/bin/sh
# 云构建入口（ci-build 通用构建脚本要求仓库根有 ./gradlew）
# 真工程在 standalone-android/，此处只做转发：wrapper 不可执行位时用 sh 兜底。
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec sh "$DIR/standalone-android/gradlew" -p "$DIR/standalone-android" "$@"
