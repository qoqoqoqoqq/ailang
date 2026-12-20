"""本地 Web UI 测试：挂载到内核、页面可访问。

注意：NiceGUI 的 ``ui.run_with`` 是全局单例操作，同一进程只能调用一次；
因此所有断言集中在单个测试里，避免重复挂载抛 RuntimeError。
"""

from __future__ import annotations

import pytest

pytest.importorskip("nicegui")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ailang.webui import setup_webui


def test_setup_webui_mounts_page():
    app = FastAPI()
    assert setup_webui(app, mount_path="/gui") is None
    client = TestClient(app)
    # NiceGUI 页面通过挂载的子应用提供；根路径应返回 HTML 而非 404/500。
    r = client.get("/gui/")
    assert r.status_code in (200, 302)
    if r.status_code == 200:
        assert "ailang" in r.text.lower() or "<html" in r.text.lower()
