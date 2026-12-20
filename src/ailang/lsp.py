"""Editor interface: a thin LSP adapter on pygls.

Does not parse source itself nor duplicate kernel logic — on hover, the
symbol name is handed to the kernel's structured query and the result is
converted into an LSP Hover. Business behavior is identical to the HTTP
kernel / Web UI / Skill.

Dependency: pygls >= 3 (optional; a clear error is raised when missing).
Launch: ``python -m ailang.lsp`` (stdio JSON-RPC, for editor integration).
"""

from __future__ import annotations

from typing import Any

from lsprotocol import types as lsp

from .adapter import ProjectDraft, parse_project
from .symbols import from_draft


def _compatible_language_server() -> Any:
    """Support both pygls 3.x (pygls.lsp.server) and 2.x (pygls.server)."""
    try:
        from pygls.lsp.server import LanguageServer
    except ImportError:  # pragma: no cover - fallback for older versions
        from pygls.server import LanguageServer  # type: ignore[no-redef]
    return LanguageServer


LanguageServer = _compatible_language_server()


def build_server(root: str | None = None) -> Any:
    """Build the LSP server and register the ailang hover."""
    server = LanguageServer("ailang", "0.1.0")
    state: dict[str, Any] = {"draft": None}
    if root:
        state["draft"] = parse_project(root)

    @server.feature(lsp.TEXT_DOCUMENT_DID_OPEN)
    def on_open(params: lsp.DidOpenTextDocumentParams) -> None:
        # When the editor opens a file and the semantic layer is not loaded
        # yet, auto-load it once from the file's project root.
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
        # Stable symbol ID: a cross-language comparable historical anchor
        # (zero logic divergence, calls the kernel directly).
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
    """Return the identifier (alphanumeric/underscore) at the cursor."""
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
    """Convert a file:// URI into a pathlib.Path (handles Windows drive
    letters)."""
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
