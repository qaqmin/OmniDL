# OmniDL - Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
"""Unit tests for omnidl modular package & audio_only parameter."""
import inspect
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "standalone-android", "app", "src", "main", "python"))
import downloader
from omnidl import AUTHOR, REPO_URL
from omnidl.audio import download_audio_only


def test_provenance():
    assert AUTHOR == "qaqmin"
    assert REPO_URL == "https://github.com/qaqmin/OmniDL"
    assert downloader.__author__ == "qaqmin"
    assert downloader.__repo__ == "https://github.com/qaqmin/OmniDL"


def test_download_video_audio_only_signature():
    sig = inspect.signature(downloader.download_video)
    assert "audio_only" in sig.parameters
    assert sig.parameters["audio_only"].default is False
    assert "max_height" in sig.parameters
    assert sig.parameters["max_height"].default == 0
    assert callable(download_audio_only)


if __name__ == "__main__":
    test_provenance()
    test_download_video_audio_only_signature()
    print("PASS test_audio_only_unit")
