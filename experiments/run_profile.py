"""模型画像实验 runner：对每个可用模型跑 10 题多维小样本基准。

用法：
    .venv/bin/python experiments/run_profile.py --model <model> [--label profile]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.tasks_profile import PROFILE_TASKS, judge_code


def main() -> int:
    from experiments.runtime import make_client, RESULTS_DIR, SYSTEM_PROMPT

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="", help="覆盖 .env 的 ARK_MODEL")
    parser.add_argument("--label", default="profile", help="结果文件名标签")
    parser.add_argument("--thinking", default="disabled", choices=("disabled", "enabled"),
                        help="thinking 开关（火山方舟 extra_body）")
    args = parser.parse_args()

    client, model = make_client()
    if args.model:
        model = args.model

    extra_body = {"thinking": {"type": args.thinking}}

    print(f"[profile] model={model} tasks={len(PROFILE_TASKS)}")
    results = []
    for task in PROFILE_TASKS:
        started = time.monotonic()
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": task["question"]},
                ],
                temperature=0,
                extra_body=extra_body,
            )
            answer = resp.choices[0].message.content or ""
            in_tok = resp.usage.prompt_tokens if resp.usage else 0
            out_tok = resp.usage.completion_tokens if resp.usage else 0
            latency = time.monotonic() - started
        except Exception as e:
            answer = f"[API ERROR] {e!r}"
            in_tok = out_tok = 0
            latency = time.monotonic() - started

        passed, checks = judge_code(task["id"], answer)
        results.append({
            "task_id": task["id"],
            "dim": task.get("dim", ""),
            "model": model,
            "passed": passed,
            "checks": checks,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "latency_sec": round(latency, 3),
            "answer": answer[:4000],
        })
        flag = "PASS" if passed else "FAIL"
        print(f"  [{flag}] {task['id']} ({task.get('dim', '')}) "
              f"lat={latency:.1f}s out={out_tok}")

    out = RESULTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    path = out / f"{stamp}-{args.label}-{model.replace('/', '_')}.json"
    payload = {
        "label": args.label,
        "model": model,
        "thinking": args.thinking,
        "created_utc": stamp,
        "results": results,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[落盘] {path}")
    summary: dict[str, dict] = {}
    for r in results:
        d = summary.setdefault(r["dim"], {"n": 0, "pass": 0})
        d["n"] += 1
        d["pass"] += 1 if r["passed"] else 0
    print("[汇总]")
    for dim, d in sorted(summary.items()):
        print(f"  {dim}: {d['pass']}/{d['n']}")
    total_pass = sum(1 for r in results if r["passed"])
    print(f"  TOTAL: {total_pass}/{len(results)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
