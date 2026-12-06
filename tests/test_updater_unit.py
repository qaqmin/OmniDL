# OmniDL - Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
"""Unit tests for in-app yt-dlp hot-updater (SHA-256 verification & atomic swap)."""
import hashlib
import json
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "standalone-android", "app", "src", "main", "python"))
from omnidl import updater


def test_wheel_install_and_sha_check():
    with tempfile.TemporaryDirectory() as td:
        whl = os.path.join(td, "yt_dlp-test-py3-none-any.whl")
        override = os.path.join(td, "ytdlp_override")
        with zipfile.ZipFile(whl, "w") as zf:
            zf.writestr("yt_dlp/__init__.py", "from . import version\n")
            zf.writestr("yt_dlp/version.py", '__version__ = "2099.01.01"\n')
        sha = hashlib.sha256(open(whl, "rb").read()).hexdigest()

        # Bad SHA must raise
        failed = False
        try:
            updater.install_wheel_file(whl, override, expected_sha256="0" * 64)
        except ValueError:
            failed = True
        assert failed, "Bad SHA-256 should be rejected"

        # Good SHA must install & activate
        updater.install_wheel_file(whl, override, expected_sha256=sha)
        info = json.loads(updater.get_ytdlp_info(override))
        assert info["success"] and info["version"] == "2099.01.01" and info["source"] == "updated", info

        # Reset must restore bundled version
        restored = json.loads(updater.reset_ytdlp(override))
        assert restored["success"] and restored["source"] == "bundled", restored


if __name__ == "__main__":
    test_wheel_install_and_sha_check()
    print("PASS test_updater_unit")
