"""语义层持久化：JSON 权威主文件 + 人可读 Markdown 参照视图。

设计（用户 2026-12-20 拍板）：
- ``.ailang/semantic-layer.json`` 是**唯一权威源**（source of truth）：机器读写、
  AI 增量更新、可 diff、可校验；所有程序逻辑只读它。
- ``.ailang/semantic-layer.md`` 是**人审核视图**：从 JSON 确定性渲染，供人快速
  浏览/审核；明确标注「自动生成，勿手动编辑」，任何手改在下次 sync 时被覆盖。
- 这与 ``tokenopt.py`` 的思路一致：机器紧凑编码 + 人审核美化渲染，各取所长；
  避免了纯 YAML 作为权威源时「人读友好但 diff 碎」的问题。

冷启动（用户项目从未用过 ailang）：初次 ``init`` 只做两件事——建目录 + 写入
从源码客观抽取的草案。不写回宿主源码、不要求项目预先改造。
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
    """管理单个宿主项目的语义层持久化。"""

    def __init__(self, project_root: str | Path) -> None:
        self.root = Path(project_root).resolve()
        self.dir = self.root / SEMANTIC_DIR
        self.json_path = self.dir / JSON_FILE
        self.md_path = self.dir / MD_FILE

    # ---- 写 ----

    def save(self, draft: ProjectDraft, *, with_markdown: bool = True) -> Path:
        """把草案写成权威 JSON，并生成人可读视图；返回 JSON 路径。"""
        self.dir.mkdir(parents=True, exist_ok=True)
        payload = self._payload(draft)
        self.json_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        if with_markdown:
            self.sync_markdown()
        return self.json_path

    def sync_markdown(self) -> Path:
        """从权威 JSON 重新渲染 Markdown 视图（覆盖任何手改）。"""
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

    # ---- 读 ----

    def exists(self) -> bool:
        return self.json_path.is_file()

    def load_payload(self) -> dict[str, Any]:
        """读取权威 JSON；不存在或损坏时抛清晰错误。"""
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
        """从权威 JSON 还原 ProjectDraft（供 query / IR 复用）。"""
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
    """冷启动入口：在现有项目建 .ailang/ 并写入初始草案。返回 (json, md) 路径。"""
    store = SemanticLayerStore(project_root)
    json_path = store.save(draft)
    return json_path, store.md_path


def main() -> None:
    """CLI 入口：ailang-init —— 在现有项目冷启动语义层（不改动宿主源码）。"""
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
        # 自动探测：复用 server 的策略但保持 CLI 独立（无 FastAPI 依赖）
        from .server import _parse_auto
        draft = _parse_auto(root, args.max_files)

    json_path, md_path = init_project(root, draft)
    print(f"initialized: {json_path}")
    print(f"human view:  {md_path}")
    print(f"functions:   {len(draft.functions)} (from {draft.files_scanned} files)")
    if draft.parse_errors:
        print(f"parse errors: {len(draft.parse_errors)} (see JSON)")
