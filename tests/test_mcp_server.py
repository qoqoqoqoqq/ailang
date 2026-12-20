"""P1-5 MCP 工具层测试（TDD）。

硬约束：薄 stdio JSON-RPC 2.0 外套，业务逻辑零分叉——
每个 tool 直接调用内核函数（parse_project / ProjectIndex.query /
render_context / select_within_budget），handle_message 为纯函数、不占 stdin/stdout。
"""

from __future__ import annotations

import io
import json
import sys

from ailang import mcp_server
from ailang.mcp_server import handle_message


def _project(tmp_path) -> str:
    (tmp_path / "mod.py").write_text(
        "import requests\n\n"
        "def fetch_user(user_id):\n"
        "    '''取用户'''\n"
        "    resp = requests.get('/u')\n"
        "    return resp\n",
        encoding="utf-8",
    )
    return str(tmp_path)


def _req(method: str, params: dict | None = None, rid: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}


def _call(name: str, arguments: dict | None = None, rid: int = 1) -> dict:
    return _req("tools/call", {"name": name, "arguments": arguments or {}}, rid)


def _text(resp: dict) -> str:
    return resp["result"]["content"][0]["text"]


# ---- initialize ----


def test_initialize_structure():
    resp = handle_message(_req("initialize", rid=7))
    assert resp["jsonrpc"] == "2.0"
    assert resp["id"] == 7
    result = resp["result"]
    assert result["protocolVersion"]
    assert result["serverInfo"]["name"] == "ailang"
    assert result["serverInfo"]["version"]
    assert "tools" in result["capabilities"]


# ---- tools/list ----


def test_tools_list_has_four_tools_with_readonly_annotations():
    resp = handle_message(_req("tools/list"))
    tools = resp["result"]["tools"]
    assert {t["name"] for t in tools} == {"parse", "query", "schema", "budget"}
    for tool in tools:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"
        assert tool["annotations"]["readOnlyHint"] is True
        assert tool["annotations"]["destructiveHint"] is False


# ---- tools/call：四个工具各一例 ----


def test_tools_call_parse(tmp_path):
    root = _project(tmp_path)
    resp = handle_message(_call("parse", {"root": root}))
    data = json.loads(_text(resp))
    assert any(f["name"] == "fetch_user" for f in data["functions"])
    assert data["root"] == str(tmp_path.resolve())


def test_tools_call_query(tmp_path):
    root = _project(tmp_path)
    resp = handle_message(
        _call(
            "query",
            {"root": root, "field": "function_name", "op": "equals", "value": "fetch_user"},
        )
    )
    data = json.loads(_text(resp))
    assert data["count"] == 1
    assert data["results"][0]["function_name"] == "fetch_user"


def test_tools_call_schema(tmp_path):
    root = _project(tmp_path)
    resp = handle_message(_call("schema", {"root": root, "inclusion": "minimal"}))
    xml = _text(resp)
    assert "<ailang_context" in xml
    assert 'name="fetch_user"' in xml


def test_tools_call_budget(tmp_path):
    root = _project(tmp_path)
    resp = handle_message(_call("budget", {"root": root, "budget": 1000}))
    data = json.loads(_text(resp))
    assert data["budget"] == 1000
    assert len(data["selected"]) >= 1
    assert data["estimated_tokens"] <= 1000


# ---- JSON-RPC 错误码 ----


def test_unknown_method_is_minus_32601():
    resp = handle_message(_req("does/not/exist", rid=3))
    assert resp["jsonrpc"] == "2.0"
    assert resp["id"] == 3
    assert resp["error"]["code"] == -32601


def test_unknown_tool_is_minus_32602():
    resp = handle_message(_call("nope", {}))
    assert resp["error"]["code"] == -32602


def test_invalid_params_is_minus_32602():
    resp = handle_message(_call("parse", {}))  # 缺 root
    assert resp["error"]["code"] == -32602


def test_invalid_query_field_is_minus_32602(tmp_path):
    root = _project(tmp_path)
    resp = handle_message(
        _call("query", {"root": root, "field": "bogus", "op": "equals", "value": "x"})
    )
    assert resp["error"]["code"] == -32602


# ---- 纯函数：不占 stdin/stdout、不改全局状态 ----


def test_handle_message_is_pure(monkeypatch):
    buf = io.StringIO()
    monkeypatch.setattr(sys, "stdout", buf)
    req = _call("tools/list", rid=9)
    first = handle_message(req)
    second = handle_message(req)
    assert first == second
    assert buf.getvalue() == ""
    # 不依赖/不写入模块级草稿缓存（与 server._CACHE 区分）。
    assert not any(name.startswith("_CACHE") for name in vars(mcp_server))
