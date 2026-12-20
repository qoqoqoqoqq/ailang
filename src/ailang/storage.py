"""Semantic layer persistence: a JSON authoritative master file plus a human-readable Markdown review view.

Design (decided by the user on 2026-12-20):
- ``.ailang/semantic-layer.json`` is the **single source of truth**: machine
  read/write, AI incremental updates, diffable, verifiable; all program logic
  reads from it only.
- ``.ailang/semantic-layer.md`` is the **human review view**: rendered
  deterministically from the JSON for quick browsing/review; clearly marked as
  "auto-generated, do not edit by hand" — any manual edit is overwritten on the
  next sync.
- This follows the same idea as ``tokenopt.py``: compact machine encoding plus
  prettified human review rendering, each playing to its strengths; it avoids
  the "human-friendly but fragmented diffs" problem of a pure YAML authority.

Cold start (a user project that has never used ailang): the initial ``init``
does only two things — create the directory and write a draft objectively
extracted from the source. Nothing is written back into host source and no
upfront project restructuring is required.
"""

from __future__ import annotations

import json
import argparse
from pathlib import Path
from typing import Any

from .adapter import FunctionDraft, ProjectDraft


SEMANTIC_DIR = ".ailang"
JSON_FILE = "semantic-layer.json"
MD_FILE = "semantic-layer.md"

_SCHEMA_VERSION = 1
_MD_BANNER = (
    "<!-- 由 ailang 从 semantic-layer.json 自动生成，请勿手动编辑。 -->\n"
    "<!-- 权威源是 semantic-layer.json；修改请在 AI 辅助下更新 JSON 后重新 sync。 -->\n\n"
)


class SemanticLayerStore:
    """Manage semantic layer persistence for a single host project."""

    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).resolve()
        self.dir = self.root / SEMANTIC_DIR
        self.json_path = self.dir / JSON_FILE
        self.md_path = self.dir / MD_FILE

    # ---- write ----

    def save(self, draft: ProjectDraft, *, with_markdown: bool = True) -> Path:
        """Write the draft as the authoritative JSON and generate the human-readable view; return the JSON path."""
        self.dir.mkdir(parents=True, exist_ok=True)
        payload = self._payload(draft)
        self.json_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        if with_markdown:
            self.sync_markdown()
        return self.json_path

    def sync_markdown(self) -> Path:
        """Re-render the Markdown view from the authoritative JSON (overwriting any manual edits)."""
        payload = self.load_payload()
        lines = [
            _MD_BANNER.rstrip("\n"),
            "",
            f"# 语义层 · {payload['root']}",
            "",
            f"- 扫描文件：{payload['files_scanned']}",
            f"- 函数数：{len(payload['functions'])}",
            f"- schema 版本：{payload['schema_version']}",
        ]
        errors = payload.get("parse_errors") or []
        if errors:
            lines += ["", "## 解析错误", ""]
            lines += [f"- {e}" for e in errors]
        lines += ["", "## 函数", "", "| 函数 | 参数 | 依赖 | effect | 来源 |", "|---|---|---|---|---|"]
        for f in payload["functions"]:
            params = ", ".join(f["params"]) or "—"
            deps = ", ".join(f["dependencies"]) or "—"
            effects = ", ".join(f["effects"]) or "—"
            doc = f.get("docstring") or ""
            name = f"`{f['name']}`" + (f" — {doc}" if doc else "")
            lines.append(
                f"| {name} | {params} | {deps} | {effects} | "
                f"{f['origin']}:{f['line']} |"
            )
        lines.append("")
        self.md_path.write_text("\n".join(lines), encoding="utf-8")
        return self.md_path

    # ---- read ----

    def exists(self) -> bool:
        return self.json_path.is_file()

    def load_payload(self) -> dict[str, Any]:
        """Read the authoritative JSON; raise a clear error when missing or corrupt."""
        if not self.json_path.is_file():
            raise FileNotFoundError(f"semantic layer not initialized: {self.json_path}")
        try:
            data = json.loads(self.json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"corrupt semantic layer JSON: {exc}") from exc
        if data.get("schema_version") != _SCHEMA_VERSION:
            raise ValueError(
                f"unsupported schema_version: {data.get('schema_version')} "
                f"(expected {_SCHEMA_VERSION})"
            )
        return data

    def load_draft(self) -> ProjectDraft:
        """Rebuild a ProjectDraft from the authoritative JSON (reused by query / IR)."""
        data = self.load_payload()
        functions = tuple(
            FunctionDraft(
                name=f["name"],
                params=tuple(f.get("params", [])),
                dependencies=tuple(f.get("dependencies", [])),
                effects=tuple(f.get("effects", [])),
                docstring=f.get("docstring", ""),
                origin=f.get("origin", ""),
                line=int(f.get("line", 0)),
            )
            for f in data["functions"]
        )
        return ProjectDraft(
            root=data["root"],
            functions=functions,
            files_scanned=int(data.get("files_scanned", 0)),
            parse_errors=tuple(data.get("parse_errors", [])),
        )

    @staticmethod
    def _payload(draft: ProjectDraft) -> dict[str, Any]:
        return {
            "schema_version": _SCHEMA_VERSION,
            **draft.to_dict(),
        }


def init_project(project_root: str | Path, draft: ProjectDraft) -> tuple[Path, Path]:
    """Cold start entry point: create .ailang/ in an existing project and write the initial draft. Returns (json, md) paths."""
    store = SemanticLayerStore(project_root)
    json_path = store.save(draft)
    return json_path, store.md_path


def main() -> None:
    """CLI entry point: ailang-init — cold start the semantic layer in an existing project (host source untouched)."""
    parser = argparse.ArgumentParser(
        description="Initialize ailang semantic layer in an existing project (read-only to host source)"
    )
    parser.add_argument("root", nargs="?", default=".", help="project root (default: cwd)")
    parser.add_argument(
        "--language",
        default=None,
        help="python | typescript | rust | go | c；省略则按扩展名自动探测",
    )
    parser.add_argument("--max-files", type=int, default=500)
    args = parser.parse_args()

    from .crosslang import HostLanguage
    from .adapter import parse_project as parse_python
    from .multilang import parse_project as parse_multilang

    root = Path(args.root).resolve()
    if not root.is_dir():
        parser.error(f"not a directory: {root}")

    if args.language:
        try:
            host = HostLanguage(args.language)
        except ValueError:
            parser.error(f"unsupported language: {args.language}")
        draft = (
            parse_python(root, max_files=args.max_files)
            if host == HostLanguage.PYTHON
            else parse_multilang(root, host, max_files=args.max_files)
        )
    else:
        # Auto-detection: reuse the server's strategy but keep the CLI standalone (no FastAPI dependency).
        from .server import _parse_auto
        draft = _parse_auto(root, args.max_files)

    json_path, md_path = init_project(root, draft)
    print(f"initialized: {json_path}")
    print(f"human view:  {md_path}")
    print(f"functions:   {len(draft.functions)} (from {draft.files_scanned} files)")
    if draft.parse_errors:
        print(f"parse errors: {len(draft.parse_errors)} (see JSON)")
