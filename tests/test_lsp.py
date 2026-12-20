"""编辑器 LSP 接口测试（薄适配层 + stdio 端到端）。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

pytest.importorskip("pygls")
pytest.importorskip("lsprotocol")

from ailang.lsp import _uri_to_path, _word_at, build_server


def test_build_server_with_root(tmp_path):
    (tmp_path / "app.py").write_text(
        """
def helper(x):
    \"\"\"help.\"\"\"
    return x

def main(y):
    return helper(y)
""",
        encoding="utf-8",
    )
    server = build_server(str(tmp_path))
    assert server is not None
    assert hasattr(server, "feature")
    assert hasattr(server, "start_io")


def test_build_server_without_root():
    assert build_server() is not None


def test_word_at():
    assert _word_at("def helper(x):", 8) == "helper"
    assert _word_at("foo.bar()", 1) == "foo"
    assert _word_at("foo.bar()", 5) == "bar"
    assert _word_at("   ", 2) == ""
    assert _word_at("abc", 99) == ""


def test_uri_to_path_posix_and_windows():
    assert _uri_to_path("file:///tmp/a.py") == Path("/tmp/a.py")
    assert _uri_to_path("file:///C:/Users/x/a.py") == Path("C:/Users/x/a.py")
    assert _uri_to_path("http://example.com/a.py") is None


def test_lsp_stdio_hover_end_to_end():
    """真实启动 LSP 子进程，initialize + didOpen + hover 全链路。"""
    d = tempfile.mkdtemp()
    p = Path(d)
    text = "def helper(x):\n    '''help.'''\n    return x\n\ndef main(y):\n    return helper(y)\n"
    (p / "app.py").write_text(text, encoding="utf-8")

    proc = subprocess.Popen(
        [sys.executable, "-m", "ailang.lsp", "--root", d],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=os.getcwd(),
    )

    def send(msg: dict) -> None:
        data = json.dumps(msg).encode()
        proc.stdin.write(f"Content-Length: {len(data)}\r\n\r\n".encode() + data)
        proc.stdin.flush()

    def recv() -> dict:
        headers: dict[str, str] = {}
        while True:
            line = proc.stdout.readline().decode().strip()
            if not line:
                break
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        return json.loads(proc.stdout.read(int(headers.get("content-length", 0))).decode())

    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"processId": None, "rootUri": None, "capabilities": {}}})
        init = recv()
        assert init["result"]["capabilities"]["hoverProvider"] is True

        send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
        uri = "file://" + str(p / "app.py")
        send({"jsonrpc": "2.0", "method": "textDocument/didOpen",
              "params": {"textDocument": {"uri": uri, "languageId": "python", "version": 1, "text": text}}})
        line5 = text.splitlines()[5]
        col = line5.index("helper") + 2
        send({"jsonrpc": "2.0", "id": 2, "method": "textDocument/hover",
              "params": {"textDocument": {"uri": uri}, "position": {"line": 5, "character": col}}})
        hover = recv()
        value = hover["result"]["contents"]["value"]
        assert "helper" in value and "参数" in value
        assert "语义未验证" in value  # 反自欺标注
        assert "symbol ID" in value  # 稳定 symbol ID 锚点
        assert "ailang:python:app.py:helper:function" in value
    finally:
        proc.terminate()
        proc.wait(timeout=10)
