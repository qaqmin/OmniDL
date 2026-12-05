#!/usr/bin/env bash
# OmniDL - Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
# Root wrapper delegating to standalone-android/gradlew
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$ROOT_DIR/standalone-android/gradlew" -p "$ROOT_DIR/standalone-android" "$@"
