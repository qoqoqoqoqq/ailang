"""对已落盘的 corruption 实验 JSON 用改进后的判定词表重判（不重跑 API）。

用法：.venv/bin/python experiments/rejudge_corruption.py
写回 experiments/results/*corruption*.json（只更新 found/fix_quality/located 与聚合）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.corruption import (  # noqa: E402
    generate_cases,
    judge_corruption,
    summarize_judgements,
)


def main() -> int:
    cases = {c.case_id: c for c in generate_cases(variants=2)}
    results_dir = _ROOT / "experiments" / "results"
    for path in sorted(results_dir.glob("*corruption*.json")):
        if path.stem.endswith("report"):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data.get("model_results", [])
        judge_rows = []
        for r in rows:
            c = cases.get(r["case_id"])
            if c is None:
                continue
            j = judge_corruption(c, r.get("answer", ""))
            r["found"] = j.found
            r["fix_quality"] = j.fix_quality
            r["located"] = list(j.located)
            if not r.get("error"):
                judge_rows.append((c, j))
        # 重建聚合：按 case × model 计数
        agg = {}
        for cid, c in cases.items():
            subset = [r for r in rows if r["case_id"] == cid]
            models = sorted({r["model"] for r in subset})
            agg[cid] = {
                "kind": c.kind.value,
                "model_found": {
                    m: sum(1 for r in subset if r["model"] == m and r["found"])
                    for m in models
                },
                "model_fix": {
                    m: sum(1 for r in subset if r["model"] == m and r["fix_quality"])
                    for m in models
                },
                "total_per_model": max(
                    (sum(1 for r in subset if r["model"] == m) for m in models), default=0
                ),
            }
        data["model_aggregate"] = agg
        data["model_summary"] = summarize_judgements(judge_rows)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[重判] {path.name}: {len(judge_rows)} 行")
        print("  ", json.dumps(data["model_summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
