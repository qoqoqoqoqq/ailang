#!/usr/bin/env python3
"""端到端 demo：解析 → 查询 → 漂移检测 → 诊断。

直接用内核函数（不依赖运行中的 HTTP 服务），clone 后即可跑：

    python examples/end_to_end.py

三入口如何接同一内核，见 README「三个入口」。
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import sys

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from ailang.adapter import parse_project
from ailang.consistency import ConsistencyGuard, SemanticSnapshot, SourceFingerprint
from ailang.diagnostics import DiagnosticCode
from ailang.query import Query, QueryField, QueryOperator


def main() -> None:
    root = Path(__file__).resolve().parent / "sample_project"
    print(f"=== 1. 解析真实项目：{root} ===")
    draft = parse_project(root)
    print(f"扫描 {draft.files_scanned} 文件，提取 {len(draft.functions)} 个函数：")
    for f in draft.functions:
        print(f"  - {f.name}({', '.join(f.params)}) effects={f.effects} calls={f.dependencies}")

    print("\n=== 2. 结构化查询：谁调用了 _request ===")
    index = draft.project_index()
    hits = index.query(Query(QueryField.DEPENDENCIES, QueryOperator.CONTAINS, "_request"))
    print([r.function_name for r in hits])

    print("\n=== 3. 漂移检测：模拟语义层落后于源码 ===")
    sample = draft.functions[0]
    current_hash = hashlib.sha256((root / sample.origin).read_bytes()).hexdigest()
    stale = SemanticSnapshot(
        function=sample.name,
        semantic_hash="STALE",  # 语义层停留在旧哈希
        source=SourceFingerprint(sample.origin, current_hash),
        update_succeeded=True,  # 即使自报更新成功，独立校验仍能抓出
    )
    report = ConsistencyGuard().check([stale], observed_source_hash=current_hash)
    print(f"has_drift={report.has_drift}, drift_count={len(report.drifts)}")
    for d in report.drifts:
        assert d.code == DiagnosticCode.CONSISTENCY_DRIFT
        print(f"  [{d.code.value}] {d.message}")

    print("\n=== 4. 三入口共用的同一内核 ===")
    print("  Web UI:  ailang-server --ui    → http://127.0.0.1:8765/gui/")
    print("  Skill:   python skills/ailang/scripts/ailang.py parse <path>")
    print("  LSP:     python -m ailang.lsp --root <path>")
    print("\n完成。注意：解析成功 ≠ 语义层对 AI 真的有用（见 README 实验证据）。")


if __name__ == "__main__":
    main()
