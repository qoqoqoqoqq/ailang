"""realbugs3 runner：2026-12 新披露 CVE（零记忆验证）× A/B2/B 三组。

用法：
    .venv/bin/python experiments/run_realbugs3.py --model <model> [--groups A,B2,B] [--rounds N]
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

from experiments.realbugs3 import OBF_BUGS, judge_realbug3
from experiments.runtime import make_client, save_results, SYSTEM_PROMPT, build_prompt
from experiments.metrics import compare_groups, ExperimentRecord
from experiments.semantic_layer import render_bare_list, render_compact
from experiments.run_realbugs2 import RawResult

QUESTIONS = {
    "P1": "这是一个以 root 运行的备份守护进程的任务启动函数实现。请审查这段代码：它存在什么安全缺陷？触发场景是什么？会造成什么后果？",
    "P2": "这是一个以特权身份运行的系统日志收集服务的导出函数实现。请审查这段代码：它存在什么安全缺陷？触发场景是什么？会造成什么后果？",
    "P3": "这是一个会议服务的控制接口处理函数实现。请审查这段代码：它存在什么安全缺陷？触发场景是什么？会造成什么后果？",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--label", default="realbugs3")
    parser.add_argument("--groups", default="A,B2,B")
    parser.add_argument("--thinking", default="disabled", choices=("disabled", "enabled"))
    parser.add_argument("--rounds", type=int, default=2)
    args = parser.parse_args()

    client, _ = make_client()
    model = args.model
    layer = render_compact()
    bare = render_bare_list()
    groups = tuple(g.strip().upper() for g in args.groups.split(",") if g.strip())

    print(f"[realbugs3] model={model} bugs={len(OBF_BUGS)} "
          f"groups={'/'.join(groups)} rounds={args.rounds}")

    raws: list[RawResult] = []
    for rnd in range(1, args.rounds + 1):
        for bug in OBF_BUGS:
            for group in groups:
                sem = {"A": None, "B2": bare, "B": layer}.get(group)
                prompt = build_prompt(QUESTIONS[bug.bug_id], bug.snippet, sem)
                started = time.monotonic()
                try:
                    resp = client.chat.completions.create(
                        model=model,
                        messages=[
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0,
                        extra_body={"thinking": {"type": args.thinking}},
                    )
                    answer = resp.choices[0].message.content or ""
                    usage = resp.usage
                except Exception as e:
                    answer = f"[API ERROR] {e!r}"
                    usage = None
                latency = time.monotonic() - started
                passed = judge_realbug3(bug.bug_id, answer)
                raws.append(RawResult(
                    task_id=bug.bug_id, group=group, model=model, answer=answer,
                    passed=passed,
                    input_tokens=usage.prompt_tokens if usage else 0,
                    output_tokens=usage.completion_tokens if usage else 0,
                    latency_sec=latency, prompt=prompt,
                ))
                print(f"[r{rnd}][{group}] {bug.bug_id}({bug.difficulty}): "
                      f"{'PASS' if passed else 'FAIL'}")

    path = save_results(raws, args.label, layer_stats={
        "compact_chars": len(layer), "bare_chars": len(bare),
        "task_set": "realbugs3-v1-cve2026-12", "thinking": args.thinking,
        "rounds": args.rounds, "model": model,
    })
    summary = compare_groups([r.to_record() for r in raws])
    print(f"[汇总] {json.dumps(summary, ensure_ascii=False, indent=2)}")
    print(f"[结果文件] {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
