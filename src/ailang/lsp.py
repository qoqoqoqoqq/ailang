"""编辑器接口：pygls LSP 薄适配层。

不自己解析源码、不复制内核逻辑——hover 时把符号名交给内核的结构化查询，
结果转成 LSP Hover。业务口径与 HTTP 内核 / Web UI / Skill 完全一致。

依赖：pygls >= 3（可选；缺失时抛清晰错误）。
启动：``python -m ailang.lsp``（stdio JSON-RPC，供编辑器挂载）。
"""

from __future__ import annotations

from typing import Any

from lsprotocol import types as lsp

from .adapter import ProjectDraft, parse_project
from .symbols import from_draft


def _compatible_language_server() -> Any:
    """兼容 pygls 3.x（pygls.lsp.server）与 2.x（pygls.server）。"""
    try:
        from pygls.lsp.server import LanguageServer
    except ImportError:  # pragma: no cover - 旧版本回退
        from pygls.server import LanguageServer  # type: ignore[no-redef]
    return LanguageServer


LanguageServer = _compatible_language_server()


def build_server(root: str | None = None) -> Any:
    """构造 LSP server 并注册 ailang hover。"""
    server = LanguageServer("ailang", "0.1.0")
    state: dict[str, Any] = {"draft": None}
    if root:
        state["draft"] = parse_project(root)

    @server.feature(lsp.TEXT_DOCUMENT_DID_OPEN)
    def on_open(params: lsp.DidOpenTextDocumentParams) -> None:
        # 编辑器打开文件时，若尚未加载语义层，用文件所在项目根自动加载一次。
        if state["draft"] is not None:
            return
        uri = params.text_document.uri
        path = _uri_to_path(uri)
        if path:
            state["draft"] = parse_project(str(path.parent))

    @server.feature(lsp.TEXT_DOCUMENT_HOVER)
    def hover(params: lsp.HoverParams) -> lsp.Hover | None:
        draft: ProjectDraft | None = state["draft"]
        if draft is None:
            return None
        position = params.position
        doc = server.workspace.get_text_document(params.text_document.uri)
        lines = doc.lines
        if position.line >= len(lines):
            return None
        line = lines[position.line]
        word = _word_at(line, position.character)
        if not word:
            return None
        matches = [f for f in draft.functions if f.name == word]
        if not matches:
            return None
        f = matches[0]
        parts = [f"`{f.name}` — ailang 语义骨架"]
        # 稳定 symbol ID：跨语言可比较的历史锚点（零逻辑分叉，直接调内核）。
        sid = from_draft(f, language="python")
        parts.append(f"symbol ID: `{sid}`")
        if f.params:
            parts.append(f"参数: `{', '.join(f.params)}`")
        if f.dependencies:
            parts.append(f"调用: `{', '.join(f.dependencies)}`")
        if f.effects:
            parts.append(f"effect: `{', '.join(f.effects)}`")
        if f.docstring:
            parts.append(f.docstring)
        parts.append("_来源: ailang adapter（源码可推导骨架；语义未验证）_")
        return lsp.Hover(
            contents=lsp.MarkupContent(
                kind=lsp.MarkupKind.Markdown,
                value="\n\n".join(parts),
            )
        )

    return server


def _word_at(line: str, character: int) -> str:
    """取光标处的标识符（字母数字下划线）。"""
    if character > len(line):
        return ""
    left = character
    while left > 0 and (line[left - 1].isalnum() or line[left - 1] == "_"):
        left -= 1
    right = character
    while right < len(line) and (line[right].isalnum() or line[right] == "_"):
        right += 1
    return line[left:right]


def _uri_to_path(uri: str) -> Any:
    """把 file:// URI 转成 pathlib.Path（兼容 Windows 盘符）。"""
    from pathlib import Path
    from urllib.parse import unquote, urlparse

    parsed = urlparse(uri)
    if parsed.scheme != "file":
        return None
    path = unquote(parsed.path)
    if len(path) >= 3 and path[0] == "/" and path[2] == ":":
        path = path[1:]
    return Path(path)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="ailang LSP server (stdio)")
    parser.add_argument("--root", default=None, help="预加载的项目根目录")
    args = parser.parse_args()
    server = build_server(args.root)
    server.start_io()


if __name__ == "__main__":
    main()
