"""跨模型/跨轮次汇总：把多个实验结果并排对比。

用法：
    .venv/bin/python experiments/compare_runs.py experiments/results/*-final.json

输出每个文件的 A/B 解决率、IoU、token 差，以及关键观察。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+")
    args = parser.parse_args()

    rows = []
    for f in args.files:
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        # 兼容两种格式：原始 run 结果（含 results）与 rejudge 结果（含 summary）
        if "summary" in d:
            s = d["summary"]
        else:
            from experiments.metrics import compare_groups
            from experiments.runtime import ExperimentRecord
            recs = [
                ExperimentRecord(
                    r["task_id"], r["group"], r["passed"],
                    set(r.get("located", [])), r["input_tokens"], r["output_tokens"],
                    expected=set(r.get("expected", [])), model=r["model"],
                )
                for r in d["results"]
            ]
            s = compare_groups(recs)
        rows.append((Path(f).name, s))

    print(f"{'文件':<48} {'A解决率':>8} {'B解决率':>8} {'Δ':>8} {'A IoU':>8} {'B IoU':>8} {'ΔIoU':>8} {'Δtoken':>9}")
    print("-" * 115)
    for name, s in rows:
        a, b = s["A"], s["B"]
        print(f"{name:<48} {a['solve_rate']:>8.3f} {b['solve_rate']:>8.3f} "
              f"{s['solve_rate_delta']:>+8.3f} {(a['mean_location_iou'] or 0):>8.4f} "
              f"{(b['mean_location_iou'] or 0):>8.4f} "
              f"{(s['mean_location_iou_delta'] or 0):>+8.4f} {s['token_delta']:>+9d}")
    return 0


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    sys.exit(main())
