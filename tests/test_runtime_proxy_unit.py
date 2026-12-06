# OmniDL - Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
"""Unit tests for custom proxy runtime configuration."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "standalone-android", "app", "src", "main", "python"))
from omnidl.runtime import set_custom_proxy


def test_set_and_clear_proxy():
    got = set_custom_proxy("127.0.0.1:7890")
    assert got == "http://127.0.0.1:7890"
    assert os.environ.get("https_proxy") == "http://127.0.0.1:7890"

    got2 = set_custom_proxy("socks5://127.0.0.1:1080")
    assert got2 == "socks5://127.0.0.1:1080"
    assert os.environ.get("ALL_PROXY") == "socks5://127.0.0.1:1080"

    got3 = set_custom_proxy("")
    assert got3 == ""
    assert "https_proxy" not in os.environ
    assert "ALL_PROXY" not in os.environ


if __name__ == "__main__":
    test_set_and_clear_proxy()
    print("PASS test_runtime_proxy_unit")
