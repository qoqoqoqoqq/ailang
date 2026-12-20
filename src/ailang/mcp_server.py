"""The thin stdio MCP tool layer for ailang (ROADMAP P1-5).

A second protocol adapter besides the FastAPI kernel :mod:`ailang.server`:
a minimal JSON-RPC 2.0 over stdio implemented with the stdlib (one JSON
request/response per line, newline-delimited), with no new MCP SDK dependency.

Zero business-logic divergence: the four tools call existing kernel functions
directly —

- ``parse``  → :func:`ailang.adapter.parse_project`
- ``query``  → :func:`ailang.query.ProjectIndex.query`
- ``schema`` → :func:`ailang.schema.render_context`
- ``budget`` → :func:`ailang.budget.select_within_budget`

No HTTP, no duplicated business logic, no in-process draft cache (each call
re-parses from ``root``), so :func:`handle_message` is a pure function, easy
to test; only :func:`main` actually occupies stdin/stdout to run the loop.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from .adapter import ProjectDraft, parse_project
from .budget import select_within_budget
from .query import Query, QueryField, QueryOperator
from .schema import InclusionLevel, render_context


PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "ailang", "version": "0.1.0"}

# Tool definitions exposed via tools/list. All annotations are read-only
# (consistent with the kernel's read-only positioning).
_READ_ONLY = {"readOnlyHint": True, "destructiveHint": False}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "parse",
        "description": "解析 Python 项目目录 → 语义层草案 JSON（调 parse_project）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "项目根目录绝对路径"},
                "max_files": {"type": "integer", "default": 500},
            },
            "required": ["root"],
        },
        "annotations": dict(_READ_ONLY),
    },
    {
        "name": "query",
        "description": "在已解析项目上做结构化查询（调 ProjectIndex.query）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "项目根目录绝对路径"},
                "field": {"type": "string", "enum": [f.value for f in QueryField]},
                "op": {"type": "string", "enum": [o.value for o in QueryOperator]},
                "value": {"type": "string"},
            },
            "required": ["root", "field", "op", "value"],
        },
        "annotations": dict(_READ_ONLY),
    },
    {
        "name": "schema",
        "description": "稳定 XML 语义上下文（调 render_context）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "项目根目录绝对路径"},
                "inclusion": {
                    "type": "string",
                    "enum": [i.value for i in InclusionLevel],
                    "default": InclusionLevel.STANDARD.value,
                },
            },
            "required": ["root"],
        },
        "annotations": dict(_READ_ONLY),
    },
    {
        "name": "budget",
        "description": "语义字段排名 + token 预算选择（调 select_within_budget）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "项目根目录绝对路径"},
                "budget": {"type": "integer", "minimum": 0},
            },
            "required": ["root", "budget"],
        },
        "annotations": dict(_READ_ONLY),
    },
]

_TOOL_NAMES = frozenset(t["name"] for t in TOOLS)


class _InvalidParams(Exception):
    """Missing or invalid parameters → JSON-RPC -32602."""


def _require(arguments: dict[str, Any], key: str) -> Any:
    if key not in arguments:
        raise _InvalidParams(f"missing required argument: {key}")
    return arguments[key]


def _draft(arguments: dict[str, Any]) -> ProjectDraft:
    root = _require(arguments, "root")
    max_files = arguments.get("max_files", 500)
    try:
        return parse_project(root, max_files=max_files)
    except (ValueError, OSError, TypeError) as exc:
        raise _InvalidParams(str(exc)) from exc


def _tool_parse(arguments: dict[str, Any]) -> str:
    return json.dumps(_draft(arguments).to_dict(), ensure_ascii=False)


def _tool_query(arguments: dict[str, Any]) -> str:
    draft = _draft(arguments)
    field = _require(arguments, "field")
    op = _require(arguments, "op")
    value = _require(arguments, "value")
    try:
        query = Query(QueryField(field), QueryOperator(op), value)
    except ValueError as exc:
        raise _InvalidParams(f"invalid query field/op: {exc}") from exc
    matches = draft.project_index().query(query)
    return json.dumps(
        {
            "count": len(matches),
            "results": [
                {
                    "function_name": r.function_name,
                    "dependencies": list(r.dependencies),
                    "effects": list(r.effects),
                }
                for r in matches
            ],
        },
        ensure_ascii=False,
    )


def _tool_schema(arguments: dict[str, Any]) -> str:
    draft = _draft(arguments)
    inclusion = arguments.get("inclusion", InclusionLevel.STANDARD.value)
    try:
        level = InclusionLevel(inclusion)
    except ValueError as exc:
        raise _InvalidParams(f"invalid inclusion: {inclusion!r}") from exc
    return render_context(draft, inclusion=level)


def _tool_budget(arguments: dict[str, Any]) -> str:
    draft = _draft(arguments)
    budget = _require(arguments, "budget")
    if not isinstance(budget, int) or isinstance(budget, bool) or budget < 0:
        raise _InvalidParams(f"invalid budget: {budget!r}")
    selection = select_within_budget(draft.functions, budget)
    return json.dumps(
        {
            "budget": budget,
            "estimated_tokens": selection.estimated_tokens,
            "total_score": selection.total_score,
            "selected": [
                {
                    "name": item.name,
                    "score": item.score,
                    "reasons": list(item.reasons),
                    "token_cost": item.token_cost,
                    "text": item.text,
                }
                for item in selection.selected
            ],
        },
        ensure_ascii=False,
    )


_TOOL_HANDLERS = {
    "parse": _tool_parse,
    "query": _tool_query,
    "schema": _tool_schema,
    "budget": _tool_budget,
}


def _error(rid: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _result(rid: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def handle_message(request: dict[str, Any]) -> dict[str, Any]:
    """Handle one JSON-RPC 2.0 request and return the response dict.

    Pure function: reads only its input, calls only kernel functions, does
    not touch stdin/stdout, and has no module-level cache.
    """
    rid = request.get("id")
    method = request.get("method")
    params = request.get("params") or {}
    if not isinstance(params, dict):
        return _error(rid, -32602, "params must be an object")

    if method == "initialize":
        return _result(
            rid,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "serverInfo": dict(SERVER_INFO),
                "capabilities": {"tools": {}},
            },
        )

    if method == "tools/list":
        return _result(rid, {"tools": [dict(t) for t in TOOLS]})

    if method == "tools/call":
        name = params.get("name")
        if name not in _TOOL_NAMES:
            return _error(rid, -32602, f"unknown tool: {name}")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _error(rid, -32602, "arguments must be an object")
        try:
            text = _TOOL_HANDLERS[name](arguments)
        except _InvalidParams as exc:
            return _error(rid, -32602, str(exc))
        except Exception as exc:  # Kernel exceptions always become JSON-RPC errors; the loop must never crash
            return _error(rid, -32602, f"{type(exc).__name__}: {exc}")
        return _result(rid, {"content": [{"type": "text", "text": text}]})

    return _error(rid, -32601, f"method not found: {method}")


def main() -> None:
    """stdio loop: read stdin line by line, write one JSON response to stdout."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
            response = handle_message(request)
        except Exception as exc:  # Invalid JSON / non-dict requests still get a standard error reply
            response = _error(None, -32602, f"invalid request: {exc}")
        sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
