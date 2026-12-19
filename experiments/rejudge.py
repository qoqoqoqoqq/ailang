"""对已保存的原始回答用当前判定器重判（不重新调用 API）。

用途：修正判定器规则后，用同一批模型回答重算指标，保证判定规则可演化、
原始证据不被覆盖。输出新的 summary 文件，不改原 records。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.metrics import compare_groups  # noqa: E402
from experiments.runtime import ExperimentRecord, judged_from_text  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result_file", help="experiments/results/*.json")
    parser.add_argument("--label", default="rejudged", help="输出标签")
    args = parser.parse_args()

    data = json.loads(Path(args.result_file).read_text(encoding="utf-8"))
    new_results = []
    for r in data["results"]:
        passed, located, expected = judged_from_text(r["task_id"], r["answer"])
        new_results.append({
            **r,
            "passed_before": r["passed"],
            "passed": passed,
            "located": sorted(located),
            "expected": sorted(expected),
        })

    records = [
        ExperimentRecord(
            r["task_id"], r["group"], r["passed"],
            set(r["located"]), r["input_tokens"], r["output_tokens"],
            expected=set(r["expected"]), model=r["model"],
        )
        for r in new_results
    ]
    summary = compare_groups(records)
    out = Path(args.result_file).with_name(
        f"{Path(args.result_file).stem}-{args.label}.json"
    )
    out.write_text(json.dumps({
        "label": args.label,
        "source": str(args.result_file),
        "summary": summary,
        "results": new_results,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    changed = [(r["group"], r["task_id"], r["passed_before"], r["passed"])
               for r in new_results if r["passed_before"] != r["passed"]]
    print(f"[重判变更] {changed}")
    print(f"[输出] {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
